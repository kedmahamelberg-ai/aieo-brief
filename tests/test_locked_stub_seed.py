import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from generate_editorial_stories import reviewed_first_article_seed

class LockedStubSeedTests(unittest.TestCase):
    def test_exact_seed_can_complete_stub_but_never_replace_existing_article(self):
        seed={"complete_locked_stub":True,"evidence_sha256":["a"*64]}
        sources=[{"quality":{"body_sha256":"a"*64}}]
        self.assertTrue(reviewed_first_article_seed(seed,None,sources))
        self.assertFalse(reviewed_first_article_seed(seed,{"publication_status":"published"},sources))
        self.assertFalse(reviewed_first_article_seed(seed,None,[{"quality":{"body_sha256":"b"*64}}]))
        self.assertFalse(reviewed_first_article_seed(seed,None,[]))
        self.assertFalse(reviewed_first_article_seed({"evidence_sha256":["a"*64]},None,sources))
