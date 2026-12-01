import copy
import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from build_site import retain_withheld_news

class HeldNewsRoutes(unittest.TestCase):
    def test_removed_current_item_keeps_path_without_unsupported_prose(self):
        old=[{"key":"event:held","kind":"news","edition":"2026-W48","path":"story/old-address/index.html","slug":"old-address","sources":[{"url":"https://example.org/source"}],"has_editorial":True,"body_paragraphs":["Old unchecked account"],"what_happened":"Old claim","for_ai":"Old benefit"}]
        before=copy.deepcopy(old)
        kept=retain_withheld_news(old,set(),"2026-W48")["event:held"]
        self.assertEqual(old,before)
        self.assertEqual(kept["path"],old[0]["path"])
        self.assertEqual(kept["sources"],old[0]["sources"])
        self.assertTrue(kept["withdrawn"])
        self.assertFalse(kept["has_editorial"])
        self.assertEqual(kept["body_paragraphs"],[])
        self.assertEqual(kept["for_ai"],"")
    def test_current_and_past_articles_are_preserved(self):
        old=[{"key":"event:current","kind":"news","edition":"2026-W48","body_paragraphs":["Checked"]},{"key":"event:past","kind":"news","edition":"2026-W47","body_paragraphs":["Past"]}]
        self.assertEqual(list(retain_withheld_news(old,{"event:current"},"2026-W48").values()),old)

if __name__=="__main__":unittest.main()
