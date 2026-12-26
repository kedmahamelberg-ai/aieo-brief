import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from research_reading import checked_pdf_unicode


class PdfUnicodeTests(unittest.TestCase):
    digest = '8f2a10e32e39cb53c369fd96137c1d2a2c78d05879715ddcc5839f556e8a44b7'
    label = 'Credit Assignment\n\ud8351 \ud8351\n\ud8352 \ud8352\n\ud8353 \ud8353\nTwo-Stage Curriculum'

    def test_exact_figure_and_original_only(self):
        pages = ['text'] * 45
        pages[1] = self.label
        checked_pdf_unicode(pages, self.digest)
        self.assertIn('τ1 A1\nτ2 A2\nτ3 A3', pages[1])
        checked_pdf_unicode(pages, self.digest)
        for digest, figure in [('changed', self.label), (self.digest, self.label[:-1]),
                               (self.digest, self.label + '\ud835')]:
            with self.assertRaisesRegex(ValueError, 'pdf_invalid_unicode'):
                checked_pdf_unicode(['text', figure] + ['text'] * 43, digest)
