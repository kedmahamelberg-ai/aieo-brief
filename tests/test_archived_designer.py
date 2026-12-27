import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from editorial_corrections import apply_corrections, is_locked
from research_reading import ready_for_research_feed, verified_pdf_title, style_problem


class DesignerReading(unittest.TestCase):
    def test_exact_record_and_bytes_required(self):
        title = 'Designer-RSI: Evolving Procedural Memory from User Traffic for Agentic Graphic Design'
        digest = '8c4451a78d690135d431282505bbfc40f6e9f0934fec89c4af598c061fcb71d0'
        self.assertEqual(verified_pdf_title(title, digest), title.split(': ')[1])
        self.assertEqual(verified_pdf_title(title, 'another'), title)
        self.assertEqual(verified_pdf_title(title + ' II', digest), title + ' II')

    def test_archive_review_preserves_route_and_source(self):
        key = 'paper:3ffa2d84b6e20da2db465da1'
        rows = json.loads((ROOT / 'data/archive/stories.json').read_text())['stories']
        row, = [x for x in rows if x['key'] == key]
        before = (row['path'], row['url'])
        apply_corrections([row])
        self.assertTrue(is_locked(key))
        self.assertTrue(ready_for_research_feed(row))
        self.assertFalse(style_problem(row))
        self.assertEqual(before, (row['path'], row['url']))
        self.assertEqual(row['paper_source_url'], 'https://arxiv.org/pdf/2609.22086v1')
        self.assertEqual(row['paper_pages'], 30)
        self.assertIn('24%', row['what_happened'])
        self.assertIn('32%', row['what_happened'])
        self.assertIn('Automated judges', row['limitation'])
        with self.assertRaisesRegex(ValueError, 'source changed'):
            apply_corrections([dict(row, metadata_sha256='different')])
