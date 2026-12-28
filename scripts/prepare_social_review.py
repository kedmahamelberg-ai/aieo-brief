"""Produce review-only social assets from a successfully deployed news edition.

No model API, social account, scheduling, or publishing credentials are used.
"""
import argparse
import hashlib
import html
import json
import os
import re
import subprocess
import time
import zipfile
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import urlencode, urlparse
from zoneinfo import ZoneInfo
from social_completion import locked_week as completed_week, require_unfinished
from social_policy import four_daily, news_count, news_slots, publication_week, POLICY_VERSION, DAILY_TIMES
from social_linkedin import mentions_for

ROOT = Path(__file__).resolve().parents[1]
ZONE = ZoneInfo('Europe/Amsterdam')
BASE = 'https://brief.hamelberg-ai.com/'
STATUS = 'DRAFT_NOT_APPROVED_DO_NOT_PUBLISH'
REVIEW_REVISION = 4
COUNTRIES = {'US': 'United States', 'CA': 'Canada', 'GB': 'United Kingdom', 'FR': 'France', 'CN': 'China'}
GEO = dict(US='#USAI', CA='#CanadaAI', GB='#UKAI', FR='#FranceAI', CN='#ChinaAI')
SUBJECT_TAGS = {'policy': '#AIGovernance', 'work': '#FutureOfWork',
                'creativity': '#AICreativity', 'business': '#AIEconomy',
                'technology': '#AITechnology', 'research': '#AIResearch',
                'everyday': '#AIApplications'}
ACCOUNTS = {'linkedin': 'The Brief | AI Empowerment Observatory Page, company 146490147', 'facebook': 'The Brief | AI Empowerment Observatory Page, profile 61594324679612', 'instagram': 'thebrief_ai.empowerment', 'substack_note': 'The Brief publication, @thebriefaieo'}
SCENE_PLACES = {
    'US': r'United States|New York|Manhattan|American|USA',
    'CA': r'Canada|Canadian|Ottawa|Quebec|Québec|Ontario|Alberta|British Columbia|Manicouagan|Newfoundland|St. John.s',
    'GB': r'United Kingdom|Britain|British|London|England|Wales|Scotland|Northern Ireland|Belfast',
    'FR': r'France|French|Paris|Parijs',
    'CN': r'China|Shanghai|Pudong|Beijing|Chengdu|Zhuhai|Shenzhen|Qingdao|Hong Kong',
}
SCENE_SEARCHES = {
    'US': ('New York skyline', 'United States skyline'),
    'CA': ('Canada skyline', 'Ottawa cityscape', 'Quebec cityscape'),
    'GB': ('London skyline', 'Scotland landscape'),
    'FR': ('Paris skyline', 'Paris cityscape', 'France cityscape'),
    'CN': ('Shanghai skyline', 'Beijing skyline', 'Hong Kong skyline'),
    'GLOBAL': ('city skyline', 'cityscape'),
}


def read(path, default=None):
    return json.loads(path.read_text()) if path.exists() else default


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + '\n')


def fetch(url, output=None):
    args = ['curl', '--fail', '--silent', '--show-error', '--location', '--max-time', '60', '--retry', '3', '--retry-delay', '2', '-A', 'TheBriefSocialReview/1.0', url]
    if output:
        subprocess.run(args + ['-o', str(output)], check=True)
        return
    return subprocess.check_output(args)


def edition(items):
    news = [i for i in items if i.get('kind') == 'news' and i.get('period_end')]
    if not news:
        raise ValueError('No published news edition')
    end = max(i['period_end'] for i in news)
    current = [i for i in news if i['period_end'] == end]
    ids = {i['edition'] for i in current}
    starts = {i['period_start'] for i in current}
    if len(ids) != 1 or len(starts) != 1:
        raise ValueError('Inconsistent edition metadata')
    start, end_date = date.fromisoformat(next(iter(starts))), date.fromisoformat(end)
    if start.weekday() != 0 or end_date - start != timedelta(days=6):
        raise ValueError('Expected complete Monday through Sunday coverage')
    monday = end_date + timedelta(days=1)
    return next(iter(ids)), start, end_date, monday, current


def due(items, state, today):
    release, start, end, monday, news = edition(items)
    now = today if isinstance(today, datetime) else None
    today = now.astimezone(ZONE).date() if now else today
    if end >= today and not (four_daily(release) and end == today and now and now.astimezone(ZONE).hour >= 16):
        raise ValueError('Coverage period has not ended')
    if now and monday.strftime('%G-W%V') != publication_week(now):
        return False, release
    # Never catch up an obsolete edition as if it were this week's content.
    if today >= monday + timedelta(days=7):
        return False, release
    if completed_week(ROOT, monday.strftime('%G-W%V'), state):
        return False, release
    editions = state.get('editions', {})
    previous = editions.get(release, {})
    required_revision = REVIEW_REVISION if release == '2026-W45' else 1
    return previous.get('review_revision', 1 if release in editions else 0) < required_revision, release


def clean(text):
    return re.sub(r'\s+', ' ', html.unescape(re.sub('<[^>]+>', '', str(text or '')))).strip().replace('–', ', ').replace('—', ', ').replace(':', ',')


def geography_fingerprint(row):
    value = {key: row.get(key) for key in ('headline', 'deck', 'what_happened', 'body_paragraphs')}
    value['source_urls'] = sorted(source['url'] for source in row.get('sources', []))
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def verified_markets(row):
    """Discovery-stream labels are not evidence of a story's featured country."""
    checked = read(ROOT / 'config/social-geography.json', {}).get('articles', {}).get(row.get('key'))
    if checked is not None:
        if checked.get('content_sha256') != geography_fingerprint(row):
            raise ValueError('Reviewed social geography is stale for ' + row['key'])
        return [market for market in checked['markets'] if market in COUNTRIES]
    # A conservative candidate check for future editions. The full package
    # still requires source and visual review before the owner can approve it.
    material = ' '.join(str(row.get(key) or '') for key in ('headline', 'deck', 'what_happened'))
    anchors = {
        'US': r'\b(?:United States|U\.S\.|American|NASA|White House|New York)\b',
        'CA': r'\b(?:Canada|Canadian|Quebec|Québec|Montréal|Montreal|Chambly|Rouyn)\b',
        'GB': r'\b(?:United Kingdom|British|Britain|UK|NHS|England|Wales|Scotland|Scottish|University of Oxford|Reuters Institute)\b',
        'FR': r'\b(?:France|French|Paris|Mistral)\b',
        'CN': r'\b(?:China|Chinese|Chengdu|Beijing|Shanghai|Zhuhai|Hong Kong)\b',
    }
    return [market for market in row.get('markets', []) if market in anchors and re.search(anchors[market], material, re.I)]


def social_source_readiness(items, monday, news, release):
    """Check the content minimum without fetching photos or making a package."""
    audit = read(ROOT / 'config' / f'social-source-audit-{release}.json', {})
    if audit and audit.get('schema_version') != 'brief_social_source_audit_v1':
        raise ValueError('Unknown social source audit schema')
    excluded = {row['path'] for row in audit.get('excluded_news', [])}
    selected = set(audit.get('selected_news', []))
    ready = {row['path'] for row in news if row['path'] not in excluded
             and (not selected or row['path'] in selected)
             and row.get('claim_status') != 'opinion' and row.get('has_editorial')
             and row.get('what_happened') and row.get('body_paragraphs') and row.get('sources')
             and not any('_localized_' in str(part) for part in row['body_paragraphs'])}
    research = any(row.get('kind') == 'research'
                   and str(monday - timedelta(days=7)) <= row.get('date', '') < str(monday)
                   and row.get('what_happened') and row.get('sources') for row in items)
    return len(ready), research


def topic_plan(items, monday, news):
    """Prefer verified country stories, then use unlabelled edition stories."""
    release = news[0]['edition'] if news else ''
    audit = read(ROOT / 'config' / f'social-source-audit-{release}.json', {})
    if audit and audit.get('schema_version') != 'brief_social_source_audit_v1':
        raise ValueError('Unknown social source audit schema')
    excluded = {row['path']: row['source_url'] for row in audit.get('excluded_news', [])}
    for row in news:
        if row['path'] in excluded and excluded[row['path']] not in [source['url'] for source in row.get('sources', [])]:
            raise ValueError('Social exclusion source changed: ' + row['path'])
    selected_news = set(audit.get('selected_news', []))
    required_news = news_count(release)
    if selected_news and len(selected_news) != required_news:
        raise ValueError('A frozen social News selection must contain the required number of distinct paths')
    eligible = [row for row in news if row['path'] not in excluded and row.get('claim_status') != 'opinion'
                and (not selected_news or row['path'] in selected_news)]
    if selected_news and selected_news != {row['path'] for row in eligible}:
        raise ValueError('A frozen social News selection is unavailable or was excluded by a source audit')
    target = {k: required_news // 5 for k in COUNTRIES}
    for offset in range(required_news % 5):
        target[list(COUNTRIES)[(monday.isocalendar().week + offset) % 5]] += 1
    pools = {}
    for market in COUNTRIES:
        pools[market] = [i for i in eligible if market in verified_markets(i) and i.get('what_happened') and i.get('body_paragraphs') and i.get('sources') and not any('_localized_' in str(p) for p in i.get('body_paragraphs', []))]
        pools[market].sort(key=lambda i: (not i.get('has_editorial'), -date.fromisoformat(i['date']).toordinal(), i['path']))
    topics, used, counts, previous = [], set(), Counter(), None
    slots = news_slots(monday, release)
    for n in range(required_news):
        available = [m for m in COUNTRIES if counts[m] < target[m] and any(a['path'] not in used for a in pools[m])]
        if available:
            market = min(available, key=lambda m: (m == previous, counts[m], list(COUNTRIES).index(m)))
            a = next(a for a in pools[market] if a['path'] not in used)
        else:
            remaining = [i for i in eligible if i['path'] not in used and i.get('has_editorial')
                         and i.get('what_happened') and i.get('body_paragraphs') and i.get('sources')
                         and not any('_localized_' in str(p) for p in i['body_paragraphs'])]
            remaining.sort(key=lambda i: (-date.fromisoformat(i['date']).toordinal(), i['path']))
            if not remaining:
                raise ValueError('Too few distinct source-backed news stories are ready')
            market, a = 'GLOBAL', remaining[0]
        used.add(a['path']); counts[market] += 1; previous = market
        day, hour = slots[n]
        ident = day.strftime('%a').upper() + hour[:2] + '_' + market + '_' + hashlib.sha256(a['path'].encode()).hexdigest()[:8].upper()
        subject_tag = {'acr-2026-ai-boosts-ultrasound-rheumatology-clinician-oversight': '#HealthAI',
                       'ai-already-factor-le-mans-according-teams-experts': '#MotorsportAI'}.get(a.get('slug'), SUBJECT_TAGS.get(a.get('topic'), '#AIApplications'))
        topics.append({'id': ident, 'date': str(day), 'time': hour, 'kind': 'News', 'country': COUNTRIES.get(market, ''), 'market': market, 'path': a['path'], 'headline': clean(a['headline']), 'brief_overview': clean(' '.join([a.get('what_happened') or '', *a.get('body_paragraphs', [])])), 'hook': clean(a.get('deck') or a['headline']), 'fact': clean(a['what_happened']), 'tags': ['#TheBrief', '#ResponsibleAI', GEO.get(market, '#AINews')], 'second_subject_tag': subject_tag, 'evidence': 'Published source-backed Brief reporting', 'source_urls': [s['url'] for s in a['sources']], 'source_limitation': a.get('limitation', ''), 'market_rationale': 'Country named only when anchored in the article or a matching source-checked geography record', 'substack_lead': 'From this week’s Brief, a closer look at how AI is being used.'})
    if selected_news and {topic['path'] for topic in topics} != selected_news:
        raise ValueError('The frozen social News selection could not be fully scheduled')
    research = [i for i in items if i.get('kind') == 'research' and str(monday - timedelta(days=7)) <= i.get('date', '') < str(monday) and i.get('what_happened') and i.get('sources')]
    if not research:
        raise ValueError('No current source-backed Research item')
    a = max(research, key=lambda i: (i['date'], i['path']))
    topics.append({'id': 'WED12_RESEARCH' if four_daily(release) else 'WED06_RESEARCH', 'date': str(monday + timedelta(days=2)), 'time': '12:00' if four_daily(release) else '06:00', 'kind': 'Research', 'country': '', 'market': '', 'path': a['path'], 'headline': clean(a['headline']), 'brief_overview': clean(' '.join([a.get('what_happened') or '', *a.get('body_paragraphs', [])])), 'hook': clean(a.get('deck') or a['headline']), 'fact': clean(a['what_happened']), 'tags': ['#TheBrief', '#AIResearch', '#ResearchCommunity'], 'second_subject_tag': '#MachineLearning', 'evidence': clean(a.get('research_label', 'Research')) + ', ' + clean(a.get('summary_basis', 'Evidence scope requires review')), 'source_urls': [s['url'] for s in a['sources']], 'source_limitation': a.get('limitation', ''), 'substack_lead': 'The research selection examines the evidence behind the result.'})
    for override in audit.get('research_overrides', []):
        if override['path'] == a['path']:
            if override['source_url'] not in topics[-1]['source_urls']:
                raise ValueError('Social research override source changed')
            topics[-1].update(override['after'])
    if four_daily(release):
        for topic in topics:
            if not topic['hook'].rstrip().endswith('?'):
                topic['hook'] = ('What is the evidence behind this AI research?' if topic['kind'] == 'Research' else 'How could this AI development affect people?')
    return sorted(topics, key=lambda t: (t['date'], t['time']))


def country_scene_candidate(page, market):
    """Reject misleading people/disaster images before any photo download.

    This is a conservative candidate filter, not a replacement for visual
    review of every final image against its article.
    """
    info = page.get('imageinfo', [{}])[0]
    meta = info.get('extmetadata', {})
    material = clean(' '.join([page.get('title', ''),
        str(meta.get('ImageDescription', {}).get('value', '')),
        str(meta.get('Categories', {}).get('value', ''))]))
    if re.search(r'\b(?:painting|drawing|maps?|engraving|lithograph|illustration|portrait|headshot|selfie|people|persons?|man|woman|men|women|wildfires?|fires?|floods?|earthquake|disaster|war|protest|funeral|memorial)\b', material, re.I):
        return False
    scene = r'\b(?:skyline[0-9]*|cityscape|landscape|river|lake|mountains?|forest|trees|crater|coast|harbou?r|bridge|buildings?|cathedral|countryside|city)\b'
    if market == 'GLOBAL':
        return bool(re.search(scene, material, re.I))
    return bool(market in SCENE_PLACES and re.search(r'\b(?:'+SCENE_PLACES[market]+r')\b', material, re.I) and re.search(scene, material, re.I))


def verified_camera_date(page, release):
    """Require a dated camera photograph, never an upload-date guess.

    Commons upload dates do not establish when a photograph was taken.
    Missing or ambiguous capture dates need human sourcing, not a guess. A
    photograph is fresh for a batch when its source URL and exact bytes have
    never been used before; the camera date does not have to match the news
    edition week.
    """
    meta = page.get('imageinfo', [{}])[0].get('extmetadata', {})
    material = clean(' '.join([page.get('title', ''), *(
        str(meta.get(key, {}).get('value', '')) for key in
        ('ObjectName', 'ImageDescription', 'Categories'))]))
    if re.search(r'\b(?:AI.generated|artificial.intelligence.generated|generative AI|'
                 r'stable diffusion|midjourney|dall.e|synthetic image|rendered image|'
                 r'computer.generated|digital art|photomontage|AI.upscaled|'
                 r'upscaled with AI|AI.enhanced|AI.edited)\b', material, re.I):
        return None
    raw = clean(meta.get('DateTimeOriginal', {}).get('value', ''))
    match = re.fullmatch(r'(\d{4})[-:/](\d{1,2})[-:/](\d{1,2})(?:[ T].*)?', raw)
    if not match:
        return None
    try:
        taken = date(*(int(part) for part in match.groups()))
    except (ValueError, TypeError):
        return None
    # Scanned or reprocessed photographs can expose a scan date in EXIF.
    # An explicit, different year in the source title needs human sourcing.
    title_years = re.findall(r'(?<!\d)(?:18|19|20)\d{2}(?!\d)', page.get('title', ''))
    if title_years and str(taken.year) not in title_years:
        return None
    return str(taken) if taken <= datetime.now(ZONE).date() else None


def visual_searches(topic):
    material = (topic.get('headline', '') + ' ' + topic.get('fact', '')).lower()
    if re.search(r'hospital|health|medical|doctor|colon', material):
        return [('people', 'medical staff'), ('people', 'doctors training'), ('metaphor', 'helping hands')]
    if re.search(r'university|school|education|training|course|teach', material):
        return [('people', 'students classroom'), ('people', 'people workshop'), ('metaphor', 'open book')]
    if re.search(r'book|author|copyright', material):
        return [('people', 'people library'), ('people', 'people reading'), ('metaphor', 'books library')]
    if re.search(r'research|science|model', material):
        return [('people', 'scientists laboratory'), ('people', 'people computer'), ('metaphor', 'puzzle pieces')]
    if re.search(r'work|business|company|budget', material):
        return [('people', 'people office'), ('people', 'people meeting'), ('metaphor', 'bridge')]
    return [('people', 'people discussion'), ('people', 'people meeting'), ('metaphor', 'crossroads'), ('metaphor', 'bridge')]


def illustrative_candidate(page, visual_type):
    """People may illustrate a topic, without being passed off as its subjects."""
    meta = page.get('imageinfo', [{}])[0].get('extmetadata', {})
    text = clean(page.get('title', '') + ' ' + str(meta.get('ImageDescription', {}).get('value', '')))
    if re.search(r'\b(?:painting|drawing|engraving|illustration|portrait|headshot|selfie|wildfire|earthquake|war|funeral|memorial|protest|encampment|actress|actor|awards?)\b|sexual violence|gender.based violence', text, re.I):
        return False
    pattern = (r'people|persons?|men|women|students?|doctors?|staff|scientists?|researchers?|meeting|workshop|classroom|discussion|reading'
               if visual_type == 'people' else r'bridge|crossroads|path|hands|books?|puzzle')
    return bool(re.search(r'\b(?:' + pattern + r')\b', text, re.I))


def new_photos(topics, history, output, release):
    """Use topic-scoped Commons photographs with permanent duplicate history."""
    old_urls = set(history.get('source_urls', [])); old_hashes = set(history.get('sha256', []))
    scope_file = ROOT / 'config' / f'social-photo-scopes-{release}.json'
    scopes = read(scope_file, {})
    if scopes and (scopes.get('schema_version') != 'brief_social_photo_scopes_v1' or scopes.get('source_edition') != release):
        raise ValueError('Photo scope manifest does not match the source edition')
    scoped = scopes.get('topics', {})
    photos = {}
    candidates_by_lookup = {}
    save(output/'PHOTO_MANIFEST.json', photos)
    (output/'PHOTO_SELECTION_REPORT.json').unlink(missing_ok=True)
    stems = set()
    selected = [t for t in topics if t['kind'] == 'News']
    if scoped and not {topic['path'] for topic in selected}.issubset(set(scoped)):
        missing = sorted({topic['path'] for topic in selected} - set(scoped))
        raise ValueError(f'Photo scope manifest lacks the selected News stories: {missing}.')
    for topic in selected:
        market = topic['market']
        scope = scoped.get(topic['path'], {})
        modern = four_daily(release)
        visual_queries = visual_searches(topic) if modern and not scope else []
        searches = scope.get('queries') or [query+' incategory:CC-Zero' for _, query in visual_queries] or [query+' incategory:CC-Zero' for query in SCENE_SEARCHES[market]]
        visual_types = {query+' incategory:CC-Zero': kind for kind, query in visual_queries}
        # A New York or London filename need not spell out its country's name.
        # Keep the country/place check aligned with the scene metadata gate.
        pattern = scope.get('title_pattern') or (r'.' if modern else (r'skyline|cityscape|landscape' if market == 'GLOBAL' else r'\b(?:'+SCENE_PLACES[market]+r')\b'))
        lookups = [('file', name) for name in scope.get('preferred_files', [])]
        if not scope.get('only_preferred'):
            lookups += [('search', query) for query in searches]
        for lookup_kind, query in lookups:
            visual_type = scope.get('visual_type') or visual_types.get(query)
            params = dict(action='query', prop='imageinfo', iiprop='url|size|mime|extmetadata', iiurlwidth=1400, format='json')
            if lookup_kind == 'file':
                params['titles'] = query if query.startswith('File:') else 'File:' + query
            else:
                params.update(generator='search', gsrsearch=query+' -painting -drawing -map', gsrnamespace=6, gsrlimit=100)
            lookup = (lookup_kind, query)
            if lookup not in candidates_by_lookup:
                data = json.loads(fetch('https://commons.wikimedia.org/w/api.php?' + urlencode(params)))
                candidates_by_lookup[lookup] = sorted(data.get('query', {}).get('pages', {}).values(), key=lambda p: p.get('index', 999))
            candidates = candidates_by_lookup[lookup]
            for page in candidates:
                info = page.get('imageinfo', [{}])[0]; meta = info.get('extmetadata', {})
                license = meta.get('LicenseShortName', {}).get('value')
                url = info.get('descriptionurl', '')
                if license not in ('Public domain', 'CC0') or info.get('mime') != 'image/jpeg' or min(info.get('width', 0), info.get('height', 0)) < 900 or url in old_urls:
                    continue
                taken_on = verified_camera_date(page, release)
                if not taken_on:
                    continue
                title = page['title'].removeprefix('File:')
                if not re.search(pattern, title, re.I):
                    continue
                if re.search(r'\b(?:Gezicht|etching|engraving|lithograph|drawing|painting|sketch|woodcut|poster|illustration)\b', title, re.I):
                    continue
                if scope.get('reject_title_pattern') and re.search(scope['reject_title_pattern'], title, re.I):
                    continue
                if scope.get('location_pattern') and not re.search(scope['location_pattern'], title, re.I):
                    continue
                if modern and not scope and not illustrative_candidate(page, visual_type):
                    continue
                if not modern and not country_scene_candidate(page, market) and scope.get('kind') != 'subject':
                    continue
                if scope.get('kind') == 'subject' and re.search(r'\b(?:painting|drawing|engraving|illustration|portrait|headshot|selfie|wildfire|flood|earthquake|war|protest|funeral|memorial)\b', title, re.I):
                    continue
                stem = re.sub(r'\b(?:18|19|20)\d\d\b|\b\d{1,4}\b', '', title.casefold())
                stem = re.sub(r'[^a-z]+', ' ', stem).strip()
                if stem in stems:
                    continue
                path = output/'sources'/f"{topic['id']}.jpg"
                try:
                    fetch(info.get('thumburl') or info['url'], path)
                except subprocess.CalledProcessError:
                    continue
                digest = hashlib.sha256(path.read_bytes()).hexdigest()
                if digest in old_hashes:
                    continue
                topic['photo'] = topic['id']
                photos[topic['photo']] = {'title': title, 'creator': clean(meta.get('Artist', {}).get('value')), 'archive': 'Wikimedia Commons', 'source_url': url, 'download_url': info.get('thumburl') or info['url'], 'rights_status': license, 'camera_capture_date': taken_on, 'image_origin': 'camera photograph', 'local_source': 'sources/'+path.name, 'sha256': digest, 'duplicate_check': 'PASS, URL and SHA-256 absent from permanent history', 'verified_on': str(datetime.now(ZONE).date())}
                if modern:
                    photos[topic['photo']].update(photo_role=scope.get('photo_role', 'illustrative'), visual_type=visual_type or 'subject', scope_note='Illustrative photograph; not a claim that the pictured people or place are the reported event.')
                old_urls.add(url); old_hashes.add(digest); stems.add(stem)
                save(output/'PHOTO_MANIFEST.json', photos)
                print(json.dumps({'topic': topic['id'], 'photo': title, 'rights': license, 'source_url': url}, ensure_ascii=False))
                break
            if topic.get('photo'):
                break
        if not topic.get('photo'):
            save(output/'PHOTO_SELECTION_REPORT.json', {
                'status': 'NEEDS_PHOTO_SOURCE_REVIEW', 'source_edition': release,
                'failed_topic': topic['id'], 'selected_photos': len(photos),
                'message': 'No unused photograph passed the topic, rights, size and camera-date checks.',
            })
            raise ValueError('No fresh, topic-relevant rights-cleared photograph for '+topic['id'])
    return photos


def header(t):
    return 'The brief AI research' if t['kind'] == 'Research' else ('The brief AI news from '+t['country'] if t['country'] else 'The brief AI news')


def validate_curated_photo_policy(photos, release):
    """Apply the current image policy to a new curated social batch."""
    for photo in photos.values():
        try:
            captured = date.fromisoformat(photo['camera_capture_date'])
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError('Curated photo needs a verified camera capture date') from exc
        if (photo.get('image_origin') != 'camera photograph' or
            photo.get('rights_status') not in ('Public domain', 'CC0') or
            captured > datetime.now(ZONE).date() or
            not photo.get('source_url', '').startswith('https://commons.wikimedia.org/wiki/File:')):
            raise ValueError('Curated photo must be a real public-domain camera photograph with a verified capture date')


def curated_photos(photos, history, output, archive):
    """Use the reviewed bytes, not a CDN thumbnail that can be re-encoded."""
    if not archive.exists():
        for photo in photos.values():
            if photo['source_url'] in history['source_urls'] or photo['sha256'] in history['sha256']:
                raise ValueError('Curated photo already used by another batch')
            relative = Path(photo['local_source'])
            if relative.is_absolute() or '..' in relative.parts or relative.parts[0] != 'sources':
                raise ValueError('Invalid curated photo path')
            path = output / relative
            if not path.exists():
                if urlparse(photo.get('download_url', '')).hostname not in ('upload.wikimedia.org', 'thumb.wikimedia.org'):
                    raise ValueError('Pinned photo download must be on Wikimedia Commons')
                fetch(photo['download_url'], path)
            if hashlib.sha256(path.read_bytes()).hexdigest() != photo['sha256']:
                raise ValueError('Pinned reviewed photograph bytes changed; source review required')
        return
    with zipfile.ZipFile(archive) as bundle:
        for photo in photos.values():
            if photo['source_url'] in history['source_urls'] or photo['sha256'] in history['sha256']:
                raise ValueError('Curated photo already used by another batch')
            relative = Path(photo['local_source'])
            if relative.is_absolute() or '..' in relative.parts or relative.parts[0] != 'sources':
                raise ValueError('Invalid curated photo path')
            data = bundle.read(relative.as_posix())
            if hashlib.sha256(data).hexdigest() != photo['sha256']:
                raise ValueError('Reviewed photo archive content changed')
            (output / relative).write_bytes(data)


def cta(t):
    return 'Read the research briefing on The Brief.' if t['kind'] == 'Research' else 'Read the full story on The Brief.'


def render(topics, photos, output):
    from PIL import Image, ImageDraw, ImageFont, ImageOps
    paper, green = '#f6f3ec', '#123b32'
    candidates = ['/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf', '/System/Library/Fonts/Supplemental/Arial Bold.ttf']
    fontpath = next((p for p in candidates if Path(p).exists()), None)
    if not fontpath:
        raise ValueError('A scalable font is required')
    def block(draw, text, box, max_size=54, fill=green):
        x,y,w,h=box
        for size in range(max_size, 21, -2):
            font=ImageFont.truetype(fontpath,size); lines=[]; line=''
            for word in text.split():
                trial=(line+' '+word).strip()
                if draw.textbbox((0,0),trial,font=font)[2]>w and line:lines.append(line);line=word
                else:line=trial
            if line:lines.append(line)
            lineheight=int(size*1.3)
            if len(lines)*lineheight<=h:break
        else:raise ValueError('Copy does not fit the artwork; editorial shortening required')
        for line in lines:draw.text((x,y),line,font=font,fill=fill);y+=lineheight
    logo=Image.open(ROOT/'assets/favicon-512.png').convert('RGBA');logo.thumbnail((115,115))
    for t in topics:
        for n,text in enumerate([t['hook'],t['fact'],cta(t)],1):
            im=Image.new('RGB',(1080,1350),paper);d=ImageDraw.Draw(im)
            if n==1 and t['kind']=='News' and t.get('photo'):
                photo=Image.open(output/photos[t['photo']]['local_source']).convert('RGB')
                im.paste(ImageOps.fit(photo,(1080,650),centering=tuple(photos[t['photo']].get('crop_center',(0.5,0.5)))),(0,250));d.rectangle((0,900,1080,1350),fill=green)
                if photos[t['photo']].get('photo_role') == 'illustrative':
                    d.rectangle((0,855,1080,900), fill=green)
                    d.text((25,862), 'Illustrative photograph', font=ImageFont.truetype(fontpath,22), fill=paper)
                block(d,text,(65,935,950,310),fill=paper)
            elif n==1 and t['kind']=='News':
                raise ValueError('A reviewed photograph is required for every News cover')
            else:block(d,text,(65,380,950,700),max_size=60 if n==1 else 50)
            if n==1 and t['kind']=='Research':
                d.rectangle((65,1080,1015,1195),fill=green)
                block(d,t['evidence'],(95,1100,890,80),30,paper)
            im.paste(logo,(45,50),logo)
            if t['kind']=='News' and t['country']:
                block(d,'The brief AI news from',(190,55,820,60),36)
                block(d,t['country'].upper(),(190,115,820,100),58)
            elif t['kind']=='News':block(d,'The brief AI news',(190,65,820,100),43)
            else:block(d,header(t),(190,65,820,100),43)
            block(d,'brief.hamelberg-ai.com',(65,1260,780,55),25, paper if n==1 and t['kind']=='News' else green)
            im.save(output/'assets'/f"{t['id']}_carousel_{n}.png")
            story=Image.new('RGB',(1080,1920),paper);story.paste(im,(0,240))
            ImageDraw.Draw(story).text((65,1740),f'{n} / 3',font=ImageFont.truetype(fontpath,32),fill=green)
            story.save(output/'assets'/f"{t['id']}_story_{n}.png")


def build(topics, photos, output, release, start, end, monday):
    week=monday.strftime('%G-W%V'); campaign='brief_'+week.lower().replace('-','_');items=[]
    for t in topics:
        if not re.fullmatch(r'(story|research)/[a-z0-9-]+/(index\.html)?',t['path']):raise ValueError('Unsafe article path')
        dt=datetime.fromisoformat(t['date']+'T'+t['time']+':00').replace(tzinfo=ZONE).isoformat()
        slides=[str((output/'assets'/f"{t['id']}_carousel_{n}.png").resolve()) for n in (1,2,3)]
        for platform,account in ACCOUNTS.items():
            url=BASE+t['path']+'?'+urlencode(dict(utm_source=platform,utm_medium='organic_social',utm_campaign=campaign,utm_content=t['id']))
            tags=t['tags'] if platform=='linkedin' else t['tags'][:2]
            if platform=='instagram':tags=['#TheBrief','#AIBriefResearch' if t['kind']=='Research' else '#AIBriefNews',t['tags'][1],t['second_subject_tag'],t['tags'][2]]
            pieces=[header(t),t['hook'],t['fact'],cta(t)]
            if platform=='substack_note':pieces.insert(1,t['substack_lead'])
            if platform!='instagram':pieces.append(url)
            pieces.append(' '.join(tags))
            mentions = mentions_for(t, ROOT, datetime.now(ZONE).date()) if platform == 'linkedin' and four_daily(release) else []
            if mentions:
                pieces.append('\n'.join(mention['caption_text'] for mention in mentions))
            i=dict(id=t['id']+'_'+platform,topic_id=t['id'],platform=platform,account=account,scheduled_at=dt,status=STATUS,caption='\n\n'.join(pieces),visible_link=url if platform!='instagram' else None,resolved_destination=url,feed_asset=slides[0],prepared_carousel_assets=slides if platform in ('facebook','instagram') else slides[:1],media_type='photo_carousel' if platform in ('facebook','instagram') else 'single_image',photo_rights=photos.get(t.get('photo')),evidence_status=t['evidence'],music_enabled=False)
            if platform=='linkedin':
                i['single_image_asset']=slides[0]
                i['linkedin_mentions']=mentions
                i['mention_publication_instruction']='After approval, select each verified profile/page in the native @mention picker after the hashtags. Reopen the saved post and verify every linked target; typed @text alone is not a tag.'
            if platform=='instagram':i['story']=dict(scheduled_at=dt,frames=[str((output/'assets'/f"{t['id']}_story_{n}.png").resolve()) for n in (1,2,3)],link_stickers_enabled=False,article_destination=url,music_enabled=False)
            items.append(i)
    roundup = topics[::3]
    research = next(t for t in topics if t['kind'] == 'Research')
    if research not in roundup:
        roundup.append(research)
    post={'status':STATUS,'proposed_at':datetime.combine(monday,datetime.min.time(),tzinfo=ZONE).replace(hour=12).isoformat(),'title':'This week in The Brief','body':'This edition follows source-linked reporting on AI and its effects on people and institutions. Start with these stories and the research selection.\n\n'+'\n\n'.join(t['hook']+'\n'+BASE+t['path'] for t in roundup),'destination':BASE+'?'+urlencode(dict(utm_source='substack_post',utm_medium='organic_social',utm_campaign=campaign))}
    return dict(cadence_policy=POLICY_VERSION if four_daily(release) else 'legacy', daily_times=list(DAILY_TIMES) if four_daily(release) else [], schema_version='aieo_social_batch_v4',source_edition=release,source_dates=f'{start} to {end}',publishing_week=week,timezone='Europe/Amsterdam',status=STATUS,approval_phrase='APPROVE SOCIAL WEEK '+week,topics=topics,items=items,substack_post=post,editorial_review_required=True)


def verify_links(batch):
    checks=[]
    for url in sorted({i['resolved_destination'] for i in batch['items']}):
        body=fetch(url).decode('utf-8');topic=next(t for t in batch['topics'] if BASE+t['path']==url.split('?')[0])
        # HTTP 200 alone does not prove the destination is the selected article.
        if '<h1' not in body or topic['path'].split('/')[1] not in body:
            raise ValueError('Article route/content did not match '+url)
        checks.append(dict(url=url,ok=True,http_status=200))
    return dict(all_ok=True,checked_at=datetime.now(ZONE).isoformat(),results=checks)


def review(batch, output):
    lines=['# The Brief social approval batch '+batch['publishing_week'],'','**DRAFT. NOT APPROVED. DO NOT PUBLISH.**','','Source coverage '+batch['source_dates']+'. All dates use Europe/Amsterdam.','','LinkedIn uses one image. Facebook and Instagram carousels must appear in this exact order: 1 relevant photograph and headline, 2 explanation, 3 CTA. Upload each carousel image separately and wait for Meta to finish processing it before adding the next. After scheduling or publishing, reopen the saved post and check all three cards in order; a correct composer preview is not sufficient. If the saved order is wrong, create and verify a replacement before moving the wrong scheduled copy to Drafts. Stories use the same three-card sequence. Music and stickers are omitted. Exact tracked URLs are the fallback until approved short aliases are imported.','','## Editorial review','', 'Review copy, featured geography, claims, and each photograph against its linked source before approval. Photo source, rights and creator are listed with every item. No generated images or paid model calls are used. Draft tags reflect source topics and require search-interest review.','']
    for t in batch['topics']:
        lines+=['## '+t['id'],'',t['date']+' '+t['time']+' Amsterdam','',f"[Article]({BASE+t['path']})",'',t['evidence'],'',t.get('source_limitation',''),'']
        lines += ['**Compare the source, Brief and proposed post**', '',
                  'Check the main outcome before the example. Separate totals from individual cases, projections from results and requirements from recommendations.', '',
                  *[f'[Original source {n}]({u})' for n, u in enumerate(t.get('source_urls', []), 1)],
                  '', t.get('brief_overview', ''), '', t['hook'], '', t['fact'], '']
        if t.get('photo'):
            p=batch['items'][next(n for n,i in enumerate(batch['items']) if i['topic_id']==t['id'])]['photo_rights']
            lines += [f"Photo {p['title']} by {p['creator']}. {p['rights_status']}. [Rights source]({p['source_url']}). SHA-256 `{p['sha256']}`.",'']
        lines += [f"![Photo/headline](assets/{t['id']}_carousel_1.png)",f"![Explanation](assets/{t['id']}_carousel_2.png)",f"![CTA](assets/{t['id']}_carousel_3.png)",'']
        for i in [i for i in batch['items'] if i['topic_id']==t['id']]:
            lines+=['### '+i['platform'],'',i['account'],'',i['caption'],'']
            if i['platform']=='linkedin' and i.get('linkedin_mentions'):
                lines += ['Verified native mention targets, to select after the hashtags after approval:','']
                lines += ['- ['+target['name']+']('+target['profile_url']+') · '+target['identity_evidence'] for target in i['linkedin_mentions']]
                lines += ['',i['mention_publication_instruction'],'']
            if i['platform']=='instagram':
                lines+=['Internal article reference '+i['resolved_destination'],'','Matching three-frame Story at the same Amsterdam time. No link stickers.','']
    lines += ['## Weekly Substack Post','',batch['substack_post']['title'],'',batch['substack_post']['body'],'','## Approval','',batch['approval_phrase'],'','Approval authorizes overdue slots to publish as soon as practical and future slots to be scheduled through the organization accounts. This package itself does not publish or schedule anything.']
    (output/'BATCH_REVIEW.md').write_text('\n'.join(lines))


def main():
    p=argparse.ArgumentParser();p.add_argument('--output',type=Path,default=ROOT/'social-review');p.add_argument('--check-only',action='store_true');p.add_argument('--record',action='store_true');a=p.parse_args()
    statepath=ROOT/'data/social-production/state.json';state=read(statepath,{'editions':{}})
    if a.record:
        batch=read(a.output/'batch.json');ready=read(a.output/'READY_FOR_REVIEW.json');assert ready and ready['status']==STATUS
        require_unfinished(ROOT, batch['publishing_week'])
        artifact=os.environ.get('SOCIAL_ARTIFACT_URL');assert artifact and artifact.startswith('https://github.com/')
        history=read(ROOT/'config/social-photo-history.json',{'source_urls':[],'sha256':[]})
        for photo in read(a.output/'PHOTO_MANIFEST.json').values():
            for field,key in [('source_url','source_urls'),('sha256','sha256')]:history[key]=sorted(set(history[key]+[photo[field]]))
        prior = state.get('editions', {}).get(batch['source_edition'])
        if prior:
            state.setdefault('review_history', {}).setdefault(batch['source_edition'], []).append(prior)
        revision = REVIEW_REVISION if batch['source_edition'] == '2026-W45' else 1
        state['editions'][batch['source_edition']]={'publication_week':batch['publishing_week'],'status':STATUS,'artifact_url':artifact,'run_id':os.environ.get('GITHUB_RUN_ID'),'review_revision':revision,'created_at':datetime.now(ZONE).isoformat()}
        save(statepath,state);save(ROOT/'config/social-photo-history.json',history);return
    week = publication_week(datetime.now(ZONE))
    if completed_week(ROOT, week, state):
        if os.environ.get('GITHUB_OUTPUT'):
            with open(os.environ['GITHUB_OUTPUT'], 'a') as stream: stream.write('needed=false\n')
        print(json.dumps({'production_needed': False, 'publication_week': week, 'reason': 'already approved or published'}))
        return
    expected_path=os.environ.get('EXPECTED_ITEMS')
    expected=edition(read(Path(expected_path))['items'])[0] if expected_path else None
    for attempt in range(6):
        items=json.loads(fetch(BASE+'data/public-items.json'))['items']
        if expected is None or edition(items)[0]==expected:break
        if attempt==5:raise ValueError('Live site has not reached the deployed news edition; do not produce stale drafts')
        time.sleep(10)
    needed,release=due(items,state,datetime.now(ZONE))
    ready_news=0;ready_research=False
    if needed:
        _,_,_,monday,news=edition(items)
        ready_news,ready_research=social_source_readiness(items,monday,news,release)
        if ready_news < news_count(release) or not ready_research:
            needed=False
            print(f'::notice::Social package waiting for source-backed articles: {ready_news}/{news_count(release)} news; research ready={ready_research}.',flush=True)
    if os.environ.get('GITHUB_OUTPUT'):
        with open(os.environ['GITHUB_OUTPUT'],'a') as f:f.write('needed='+str(needed).lower()+'\n')
    print(json.dumps({'production_needed':needed,'release_id':release,'ready_news':ready_news,'ready_research':ready_research}))
    if a.check_only or not needed:return
    release,start,end,monday,news=edition(items);output=a.output.resolve()
    for name in ['assets','sources']: (output/name).mkdir(parents=True,exist_ok=True)
    (output/'READY_FOR_REVIEW.json').unlink(missing_ok=True)
    curated=read(ROOT/'config'/f'social-{release}.json')
    topics=curated['topics'] if curated else topic_plan(items,monday,news)
    for t in topics:
        current=next((i for i in items if i.get('path')==t['path']),None)
        if not current or (t['kind']=='News' and current.get('edition')!=release):raise ValueError('Selected article is not in the deployed edition')
        if t['kind'] == 'News' and t['market'] != 'GLOBAL' and t['market'] not in verified_markets(current):
            raise ValueError('Featured country is not supported by the selected article: ' + t['id'])
    history=read(ROOT/'config/social-photo-history.json',{'source_urls':[],'sha256':[]})
    save(output/'topics.json',topics)
    if curated:
        photos=curated['photos']
        validate_curated_photo_policy(photos, release)
        curated_photos(photos, history, output, ROOT/'config'/f'social-photos-{release}.zip')
    else:
        photos=new_photos(topics,history,output,release)
    expected_photos = sum(t['kind'] == 'News' for t in topics)
    if len(photos)!=expected_photos or len({p['sha256'] for p in photos.values()})!=expected_photos:raise ValueError('One distinct photograph required per News topic')
    save(output/'PHOTO_MANIFEST.json',photos);save(output/'topics.json',topics)
    render(topics,photos,output);batch=build(topics,photos,output,release,start,end,monday)
    if curated and curated.get('substack_post'):
        batch['substack_post']=curated['substack_post']
    from validate_social_package import validate
    errors=validate(batch)
    if errors:raise ValueError('\n'.join(errors))
    save(output/'batch.json',batch);save(output/'LINK_CHECK.json',verify_links(batch));review(batch,output)
    # Portable downloaded artifacts must not retain runner-specific absolute paths.
    prefix=str(output)+'/'
    portable=json.loads(json.dumps(batch).replace(prefix,''));save(output/'batch.json',portable)
    save(output/'READY_FOR_REVIEW.json',{'status':STATUS,'publication_week':batch['publishing_week'],'editorial_review_required':True,'checks':['prepared media','copy fields','link responses','photo provenance and declared visual role'],'created_at':datetime.now(ZONE).isoformat()})
    if os.environ.get('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'],'a') as f:f.write('## Social review '+batch['publishing_week']+'\n\nDraft package produced after website deployment. Download the social-review artifact and review BATCH_REVIEW.md. **No posts published or scheduled.**\n\n'+batch['approval_phrase']+'\n')


if __name__=='__main__':main()
