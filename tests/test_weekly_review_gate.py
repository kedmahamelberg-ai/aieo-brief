import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import prepare_weekly_review
import weekly_review_gate


class WeeklyReviewGateTests(unittest.TestCase):
    def test_unapproved_week_with_pending_sections_only_saves_diagnostics(self):
        from contextlib import chdir
        m = prepare_weekly_review
        release = dict(release_id="2026-W50", period_start="2026-12-07", period_end="2026-12-13")
        pending = dict(release, editorial_status="pending", markets={"status": "pending"},
                       research={"status": "pending"})
        with tempfile.TemporaryDirectory() as folder, chdir(folder):
            output = Path(folder) / "outputs"
            with patch.multiple(m, ROOT=Path(folder), inputs=lambda: (release, {}),
                                dbmaps=lambda _: ({}, {}, {}), cards=lambda *_: [], papers=lambda: [],
                                apply_corrections=lambda *_: None,
                                prepare_weekly_overviews=lambda *a, **kw: (pending, []),
                                email_content=lambda *a, **kw: {"html": "pending"}), patch.dict(
                                    os.environ, {"GITHUB_OUTPUT": str(output), "EXPECTED_RELEASE_ID": "2026-W50"}):
                m.main()
            self.assertIn("ready=false", output.read_text())
            self.assertIn("needs_review=false", output.read_text())
            self.assertTrue(Path("weekly-review-draft.json").exists())

    def approved_root(self, root: Path, release_id: str = "2026-W46") -> None:
        path = root / "data/weekly-overviews/approved" / f"{release_id}.json"
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps({
            "release_id": release_id,
            "human_approved_at": "2026-11-16T15:39:42+00:00",
            "markets": {"status": "ready", "human_approved": True},
            "research": {"status": "ready", "human_approved": True},
        }), encoding="utf-8")

    def test_approved_current_week_skips_review_before_model_setup(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            self.approved_root(root)
            output = root / "github-output"
            with patch.object(weekly_review_gate, "ROOT", root), \
                 patch.object(weekly_review_gate, "current_release_id", return_value="2026-W46"), \
                 patch.dict(os.environ, {"GITHUB_OUTPUT": str(output), "REOPEN_APPROVED": "false"}):
                weekly_review_gate.main()
            self.assertIn("prepare=false", output.read_text())

            output.write_text("")
            with patch.object(prepare_weekly_review, "ROOT", root), \
                 patch.object(prepare_weekly_review, "inputs", return_value=({"release_id": "2026-W46"}, {})), \
                 patch.object(prepare_weekly_review, "dbmaps", side_effect=AssertionError("model setup reached")), \
                 patch.dict(os.environ, {"GITHUB_OUTPUT": str(output), "REOPEN_APPROVED": "false",
                                         "EXPECTED_RELEASE_ID": "2026-W46"}):
                prepare_weekly_review.main()
            self.assertIn("needs_review=false", output.read_text())
            self.assertIn("ready=false", output.read_text())

    def test_new_week_and_explicit_recheck_can_prepare(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            self.approved_root(root)
            output = root / "github-output"
            with patch.object(weekly_review_gate, "ROOT", root), \
                 patch.object(weekly_review_gate, "current_release_id", return_value="2026-W47"), \
                 patch.object(weekly_review_gate, "active_review_exists", return_value=False), \
                 patch.dict(os.environ, {"GITHUB_OUTPUT": str(output), "REOPEN_APPROVED": "false"}):
                weekly_review_gate.main()
            self.assertIn("prepare=true", output.read_text())

            output.write_text("")
            with patch.object(weekly_review_gate, "ROOT", root), \
                 patch.object(weekly_review_gate, "current_release_id", return_value="2026-W46"), \
                 patch.object(weekly_review_gate, "active_review_exists", return_value=False), \
                 patch.dict(os.environ, {"GITHUB_OUTPUT": str(output), "REOPEN_APPROVED": "true"}):
                weekly_review_gate.main()
            self.assertIn("prepare=true", output.read_text())

    def test_pending_review_blocks_only_its_own_week(self):
        def github_response(path, token):
            self.assertEqual(token, "test-token")
            if "status=waiting" in path:
                return {"total_count": 1, "workflow_runs": [{"id": 123, "status": "waiting"}]}
            if "/actions/runs/123/artifacts" in path:
                return {"total_count": 1, "artifacts": [{
                    "name": "weekly-review-2026-W47-123", "expired": False,
                }]}
            return {"total_count": 0, "workflow_runs": []}

        with patch.object(weekly_review_gate, "github_json", side_effect=github_response):
            self.assertTrue(weekly_review_gate.active_review_exists("2026-W47", "456", "test-token"))
            self.assertFalse(weekly_review_gate.active_review_exists("2026-W48", "456", "test-token"))
            self.assertFalse(weekly_review_gate.active_review_exists("2026-W47", "123", "test-token"))

        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / "github-output"
            with patch.object(weekly_review_gate, "ROOT", Path(folder)), \
                 patch.object(weekly_review_gate, "current_release_id", return_value="2026-W47"), \
                 patch.object(weekly_review_gate, "active_review_exists", return_value=True), \
                 patch.dict(os.environ, {"GITHUB_OUTPUT": str(output), "REOPEN_APPROVED": "false",
                                         "GITHUB_RUN_ID": "456", "GITHUB_TOKEN": "test-token"}):
                weekly_review_gate.main()
            self.assertIn("prepare=false", output.read_text())

    def test_incomplete_read_rechecks_for_waiting_owner_before_model_setup(self):
        replies = [{"total_count": 1, "workflow_runs": []},
                   {"total_count": 1, "workflow_runs": [{"id": 123, "status": "waiting"}]},
                   {"total_count": 1, "artifacts": [{"name": "weekly-review-2026-W50-123", "expired": False}]}]
        with patch.object(weekly_review_gate, "github_json", side_effect=replies), patch("time.sleep") as sleep:
            self.assertTrue(weekly_review_gate.active_review_exists("2026-W50", "456", "test-token"))
            sleep.assert_called_once_with(2)

    @patch("time.sleep", return_value=None)
    def test_incomplete_github_run_list_fails_closed(self, sleep):
        with patch.object(weekly_review_gate, "github_json", return_value={
                "total_count": 101, "workflow_runs": []}):
            with self.assertRaisesRegex(ValueError, "complete active weekly review list"):
                weekly_review_gate.active_review_exists("2026-W47", "456", "test-token")

    def test_invalid_approval_fails_closed(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            self.approved_root(root)
            path = root / "data/weekly-overviews/approved/2026-W46.json"
            value = json.loads(path.read_text())
            value["research"]["human_approved"] = False
            path.write_text(json.dumps(value))
            with self.assertRaisesRegex(ValueError, "Invalid owner approval"):
                weekly_review_gate.approved_for_release(root, "2026-W46")

    def test_feed_identity_must_match_release(self):
        class Response:
            def __enter__(self):
                return self

            def __exit__(self, *_):
                pass

            def read(self):
                return json.dumps({"release_id": "2026-W47", "release": {"release_id": "2026-W46"}}).encode()

        with patch.object(weekly_review_gate, "urlopen", return_value=Response()):
            with self.assertRaisesRegex(ValueError, "identity is invalid"):
                weekly_review_gate.current_release_id("https://observatory.example")


if __name__ == "__main__":
    unittest.main()
