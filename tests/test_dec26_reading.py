import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from editorial_corrections import apply_corrections, is_locked
from editorial_engine import RESEARCH_BUDGET
from research_reading import complete_research_article, style_problem


class ResearchReadingTests(unittest.TestCase):
    def test_plain_language_guidance_in_shared_prompt(self):
        self.assertIn('how randomly the model chooses words', RESEARCH_BUDGET)
        self.assertIn('comparison that supports any advantage', RESEARCH_BUDGET)

    def test_verified_reading_remains_bound_after_feed_rollover(self):
        manifest = json.loads((ROOT / 'data/editorial/research-completion-2026-12-26.json').read_text())
        papers = json.loads((ROOT / 'data/research/public.json').read_text())['papers']
        key = 'paper:0d309ea45ac3cfbc8a291b71'
        reviewed = next(x for x in manifest['research'] if x['key'] == key)
        item = dict(key=key, metadata_sha256=reviewed['reviewed_metadata_sha256'])
        apply_corrections([item])
        self.assertTrue(is_locked(key))
        self.assertTrue(complete_research_article(item))
        self.assertFalse(style_problem(item))
        self.assertEqual(item['paper_pages'], 18)
        self.assertEqual(item['paper_text_sha256'], '7379e35c60c135d20ce355aff4a02de1cc2c0600791e68c1a81dd14c73f39e5b')
        self.assertIn('three of 12', item['what_happened'])
        self.assertIn('12 of 20', item['body_paragraphs'][1])
        for paper in papers:
            if paper['key'] == key:
                self.assertEqual(paper['body_paragraphs'], item['body_paragraphs'])
                self.assertTrue(complete_research_article(paper))
        with self.assertRaisesRegex(ValueError, 'source changed'):
            apply_corrections([dict(item, metadata_sha256='different')])
