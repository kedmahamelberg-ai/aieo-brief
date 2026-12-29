"""Publish the Monitor's AI-labelled government narratives in The Brief."""
from __future__ import annotations
import argparse
import hashlib
import json
import os
import re
import uuid
from datetime import date, datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from urllib.parse import urlsplit

from story_photos import named_photos, photo_registry

ROOT = Path(__file__).resolve().parents[1]
FEED = 'https://monitor.hamelberg-ai.com/government-data.json'
# Explicit owner removal includes the old withdrawal page and future imports.
OWNER_REMOVED_MONITOR_IDS = frozenset({'8e13621aa943ba4113c5'})
OWNER_REMOVED_GOVERNMENT_KEYS = frozenset(
    'event:' + str(uuid.uuid5(uuid.NAMESPACE_URL, FEED + '#' + ident))
    for ident in OWNER_REMOVED_MONITOR_IDS
)
POLICY = 'government-ai-brief-v5'
PREVIOUS_POLICY = 'government-ai-brief-v2'
INTERMEDIATE_POLICY = 'government-ai-brief-v3'
# Publisher publication zones, not event locations or visitor timezones.
PUBLICATION_TIMEZONES = {'AD': 'Europe/Andorra', 'AM': 'Asia/Yerevan', 'AT': 'Europe/Vienna', 'BA': 'Europe/Sarajevo', 'BE': 'Europe/Brussels', 'BG': 'Europe/Sofia', 'BY': 'Europe/Minsk', 'EE': 'Europe/Tallinn', 'GE': 'Asia/Tbilisi', 'GR': 'Europe/Athens', 'HR': 'Europe/Zagreb', 'IS': 'Atlantic/Reykjavik', 'IT': 'Europe/Rome', 'MT': 'Europe/Malta', 'GB': 'Europe/London', 'MD': 'Europe/Chisinau', 'NL': 'Europe/Amsterdam', 'NO': 'Europe/Oslo', 'RS': 'Europe/Belgrade', 'DE': 'Europe/Berlin', 'SE': 'Europe/Stockholm', 'DK': 'Europe/Copenhagen', 'SI': 'Europe/Ljubljana', 'SK': 'Europe/Bratislava', 'PL': 'Europe/Warsaw', 'CZ': 'Europe/Prague', 'HU': 'Europe/Budapest', 'PT': 'Europe/Lisbon', 'MK': 'Europe/Skopje', 'KZ': 'Asia/Almaty', 'LI': 'Europe/Vaduz', 'RO': 'Europe/Bucharest', 'MC': 'Europe/Monaco', 'ME': 'Europe/Podgorica', 'LU': 'Europe/Luxembourg', 'AZ': 'Asia/Baku', 'XK': 'Europe/Belgrade', 'ES': 'Europe/Madrid', 'TR': 'Europe/Istanbul', 'UA': 'Europe/Kyiv', 'CH': 'Europe/Zurich', 'US': 'America/New_York', 'CA': 'America/Toronto', 'CN': 'Asia/Shanghai', 'SM': 'Europe/Rome', 'VA': 'Europe/Rome'}


def registration_items(items):
    """Keep retired identities out of community and UX indexes even on stale builds."""
    return [row for row in items if row['key'] not in OWNER_REMOVED_GOVERNMENT_KEYS]


def clean(value):
    return re.sub(r'\s+', ' ', str(value or '')).strip()


def published_day(item):
    """Reuse the native source day; UTC midnight can belong to the day before."""
    value = item.get('published_date')
    if value:
        try:
            return date.fromisoformat(value).isoformat()
        except (ValueError, TypeError):
            return ''
    stamp = str(item.get('published_at') or '')
    if re.fullmatch(r'\d{4}-\d{2}-\d{2}', stamp):
        try:
            return date.fromisoformat(stamp).isoformat()
        except ValueError:
            return ''
    zone = item.get('publication_timezone') or PUBLICATION_TIMEZONES.get(item.get('country_code'))
    try:
        instant = datetime.fromisoformat(stamp.replace('Z', '+00:00'))
        if not zone or instant.tzinfo is None:
            return ''
        return instant.astimezone(ZoneInfo(zone)).date().isoformat()
    except (ValueError, TypeError, ZoneInfoNotFoundError):
        return ''


def candidate(item):
    """Use the Monitor's independent, source-checked AI announcement label."""
    if item.get('id') in OWNER_REMOVED_MONITOR_IDS:
        return False
    url = urlsplit(str(item.get('url') or ''))
    topics = item.get('topics')
    ai = item.get('ai_announcement') or {}
    if ai.get('status') in ('included', 'excluded'):
        eligible = (ai['status'] == 'included'
                    and clean(ai.get('evidence_quote'))
                    and clean(ai.get('headline')) and clean(ai.get('summary')))
    else:
        # Preserve already published security-topic records while the Monitor
        # finishes its checkpointed, full-archive AI review.
        eligible = isinstance(topics, list) and 'artificial_intelligence' in topics
    return bool(item.get('id') and published_day(item) and item.get('country')
                and re.fullmatch(r'[A-Z]{2}', str(item.get('country_code', '')))
                and url.scheme == 'https' and url.hostname and not url.username
                and not item.get('source_revision_pending')
                and eligible
                and (ai.get('status') == 'included'
                     or (item.get('translation_complete') is True
                         and item.get('classification_status') in ('provisional', 'human_reviewed')
                         and clean(item.get('english_summary')))))


def fingerprint(item, policy=POLICY):
    fields = {k: item.get(k) for k in ('id', 'country', 'country_code', 'url', 'english_summary')}
    fields['date'] = published_day(item)
    if policy in (POLICY, 'government-ai-brief-v4', INTERMEDIATE_POLICY):
        fields['ticker_message'] = item.get('ticker_message')
        fields['topics'] = item.get('topics')
    if policy == POLICY:
        fields['ai_announcement'] = item.get('ai_announcement')
    return hashlib.sha256(json.dumps([policy, fields], sort_keys=True).encode()).hexdigest()


def brief_length(value, limit):
    """Shorten Monitor wording mechanically for the Brief's card limits."""
    words = clean(value).split()
    return ' '.join(words[:limit]) + ('…' if len(words) > limit else '')


def within_brief_limits(record):
    return (len(clean(record.get('headline')).split()) <= 16
            and len(clean(record.get('summary')).split()) <= 45)


def reviewed_context():
    path = ROOT / 'data/governments/announcement-context.json'
    if not path.exists():
        return {}
    rows = json.loads(path.read_text())
    for ident, row in rows.items():
        paragraphs = row.get('body_paragraphs')
        if not (isinstance(paragraphs, list) and len(paragraphs) >= 2
                and all(isinstance(p, str) and clean(p) for p in paragraphs)
                and len(set(map(clean, paragraphs))) == len(paragraphs)):
            raise ValueError(f'Expected an overview and distinct supporting text for {ident}')
        if not (clean(row['headline']) and clean(row['summary']) and within_brief_limits(row)
                and re.fullmatch(r'[0-9a-f]{64}', row['input_fingerprint'])
                and row['source_url'].startswith('https://')):
            raise ValueError(f'Invalid government source review for {ident}')
    return rows


CONTEXT = reviewed_context()


def monitor_record(item, sha):
    """Use the Monitor decision. Apply editorial context only to the exact reviewed input."""
    ai = item.get('ai_announcement') or {}
    full_summary = clean(ai.get('summary') if ai.get('status') == 'included'
                         else item['english_summary'])
    source_headline = (clean(ai.get('headline') if ai.get('status') == 'included'
                             else item.get('ticker_message'))
                       or re.split(r'(?<=[.!?])\s+', full_summary, maxsplit=1)[0])
    body = []
    correction = CONTEXT.get(str(item['id']))
    if (correction and ai.get('status') == 'included'
            and not item.get('source_revision_pending')
            and correction['source_url'] == item['url']
            and correction['input_fingerprint'] == sha == fingerprint(item)):
        source_headline = correction['headline']
        full_summary = correction['summary']
        # The list card stays short. The article opens with the wider
        # announcement and follows it with the reviewed examples.
        body = [clean(p) for p in correction.get('body_paragraphs', [])]
    summary = brief_length(full_summary, 45)
    return {'id': str(item['id']), 'country': clean(item['country']),
            'country_code': item['country_code'], 'url': item['url'],
            'date': published_day(item), 'headline': brief_length(source_headline, 16),
            'page_headline': source_headline,
            'summary': summary,
            'ai_announcement_evidence_quote': (clean(ai.get('evidence_quote'))
                                               if ai.get('status') == 'included' else ''),
            'body_paragraphs': body or ([full_summary] if summary != full_summary else []),
            'input_fingerprint': sha}


def refresh(snapshot, state):
    if not isinstance(snapshot, dict) or not isinstance(snapshot.get('items'), list) or not snapshot.get('as_of'):
        raise ValueError('Monitor government snapshot is invalid')
    if not snapshot['items'] and (state.get('records') or state.get('checked')):
        raise ValueError('Monitor government snapshot is unexpectedly empty')
    records = dict(state.get('records', {}))
    checked = dict(state.get('checked', {}))
    seen = set()
    for item in snapshot['items']:
        ident = str(item.get('id') or '')
        if ident in seen:
            continue
        seen.add(ident)
        if not candidate(item):
            records.pop(ident, None)
            checked.pop(ident, None)
            continue
        sha = fingerprint(item)
        # An input fingerprint proves which source was seen, not that cached
        # prose still reproduces it. Rebuild deterministically even when a
        # legacy/generated record carries the current input fingerprint.
        # Community identities and existing URLs are preserved by the ID/key.
        records[ident] = monitor_record(item, sha)
        checked[ident] = sha
    for ident in (set(records) | set(checked)) - seen:
        records.pop(ident, None)
        checked.pop(ident, None)
    return {'policy': POLICY, 'monitor_as_of': snapshot['as_of'],
            'last_checked_at': datetime.now(timezone.utc).isoformat(),
            'records': records, 'checked': checked,
            'retry': {}, 'pending': 0, 'failures': []}


def load(root=ROOT):
    path = Path(root) / 'data/governments/public.json'
    return json.loads(path.read_text()) if path.exists() else {'records': {}}


def page_headline(record):
    heading = clean(record.get('page_headline')) or clean(record['headline'])
    country = record['country']
    if not re.search(r'\b' + re.escape(country) + r'\b', heading, re.IGNORECASE):
        heading = country + ' — ' + heading
    return heading


def withdraw_record(item):
    """Keep the shared route and source while clearing withdrawn editorial copy."""
    heading = 'Government announcement removed from this feed'
    message = ('This announcement is not included in the current Governments say feed. '
               'The official source remains available.')
    item.update(headline=heading, page_headline=heading, deck=message,
                page_description=message, summary='', body_paragraphs=[],
                announcement_paragraphs=[], ticker_message='', has_editorial=False,
                summary_basis='Archived government announcement',
                topic_label='Government announcement', withdrawn=True, government_photo=None)


def cards(root=ROOT):
    result = []
    registry = photo_registry(root)
    photos = registry['photos']
    for row in load(root).get('records', {}).values():
        if row.get('id') in OWNER_REMOVED_MONITOR_IDS:
            continue
        # A UUID5 gives these articles stable community identities without new
        # database key types. It never references an Observatory event record.
        key = 'event:' + str(uuid.uuid5(uuid.NAMESPACE_URL, FEED + '#' + row['id']))
        ident = key.removeprefix('event:')
        paragraphs = row.get('body_paragraphs') or [row['summary']]
        heading = page_headline(row)
        country = row['country']
        description = clean(paragraphs[0])
        if len(description) > 165:
            first = re.split(r'(?<!\b[A-Z]\.)(?<=[.!?])\s+', description, maxsplit=1)[0]
            description = first if len(first) <= 165 else clean(row['summary'])
        result.append({**row, 'page_headline': heading, 'page_description': description,
                       'announcement_paragraphs': paragraphs, 'key': key, 'kind': 'news', 'section': 'governments',
                       'slug': 'government-' + ident, 'path': 'story/government-' + ident + '/index.html',
                       'deck': row['summary'], 'publisher': 'Government of ' + row['country'],
                       'source_count': 1, 'sources': [{'publisher': 'Government of ' + row['country'],
                           'headline': 'Official government announcement', 'url': row['url'], 'date': row['date'], 'language': ''}],
                       'display_date': date.fromisoformat(row['date']).strftime('%-d %b %Y'), 'markets': [],
                       'market_label': row['country'], 'topic': 'policy', 'topic_label': 'Government & AI',
                       'human_direction': 'none', 'ai_direction': 'none', 'human_label': 'No direction stated',
                       'ai_label': 'No direction stated', 'for_humans': '', 'for_ai': '',
                       'has_editorial': True, 'evidence_complete': False, 'body_paragraphs': row.get('body_paragraphs', []),
                       'summary_basis': ('Monitor government narrative · source-checked AI announcement'
                                         if row.get('ai_announcement_evidence_quote') else
                                         'Monitor government narrative · AI topic label'), 'reading_minutes': 1,
                       'edition': 'Governments · ' + row['date'][:7], 'publication_language': 'en',
                       'english_status': 'checked', 'government_photo': None})
    result.sort(key=lambda x: (x['date'], x['country'], x['key']), reverse=True)
    assign_photos(result, registry)
    return result


def assign_photos(items, registry):
    """Choose faces, then subject imagery. Reserve geography for sparse dates."""
    catalog = registry.get('government_photos', [])
    photos = registry['photos']
    days = {}
    for item in items:
        days.setdefault(item['date'], []).append(item)
    last = {}
    for index, day in enumerate(sorted(days, reverse=True)):
        illustrated = False
        choices = []
        for item in days[day]:
            copy = ' '.join([item['headline'], item['deck'], *item['body_paragraphs']])
            # Only full name matches for additional portraits. Never infer the
            # speaker from the issuing country, job title or a short surname.
            faces = named_photos(item, registry)
            motifs = []
            for photo in catalog:
                if photo.get('subjects'):
                    name = photo['subjects'][0]
                    if re.search(r'(?<!\w)' + re.escape(name) + r'(?!\w)', copy, re.I):
                        faces.append(photo)
                else:
                    pattern = r'\b(?:' + photo['pattern'] + r')\b'
                    if re.search(pattern, copy, re.I):
                        motifs.append((not re.search(pattern, item['headline'], re.I), photo))
            if item['id'] == '7c371c86683310ec946f':
                faces = [{**photos['gb'],
                          'alt': 'British service members march in London on Armistice Day 2025.',
                          'caption': 'Archive photograph · UK Armed Forces in London, 2025.'}]
            country = photos.get({'FR':'fr', 'US':'us', 'CA':'quebec', 'CN':'beijing',
                                  'GR':'athens', 'MT':'valletta'}.get(item['country_code']))
            fallback = []
            if country:
                fallback.append({**country,
                                 'caption': item['country'] + ' · Archive image for country context.'})
            # A circuit board can illustrate AI infrastructure on an otherwise
            # imageless day. Never attach a different country's scene.
            fallback.extend(p for p in catalog if p['path'].endswith('/gov-circuit.jpg'))
            symbols = [p for _, p in sorted(motifs, key=lambda pair: pair[0])]
            options = faces + symbols
            if options or fallback:
                # Avoid filling the archive with the same generic fallback.
                if options or not catalog:
                    item['government_photo'] = (options or fallback)[0]
                item['show_feed_photo'] = False
                choices.append((item, faces, symbols, fallback))

        def show(item, photo):
            nonlocal illustrated
            item['government_photo'] = photo
            item['show_feed_photo'] = True
            illustrated = True
            last[photo['sha256']] = index

        # Give single-person stories first pick before multi-person cards.
        for tier in (1, 2):
            for entry in sorted(choices, key=lambda row: len(row[tier])):
                item = entry[0]
                if item['show_feed_photo']:
                    continue
                for photo in entry[tier]:
                    if index - last.get(photo['sha256'], -100) > 5:
                        show(item, photo)
                        break
        # A country view can cover a story with no matched person or topic.
        # Keep the same cross-date cooldown and never displace a specific image.
        for item, faces, symbols, fallback in choices:
            if faces or symbols or not fallback:
                continue
            country = fallback[0]
            if (not country['path'].endswith('/gov-circuit.jpg')
                    and index - last.get(country['sha256'], -100) > 5):
                show(item, country)
        if not illustrated and choices:
            # Keep each date illustrated even when every relevant image was
            # seen recently. Prefer unused imagery to yesterday's photograph.
            candidates = [(index - last.get(p['sha256'], -100) <= 5,
                           last.get(p['sha256'], -100), tier, row[0], p)
                          for row in choices for tier in (1, 2, 3) for p in row[tier]]
            *_, item, photo = min(candidates, key=lambda c: c[:3])
            show(item, photo)


def main():
    import requests
    parser = argparse.ArgumentParser()
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args()
    response = requests.get(FEED, timeout=45)
    response.raise_for_status()
    snapshot = response.json()
    previous = load()
    if args.dry_run:
        if not isinstance(snapshot.get('items'), list) or not snapshot.get('as_of'):
            raise ValueError('Monitor government snapshot is invalid')
        pending = sum(candidate(item) and previous.get('checked', {}).get(str(item['id'])) != fingerprint(item)
                      for item in snapshot['items'])
        print('AI-labelled Monitor narratives awaiting import:', pending)
        return 0
    state = refresh(snapshot, previous)
    path = ROOT / 'data/governments/public.json'
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(state, ensure_ascii=False, indent=2) + '\n')
    temporary.replace(path)
    print(json.dumps({'policy': state['policy'], 'monitor_as_of': state['monitor_as_of'],
                      'last_checked_at': state['last_checked_at'],
                      'retained': len(state['records']), 'pending': 0, 'failures': []}))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
