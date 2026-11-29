import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from verify_successor_build import successor


class SupersededPublication(unittest.TestCase):
    def test_only_active_replacement_for_exact_main_revision_can_take_over(self):
        active = dict(id=18, head_sha="next", head_branch="main", event="workflow_run", status="pending")
        for change in ({"head_sha": "old"}, {"head_branch": "topic"}, {"status": "completed"},
                       {"id": 14}, {"event": "pull_request"}):
            self.assertIsNone(successor([{**active, **change}], 14, "next"))
        self.assertEqual(successor([active], 14, "next"), active)
