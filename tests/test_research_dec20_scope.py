import json
from pathlib import Path
import unittest


class ResearchClaimScope(unittest.TestCase):
    def test_preserve_measured_quantities(self):
        seeds = json.loads((Path(__file__).resolve().parents[1] / 'data/research/editorial-seeds.json').read_text())
        physics, video, bits = [seeds['paper:' + key] for key in (
            'd3869c541622e4433defbac6', 'b42675343df73f0998372fe4', '84ea2ca7aab780e433db209f')]
        for seed in (physics, video, bits):
            for field in ('metadata_sha256', 'paper_text_sha256', 'support_catalog_sha256', 'supersedes_rejected_fingerprint'):
                self.assertRegex(seed[field], r'^[0-9a-f]{64}$')
        self.assertIn('initial angular velocity', physics['draft']['body_paragraphs'][0])
        self.assertIn('accelerator energy per video', video['draft']['body_paragraphs'][1])
        self.assertIn('starts with full calculations', video['draft']['editorial_deck'])
        self.assertIn('probability estimates', bits['draft']['editorial_headline'])
