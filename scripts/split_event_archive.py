"""Restore an earlier accepted article after a source-identity split."""
import copy
import json


def restore_split_archives(old, current_keys, release_id, root):
    path = root / 'data/editorial/split-event-archive-restorations.json'
    if not path.exists():
        return old
    manifest = json.loads(path.read_text())
    if manifest.get('schema_version') != 'brief_split_event_archive_restorations_v1':
        raise ValueError('Unknown split-event archive restoration schema')
    records = {row['key']: copy.deepcopy(row) for row in old}
    for restoration in manifest.get('restorations', []):
        article = restoration['article']
        key = article['key']
        # A current source record must never inherit prose about the old event.
        if (release_id != restoration['corrected_release_id'] or key in current_keys
                or 'event:' + restoration['separate_event_id'] not in current_keys):
            continue
        if (article.get('kind') != 'news' or not article.get('has_editorial')
                or not article.get('what_happened') or not article.get('body_paragraphs')
                or article.get('edition', '') >= release_id
                or [s['url'] for s in article.get('sources', [])] != restoration['original_source_urls']
                or not restoration.get('reason')):
            raise ValueError('Split-event restoration lacks its accepted historical article')
        existing = records.get(key, {})
        if existing.get('human_reviewed') or existing.get('reviewed'):
            continue
        records[key] = copy.deepcopy(article)
    return list(records.values())
