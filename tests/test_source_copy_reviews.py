import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from source_copy_reviews import PATH, apply_source_copy_reviews
import news_reading


class SourceCopyReviewTests(unittest.TestCase):
    def setUp(self):
        self.manifest = json.loads((ROOT / PATH).read_text())
        self.review = self.manifest['news'][0]
        r = self.review
        self.rows = [{'key': r['key'], 'event_id': r['key'].removeprefix('event:'),
                      'has_editorial': True, 'what_happened': r['before']['what_happened'],
                      'body_paragraphs': ['Preserve every accepted paragraph.'],
                      'sources': [{'url': url} for url in r['source_urls']],
                      'headline': 'Preserve the accepted headline'}]
        self.relationship = {'evidence': [{'event_id': self.rows[0]['event_id'],
            'evidence_basis_summary': {'source_fingerprints': copy.deepcopy(r['source_fingerprints'])}}]}

    def test_exact_source_review_changes_only_the_documented_attribution(self):
        before = copy.deepcopy(self.rows)
        apply_source_copy_reviews(self.rows, self.relationship, ROOT)
        expected = copy.deepcopy(before)
        expected[0].update(self.review['after'])
        self.assertEqual(self.rows, expected)
        self.assertIn('Backstage Communication', self.rows[0]['what_happened'])
        self.assertNotIn('by the author of FinanceX Magazine', self.rows[0]['what_happened'])
        self.assertEqual(apply_source_copy_reviews(self.rows, self.relationship, ROOT), expected)

    def test_changed_source_body_identity_or_accepted_text_is_not_overwritten(self):
        for kind in ['body', 'url', 'copy']:
            rows, relationship = copy.deepcopy(self.rows), copy.deepcopy(self.relationship)
            if kind == 'body': relationship['evidence'][0]['evidence_basis_summary']['source_fingerprints'] = {'different': '0' * 64}
            elif kind == 'url': rows[0]['sources'][0]['url'] = 'https://example.com/new-source'
            else: rows[0]['what_happened'] = 'A later source-checked version.'
            before = copy.deepcopy(rows)
            self.assertEqual(apply_source_copy_reviews(rows, relationship, ROOT), before)

    def test_signed_corrections_and_unfinished_articles_remain_untouched(self):
        before = copy.deepcopy(self.rows)
        self.assertEqual(apply_source_copy_reviews(self.rows, self.relationship, ROOT, protected={self.review['key']}), before)
        self.rows[0]['human_reviewed'] = True
        before = copy.deepcopy(self.rows)
        self.assertEqual(apply_source_copy_reviews(self.rows, self.relationship, ROOT), before)
        self.rows[0].pop('human_reviewed')
        self.rows[0]['has_editorial'] = False
        self.rows[0]['what_happened'] = ''
        before = copy.deepcopy(self.rows)
        self.assertEqual(apply_source_copy_reviews(self.rows, self.relationship, ROOT), before)

    def test_reader_contract_distinguishes_publisher_writer_and_research_participants(self):
        self.assertIn('Keep the publisher, the writer and the study organizers distinct', news_reading.INSTRUCTIONS)
        self.assertIn('Do not invent an affiliation', news_reading.INSTRUCTIONS)


if __name__ == '__main__': unittest.main()
