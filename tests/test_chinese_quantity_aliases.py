import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from editorial_engine import source_numeric_aliases, draft_numeric_values


class ChineseQuantityAliases(unittest.TestCase):
    def test_reported_wuxi_count_matches_english_quantity(self):
        source = '已集聚近百家人工智能核心企业，并设立30亿元人工智能产业基金'
        allowed = source_numeric_aliases(source)
        self.assertTrue(draft_numeric_values('nearly 100 AI companies and a 3 billion yuan fund') <= allowed)
        self.assertFalse(draft_numeric_values('nearly 1000 AI companies') <= allowed)

    def test_reported_shenzhen_amount_matches_english_quantity(self):
        allowed = source_numeric_aliases('与企业组建10个单体超千万元的创新联合体')
        self.assertIn('10000000', allowed)
        self.assertIn('10,000,000', allowed)
        self.assertNotIn('1000000', allowed)

    def test_chinese_idioms_and_unqualified_text_do_not_authorize_numbers(self):
        for text in ('千万不能误报金额', '百科知识', '千万元', '近百年', '百家争鸣'):
            with self.subTest(text=text):
                self.assertEqual(source_numeric_aliases(text), set())
