import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import news_reading


class NewsScope(unittest.TestCase):
    def test_reviewed_evidence_and_scope(self):
        seeds = json.loads((ROOT / 'data/editorial/news-seeds.json').read_text())['seeds']
        hashes = {
            "982cdb0b-e943-4b6e-9027-4bc094ea9515": "1efe681e2bedc27b843c4f8e615ca6a0c9ffeb2bea7b672df98e36ddc1b00c58",
            "c4a40bb6-bedd-417d-b6db-6556d7dab780": "3da13ad3f0df01df30915995b0ba7c95da8e58dda4f5e808d52cb1f4f02267bc",
            "03914b49-2b1f-403d-802a-91e1228a6a45": "85060f9b455015470e3998c9dbda86653fd4d1db37805cf6e3302106386fd6ed",
            "350ef3c5-ea0e-40d7-b1ef-a02ee3a058d4": "d100175a62b65b4a71f8bfe163d1f9dbc53394f6877320dfe387e9c87b90520f",
            "c57c5f2f-52b0-4fed-ac81-b44d544efdc0": "39a23e5530e11aad9be28e59f1b35268c483f797c9d6d769ba018a182cdf6104",
            "7bc4e7a1-8568-4fcf-869c-bea7bbe52891": "1922a02a6161cfbc99a2d76b0a381851ef0dc4cc158f949c368b4d317e1dafaa",
            "e73b2557-73b8-494d-8f53-a914577e4c15": "a6095b346e3e056ae162f6d6b7c411b25dc0b17a9f1427c0d849698e76fac677",
            "035148b4-5dc5-45c7-a4fc-29538b820ae1": "43ab3b3bb3f423ca62efbaaae47072b98035ce3a22da2ad9cf7ed7c5584a0801",
            "b088509a-1fad-4fe0-a940-f907c9ae19ba": "8ff4bb9a6e46dd8ff8f2770f1ddf19e7e5897effbb83d47dce0944bd77012ce8"
        }
        for key, digest in hashes.items():
            with self.subTest(key=key):
                self.assertEqual(seeds[key]['evidence_sha256'], [digest])
                draft = seeds[key]['draft']
                self.assertFalse(news_reading.draft_style_problem(draft))
                self.assertFalse(news_reading.draft_punctuation_problem(draft))
                self.assertTrue(draft['body_paragraphs'])
                self.assertEqual({q['field'] for q in draft['support']},
                                 {'editorial_headline', 'what_happened', 'why_it_matters'})
                for field in ('for_ai', 'for_humans'):
                    self.assertTrue(draft[field])
                    self.assertLessEqual(len(draft[field].split()), 25)
        letter = seeds['035148b4-5dc5-45c7-a4fc-29538b820ae1']['draft']
        self.assertEqual(letter['claim_status'], 'opinion')
        self.assertIn('Ed Collard', letter['what_happened'])
        self.assertNotRegex(str(letter), r'Clint Eastwood|drinking|Reform UK')
        warning = seeds['03914b49-2b1f-403d-802a-91e1228a6a45']['draft']
        self.assertIn('could trigger', ' '.join(warning['body_paragraphs']))
