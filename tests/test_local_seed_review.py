import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from generate_editorial_stories import seed_review_allowed


class LocalSeedReview(unittest.TestCase):
    def test_cpu_verification_budget(self):
        import editorial_engine as engine
        from generate_editorial_stories import local_timeout_hold
        with patch.dict(os.environ, BRIEF_LOCAL_SEEDS_ONLY='1'), patch.object(engine.time, 'monotonic', return_value=100):
            with patch.object(engine.ai_runtime, 'uses_openai', return_value=False):
                self.assertEqual(engine.request_timeout('scope_review', None), 1200)
                self.assertEqual(engine.request_timeout('scope_review', 200), 90)
                self.assertEqual(engine.request_timeout('draft', None), 480)
            with patch.object(engine.ai_runtime, 'uses_openai', return_value=True):
                self.assertEqual(engine.request_timeout('scope_review', None), 480)
        retry = dict(local_seed_event='id', last_code='model_timeout')
        self.assertFalse(local_timeout_hold(retry))
        retry['local_review_budget_seconds'] = 1200
        self.assertTrue(local_timeout_hold(retry))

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

    def test_batch_filter_scoped_to_model_and_candidate_steps(self):
        workflow = (ROOT / '.github/workflows/generate-brief-editorial.yml').read_text()
        self.assertNotIn('BRIEF_LOCAL_SEEDS_ONLY:', workflow.split('    steps:', 1)[0])
        restricted = [s for s in workflow.split('      - ') if 'BRIEF_LOCAL_SEEDS_ONLY:' in s]
        self.assertEqual(len(restricted), 3)
        for step in restricted:
            self.assertTrue('generate_editorial_stories.py' in step or 'local-editorial-model' in step)
            self.assertNotIn('unittest', step)


    def test_tagged_handoff_owns_publication(self):
        workflows = ROOT / '.github/workflows'
        follow = (workflows / 'follow-observatory.yml').read_text()
        build = (workflows / 'build-brief-preview.yml').read_text()
        self.assertIn("run: python -m unittest discover -s tests -p 'test_local_seed_review.py'", follow)
        self.assertIn("inputs.saved_news_only == true ||", build)
        self.assertIn("!contains(github.event.head_commit.message, '[local-seed-review]')", build)
        self.assertIn("saved_news_only: " + "$" + "{{ github.event_name == 'push'", follow)
