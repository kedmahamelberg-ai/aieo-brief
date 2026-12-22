import sys
import unittest
from pathlib import Path
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from collect_research import probe_held_papers
from generate_research_summaries import pending, public_record
from research_reading import ready_for_research_feed
from validate_public_site import validate_research_feed


class ResearchPublication(unittest.TestCase):
    def setUp(self):
        self.paper = dict(key='paper:abc', source='pnas', doi='10.1073/pnas.2625506123',
                          metadata_sha256='a'*64, pdf_url='https://pnas.org/doi/pdf/10.1073/pnas.2625506123')
        self.prior = dict(self.paper, has_editorial=False, full_text_status='pdf_unavailable',
                          full_text_retry_after='2099-01-01')
        self.complete = dict(self.paper, has_editorial=True, summary_basis='Summary of the paper',
                             evidence_scope='paper_text', paper_pages=10, full_text_status='read',
                             paper_text_sha256='b'*64, headline='Finding', deck='Context',
                             what_happened='Study', why_it_matters='Impact',
                             body_paragraphs=['Findings'], limitation='Scope')
        self.html = ('<div id="story-feed"><article data-story-card data-kind="research" '
                     'data-key="paper:abc" data-editorial-status="complete"></article></div>')

    def test_title_only_even_with_complete_card_status_is_rejected(self):
        validate_research_feed([self.complete], self.html)
        for row in (self.prior, dict(self.complete, body_paragraphs=['  ']),
                    dict(self.complete, paper_text_sha256=''), dict(self.complete, limitation=' '),
                    dict(self.complete, what_happened=''), dict(self.complete, evidence_scope='abstract')):
            self.assertFalse(ready_for_research_feed(row))
            with self.assertRaises(ValueError):
                validate_research_feed([row], self.html)
        with self.assertRaises(ValueError):
            validate_research_feed([], self.html)
        with self.assertRaises(ValueError):
            validate_research_feed([self.complete], self.html.replace('complete', 'source-only'))

    def test_newly_readable_paper_reopens_before_writer_without_releasing_unavailable_one(self):
        for status in ('pdf_unavailable', 'paper_identity_mismatch', 'read'):
            row = self.paper.copy()
            old = {row['key']:self.prior}
            reader = Mock(return_value={'status':status, 'text':'private'})
            counts = probe_held_papers([row], old, reader)
            reader.assert_called_once()
            self.assertEqual(counts['read'], int(status=='read'))
            self.assertEqual(pending({'papers':[row]}, old), [row] if status=='read' else [])
            self.assertNotIn('text', row)
            self.assertNotIn('full_text_probe', public_record(row))
            self.assertFalse(ready_for_research_feed(row))

    def test_existing_readings_and_changed_locators_do_not_need_a_hold_probe(self):
        reader = Mock()
        probe_held_papers([self.paper], {self.paper['key']:self.complete}, reader)
        probe_held_papers([dict(self.paper, pdf_url='https://pnas.org/new')], {self.paper['key']:self.prior}, reader)
        reader.assert_not_called()

    def test_journal_reviews_bind_full_text_and_metadata_without_expiring_with_feed(self):
        import json
        from research_reading import style_problem
        from editorial_corrections import apply_corrections, is_locked, PNAS_READINGS
        root = Path(__file__).resolve().parents[1]
        audit = json.loads((root / PNAS_READINGS).read_text())['research']
        self.assertEqual(len(audit), 2)
        current = {row['key']:row for row in json.loads((root/'data/research/public.json').read_text())['papers']}
        for review in audit:
            doi = review['after']['paper_doi']
            row = dict(key=review['key'], source='pnas', doi=doi, url='https://doi.org/'+doi,
                       original_headline=review['original_headline'], metadata_sha256=review['reviewed_metadata_sha256'])
            apply_corrections([row])
            self.assertTrue(is_locked(row['key']))
            self.assertTrue(ready_for_research_feed(row))
            self.assertFalse(style_problem(row))
            if row['key'] in current:
                saved = current[row['key']]
                self.assertTrue(ready_for_research_feed(saved))
                self.assertNotIn('full_text_retry_after', saved)
                for field, value in review['after'].items():
                    self.assertEqual(saved[field], value)
            for change in (dict(doi='10.1073/pnas.1'), dict(paper_sections=0),
                           dict(paper_source_url='https://www.pnas.org/doi/abs/'+doi),
                           dict(paper_text_sha256='0'*64), dict(original_headline='Changed'),
                           dict(arxiv_id='2508.04301v1'), dict(metadata_sha256='0'*64)):
                self.assertFalse(ready_for_research_feed(dict(row, **change)))
            with self.assertRaisesRegex(ValueError, 'source changed'):
                apply_corrections([dict(row, metadata_sha256='0'*64)])
