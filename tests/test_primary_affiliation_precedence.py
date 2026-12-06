import copy
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from research_affiliations import enrich_affiliations, prefer_primary_affiliations
from generate_research_summaries import unchanged_record


class PrimaryAffiliationPrecedence(unittest.TestCase):
    def setUp(self):
        self.prior = {
            'key': 'paper:precedence-example', 'arxiv_id': '2612.06311v1',
            'pdf_url': 'https://arxiv.org/pdf/2612.06311v1',
            'institutions': ['University of Maryland', 'Meta'],
            'affiliation_source_url': 'https://arxiv.org/pdf/2612.06311v1',
            'full_text_status': 'read', 'paper_text_sha256': 'a' * 64,
            'source_verified_at': datetime.now(timezone.utc).isoformat(),
            'has_editorial': True, 'evidence_scope': 'paper_text',
            'body_paragraphs': ['The published source-grounded article.'],
        }
        self.discovery = {
            'key': self.prior['key'], 'arxiv_id': self.prior['arxiv_id'],
            'pdf_url': self.prior['pdf_url'], 'institutions': ['University of Maryland'],
            'authors': ['Example Author'],
            'affiliation_source_url': 'https://openalex.org/example',
            'evidence_scope': 'abstract', 'source_verified_at': self.prior['source_verified_at'],
        }

    def test_collection_refresh_and_unchanged_merge_keep_primary_byline(self):
        before = copy.deepcopy(self.discovery)
        discovery = prefer_primary_affiliations(self.prior, self.discovery)
        self.assertEqual(self.discovery, before)
        self.assertNotIn('full_text_status', discovery)
        self.assertNotIn('body_paragraphs', discovery)
        with patch('research_affiliations._lookup') as index, \
                patch('research_affiliations._verify_source', return_value=True):
            status = enrich_affiliations([discovery], refresh_days=0)
        # Source verification may be refreshed, but an index cannot replace
        # the same immutable manuscript's complete primary author block.
        index.assert_not_called()
        self.assertEqual(status[0]['status'], 'primary_paper')
        result = unchanged_record(self.prior, discovery)
        self.assertEqual(result['institutions'], self.prior['institutions'])
        self.assertEqual(result['affiliation_source_url'], self.prior['affiliation_source_url'])
        self.assertEqual(result['body_paragraphs'], self.prior['body_paragraphs'])
        self.assertEqual(result['evidence_scope'], 'paper_text')

    def test_direct_unchanged_merge_also_protects_partial_nonempty_match(self):
        result = unchanged_record(self.prior, self.discovery)
        self.assertEqual(result['institutions'], self.prior['institutions'])

    def test_changed_version_pdf_or_manuscript_must_not_inherit_byline(self):
        for field, value in [('arxiv_id', '2612.06311v2'),
                             ('pdf_url', 'https://arxiv.org/pdf/2612.06311v2'),
                             ('paper_text_sha256', 'b' * 64)]:
            incoming = {**self.discovery, field: value}
            self.assertEqual(prefer_primary_affiliations(self.prior, incoming), incoming)

    def test_source_url_without_reading_evidence_does_not_freeze_metadata(self):
        prior = {**self.prior, 'full_text_status': 'unavailable'}
        self.assertEqual(prefer_primary_affiliations(prior, self.discovery), self.discovery)

    def test_new_primary_reading_can_correct_previous_byline(self):
        incoming = {**self.prior, 'institutions': ['A source-supported correction']}
        self.assertEqual(prefer_primary_affiliations(self.prior, incoming), incoming)

    def test_explicit_version_bound_review_wins_over_prior_primary_names(self):
        prior = {**self.prior, 'key': 'paper:86be8f88ba1af8045bab2462',
                 'institutions': ['University of Maryland']}
        incoming = {**self.discovery, 'key': prior['key']}
        result = unchanged_record(prior, incoming)
        self.assertEqual(result['institutions'], ['University of Maryland', 'Meta'])
        incoming['arxiv_id'] = '2612.06311v2'
        incoming['pdf_url'] = 'https://arxiv.org/pdf/2612.06311v2'
        self.assertEqual(prefer_primary_affiliations(prior, incoming), incoming)


if __name__ == '__main__':
    unittest.main()
