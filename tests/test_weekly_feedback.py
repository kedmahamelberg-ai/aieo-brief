import copy
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import weekly_feedback as wf


class FeedbackTests(unittest.TestCase):
    def setUp(self):
        self.run = {"path": ".github/workflows/prepare-weekly-review.yml",
                    "head_branch": "main", "head_repository": {"full_name": wf.REPOSITORY},
                    "run_attempt": 1, "conclusion": "failure"}
        self.vote = {"state": "rejected", "user": {"id": wf.OWNER_ID, "login": wf.OWNER_LOGIN},
                     "environments": [{"name": "weekly-editorial"}],
                     "comment": "Where are the rhetorical questions? One for news and one for research."}

    def check(self):
        jobs = {"jobs": [{"name": k, "conclusion": v} for k, v in
                         [("email", "success"), ("approve", "failure"), ("publish", "skipped")]]}
        files = {"artifacts": [{"name": "weekly-review-2026-W52-123", "expired": False}]}
        with patch.object(wf, "api", side_effect=[self.run, [self.vote], jobs, files]):
            return wf.feedback("123")

    def test_owner_rejection_is_matched_to_this_artifact(self):
        self.assertEqual(self.check(), ("2026-W52", self.vote["comment"]))
        self.vote["user"]["id"] = 55
        self.assertIsNone(self.check())

    def test_no_retry_for_unrelated_failures_cancellations_or_reruns(self):
        for change in ({"state": "approved"}, {"comment": ""}, {"comment": "hold this week"},
                       {"environments": [{"name": "social"}]}):
            with patch.dict(self.vote, change):
                self.assertIsNone(self.check())
        for change in ({"head_branch": "other"}, {"run_attempt": 2},
                       {"path": ".github/workflows/weekly-owner-feedback.yml"}):
            with patch.dict(self.run, change):
                self.assertIsNone(self.check())

    def test_never_revise_a_revision_or_another_week(self):
        with patch.object(wf, "feedback", return_value=("2026-W52", "Add questions")):
            with self.assertRaisesRegex(ValueError, "No matching"):
                wf.checked_parent("123", "2026-W53", None)
            with patch.object(Path, "read_text", return_value=json.dumps({
                    "release_id": "2026-W52", "revision_of": "122"})):
                with self.assertRaisesRegex(ValueError, "previously revised"):
                    wf.checked_parent("123", "2026-W52", Path("unused"))
