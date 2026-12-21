import hashlib
import sys
from pathlib import Path
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import research_reading as reader
from generate_research_summaries import waiting_for_full_text


class PinnedPmcPdf(unittest.TestCase):
    def setUp(self):
        self.doi = '10.1073/pnas.2638566123'
        self.url = reader.PNAS_PMC_PDFS[self.doi][0]
        self.paper = dict(source='pnas', doi=self.doi, original_headline='Correction',
                          metadata_sha256='a' * 64, pdf_url='https://pnas.org/doi/pdf/' + self.doi)

    def test_exact_identity_only(self):
        self.assertFalse(reader.allowed_pdf(self.url))
        for change in (dict(doi='10.1073/pnas.2623763123'), dict(source='other'), dict(arxiv_id='2511.02647')):
            paper = {**self.paper, **change, 'pdf_url': self.url}
            self.assertIsNone(reader.pmc_pdf_pin(paper))
            with patch.object(reader, 'read_arxiv_html', return_value={'status': 'html_unavailable'}), \
                    patch.object(reader.requests, 'get') as get:
                expected = 'html_unavailable' if paper.get('arxiv_id') else 'no_supported_pdf'
                self.assertEqual(reader.read_pdf(paper)['status'], expected)
                get.assert_not_called()

    def test_only_a_changed_locator_reopens_a_hold(self):
        held = dict(self.paper, full_text_status='pdf_unavailable', full_text_retry_after='2099-12-31')
        new = reader.with_pmc_pdf(self.paper)
        self.assertTrue(waiting_for_full_text(self.paper, held))
        self.assertFalse(waiting_for_full_text(new, held))
        self.assertTrue(waiting_for_full_text(new, reader.with_pmc_pdf(held)))

    @patch('research_reading.extract_paper')
    @patch('research_reading.requests.get')
    def test_no_redirect_or_changed_bytes(self, get, extract):
        response = get.return_value.__enter__.return_value
        response.is_redirect = True
        self.assertEqual(reader.read_paper(self.paper)['status'], 'unsupported_pdf_redirect')
        self.assertEqual(get.call_count, 1)
        self.assertFalse(get.call_args.kwargs['allow_redirects'])
        response.is_redirect = False
        response.iter_content.return_value = [b'changed']
        self.assertEqual(reader.read_paper(self.paper)['status'], 'paper_identity_mismatch')
        extract.assert_not_called()

    @patch('research_reading.extract_paper')
    @patch('research_reading.requests.get')
    def test_digest_title_and_first_page_doi(self, get, extract):
        response = get.return_value.__enter__.return_value
        response.is_redirect = False
        response.iter_content.return_value = [b'paper']
        with patch.dict(reader.PNAS_PMC_PDFS, {self.doi: (self.url, hashlib.sha256(b'paper').hexdigest())}):
            extract.return_value = {'text': '[PDF page 2]' + self.doi}
            self.assertEqual(reader.read_paper(self.paper)['status'], 'paper_identity_mismatch')
            extract.return_value = {'text': self.doi}
            result = reader.read_paper(self.paper)
            extract.assert_called_with(b'paper', self.paper['original_headline'])
            self.assertEqual((result['status'], result['url'], result['format']), ('read', self.url, 'pdf'))
