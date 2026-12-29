#!/usr/bin/env python3
"""Static publication gate: source counts, destinations and private-data exclusion."""
import argparse,collections,hashlib,json,re
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit,unquote
from xml.etree import ElementTree
from editorial_artifacts import DRAFT_MARKER, FIELD_FRAGMENT, LEADING_ARTIFACT
from research_reading import ready_for_research_feed, verified_paper_reading
from news_reading import EFFECT_LABELS, style_problem as box_style_problem, validate_effects
ROOT=Path(__file__).resolve().parents[1]
PRIVATE_KEYS={'evidence_text','body_text','private_validation','segment_readings','support','evidence_basis_summary','supabase_secret_key','text_sha256','snapshot_id','evidence_ref','private_key','manage_token_hash','subscription_id','auth_key'}

def validate_news_layout(raw):
 if 'class="axis-grid"' not in raw:return
 if re.search(r'<strong\b[^>]*>\s*Evidence incomplete\s*</strong>',raw):
  raise ValueError('Internal reading status reached a public implication badge')
 boxes=re.findall(r'<div class="axis-note [^"]*">(.*?)</div>',raw,re.S)
 if len(boxes)!=2 or any(not any('<strong>'+label+'</strong>' in box for label in set(EFFECT_LABELS.values())) for box in boxes):
  raise ValueError('Each news implication box must display a valid effect label')
 limit=raw.find('<h2>Reading notes</h2>')
 if limit<0:return
 people=raw.find('<h3>FOR PEOPLE</h3>')
 ai=raw.find('<h3>FOR AI TOOLS AND COMPANIES</h3>')
 sources=raw.find('<summary>Original sources')
 if people<0 or ai<people or limit<ai or sources<ai or limit<sources:
  raise ValueError('The news limits section must be at the end, after the implication boxes and sources')

def validate_news_boxes(item):
 for side in ('human','ai'):
  if item.get(side+'_label')!=EFFECT_LABELS.get(item.get(side+'_direction')):
   raise ValueError('News implication label does not match its direction: '+item.get('key','unknown'))
 if item.get('box_effects') is not None:
  effects=validate_effects(item['box_effects'],item)
  if any(item.get(side+'_direction')!=effects[side] for side in effects):
   raise ValueError('News implication direction differs from its reviewed box')
  problem=box_style_problem(item)
  if problem:raise ValueError(problem)

class Page(HTMLParser):
 def __init__(self):super().__init__(convert_charrefs=True);self.links=[];self.ids=[];self.headings=0;self.script_data=[];self.capture=False;self.canonicals=[];self.robots=''
 def handle_starttag(self,tag,attrs):
  a=dict(attrs)
  if 'id' in a:self.ids.append(a['id'])
  if tag=='h1':self.headings+=1
  if tag=='link' and a.get('rel')=='canonical':self.canonicals.append(a.get('href',''))
  if tag=='meta' and a.get('name')=='robots':self.robots=a.get('content','')
  if tag in ('a','link','script','img'):
   value=a.get('src') if tag in ('script','img') else a.get('href')
   if value:self.links.append(value)
  self.capture=tag=='script' and a.get('type')=='application/json'
 def handle_endtag(self,tag):
  if tag=='script':self.capture=False
 def handle_data(self,data):
  if self.capture:self.script_data.append(data)

class NewsFeed(HTMLParser):
 def __init__(self,kind="news"):
  self.kind=kind
  super().__init__(convert_charrefs=True);self.depth=0;self.found=False;self.keys=[];self.cards=[];self.current=None;self.in_title=False
 def handle_starttag(self,tag,attrs):
  values=dict(attrs)
  if tag=='div' and values.get('id')=='story-feed':
   if self.found:raise ValueError('Repeated homepage news feed')
   self.found=True;self.depth=1;return
  if self.depth:
   if tag=='div':self.depth+=1
   if tag=='article' and 'data-story-card' in values and values.get('data-kind')==self.kind:
    self.keys.append(values.get('data-key'))
    self.current={'key':values.get('data-key'),'status':values.get('data-editorial-status'),'href':'','hidden':'hidden' in values}
   if tag=='h2' and self.current:self.in_title=True
   if tag=='a' and self.current and self.in_title and not self.current['href']:
    self.current['href']=values.get('href','')
 def handle_endtag(self,tag):
  if tag=='h2':self.in_title=False
  if tag=='article' and self.current:self.cards.append(self.current);self.current=None
  if tag=='div' and self.depth:self.depth-=1

def validate_home_news_coverage(payload,html):
 """Every current news ID must have a reachable card in the rendered feed."""
 stories=payload.get('stories') or []
 ids=[str(item.get('event_id') or '') for item in stories]
 if not all(ids) or len(ids)!=len(set(ids)):
  raise ValueError('Brief news data has missing or duplicate event IDs')
 recent=payload.get('recent_news') or []
 if any(not item.get('has_editorial') or not item.get('what_happened') or not item.get('body_paragraphs') for item in recent):
  raise ValueError('Recent home articles must retain their completed reading')
 if set(ids)&{item.get('event_id') for item in recent}:raise ValueError('Repeated current and recent home article')
 expected={'event:'+event_id for event_id in ids}|{item['key'] for item in recent}
 eligible=set((payload.get('complete_content') or {}).get('eligible_event_ids') or [])
 from owner_news_exclusions import EXCLUDED_EVENT_IDS
 eligible-=EXCLUDED_EVENT_IDS
 if eligible and eligible!=set(ids):
  raise ValueError(f'Brief current edition has {len(ids)} news records but {len(eligible)} eligible Observatory IDs')
 parser=NewsFeed();parser.feed(html)
 if not parser.found:raise ValueError('Homepage news feed missing')
 actual=parser.keys
 if len(actual)!=len(set(actual)) or set(actual)!=expected:
  missing=sorted(expected-set(actual));extra=sorted(set(actual)-expected)
  raise ValueError(f'Homepage has {len(actual)} news cards for {len(expected)} Brief records; '
                   f'missing={missing[:5]}, extra={extra[:5]}')
 by_key={item['key']:item for item in stories+recent}
 if recent:
  current_keys={item['key'] for item in stories}
  if set(actual[:len(stories)])!=current_keys:
   raise ValueError('Current edition news must appear before earlier articles')
  if any(not card['hidden'] for card in parser.cards if card['key'] not in current_keys):
   raise ValueError('Earlier articles must be hidden in the default current-edition view')
 for card in parser.cards:
  item=by_key[card['key']]
  if item.get('has_editorial'):
   if card['status']!='complete' or card['href'].startswith(('http://','https://')):
    raise ValueError('Completed Brief article is not linked as an article: '+card['key'])
  elif (card['status']!='source-only' or card['href'].startswith(('http://','https://'))
        or card['href'].removesuffix('index.html')!=item['path'].removesuffix('index.html')):
   raise ValueError('Unfinished Brief record must retain its stable local story URL: '+card['key'])
 return {'source_linked_news':len(expected),'rendered_news_cards':len(actual),
         'full_brief_articles':sum(bool(item.get('has_editorial')) for item in stories),
         'recent_full_brief_articles':len(recent)}

def inspect_json(value):
 if isinstance(value,dict):
  for k,v in value.items():
   if k.lower() in PRIVATE_KEYS:raise ValueError('Private field leaked: '+k)
   inspect_json(v)
 elif isinstance(value,list):
  for v in value:inspect_json(v)
 elif isinstance(value,str) and (DRAFT_MARKER.search(value) or FIELD_FRAGMENT.match(value) or LEADING_ARTIFACT.match(value)):raise ValueError('Draft placeholder reached public data')
def validate_research_reading(item):
 if not item.get('limitation') or item.get('evidence_scope') not in ('abstract','paper_text'):
  raise ValueError('Research summary lacks evidence scope and limit')
 if item.get('evidence_scope') != 'paper_text':
  raise ValueError('A published research summary must be based on a verified full-paper reading')
 if not verified_paper_reading(item):
  raise ValueError('Paper summary lacks a completed, identifiable paper reading')

def validate_research_feed(papers,html):
 parser=NewsFeed('research');parser.feed(html)
 if not parser.found or parser.keys!=[row['key'] for row in papers]:
  raise ValueError('Rendered Research list differs from the published papers')
 for row,card in zip(papers,parser.cards):
  if not ready_for_research_feed(row) or card['status']!='complete':
   raise ValueError('Incomplete paper reached Research: '+row['key'])

def validate_weekly_research_window(overview,papers):
 """Use canonical public-paper dates, not the shortened approval record."""
 by_key={paper.get('key'):paper for paper in papers}
 for key in (overview.get('research') or {}).get('source_hashes') or {}:
  paper=by_key.get(key)
  if not paper or not overview['period_start']<=paper.get('date','')<=overview['period_end']:
   raise ValueError('Weekly paper is outside the edition week')

def validate_government_detail(item):
 """Only exact, source-bound editorial reviews can expand the standard detail."""
 from government_briefs import CONTEXT, clean
 body=item.get('body_paragraphs',[])
 review=CONTEXT.get(item.get('id'))
 if (review and item.get('url')==review['source_url']
     and item.get('input_fingerprint')==review['input_fingerprint']):
  expected=[clean(p) for p in review['body_paragraphs']]
  if (body!=expected or item.get('announcement_paragraphs')!=expected
      or item.get('headline')!=clean(review['headline'])
      or item.get('deck')!=clean(review['summary']) or item.get('summary')!=item['deck']):
   raise ValueError('Government article differs from reviewed overview or examples')
  return
 if len(body)>2 or sum(len(p.split()) for p in body)>90:
  raise ValueError('Government article exceeds its concise detail limit')

def validate(site):
 if not site.exists():raise ValueError('No built website')
 payload=json.loads((site/'data/current.json').read_text());inspect_json(payload)
 inspect_json(json.loads((site/'data/public-items.json').read_text()))
 news=payload['stories'];papers=payload['research'];culture=payload.get('culture',[]);governments=payload.get('governments',[]);keys=[x['key'] for x in news+papers+culture+governments]
 if len(keys)!=len(set(keys)):raise ValueError('Duplicate story IDs')
 if len(news)!=payload['story_count'] or len(papers)!=payload['research_count']:raise ValueError('Inconsistent collection count')
 news_coverage=validate_home_news_coverage(payload,(site/'index.html').read_text())
 if len(culture)!=payload.get('culture_count',0):raise ValueError('Inconsistent culture count')
 if len(governments)!=payload.get('government_count',0):raise ValueError('Inconsistent government count')
 if not (site/'governments-say/index.html').is_file():raise ValueError('Government page missing')
 government_feed=(site/'governments-say/index.html').read_text()
 feed_photo_hashes_by_date={}
 for item in governments:
  if item.get('section')!='governments' or not re.fullmatch(r'[A-Z]{2}',item.get('country_code','')) or not item.get('country') or len(item.get('deck','').split())>45 or len(item.get('headline','').split())>16:raise ValueError('Government brief lacks country or exceeds brief limits')
  validate_government_detail(item)
  photo=item.get('government_photo')
  if photo:
   story_html=(site/item['path']).read_text()
   story_order=(story_html.find('<h1>'),story_html.find('<figure class="government-photo'),story_html.find('<p class="deck">'))
   if min(story_order)<0 or story_order!=tuple(sorted(story_order)):
    raise ValueError('Government story photograph must follow the headline and precede the text')
   path=site/photo['path']
   # This reviewed EU portrait requires the exact attribution and license link.
   shen_credit = (photo.get('license') == 'CC BY 4.0'
                  and photo.get('path') == 'assets/spotlight/gov-shen.jpg'
                  and photo.get('credit') == 'Aaron Berkovich / © European Union, 2026'
                  and photo.get('source_url') == 'https://commons.wikimedia.org/wiki/File%3AShen_Yiqin_%282024%29_%28cropped%29.jpg'
                  and photo.get('license_url') == 'https://creativecommons.org/licenses/by/4.0/'
                  and photo['credit'] in story_html and photo['license_url'] in story_html)
   if (path.suffix.lower() not in ('.jpg','.jpeg','.png','.webp') or not path.is_file()
       or not (shen_credit or photo.get('license','').startswith(('CC0','Public domain','CC BY-SA 3.0'))) or not photo.get('source_url')
       or not photo.get('license_url') or not photo.get('credit')):
    raise ValueError('Government photograph lacks its asset or provenance')
   if item.get('show_feed_photo'):
    marker='data-key="'+item['key']+'"'
    start=government_feed.find(marker)
    card=government_feed[start:government_feed.find('</article>',start)] if start>=0 else ''
    feed_order=(card.find('<h3>'),card.find('<figure class="government-photo'),card.find('<p class="story-deck">'))
    if min(feed_order)<0 or feed_order!=tuple(sorted(feed_order)):
     raise ValueError('Government feed photograph must follow the headline and precede the text')
    fingerprint=hashlib.sha256(path.read_bytes()).hexdigest()
    # Each day is a separate reading group. Reusing an approved archive
    # image on another day must not suppress that day's only photograph.
    feed_photo_hashes=feed_photo_hashes_by_date.setdefault(item['date'],set())
    if fingerprint in feed_photo_hashes:raise ValueError('Repeated government feed photograph within a publication day')
    feed_photo_hashes.add(fingerprint)
 overview=payload.get('weekly_overview') or {}
 if overview.get('schema_version')!='aieo_weekly_overview_v1':raise ValueError('Weekly overview missing')
 if len((overview.get('markets') or {}).get('entries') or [])!=5:raise ValueError('Weekly overview must retain five discovery markets')
 if overview.get('editorial_version'):
  from weekly_editorials import validate_section
  for kind in ('markets','research'):validate_section(overview[kind])
  validate_weekly_research_window(overview,papers)
 elif (overview.get('markets') or {}).get('word_count',999)>145 or (overview.get('research') or {}).get('word_count',999)>145:raise ValueError('Weekly overview exceeds one-minute editorial limit')
 if not (site/overview.get('path','')).is_file() or not (site/'week-from-above/index.html').is_file():raise ValueError('Weekly overview pages missing')
 social=json.loads((site/'data/social/current.json').read_text())
 if social.get('release_id')!=payload.get('release_id') or len(social.get('items',[]))!=2:raise ValueError('Social traffic queue does not match the edition')
 for paper in (overview.get('research') or {}).get('papers') or []:
  if not str(paper.get('url','')).startswith('https://') or 'institutions' not in paper:raise ValueError('Research overview source or affiliation status missing')
 for axis in ('human','ai'):
  counts=collections.Counter(x[axis+'_direction'] for x in news)
  if any(counts[k]!=v for k,v in payload['directional_counts'][axis].items()):raise ValueError('Wrong '+axis+' totals')
 for item in news:
  validate_news_boxes(item)
  if not item.get('has_editorial') and (item.get('for_humans') or item.get('for_ai') or
      item.get('what_happened') or item.get('why_it_matters') or item.get('body_paragraphs') or
      item.get('reading_minutes')):
   raise ValueError('Unfinished news source contains Brief article prose: '+item.get('key','unknown'))
 validate_research_feed(papers,(site/'research/index.html').read_text())
 for item in news+papers+culture+governments:
  if not item['sources'] or len(item['sources'])!=item['source_count']:raise ValueError('Missing or inconsistent source list')
  if not (site/item['path']).is_file():raise ValueError('Story page missing')
  if item['kind']=='news' and not item.get('has_editorial'):
   source_page=(site/item['path']).read_text()
   if 'class="axis-grid"' in source_page or 'name="robots" content="noindex,' not in source_page:
    raise ValueError('Unfinished news source was published as an article: '+item['key'])
  if item['kind']=='research' and item['has_editorial']:validate_research_reading(item)
  if item['kind']=='culture':
   if not item.get('creator') or not item.get('creator_origin') or not item.get('rights',{}).get('url') or not item.get('work_date'):raise ValueError('Culture attribution missing')
   if item['date']!=item['selected_on']:raise ValueError('Selection date changed')
   if item['culture_type']=='quote' and item['excerpt'] not in item.get('quote_context',''):raise ValueError('Quotation is not in its source context')
   if item['culture_type']=='poetry' and item['excerpt']!='\n'.join(item['poem_lines']):raise ValueError('Poem text was altered')
   if item['culture_type']=='music':
    rights=item['rights'];label=rights.get('label','')
    if not item.get('media_url','').startswith('https://') or not rights['url'].startswith('https://'):raise ValueError('Music lacks a safe source')
    if not label.startswith(('CC BY ','CC BY-SA ','CC0','Public domain')) or re.search(r'\b(?:NC|ND)\b',label):raise ValueError('Music lacks compatible source-declared terms')
 pages=list(site.rglob('*.html'));links=0;metadata={}
 for path in pages:
  raw=path.read_text();parser=Page();parser.feed(raw)
  if path.relative_to(site).parts[0]=='story' and any(phrase in raw for phrase in (
      'Reporting discovered in', 'Discovery market does not mean the event happened there.',
      'Discovery feeds:', 'Updated 17 November: this accessible column replaces the earlier Le Temps chart-only reading.')):
   raise ValueError('Discovery metadata or obsolete source-replacement note reached a story page: '+str(path.relative_to(site)))
  validate_news_layout(raw)
  metadata[path.resolve()]=parser
  if parser.headings!=1:raise ValueError(f'{path.relative_to(site)} needs one page heading')
  if len(parser.ids)!=len(set(parser.ids)):raise ValueError('Duplicate element IDs: '+str(path))
  if re.search(r'sb_secret_|SUPABASE_SECRET_KEY|\bservice_role\b|"body_text"|"evidence_text"',raw):raise ValueError('Private material reached HTML')
  if DRAFT_MARKER.search(raw):raise ValueError('Draft placeholder reached HTML: '+str(path.relative_to(site)))
  for data in parser.script_data:inspect_json(json.loads(data))
  for url in parser.links:
   p=urlsplit(url)
   if p.scheme in ('http','https','mailto'):continue
   if p.scheme or p.netloc:raise ValueError('Unsafe link scheme')
   target=(path.parent/unquote(p.path)).resolve() if p.path else path
   if target.is_dir():target=target/'index.html'
   if site.resolve() not in target.parents or not target.is_file():raise ValueError('Broken local link '+str(path.relative_to(site))+': '+url)
   links+=1
 sitemap=site/'sitemap.xml'
 if sitemap.exists():
  urls=[x.text for x in ElementTree.parse(sitemap).findall('.//{http://www.sitemaps.org/schemas/sitemap/0.9}loc')]
  if not urls or len(urls)!=len(set(urls)):raise ValueError('Sitemap is empty or repeats canonical URLs')
  base=urls[0]
  preview='Disallow: /' in (site/'robots.txt').read_text()
  for url in urls:
   if not url.startswith(base) or not base.endswith('/') or url.endswith('index.html'):raise ValueError('Sitemap must use canonical directory URLs')
   page=metadata.get((site/unquote(url[len(base):])/'index.html').resolve())
   if page is None or page.canonicals!=[url]:raise ValueError('Sitemap destination and HTML canonical disagree')
   if not preview and 'noindex' in page.robots.lower():raise ValueError('Public sitemap page accidentally has noindex')
 for f in site.rglob('*'):
  if f.is_file() and f.suffix in ('.sql','.py','.env','.csv'):raise ValueError('Private/build-only file in published website')
 return {'html_pages':len(pages),'local_destinations_checked':links,'news':len(news),**news_coverage,'research':len(papers),'culture':len(culture),'source_links':sum(x['source_count'] for x in news),'human_counts':payload['directional_counts']['human'],'ai_counts':payload['directional_counts']['ai'],'result':'passed'}
def main():
 p=argparse.ArgumentParser();p.add_argument('--site',default='_site');args=p.parse_args();result=validate(ROOT/args.site)
 (ROOT/'validation-summary.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result,indent=2))
if __name__=='__main__':main()
