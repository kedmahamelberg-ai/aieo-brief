import sys
import unittest
from pathlib import Path
from unittest.mock import patch, call
import json

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import retry_archive_push as archive


class ArchiveRace(unittest.TestCase):
    def test_only_clock_changes_are_safe(self):
        old = dict(last_checked_at="old", monitor_as_of="old", records={"id": "copy"})
        new = dict(old, last_checked_at="new")
        for changed in (old, dict(new, records={}), dict(new, policy="changed"), {}):
            self.assertFalse(archive.same_content(old, changed))
        with patch.object(archive, "git", side_effect=[
            "base", "", "tip", archive.GOV, "", json.dumps(old), json.dumps(new), "", ""
        ]) as git:
            archive.retry()
            self.assertEqual(git.call_args_list[-2:], [
                call("rebase", "tip"), call("push", "origin", "HEAD:main")])

    def test_other_writes_fail_closed(self):
        for changed in ("", "scripts/build.py", archive.GOV + "\ndata/archive/stories.json"):
            with patch.object(archive, "git", side_effect=["base", "", "tip", changed]):
                with self.assertRaises(SystemExit):
                    archive.retry()
