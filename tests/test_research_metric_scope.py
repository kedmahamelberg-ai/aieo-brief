import json
from pathlib import Path
import unittest

class ResearchMetricScope(unittest.TestCase):
    def test_source_bound_comparisons(self):
        seeds = json.loads((Path(__file__).resolve().parents[1] / 'data/research/editorial-seeds.json').read_text())
        arm = seeds['paper:10c3e9640f46a931c9dcc103']
        building = seeds['paper:67320a7573307aa277938a07']
        for seed in (arm, building):
            for field in ('metadata_sha256','paper_text_sha256','support_catalog_sha256','supersedes_rejected_fingerprint'):
                self.assertRegex(seed[field], r'^[0-9a-f]{64}$')
        self.assertIn('98% of target sequences', arm['draft']['what_happened'])
        self.assertIn('nine to twelve', arm['draft']['body_paragraphs'][1])
        self.assertIn('damaged model', building['draft']['body_paragraphs'][0])
        self.assertIn('undamaged model', building['draft']['body_paragraphs'][1])
