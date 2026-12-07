"""Bounded source-proven copy repairs without regeneration or owner-review locks."""
import copy
import json
from pathlib import Path

PATH = 'data/editorial/source-copy-reviews.json'


def apply_source_copy_reviews(rows, relationship, root, *, protected=()):
    path = Path(root) / PATH
    if not path.exists():
        return rows
    manifest = json.loads(path.read_text())
    if manifest.get('schema_version') != 'brief_source_copy_reviews_v1':
        raise ValueError('Unknown source copy review schema')
    readings = {str(r.get('event_id')): r for r in relationship.get('evidence', [])}
    reviews = {r['key']: r for r in manifest.get('news', [])}
    for row in rows:
        key = row.get('key')
        review = reviews.get(key)
        if (not review or key in protected or not row.get('has_editorial')
                or row.get('human_reviewed') or row.get('reviewed')):
            continue
        if (review.get('review_origin') != 'source_reviewed_agent'
                or review.get('source_reading_complete') is not True
                or not review.get('source_urls') or not review.get('source_fingerprints')
                or not review.get('reason') or not review.get('after')
                or set(review.get('before', {})) != set(review.get('after', {}))
                or not set(review.get('after', {})) <= {'what_happened'}):
            raise ValueError('Source copy review lacks bounded source evidence')
        fingerprints = (readings.get(str(row.get('event_id')), {}).get('evidence_basis_summary') or {}).get('source_fingerprints')
        if (fingerprints != review['source_fingerprints']
                or [s.get('url') for s in row.get('sources', [])] != review['source_urls']):
            continue  # A later publisher revision needs its own review.
        if any(row.get(field) not in (before, review['after'][field])
               for field, before in review['before'].items()):
            continue  # Do not overwrite a later accepted or owner-corrected text.
        row.update(copy.deepcopy(review['after']))
    return rows
