import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from editorial_corrections import apply_corrections, is_locked
from research_reading import verified_paper_reading
from verify_live_government_coverage import held_ai_review_items


class RecoveryTests(unittest.TestCase):
    def test_unclassified_ai_mentions_are_review_candidates_not_eligibility(self):
        rows = [dict(id='held', classification_status='needs_review', english_summary='A code governs artificial intelligence in media.'),
                dict(id='pending', classification_status='pending_classification', proposed_topics=['artificial_intelligence']),
                dict(id='excluded', classification_status='provisional', topics=[], english_summary='Ordinary AI training.'),
                dict(id='other', classification_status='needs_review', english_summary='A housing announcement.')]
        before = copy.deepcopy(rows)
        self.assertEqual([x['id'] for x in held_ai_review_items({'items': rows})], ['held', 'pending'])
        self.assertEqual(rows, before)

    def test_research_completion_is_locked_and_bound_to_reviewed_metadata(self):
        key = 'paper:937da7647762c2141f895c03'
        item = next(x for x in json.loads((ROOT / 'data/research/public.json').read_text())['papers'] if x['key'] == key)
        self.assertTrue(is_locked(key))
        self.assertTrue(verified_paper_reading(item))
        self.assertEqual(item['paper_pages'], 19)
        self.assertIn('without improving accuracy', ' '.join(item['body_paragraphs']))
        changed = dict(item, metadata_sha256='different-source')
        with self.assertRaisesRegex(ValueError, 'source changed'):
            apply_corrections([changed])
