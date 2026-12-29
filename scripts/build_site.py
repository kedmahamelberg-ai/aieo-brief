#!/usr/bin/env python3
"""Build a source-linked Brief and stable historical story pages; private inputs never ship."""
from __future__ import annotations
from owner_news_exclusions import EXCLUDED_EVENT_IDS
from editorial_corrections import apply_corrections, corrections, reading_proof, reviewed_source_url_sets
from source_copy_reviews import apply_source_copy_reviews
from split_event_archive import restore_split_archives
from article_access_audit import audit as audit_article_access
from news_reading import prepare_display as prepare_news_display, EFFECT_LABELS
from claim_grounding import VERSION as GROUNDING_VERSION
import argparse, collections, copy, hashlib, json, os, re, shutil, time
from functools import lru_cache
from datetime import datetime, timezone, date
from pathlib import Path
from urllib.parse import urlparse
from xml.sax.saxutils import escape as xml_escape
import requests
from PIL import Image, ImageOps
from jinja2 import Environment, FileSystemLoader, select_autoescape
from brief_contract import validate_complete_export, validate_pair, load_config, safe_url, digest, editorial_source_fingerprint, editorial_content_fingerprint, relationship_fingerprint, MARKETS, PROMPT_VERSION
from brief_database import dbmaps, recovered_public_source_links
from news_notifications import public_settings
from daily_selection import rotation_plan, reading_day, reading_time_slot
from culture_library import publication as culture_publication, discoveries as culture_discoveries, summary as culture_summary
from english_publication import EnglishPublication, content_version, LAYOUT
from weekly_overviews import prepare_weekly_overviews, published_overviews, engagement_items, social_queue
from weekly_editorials import validate_public_weekly_sources
from short_links import short_link_routes
from article_urls import assign_article_urls
from search_metadata import identity_graph, canonical_local, weekly_overview_with_canonical_links
from spotlight import spotlight_feed
from story_photos import photo_registry, story_photo
from editorial_artifacts import isolated_artifact
from research_reading import ready_for_research_feed, restore_reading_scope, withhold_abstract_summary
from research_affiliations import clean_institutions, apply_reviewed_affiliations
from source_evidence_quality import assess_body
from source_chronology import older_source_year
from government_briefs import cards as government_cards, load as government_state, withdraw_record, OWNER_REMOVED_GOVERNMENT_KEYS
ROOT=Path(__file__).resolve().parents[1]
SITE=ROOT/'_site'
OBS=os.environ.get('OBSERVATORY_BASE_URL','https://observatory.hamelberg-ai.com').rstrip('/')
TOPICS={'work':'Work & skills','creativity':'Culture & creativity','everyday':'Everyday life','policy':'Rules & rights','technology':'AI & technology','research':'Science & research','business':'Business & investment'}
DIRECTION_LABELS=EFFECT_LABELS
ISO={'CAN':'CA','CHN':'CN','FRA':'FR','GBR':'GB','USA':'US',**dict((k,k) for k,_ in MARKETS)}

def optimize_site_photos(site: Path) -> None:
    """Reduce the Pages artifact without changing source assets or image geometry."""
    original_bytes = optimized_bytes = changed = 0
    for folder in ('culture', 'spotlight'):
        for path in (site / 'assets' / folder).rglob('*'):
            if path.suffix.lower() not in ('.jpg', '.jpeg') or not path.is_file():
                continue
            size = path.stat().st_size
            original_bytes += size
            if size < 100_000:
                optimized_bytes += size
                continue
            with Image.open(path) as source:
                profile = source.info.get('icc_profile')
                photo = ImageOps.exif_transpose(source).convert('RGB')
                options = {'format': 'JPEG', 'quality': 84, 'subsampling': 0,
                           'optimize': True, 'progressive': True}
                if profile:
                    options['icc_profile'] = profile
                temporary = path.with_name(path.name + '.optimized')
                photo.save(temporary, **options)
            candidate_size = temporary.stat().st_size
            if candidate_size < size:
                temporary.replace(path)
                optimized_bytes += candidate_size
                changed += 1
            else:
                temporary.unlink()
                optimized_bytes += size
    print(f'Pages photo transfer: {original_bytes} -> {optimized_bytes} bytes across {changed} optimized files')


def prune_unreferenced_culture_photos(site: Path, cards: list[dict], overviews: list[dict]) -> None:
    """Deploy museum photos used by public pages; keep the source library intact."""
    referenced = set()
    for item in cards:
        path = item.get('image_path', '')
        if re.fullmatch(r'assets/culture/[a-f0-9]{24}\.jpg', path):
            referenced.add(Path(path).name)
    for overview in overviews:
        for kind in ('markets', 'research'):
            path = overview.get(kind, {}).get('image_path', '')
            if re.fullmatch(r'assets/culture/[a-f0-9]{24}\.jpg', path):
                referenced.add(Path(path).name)
    folder = site / 'assets' / 'culture'
    removed = 0
    for path in folder.glob('*.jpg'):
        if path.name not in referenced:
            path.unlink()
            removed += 1
    print(f'Pages culture photos: kept {len(referenced)} referenced files; removed {removed} unused deployment copies')


def pin_weekly_images(site: Path, overviews: list[dict]) -> dict[str, str]:
    """Keep approved weekly art at verified, content-addressed deployment URLs.

    Culture rotates independently of the weekly archive. A dedicated copy keeps
    old overviews independent of that library and replaces cached failed URLs.
    Approval records and the artwork bytes remain unchanged.
    """
    paths = {}
    for overview in overviews:
        for kind in ('markets', 'research'):
            section = overview.get(kind, {})
            path = section.get('image_path')
            if not path or path in paths or section.get('status') != 'ready':
                continue
            source = (site / path).resolve()
            if not source.is_relative_to((site / 'assets').resolve()) or not source.is_file():
                raise ValueError('Weekly image missing from deployment: ' + path)
            with Image.open(source) as image:
                image.load()
            fingerprint = hashlib.sha256(source.read_bytes()).hexdigest()[:16]
            relative = f'assets/weekly-overviews/{source.stem}-{fingerprint}{source.suffix}'
            target = site / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
            paths[path] = relative
    return paths


def utc_now(): return datetime.now(timezone.utc).isoformat()
def fetch(url):
    r=requests.get(url,timeout=45);r.raise_for_status();return r.json()
def inputs(preview=False):
    if preview:
        return tuple(json.loads((ROOT/'data/preview'/x).read_text()) for x in ('release.json','symbiosis.json'))
    for attempt in range(3):
        try:
            return validate_complete_export(fetch(f'{OBS}/data/brief/current.json'))
        except (ValueError, requests.RequestException):
            if attempt==2: raise
            time.sleep(2)
def text(value): return re.sub(r'\s+',' ',str(value or '')).replace('—',',').strip()
def validate_current_readings(news):
    """Keep a directional label from shipping with an empty explanation."""
    for row in news:
        if row.get('english_status') == 'pending' or not row.get('evidence_complete'):
            continue
        for direction, reading in (('human_direction', 'for_humans'), ('ai_direction', 'for_ai')):
            if row.get(direction) in ('gain', 'loss', 'mixed') and not text(row.get(reading)):
                raise ValueError(f"{row.get('key')}: {direction} requires a source-scoped {reading} reading")
def clean_body_paragraphs(paragraphs):
    """Drop isolated generator fields from previously stored editorial bodies."""
    return [p for p in paragraphs if not isolated_artifact(p)]
def fmt(value):
    try: return datetime.fromisoformat(str(value)[:10]).strftime('%d %b %Y').lstrip('0')
    except ValueError: return ''
def public_evidence(value):
    # Audit-process commentary is private, while the actual evidence stays intact.
    sentences=re.split(r'(?<=[.!?])\s+',text(value))
    bad=re.compile(r'old (?:rationale|classification)|earlier (?:rationale|classification)|previous (?:coding|rationale)|supabase|override|reclassif|gold.standard|rubric|stored body|manually|model.cod|coding|codebook',re.I)
    return ' '.join(s for s in sentences if not bad.search(s))
def detect_topic(event):
    raw=text((event.get('classification') or {}).get('topic')).lower()
    value=raw+' '+text(event.get('event_title')).lower()
    for key,terms in [('policy','regulat|polic|law|copyright|govern|rights'),('work','work|job|skill|employ|educat|student|teach|legal'),('creativity','music|creativ|art |film|fiction|culture'),('research','scient|research|study|discovery'),('business','business|invest|profit|stocks|fund|market|valuation|bank')]:
        if re.search(terms,value):return key
    return 'technology' if re.search('model|chip|robot|compute|agent',value) else 'everyday'
@lru_cache(maxsize=1)
def legacy_content_proofs():
    path=ROOT/'data/editorial/legacy-content-proofs.json'
    return json.loads(path.read_text()) if path.exists() else {}

def version_valid(version, row, release, event=None, legacy_proofs=None):
    if not version or version.get('publication_status') not in ('published','preview'):return False
    basis=version.get('evidence_basis_summary') or {}
    if basis.get('prompt_version')!=PROMPT_VERSION:return False
    # Independent Observatory rereadings may change axes and summary wording
    # while the original reporting stays byte-for-byte identical. Reuse an
    # accepted article only with proof of the same event and complete sources.
    # Its reviewed boxes remain in the version; a model rereading cannot
    # silently replace them or turn the article into a headline-only stub.
    if event and basis.get('release_id')==release.get('release_id'):
        current_content=editorial_content_fingerprint(event,row)
        content_proof=basis.get('editorial_content_fingerprint')
        if not content_proof or content_proof != current_content:
            old=(legacy_content_proofs().get(basis.get('source_release_sha256')) or {}).get(str(row.get('event_id')))
            accepted=([old.get('editorial_source_fingerprint')]+old.get('accepted_version_fingerprints',[])) if old else []
            if (old and basis.get('editorial_source_fingerprint') in accepted
                    and ('input_fingerprint' not in old or (
                        content_proof and old['input_fingerprint']==basis.get('input_fingerprint')
                        and basis.get('access_recovery_validated') is True))
                    and (not content_proof or content_proof in old.get('accepted_content_fingerprints', []))):
                content_proof=old.get('editorial_content_fingerprint')
        if (basis.get('access_recovery_validated') is True
                and basis.get('verified_copy_fingerprint') == current_content):
            return True
        if content_proof and content_proof==current_content:
            return True
    if basis.get('axes_sha256')!=digest(row.get('axes',{})):
        # A corrected reading changes the relationship/export hash, but the
        # original full source and independently reviewed story prose remain.
        key='event:'+str(row.get('event_id') or '')
        proof=reading_proof(key,ROOT)
        current=(row.get('evidence_basis_summary') or {}).get('source_fingerprints')
        source_urls={s.get('url') for s in (event or {}).get('sources',[])}
        return bool(proof and basis.get('release_id')==release.get('release_id')
                    and proof['source_fingerprints']==current
                    and set(proof['source_urls'])==source_urls)
    if basis.get('source_release_sha256')==release.get('content_sha256'):return True
    if not event or basis.get('release_id')!=release.get('release_id'):return False
    proof=basis.get('editorial_source_fingerprint')
    if not proof:
        proof=(legacy_proofs or {}).get(basis.get('source_release_sha256'),{}).get(str(row.get('event_id')))
    return bool(proof and proof==editorial_source_fingerprint(event,row))

def source_ready_for_editorial(axes, readiness):
    """A stale upstream reading cannot certify a source rejected by the local source gate."""
    if not axes.get('evidence_complete'):
        return False
    if not readiness:
        return True
    return int(readiness.get('full_source_count') or 0) > 0


def merge_held_news_routes(old, held):
    """Restore missing records and retain new aliases on already cached stories."""
    records = {item['key']: copy.deepcopy(item) for item in old}
    for seed in held:
        existing = records.get(seed['key'])
        if existing is None:
            records[seed['key']] = copy.deepcopy(seed)
            continue
        paths = {existing['path'], seed['path'],
                 *existing.get('legacy_paths', []), *seed.get('legacy_paths', [])}
        existing['legacy_paths'] = sorted(paths - {existing['path']})
    return list(records.values())


def retain_withheld_news(old, current_keys, release_id):
    """Preserve shared URLs when a source hold removes a current-edition item."""
    retained = {}
    for original in old:
        item = copy.deepcopy(original)
        if (item.get('kind') == 'news' and item.get('edition') == release_id
                and item.get('key') not in current_keys and not item.get('withdrawn')):
            item.update(headline='Story awaiting source review',
                        deck='This story is being checked. Its source link remains available below.',
                        what_happened='', why_it_matters='', body_paragraphs=[],
                        for_humans='', for_ai='', summary='', has_editorial=False,
                        evidence_complete=False, withdrawn=True, reading_minutes=0,
                        human_direction='none', ai_direction='none',
                        box_effects={'human': 'none', 'ai': 'none'}, limitation='')
        retained[item['key']] = item
    return retained

def reviewed_source_link(source, reading, recovered):
    """Cite the full public page only when the reviewed body is the current one."""
    original=safe_url(source.get('url'),allow_http=True)
    candidate=(recovered or {}).get(str(source.get('article_id'))) or {}
    final=safe_url(candidate.get('url'))
    fingerprints=(reading.get('evidence_basis_summary') or {}).get('source_fingerprints') or {}
    if (original and final and candidate.get('discovery_url')==original
            and candidate.get('body_sha256')==fingerprints.get(str(source.get('article_id')))
            and urlparse(original).hostname==urlparse(final).hostname
            and '/wp-json/' not in urlparse(final).path):
        return final
    return original


def cards(release,sym,registry,readiness,editorial,preview=False,legacy_proofs=None,recovered_links=None):
    axesmap={r['event_id']:r for r in sym['evidence']}
    supplement_path=ROOT/'data/editorial/source-supplements.json'
    supplements=json.loads(supplement_path.read_text()).get('sources',{}) if supplement_path.exists() else {}
    marketmap=collections.defaultdict(set)
    for article in (release.get('units') or {}).get('coverage_articles',[]):
        eid=str(article.get('effective_event_id') or article.get('event_id'))
        for country in article.get('search_markets') or []:
            if country in ISO:marketmap[eid].add(ISO[country])
    names=dict(MARKETS);output=[]
    for event in release['evidence']:
        old_year=older_source_year(event)
        if old_year:
            print('::warning::Withheld news event '+str(event.get('event_id'))+' from the current edition: source URL dates it to '+str(old_year)+', but the release dates it to '+str(event.get('event_date'))+'.')
            continue
        eid=str(event.get('effective_event_id') or event['event_id']);row=axesmap[eid];axes=row['axes']
        reg=registry.get(eid) or {};ready=readiness.get(eid) or {};v=editorial.get(eid)
        if not version_valid(v,row,release,event,legacy_proofs):v=None
        for key in ('human','ai'):
            if axes[key]['direction'] not in DIRECTION_LABELS:raise ValueError('Invalid direction')
        sources=[]
        for src in event.get('sources') or []:
            url=reviewed_source_link(src,row,recovered_links)
            if url:sources.append({'publisher':text(src.get('publisher') or src.get('name') or urlparse(url).hostname),'headline':text(src.get('headline')),'url':url,'date':str(src.get('published_date') or '')[:10],'language':src.get('source_language','')})
        supplement=supplements.get(eid,{})
        if supplement:
            url=safe_url(supplement.get('source_url'))
            quality=assess_body({'body_text':supplement.get('evidence_text'),'content_basis':'full_source'})
            if url and (quality['usable_complete_body'] and quality['body_sha256']==supplement.get('evidence_sha256')
                        or not supplement.get('evidence_text') and supplement.get('evidence_sha256')):
                sources.append({'publisher':text(supplement['publisher']),'headline':text(supplement['headline']),
                                'url':url,'date':str(supplement.get('published_at') or '')[:10],'language':'zh'})
        if not sources:raise ValueError('A story has no usable source link: '+eid)
        slug=str(reg.get('slug') or 'development-'+eid)
        if not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_-]{0,180}',slug):slug='development-'+eid
        topic=detect_topic(event);market=sorted(marketmap[eid]);original=text(event.get('event_title'))
        if v:
            headline=text(v['editorial_headline']);deck=text(v['editorial_deck'])
            body=clean_body_paragraphs([text(p) for p in re.split(r'\n\s*\n',v.get('body_markdown','')) if text(p)])
            happened=text(v.get('what_happened'));why=text(v.get('why_it_matters'))
            basis='AIEO summary'
        else:
            headline=original;body=[];happened='';why=''
            deck='Original reporting at '+sources[0]['publisher']+'. No checked Brief article is available yet.'
            basis='Publisher headline'
        # Observatory source readings are not a substitute for a checked Brief
        # article. Source-only records must never publish their prose as impact
        # boxes while the editorial review is pending or rejected.
        human=public_evidence(axes['human'].get('evidence')) if v else ''
        ai=public_evidence(axes['ai'].get('evidence')) if v else ''
        if v:
            if (v.get('evidence_basis_summary') or {}).get('grounding_version')==GROUNDING_VERSION:
                # Empty grounded text is an intentional reviewed result; old axis prose must not replace it.
                human=text(v.get('for_humans'));ai=text(v.get('for_ai'))
            else:
                human=text(v.get('for_humans')) or human;ai=text(v.get('for_ai')) or ai
        # A reviewed editorial can intentionally withhold an unsupported axis
        # reading. Do not publish the upstream directional claim without text
        # that explains it to readers.
        human_direction = axes['human']['direction'] if not v or human or axes['human']['direction'] in ('none', 'unresolved') else 'unresolved'
        ai_direction = axes['ai']['direction'] if not v or ai or axes['ai']['direction'] in ('none', 'unresolved') else 'unresolved'
        human_label=DIRECTION_LABELS[human_direction] if human or not v else DIRECTION_LABELS['unresolved']
        ai_label=DIRECTION_LABELS[ai_direction] if ai or not v else DIRECTION_LABELS['unresolved']
        count=max(1,round(len((' '.join([happened,why,human,ai,*body])).split())/220)) if v else 0
        output.append({'key':'event:'+eid,'event_id':eid,'kind':'news','slug':slug,'path':f'story/{slug}/index.html','headline':headline,'original_headline':original,'deck':deck,'what_happened':happened,'why_it_matters':why,'body_paragraphs':body,'for_humans':human,'for_ai':ai,'human_direction':human_direction,'ai_direction':ai_direction,'human_label':human_label,'ai_label':ai_label,'evidence_complete':source_ready_for_editorial(axes,ready),'display_scope':text(row.get('display_scope')) if v else '', 'sources':sources,'source_count':len(sources),'publisher':sources[0]['publisher'],'date':str(event.get('event_date') or '')[:10],'display_date':fmt(event.get('event_date')),'markets':market,'market_label':' · '.join(names[c] for c in market) or 'Market not recorded','topic':topic,'topic_label':TOPICS[topic],'reading_minutes':count,'summary_basis':basis,'claim_status':((v or {}).get('evidence_basis_summary') or {}).get('claim_status','reporting'),'limitation':text(((v or {}).get('evidence_basis_summary') or {}).get('limitation')) if v else '', 'has_editorial':bool(v),'access_recovery_validated':((v or {}).get('evidence_basis_summary') or {}).get('access_recovery_validated') is True,'edition':release['release_id'],'period_start':release['period_start'],'period_end':release['period_end']})
        if v and (effects:=(v.get('evidence_basis_summary') or {}).get('box_effects')) is not None:
            output[-1]['box_effects']=copy.deepcopy(effects)
    return sorted(output,key=lambda c:(c['date'],c['key']),reverse=True)


def apply_current_source_corrections(rows, release_id, root=ROOT):
    """Old reviewed prose cannot promote a source-only record in a new release.

    A carried event ID may have different publisher evidence this week. Its
    current editorial must pass version_valid before any approved article prose
    can be applied. Historical saved articles retain their approved edits.
    """
    reviewed_sources = reviewed_source_url_sets(root)
    source_only_holds = {key for key, after in corrections(root).items()
                         if after.get('has_editorial') is False}
    eligible = []
    for item in rows:
        if item.get('kind') == 'news' and item.get('edition') == release_id:
            if not item.get('has_editorial') and item.get('key') not in source_only_holds:
                continue
            current_urls = tuple(source.get('url') for source in item.get('sources', []))
            if (item.get('key') in reviewed_sources
                    and current_urls not in reviewed_sources[item['key']]):
                print('::warning::Skipped earlier correction for '
                      + item['key'] + ': current release source URLs changed.')
                continue
        eligible.append(item)
    apply_corrections(eligible, root)
    return rows

def withhold_unfinished_news_prose(rows):
    """A source-only card must carry only source metadata at publication."""
    fields = ('what_happened', 'why_it_matters', 'for_humans', 'for_ai', 'limitation')
    for row in rows:
        if row.get('kind') != 'news' or row.get('has_editorial'):
            continue
        leaked = [field for field in fields if row.get(field)]
        leaked += [field for field in ('body_paragraphs', 'reading_minutes')
                   if row.get(field)]
        if leaked:
            print('::warning::Withheld stale article fields from source-only news '
                  + str(row.get('key')) + ': ' + ', '.join(leaked))
        for field in fields:
            row[field] = ''
        row.update(body_paragraphs=[], reading_minutes=0,
                   human_direction='none', ai_direction='none')
        row.pop('box_effects', None)
    return rows


def papers(sanitize=True):
    p=ROOT/'data/research/public.json'
    if not p.exists():return []
    raw=json.loads(p.read_text()).get('papers',[]);out=[]
    for r in raw:
        r=restore_reading_scope(r)
        if sanitize:r=withhold_abstract_summary(r)
        if not apply_reviewed_affiliations(r):
            r['institutions']=clean_institutions(r.get('institutions'),r.get('authors'))
        if not safe_url(r.get('url')):continue
        key=str(r['key'])
        if not re.fullmatch(r'paper:[a-f0-9]{24}',key):raise ValueError('Unsafe paper key')
        slug=key.replace(':','-')
        out.append({**r,'kind':'research','slug':slug,'path':f'research/{slug}/index.html','source_count':1,'sources':[{'publisher':r['publisher'],'headline':r['original_headline'],'url':r['url'],'date':r['date'],'language':'en'}],'display_date':fmt(r['date']),'markets':[],'market_label':'Research','topic':'research','topic_label':TOPICS['research'],'human_direction':'unresolved','ai_direction':'unresolved','for_humans':'','for_ai':'','human_label':'','ai_label':'','evidence_complete':False,'display_scope':'','edition':r['date'][:7],'summary_basis':r.get('summary_basis','Paper reference'),'body_paragraphs':clean_body_paragraphs(r.get('body_paragraphs',[])),'reading_minutes':max(1,r.get('reading_minutes',1)),'has_editorial':bool(r.get('has_editorial'))})
    return sorted(out,key=lambda x:x['date'],reverse=True)

def persist_repaired_research_scopes(path):
    """Save proof-backed scope repairs with the validated publication archive."""
    if not path.exists():return 0
    payload=json.loads(path.read_text())
    old=payload.get('papers',[])
    repaired=[restore_reading_scope(dict(row)) for row in old]
    for row in repaired:
        apply_reviewed_affiliations(row)
    changed=sum(a!=b for a,b in zip(old,repaired))
    if changed:
        payload['papers']=repaired
        path.write_text(json.dumps(payload,ensure_ascii=False,indent=2)+'\n')
    return changed

def culture_items():
    labels={'illustration':'Art & illustration','poetry':'Poetry','text':'A short reading','quote':'A quotation','music':'Music'}
    out=[]
    for r in culture_publication(root=ROOT).get('items',[]):
        if not re.fullmatch(r'culture:[a-f0-9]{24}',r.get('key','')) or r.get('culture_type') not in labels:raise ValueError('Invalid culture record')
        if not safe_url(r.get('source_url')) or not r.get('creator') or not safe_url(r.get('rights',{}).get('url')):raise ValueError('Culture attribution is incomplete')
        slug=r['key'].replace(':','-');image=r.get('image_path','')
        if image and (not re.fullmatch(r'assets/culture/[a-f0-9]{24}\.jpg',image) or not (ROOT/image).is_file()):image=''
        out.append({**r,'creator_origin':r.get('creator_origin') or 'Origin not recorded in the source','image_path':image,'kind':'culture','slug':slug,'path':f'culture/{slug}/index.html','sources':[{'publisher':r['publisher'],'headline':r['headline'],'url':r['source_url'],'date':r.get('work_date',''),'language':r.get('language','')}],'source_count':1,'display_date':fmt(r['date']),'markets':[],'market_label':'Daily culture','topic':r['culture_type'],'topic_label':labels[r['culture_type']],'research_label':labels[r['culture_type']],'human_direction':'unresolved','ai_direction':'unresolved','evidence_complete':False,'edition':r['date'],'summary_basis':'Selected '+fmt(r['date']),'has_editorial':False,'reading_minutes':max(1,round(len(r.get('excerpt','').split())/200))})
    for item in out:
        for field in ('excerpt','quote_context'):
            item[field+'_parts']=[{'text':part[1:-1] if part.startswith('_') and part.endswith('_') else part,'emphasis':part.startswith('_') and part.endswith('_')} for part in re.split(r'(_[^_]+_)',item.get(field,''))]
    return sorted(out,key=lambda x:(x['date'],x['key']),reverse=True)

def advertising_eligible(page, story=None, news=()):
    """Exclude source-only links, account pages and cultural excerpts from ads."""
    def editorial(item):
        return bool(item.get('has_editorial') and (item.get('what_happened') or item.get('body_paragraphs')))
    if page == 'home':
        return len(news) >= 4 and any(editorial(item) for item in news)
    return page == 'story' and bool(story) and story.get('kind') in ('news', 'research') and editorial(story)

def sitemap_articles(items):
    """Return only original, substantial Brief articles for sitemap submission.

    Archive and culture pages remain public and linked from their collections, but
    a sitemap should not ask a crawler to process source-only cards or short
    excerpts as standalone search results. The page itself stays available to
    readers and retains its canonical URL.
    """
    return [item for item in items if item.get('has_editorial') and (item.get('what_happened') or item.get('body_paragraphs'))]


def completed_news(items):
    """Only checked, substantive news articles belong in the reading feed."""
    return [item for item in items if item.get('has_editorial')
            and item.get('what_happened') and item.get('body_paragraphs')]


def recent_completed_news(current, archive):
    """Keep the preceding edition's finished articles on the home reading feed."""
    keys = {item['key'] for item in current}
    editions = {item.get('edition', '') for item in current}
    prior = [item for item in completed_news(archive)
             if item.get('kind') == 'news' and item['key'] not in keys
             and item.get('edition', '') < max(editions, default='')]
    latest = max((item.get('edition', '') for item in prior), default='')
    return [item for item in prior if item.get('edition', '') == latest]


def absolute_url(baseurl, path):
    return (baseurl.rstrip('/') + '/' + path.lstrip('/')) if baseurl and path else ''


def image_object(baseurl, path, alt='', caption='', credit='', rights='', source_url=''):
    """Describe a page image in schema without inventing ownership details."""
    url = absolute_url(baseurl, path)
    if not url:
        return None
    result = {'@type': 'ImageObject', 'contentUrl': url, 'url': url,
              'caption': caption or alt, 'description': alt or caption,
              'representativeOfPage': True}
    if credit:
        result['creditText'] = credit
    if rights:
        result['copyrightNotice'] = rights
    if source_url:
        result['isBasedOn'] = source_url
    return result


def article_schema(item, canonical, baseurl, page_image='', page_image_alt=''):
    """Source-linked Article markup for people, search and answer engines."""
    if not item or not item.get('has_editorial'):
        return None
    image = image_object(baseurl, page_image, page_image_alt)
    schema = {'@context': 'https://schema.org',
              '@type': 'NewsArticle' if item.get('kind') == 'news' else 'Article',
              'mainEntityOfPage': {'@type': 'WebPage', '@id': canonical},
              'headline': item.get('page_headline') or item['headline'],
              'description': item.get('page_description') or item['deck'],
              'datePublished': item['date'], 'dateModified': item.get('date_modified', item['date']),
              'author': {'@type': 'Person', '@id': 'https://kedmahamelberg.com/#person',
                         'name': 'Kedma Hamelberg', 'url': 'https://kedmahamelberg.com/'},
              'publisher': {'@id': 'https://brief.hamelberg-ai.com/#organization'},
              'about': {'@type': 'Thing', 'name': item.get('topic_label', 'AI')},
              'citation': [source['url'] for source in item.get('sources', []) if source.get('url')]}
    if item.get('limitation'):
        schema['disambiguatingDescription'] = item['limitation']
    if image:
        schema['image'] = image
    return schema

def sponsor_is_active(config, day, preview=False):
    sponsor=config.get('sponsor',{})
    return bool(not preview and sponsor.get('enabled') and sponsor.get('starts','')<=day<=sponsor.get('ends',''))


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--preview',action='store_true');parser.add_argument('--mock',action='store_true',help='Compatibility alias for the real-source preview');parser.add_argument('--output',default='_site');parser.add_argument('--update-archive',action='store_true');args=parser.parse_args()
    global SITE;SITE=ROOT/args.output
    if SITE.resolve()==ROOT or ROOT not in SITE.resolve().parents:raise ValueError('Build directory must be inside the repo')
    preview=args.preview or args.mock
    config=load_config(ROOT);release,sym=inputs(preview);validate_pair(release,sym)
    if preview:
        registry={};readiness={};editorial=json.loads((ROOT/'data/preview/editorial.json').read_text())
        config.update(community_enabled=False,ga4_measurement_id='',supabase_publishable_key='');config['adsense']['enabled']=False
    else:
        registry,readiness,editorial=dbmaps(False)
        axes_by_id={x['event_id']:x for x in sym['evidence']}
        for seedfile in sorted((ROOT/'data/editorial').glob('seed-*.json')):
            for eid,version in json.loads(seedfile.read_text()).items():
                row=axes_by_id.get(eid)
                if row and version_valid(version,row,release) and not version_valid(editorial.get(eid),row,release):editorial[eid]=version
    proof_path=ROOT/'data/editorial/release-source-fingerprints.json'
    legacy_proofs=json.loads(proof_path.read_text()) if proof_path.exists() else {}
    news=cards(release,sym,registry,readiness,editorial,preview,legacy_proofs,
               recovered_public_source_links() if not preview else {});research=papers();weekly_source_research=papers(sanitize=False);culture=culture_items()
    # Owner-requested removal: the publisher's article is behind a sign-in gate.
    # Filter both the current release and the archive to prevent republishing it.
    owner_removed_news = {'event:' + event_id for event_id in EXCLUDED_EVENT_IDS}
    news = [item for item in news if item.get('key') not in owner_removed_news]
    apply_current_source_corrections(news,release['release_id'],ROOT);apply_corrections(research,ROOT);apply_corrections(weekly_source_research,ROOT)
    apply_source_copy_reviews(news,sym,ROOT,protected=corrections(ROOT))
    weekly_source_news=copy.deepcopy(news);weekly_source_research=copy.deepcopy(weekly_source_research)
    archivepath=ROOT/'data/archive/stories.json'
    old=json.loads(archivepath.read_text()).get('stories',[]) if archivepath.exists() else []
    old = [item for item in old if item.get('key') not in owner_removed_news]
    for item in old:
        if item.get('kind') in ('news','research'):
            item['body_paragraphs']=clean_body_paragraphs(item.get('body_paragraphs',[]))
        if item.get('kind')=='research':
            if not apply_reviewed_affiliations(item):
                item['institutions']=clean_institutions(item.get('institutions'),item.get('authors'))
    held_path=ROOT/'data/editorial/held-news-routes.json'
    held=json.loads(held_path.read_text()) if held_path.exists() else {}
    if held and held.get('schema_version')!='brief_held_news_routes_v1':
        raise ValueError('Unknown held news route schema')
    old=merge_held_news_routes(old, held.get('stories',[]))
    current_keys={x['key'] for x in news}
    old=restore_split_archives(old,current_keys,release['release_id'],ROOT)
    allitems=retain_withheld_news(old, current_keys, release['release_id'])
    for removed_key in OWNER_REMOVED_GOVERNMENT_KEYS:
        allitems.pop(removed_key, None)
    governments=government_cards(ROOT)
    # Government publication is owned by its checked Monitor-derived cache.
    # Removed/corrected candidates must not survive in the general archive.
    government_keys={x['key'] for x in governments}
    for key,item in allitems.items():
        if item.get('section')=='governments' and key not in government_keys:
            # Keep previously shared URLs and discussion identities, while
            # withdrawing text whose corrected source has not passed review.
            withdraw_record(item)
    for item in news+research+culture+governments:
        previous=allitems.get(item['key'])
        if previous and previous.get('path') and re.fullmatch(r'(story|research|culture)/[a-zA-Z0-9_-]+/index.html',previous['path']):
            item['path']=previous['path'];item['slug']=previous['slug']
        allitems[item['key']]=item
    # Preserve historical links. For a current research item, replace a changed
    # or withheld summary with its current metadata-only record.
    for row in research:
        allitems[row['key']]=row
    allcards=sorted(allitems.values(),key=lambda x:x['date'],reverse=True)
    apply_current_source_corrections(allcards,release['release_id'],ROOT)
    withhold_unfinished_news_prose(allcards)
    prepare_news_display(allcards)
    allcards=[withhold_abstract_summary(x) if x.get('kind')=='research' else x for x in allcards]
    raw_archive=copy.deepcopy(allcards)
    english=EnglishPublication(ROOT, allow_model=(not preview and os.environ.get('BRIEF_TRANSLATE_ENGLISH')=='true'))
    # Prepare the day's cultural translations before the shared model budget is
    # spent on less time-sensitive archive and news display fields.
    current_order={x['key']:i for i,x in enumerate(culture+news+research)}
    public_by_key={x['key']:(x if x.get('section')=='governments' else english.apply(x)) for x in sorted(allcards,key=lambda x:current_order.get(x['key'],100000))}
    allcards=[public_by_key[x['key']] for x in allcards]
    withhold_unfinished_news_prose(allcards)
    prepare_news_display(allcards)
    pending_culture=[x['key'] for x in allcards if x.get('kind')=='culture' and x.get('english_status')=='pending']
    if pending_culture:
        print('::warning::Culture translations pending; English notices are shown and translations will be retried: '+', '.join(pending_culture))
    assign_article_urls(allcards, old)
    # Search edits follow the existing canonical path, preserving inbound links.
    copy_file = ROOT / 'config/article-search-copy.json'
    search_copy = json.loads(copy_file.read_text()) if copy_file.exists() else {}
    for article in allcards:
        override = search_copy.get(article['path'])
        if override and article.get('has_editorial'):
            article.update(override)
    for archived in raw_archive:
        public = public_by_key[archived['key']]
        for field in ('path', 'slug', 'legacy_paths', 'url_slug_version'):
            if field in public:archived[field] = copy.deepcopy(public[field])
    news=[public_by_key[x['key']] for x in news]
    validate_current_readings(news)
    counts = {axis: {direction: 0 for direction in sorted(DIRECTION_LABELS)}
              for axis in ('human', 'ai')}
    for item in news:
        for axis in counts:
            counts[axis][item[axis + '_direction']] += 1
    # Preserve the records in the recovery archive and keep shared links alive.
    # Only complete readings belong in discovery, recommendations, RSS and counts.
    research=[public_by_key[x['key']] for x in research]
    held_research=[x for x in research if not ready_for_research_feed(x)]
    research=[x for x in research if ready_for_research_feed(x)]
    discoverable=[x for x in allcards if x.get('kind')!='research' or ready_for_research_feed(x)]
    for item in allcards:
        if item.get('kind')=='research' and not ready_for_research_feed(item):
            item.update(has_editorial=False, reading_minutes=0, summary_basis='Publication record',
                        headline=item['original_headline'], deck='The Brief has not verified a full-paper summary. The publisher provides the original research and access options.',
                        what_happened='', why_it_matters='', body_paragraphs=[], limitation='')
    for row in held_research:
        print(f"::warning::Research held from publication: {row['key']} ({row.get('full_text_status') or 'editorial review'})")
    culture=[public_by_key[x['key']] for x in culture]
    governments=[public_by_key[x['key']] for x in governments]
    for item in allcards:
        item['content_hash'],_=content_version(item)
    for item in allcards:
        if item.get('image_path') and not (ROOT/item['image_path']).is_file():item['image_path']=''
    weekly_overview,overview_archive=prepare_weekly_overviews(news,research,release,ROOT,write_archive=(args.update_archive and not preview),allow_model=(not preview and os.environ.get('BRIEF_WRITE_WEEKLY_OVERVIEWS')=='true'),source_news=weekly_source_news,source_research=weekly_source_research)
    published_archive=published_overviews(overview_archive)
    featured_overview=published_archive[0] if published_archive else None
    weekly_items=engagement_items(overview_archive)
    weekly_items_by_key={item['key']:item for item in weekly_items}
    validate_public_weekly_sources(weekly_overview,weekly_source_news,weekly_source_research,allcards,allcards,root=ROOT)
    if SITE.exists():shutil.rmtree(SITE)
    SITE.mkdir();shutil.copytree(ROOT/'assets',SITE/'assets',ignore=shutil.ignore_patterns('placeholder.txt'))
    prune_unreferenced_culture_photos(SITE, allcards, [weekly_overview, *overview_archive])
    optimize_site_photos(SITE)
    weekly_images = pin_weekly_images(SITE, [weekly_overview, *overview_archive])
    shutil.copyfile(ROOT/'assets/favicon.ico', SITE/'favicon.ico')
    env=Environment(loader=FileSystemLoader(str(ROOT/'templates')),autoescape=select_autoescape(['html']))
    env.globals['weekly_image'] = lambda path: weekly_images.get(path, path)
    baseurl=config.get('site_url','').rstrip('/')
    if not baseurl and os.environ.get('GITHUB_REPOSITORY'):
        owner,repo=os.environ['GITHUB_REPOSITORY'].split('/',1);baseurl=f'https://{owner}.github.io/{repo}'
    public_config={k:config.get(k) for k in ('site_name','supabase_url','supabase_publishable_key','community_enabled','ga4_measurement_id','adsense')}
    public_config['site_url']=baseurl;public_config['is_preview']=preview
    public_config['layout_version']=LAYOUT;public_config['release_id']=release['release_id']
    public_config['notifications']=public_settings(config, preview)
    sponsor=config.get('sponsor',{})
    today=reading_day().isoformat()
    sponsor_active=sponsor_is_active(config,today,preview)
    # Every eligible Observatory development stays discoverable in the news
    # feed. Only checked Brief articles may become the lead or a highlight.
    recent_news=recent_completed_news(news,allcards)
    feed_news=list(news)+recent_news
    featured_news=completed_news(news)
    market_counts={code:sum(code in c['markets'] for c in news) for code,_ in MARKETS}
    rotation=rotation_plan(feed_news, release['release_id'], release['period_end'])
    featured_rotation=rotation_plan(featured_news, release['release_id'], release['period_end'])
    feature_slot=reading_time_slot()
    for layout, featured_layout in zip(rotation['layouts'],featured_rotation['layouts']):
        layout['feature_rotations']=featured_layout['feature_rotations']
        selected=layout['feature_rotations'][feature_slot]
        layout['lead']=selected['lead']
        layout['highlights']=selected['highlights']
        statuses={item['key']:(item.get('edition')!=release['release_id'],not item.get('has_editorial')) for item in feed_news}
        layout['order'].sort(key=lambda key:statuses[key])
    day_layout=rotation['layouts'][rotation['slot']]
    bykey={c['key']:c for c in feed_news}
    lead=bykey.get(day_layout['lead'])
    highlights=[bykey[k] for k in day_layout['highlights']]
    feed_news=[bykey[k] for k in day_layout['order']]
    for rank, item in enumerate(feed_news):item['daily_rank']=rank
    defaults={'config':config,'release':release,'period_label':fmt(release['period_start'])+' - '+fmt(release['period_end']),'markets':MARKETS,'topics':list(TOPICS.items()),'market_counts':market_counts,'news_count':len(featured_news),'source_news_count':len(news),'generated_at':utc_now(),'is_preview':preview,'public_config':public_config,'sponsor_active':sponsor_active,'counts':counts}
    latest_culture_date=max((x['date'] for x in culture),default='')
    defaults.update(rotation=rotation, reading_date=fmt(rotation['selection_date']))
    defaults.update(recent_news_count=len(recent_news))
    defaults.update(culture_latest=[x for x in culture if x['date']==latest_culture_date],culture_date=fmt(latest_culture_date))
    culture_featured=sorted(defaults['culture_latest'],key=lambda x:({'illustration':0,'poetry':1,'music':2,'text':3,'quote':4}.get(x['culture_type'],5)))
    defaults.update(culture_featured=culture_featured, research_featured=sorted(research,key=lambda x:not x.get('has_editorial'))[:6])
    defaults.update(culture_discoveries=[english.apply(x) for x in culture_discoveries(root=ROOT)],culture_library=culture_summary(ROOT))
    defaults.update(weekly_overview=featured_overview,overview_archive=published_archive)
    photos=photo_registry(ROOT)
    def render(path,template,**ctx):
        article=ctx.get('story')
        if template == 'government-story.html':
            ctx['country_stories'] = [other for other in governments
                if other['country_code'] == article['country_code'] and other['key'] != article['key']
                and not other.get('withdrawn')][:3]
        if article and article.get('kind')=='news':
            photo=story_photo(article,photos)
            if photo:
                ctx.update(page_image=photo['path'],page_image_alt=photo['alt'])
                if photo.get('subjects'):ctx['named_photo']=photo
        target=SITE/path;target.parent.mkdir(parents=True,exist_ok=True)
        prefix='../'*len(Path(path).parent.parts)
        local=lambda value:canonical_local(value,prefix)
        # Full text stays in HTML. The interaction payload only needs metadata.
        local_items=allcards+weekly_items if ctx.get('page')=='saved' else discoverable if ctx.get('page') in ('archive','digest') else (
            [ctx['story']]+ctx.get('related',[]) if ctx.get('story') else
            feed_news+defaults['culture_latest']+defaults['research_featured'] if ctx.get('page')=='home' else ctx.get('items',[]))
        fields = ('key','headline','path','anchor','kind','date','topic','markets','publisher','deck','daily_rank','display_date','topic_label','market_label','location_label','reading_minutes','creator','creator_origin','content_hash','edition')
        # Preserve link tracking and saves without repeating unused article copy.
        if ctx.get('page') in ('archive', 'saved', 'digest', 'governments'):
            fields = ('key', 'path', 'kind', 'content_hash', 'edition')
            if ctx['page'] != 'archive':
                fields += ('headline', 'anchor', 'date')
            if ctx['page'] in ('saved', 'digest'):
                fields += ('deck',)
        client=[{k:x.get(k) for k in fields} for x in local_items]
        page_defaults={**defaults, 'ads_eligible':advertising_eligible(ctx.get('page'),ctx.get('story'),featured_news)}
        page_defaults['public_config']={**public_config,'is_redirect':bool(ctx.get('short_destination')),'adsense':{**public_config['adsense'],'page_eligible':page_defaults['ads_eligible']}}
        canonical=(baseurl+'/'+ctx.pop('canonical_path',path).removesuffix('index.html') if baseurl else '')
        page_defaults['identity_data']=identity_graph(ROOT,canonical,ctx.get('page'))
        # A separate JSON-LD block states what the article says, where its
        # evidence is, and which image represents it.  This is deliberately
        # derived only from visible, source-linked page content.
        existing_schema = ctx.get('structured_data')
        generated_schema = article_schema(article, canonical, baseurl,
                                          ctx.get('page_image', ''), ctx.get('page_image_alt', ''))
        if generated_schema:
            ctx['structured_data'] = ([existing_schema] if existing_schema else []) + [generated_schema]
        output=env.get_template(template).render(**page_defaults,local=local,canonical=canonical,client_items=client,**ctx)
        target.write_text(output,encoding='utf-8')
    render('index.html','index.html',page='home',lead=lead,highlights=highlights,feed=feed_news,government_ticker=governments)
    render('research/index.html','collection.html',page='research',items=research)
    explainer_path = 'governments-say/ai-in-public-services/index.html'
    explainer = json.loads((ROOT / 'data/governments/public-services-explainer.json').read_text())
    explainer['display_date'] = fmt(explainer['published'])
    explainer_schema = {
        '@context': 'https://schema.org',
        '@type': 'Article',
        'mainEntityOfPage': absolute_url(baseurl, explainer_path.removesuffix('index.html')),
        'headline': explainer['title'],
        'description': explainer['description'],
        'datePublished': explainer['published'],
        'author': {'@id': 'https://brief.hamelberg-ai.com/#organization', 'name': 'The Brief'},
        'publisher': {'@id': 'https://brief.hamelberg-ai.com/#organization'},
        'citation': [source['url'] for case in explainer['cases'] for source in case['sources']],
    }
    render(explainer_path, 'government-ai-explainer.html', page='government-explainer', explainer=explainer,
           page_title=explainer['title'], page_description=explainer['description'], structured_data=explainer_schema)
    render('governments-say/index.html', 'governments.html', page='governments', items=governments,
           government_status=government_state(ROOT), explainer=explainer, explainer_path=explainer_path)
    render('culture/index.html','culture.html',page='culture',items=culture)
    render('saved/index.html','collection.html',page='saved',items=allcards)
    render('archive/index.html','collection.html',page='archive',items=discoverable)
    archive_guide_path = 'archive/reading-guide/index.html'
    archive_paths = json.loads((ROOT / 'config/archive-guide.json').read_text())
    public_articles = {item['path']: item for item in sitemap_articles(allcards)
                       if item['kind'] in ('news', 'research')}
    guide = [public_articles[path] for path in archive_paths if path in public_articles]
    overview_path = 'week-from-above/2026-w46/index.html' if any(item['path'] == 'week-from-above/2026-w46/index.html' for item in overview_archive) else None
    render(archive_guide_path, 'archive-guide.html', page='archive-guide', guide=guide, overview_path=overview_path,
           page_title='AI news and research archive guide',
           page_description='Find checked coverage from The Brief by subject and follow each article to the original reporting or paper.')
    correction_path = 'story/abc-news-highlights-mixed-ai-uses-security-safeguards/index.html'
    render(correction_path, 'archive-correction.html', page='correction')

    render('notifications/index.html','notifications.html',page='notifications')
    render('notifications/read/index.html','digest.html',page='digest')
    render('support/index.html','support.html',page='support')
    archive_image=featured_overview or weekly_overview
    render('week-from-above/index.html','weekly-archive.html',page='weekly-archive',items=weekly_items,weekly_items_by_key=weekly_items_by_key,page_image=archive_image['markets']['image_path'],page_image_alt=archive_image['markets']['image_alt'],structured_data={'@context':'https://schema.org','@type':'CollectionPage','name':'Weekly AI overviews','description':'One-minute weekly views across five AI discovery markets and research. Every overview links to its original reporting and papers.','about':{'@type':'Thing','name':'AI news and research'}})
    # Every URL exposed by the weekly archive and sitemap must be materialized.
    # The current edition and all earlier editions are rendered from the
    # versioned overview history, so a new week can never break the prior week.
    for archived_overview in overview_archive:
        rendered_overview=weekly_overview_with_canonical_links(archived_overview,allcards)
        archived_image=(baseurl+'/'+archived_overview['markets']['image_path']) if baseurl else archived_overview['markets']['image_path']
        market_image=image_object(baseurl, archived_overview['markets']['image_path'], archived_overview['markets'].get('image_alt',''), archived_overview['markets'].get('image_caption',''), archived_overview['markets'].get('image_credit',''), archived_overview['markets'].get('image_rights',''), archived_overview['markets'].get('image_source_url',''))
        research_image=image_object(baseurl, archived_overview['research']['image_path'], archived_overview['research'].get('image_alt',''), archived_overview['research'].get('image_caption',''), archived_overview['research'].get('image_credit',''), archived_overview['research'].get('image_rights',''), archived_overview['research'].get('image_source_url',''))
        archived_schema={'@context':'https://schema.org','@type':'Article','headline':archived_overview['markets']['title'],'description':archived_overview['markets']['deck'],'datePublished':archived_overview['period_end'],'dateModified':archived_overview['period_end'],'author':{'@type':'Organization','name':'AI Empowerment Observatory'},'publisher':{'@id':'https://brief.hamelberg-ai.com/#organization'},'about':{'@type':'Thing','name':'Weekly AI news and research overview'},'citation':[absolute_url(baseurl, entry['story']['path'].removesuffix('index.html')) for entry in rendered_overview['markets'].get('entries',[]) if entry.get('story',{}).get('path')]+[paper['url'] for paper in rendered_overview['research'].get('papers',[]) if paper.get('url')]}
        archived_schema['image']=[image for image in (market_image,research_image) if image]
        if archived_overview.get('editorial_status') == 'ready':
            archived_schema['author']={'@type':'Person','@id':'https://kedmahamelberg.com/#person','name':'Kedma Hamelberg','url':'https://kedmahamelberg.com/'}
        render(
            archived_overview['path'],
            'weekly-overview.html',
            page='weekly-overview',
            page_image=archived_overview['markets']['image_path'],
            page_image_alt=archived_overview['markets'].get('image_alt',''),
            structured_data=archived_schema,
            weekly_page_overview=rendered_overview,
            weekly_page_period_label=fmt(archived_overview['period_start'])+' - '+fmt(archived_overview['period_end']),
            items=[weekly_items_by_key[f"weekly:{archived_overview['release_id']}:{section}"] for section in ('markets','research')],
            weekly_markets_item=weekly_items_by_key[f"weekly:{archived_overview['release_id']}:markets"],
            weekly_research_item=weekly_items_by_key[f"weekly:{archived_overview['release_id']}:research"],
        )
    for page in ('about','contact','privacy','account','moderation'):
        render(f'{page}/index.html','pages.html',page=page)
    for item in allcards:
        related=[c for c in discoverable if c['key']!=item['key'] and c['topic']==item['topic']
                 and (c['kind']!='news' or c['has_editorial'])][:3]
        story_template='government-story.html' if item.get('section')=='governments' else 'culture-story.html' if item['kind']=='culture' else 'story.html'
        render(item['path'],story_template,page='story',story=item,related=related)
        for alias in item.get('legacy_paths', []):
            render(alias,story_template,page='story',story=item,related=related,canonical_path=item['path'],short_destination=baseurl+'/'+item['path'].removesuffix('index.html'))
    campaign_file=ROOT/'config/social-links.json'
    campaigns=json.loads(campaign_file.read_text()).get('links',[]) if campaign_file.exists() else []
    # Preview snapshots may predate a live campaign; live builds must resolve all links.
    if preview:campaigns=[x for x in campaigns if x['article_path'] in {p for c in allcards for p in [c['path']]+c.get('legacy_paths',[])}]
    short_routes=short_link_routes(allcards,campaigns,baseurl)
    by_path={c['path']:c for c in allcards}
    for alias,route in short_routes.items():
        item=by_path[route['article_path']]
        related=[c for c in discoverable if c['key']!=item['key'] and c['topic']==item['topic']
                 and (c['kind']!='news' or c['has_editorial'])][:3]
        render(alias,'government-story.html' if item.get('section')=='governments' else 'culture-story.html' if item['kind']=='culture' else 'story.html',page='story',story=item,related=related,canonical_path=item['path'],short_destination=route['destination'])
    data=SITE/'data';data.mkdir()
    (data/'short-links.json').write_text(json.dumps(short_routes,ensure_ascii=False,indent=2)+'\n')
    payload={'schema_version':'aieo_brief_public_v3','release_id':release['release_id'],'period_start':release['period_start'],'period_end':release['period_end'],'generated_at':utc_now(),'story_count':len(news),'research_count':len(research),'source_release_sha256':release['content_sha256'],'directional_counts':counts,'stories':news,'research':research}
    payload['complete_content']=release.get('complete_content',{})
    payload['recent_news']=recent_news
    (SITE/'data/article-access-status.json').write_text(json.dumps(audit_article_access(allcards),ensure_ascii=False,indent=2)+'\n')
    payload['daily_selection']=rotation
    payload.update(culture_count=len(culture),culture=culture)
    payload.update(government_count=len(governments),governments=governments)
    payload['source_relationship_sha256'] = relationship_fingerprint(sym)
    payload['weekly_overview']=weekly_overview
    spotlight=spotlight_feed(ROOT, [lead]+[n for n in featured_news if n is not lead] if lead else featured_news, baseurl, release['release_id'], utc_now())
    (data/'spotlight.json').write_text(json.dumps(spotlight,ensure_ascii=False,indent=2)+'\n')
    (data/'current.json').write_text(json.dumps(payload,ensure_ascii=False,indent=2)+'\n')
    (data/'public-items.json').write_text(json.dumps({'items':allcards+weekly_items},ensure_ascii=False)+'\n')
    social=data/'social';social.mkdir()
    (social/'current.json').write_text(json.dumps(social_queue(weekly_overview,baseurl),ensure_ascii=False,indent=2)+'\n')
    shutil.copyfile(ROOT/'assets/news-worker.js', SITE/'news-worker.js')
    (SITE/'manifest.webmanifest').write_text(json.dumps({'name':'The Brief — AI news','short_name':'The Brief',
        'id':'./','start_url':'./','scope':'./','display':'standalone','background_color':'#ffffff',
        'theme_color':'#122b3d','icons':[
            {'src':'assets/favicon-192.png','sizes':'192x192','type':'image/png','purpose':'any'},
            {'src':'assets/favicon-512.png','sizes':'512x512','type':'image/png','purpose':'any'}]})+'\n')
    (SITE/'.nojekyll').touch()
    publisher_id=(config.get('adsense') or {}).get('publisher_id','')
    if re.fullmatch(r'ca-pub-\d{16}',publisher_id) and not preview:
        (SITE/'ads.txt').write_text('google.com, '+publisher_id.removeprefix('ca-')+', DIRECT, f08c47fec0942fa0\n')
    if baseurl and not preview and not urlparse(baseurl).hostname.endswith('.github.io') and not urlparse(baseurl).path.strip('/'):
        (SITE/'CNAME').write_text(urlparse(baseurl).hostname+'\n')
    if baseurl:
        rss=['<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel><title>AIEO Brief</title><link>'+xml_escape(baseurl)+'</link><description>Clear AI news and research, with original sources.</description>']
        weekly_url=baseurl+'/'+weekly_overview['path'].removesuffix('index.html')
        rss.append('<item><title>'+xml_escape(weekly_overview['markets']['title'])+'</title><link>'+xml_escape(weekly_url)+'</link><guid isPermaLink="false">weekly:'+xml_escape(weekly_overview['release_id'])+'</guid><description>'+xml_escape(weekly_overview['markets']['deck'])+'</description></item>')
        for item in sorted(featured_news+research+culture+governments,key=lambda x:x['date'],reverse=True)[:100]:
            url=baseurl+'/'+item['path'].removesuffix('index.html');rss.append('<item><title>'+xml_escape(item['headline'])+'</title><link>'+xml_escape(url)+'</link><guid isPermaLink="false">'+xml_escape(item['key'])+'</guid><description>'+xml_escape(item['deck'])+'</description></item>')
        (SITE/'feed.xml').write_text(''.join(rss)+'</channel></rss>')
        locations=[
            ('index.html',today,''),('research/index.html',today,''),('governments-say/index.html',today,''),('culture/index.html',today,''),
            ('archive/index.html',today,''),(archive_guide_path,'2026-11-26',''),('about/index.html',today,'https://kedmahamelberg.com/assets/images/KedmaHamelberg1092-a.jpg'),('contact/index.html',today,''),('week-from-above/index.html',release['period_end'],weekly_overview['markets']['image_path']),
            (explainer_path, explainer['published'], ''),
            *[(x['path'],x['period_end'],x['markets'].get('image_path','')) for x in overview_archive],
            *[(item['path'],item.get('date_modified',item['date']),'') for item in sitemap_articles(allcards)],
        ]
        def sitemap_url(path, modified, image=''):
            image_url = image if image.startswith('http') else absolute_url(baseurl, image)
            image_xml = '<image:image><image:loc>'+xml_escape(image_url)+'</image:loc></image:image>' if image_url else ''
            return '<url><loc>'+xml_escape(baseurl+'/'+path.removesuffix('index.html'))+'</loc><lastmod>'+xml_escape(modified)+'</lastmod>'+image_xml+'</url>'
        (SITE/'sitemap.xml').write_text('<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:image="http://www.google.com/schemas/sitemap-image/1.1">'+''.join(sitemap_url(*entry) for entry in locations)+'</urlset>')

    (SITE/'robots.txt').write_text('User-agent: *\n'+('Disallow: /\n' if preview else 'Allow: /\n'+('Sitemap: '+baseurl+'/sitemap.xml\n' if baseurl else '')))
    if args.update_archive and not preview:
        persist_repaired_research_scopes(ROOT/'data/research/public.json')
        archivepath.parent.mkdir(parents=True,exist_ok=True);archivepath.write_text(json.dumps({'schema_version':'aieo_brief_archive_v1','stories':raw_archive},ensure_ascii=False,indent=2)+'\n')
    summary={'release':release['release_id'],'news':len(news),'editorial_summaries':sum(x['has_editorial'] for x in news),'research':len(research),'historical_pages':len(allcards),'community_connected':bool(config.get('community_enabled')),'preview':preview}
    summary['research_held']=[{'key':r['key'],'doi':r.get('doi'),'status':r.get('full_text_status'),'retry_after':r.get('full_text_retry_after')} for r in held_research]
    summary['culture']=len(culture)
    summary['weekly_overview_path']=weekly_overview['path']
    summary['weekly_market_word_count']=weekly_overview['markets']['word_count']
    summary['weekly_research_word_count']=weekly_overview['research']['word_count']
    summary['english_publication']={**english.summary(),'scope':'current items, archived items and discovery credits','current_news_pending':sum(x.get('english_status')=='pending' for x in news),'current_research_pending':sum(x.get('english_status')=='pending' for x in research),'current_culture_pending':sum(x.get('english_status')=='pending' for x in culture)}
    if english.pending:print('::warning::Some English display translations remain pending. Inspect current and archive coverage in the build summary before treating the edition as fully translated.')
    print(json.dumps(summary,indent=2))
    Path(ROOT/'build-summary.json').write_text(json.dumps(summary,indent=2)+'\n')
    return 0
if __name__=='__main__':raise SystemExit(main())
