import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import news_reading


class TranslatedNews(unittest.TestCase):
    def test_source_bound_readable_copy(self):
        seeds = json.loads((ROOT / 'data/editorial/news-seeds.json').read_text())['seeds']
        reviewed = {
            "17e9f5ac-d631-44ab-a697-6a993cb06402": [
                "e0e1c210008fde939c9d5431531e55e5ae46e07b9b5c04760ece57c1e64bcc1b"
            ],
            "e0fcf340-fb80-4fb6-b87c-3579d0f67ad4": [
                "27b575bcca1f60a0763d8b3beaead657fea9b4299ad2b0186271f28960b84ba0"
            ],
            "1b2fd922-1334-4cf4-accf-bf91fb694b31": [
                "f6a21fd15e2d52cc591c0335396084896306f4e05e21b974173f5308c124cbad"
            ],
            "7e667322-d919-487e-afee-a4e21886a26a": [
                "fdafe924619e6709e1ad8cc0f199d206950ca7f57ca7da003b79e0c8199e6cc5"
            ]
        }
        for key, hashes in reviewed.items():
            with self.subTest(event=key):
                self.assertEqual(seeds[key]['evidence_sha256'], hashes)
                draft = seeds[key]['draft']
                self.assertTrue(all(draft['body_paragraphs']))
                self.assertFalse(news_reading.draft_style_problem(draft))
                self.assertFalse(news_reading.draft_punctuation_problem(draft))
                for field in ('for_humans', 'for_ai'):
                    # The Chengdu report lists discussion topics without reporting
                    # effects. The normal source check requires unclaimed effects.
                    if key == 'e0fcf340-fb80-4fb6-b87c-3579d0f67ad4':
                        self.assertEqual(draft[field], '')
                        self.assertIn('100 experts', draft['what_happened'])
                        self.assertIn('nine forums', ' '.join(draft['body_paragraphs']))
                    else:
                        self.assertTrue(draft[field])
                    self.assertLessEqual(len(draft[field].split()), 25)
                self.assertEqual({q['field'] for q in draft['support']},
                                 {'editorial_headline', 'what_happened', 'why_it_matters'})
        tests = seeds['1b2fd922-1334-4cf4-accf-bf91fb694b31']['draft']
        self.assertIn('models it tested', tests['what_happened'])
        self.assertNotIn('2030', str(tests))
