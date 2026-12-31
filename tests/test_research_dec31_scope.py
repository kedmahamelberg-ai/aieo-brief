import json
from pathlib import Path
import unittest

from editorial_engine import paper_scope_context


class ResearchDecemberScope(unittest.TestCase):
    def test_limit_feedback_keeps_verified_status(self):
        self.assertIn('early research paper', paper_scope_context({'research_label': 'Preprint'}))
        self.assertNotIn('preprint', paper_scope_context({'research_label': 'Journal'}))
        self.assertIn('checkpoints', paper_scope_context({}))

    def test_reviewed_claims(self):
        seeds = json.loads((Path(__file__).resolve().parents[1] /
                            'data/research/editorial-seeds.json').read_text())
        model = seeds['paper:7837c31ec30d408d70aed0fb']
        robot = seeds['paper:3761a6708afd6fecc9ecdef9']
        for seed in (model, robot):
            for field in ('metadata_sha256', 'paper_text_sha256', 'support_catalog_sha256',
                          'supersedes_rejected_fingerprint'):
                self.assertRegex(seed[field], r'^[0-9a-f]{64}$')
            self.assertIn('preprint, an early research paper', seed['draft']['limitation'])
        self.assertIn('different points during training', model['draft']['body_paragraphs'][0])
        self.assertNotIn('each model', model['draft']['body_paragraphs'][0])
        self.assertIn('one robot model and four tasks', robot['draft']['limitation'])
        self.assertIn('82.5%', robot['draft']['what_happened'])
