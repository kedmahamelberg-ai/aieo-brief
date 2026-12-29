import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from generate_editorial_stories import seed_review_allowed


class LocalSeedReview(unittest.TestCase):
    def test_isolate_verified_seeds(self):
        seed = dict(local_review_only=True)
        event = dict(draft_seed={'editorial_headline': 'Test'})
        with patch.dict(os.environ, BRIEF_LOCAL_SEEDS_ONLY='0'):
            self.assertFalse(seed_review_allowed(seed, event))
            self.assertTrue(seed_review_allowed({}, {}))
        with patch.dict(os.environ, BRIEF_LOCAL_SEEDS_ONLY='1', AIEO_AI_PROVIDER='local'), patch('ai_runtime.uses_openai', return_value=False):
            self.assertFalse(seed_review_allowed(seed, {}))
            self.assertFalse(seed_review_allowed({}, event))
            self.assertTrue(seed_review_allowed(seed, event))
        with patch.dict(os.environ, BRIEF_LOCAL_SEEDS_ONLY='1', AIEO_AI_PROVIDER='openai'), patch('ai_runtime.uses_openai', return_value=True):
            with self.assertRaises(ValueError):
                seed_review_allowed(seed, event)
