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

    def test_five_remaining_papers_have_complete_source_bound_copy(self):
        manifest = json.loads((ROOT / 'data/editorial/research-completion-2026-12-26.json').read_text())
        reviewed = {r['key']: r for r in manifest['research']}
        rows = json.loads((ROOT / 'data/research/public.json').read_text())['papers']
        current = {row['key']: row for row in rows}
        expected = {
            'paper:075673425c2e497a57e9836d': ('2612.41437v1', 45, 'ten trials'),
            'paper:048474ba7c749e4f91942271': ('2612.39768v1', 19, 'in simulation'),
            'paper:b48924a2175abd8b4685825f': ('2612.37718v1', 76, 'three decimal places'),
            'paper:95b99d15b8ddd95df5db8184': ('2612.37709v1', 26, 'DSpark'),
            'paper:17924257144c3876467b0d74': ('2612.37744v1', 45, 'working memory'),
        }
        for key, (version, pages, qualifier) in expected.items():
            with self.subTest(key=key):
                record = reviewed[key]
                item = dict(key=key, metadata_sha256=record['reviewed_metadata_sha256'])
                apply_corrections([item])
                self.assertTrue(is_locked(key))
                self.assertEqual(item['paper_source_url'], 'https://arxiv.org/pdf/' + version)
                self.assertEqual(item['paper_pages'], pages)
                self.assertTrue(complete_research_article(item))
                self.assertFalse(style_problem(item))
                quick = ' '.join(item[k] for k in ('what_happened', 'why_it_matters', 'limitation'))
                full = ' '.join([quick, *item['body_paragraphs']])
                self.assertIn(qualifier, full)
                self.assertLessEqual(len(quick.split()), 110)
                self.assertLessEqual(len(full.split()), 200)
                with self.assertRaisesRegex(ValueError, 'source changed'):
                    apply_corrections([dict(item, metadata_sha256='different')])
                if key in current:
                    for field, value in record['after'].items():
                        self.assertEqual(current[key][field], value)
