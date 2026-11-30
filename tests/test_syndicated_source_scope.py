import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from source_evidence_quality import assess_body
from generate_editorial_stories import source_payload

DIGEST = ('The story in brief\nA short second-hand account of another publication. '
          'What this means for your career\nTraining advice and course promotion. '
          'Original reporting:\nAn external publisher.')


class SyndicatedScope(unittest.TestCase):
    def test_digest_cannot_become_full_evidence_by_a_stale_database_label(self):
        for text in (DIGEST, DIGEST.upper().replace(' ', '\n')):
            result = assess_body({'body_text': text, 'content_basis': 'full_source'})
            self.assertFalse(result['usable_complete_body'])
            self.assertIn('syndicated_summary_only', result['flags'])
        rows = [{'article_id': 'digest', 'evidence_basis': 'full_source',
                 'evidence_text': DIGEST, 'is_canonical_source': True}]
        self.assertEqual(source_payload(rows), [])

    def test_original_reporting_label_alone_does_not_reject_an_article(self):
        text = 'Original reporting: a detailed account of a public meeting and the proposals discussed by its participants. ' * 3
        self.assertTrue(assess_body({'body_text': text, 'content_basis': 'full_source'})['usable_complete_body'])
