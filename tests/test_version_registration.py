from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from version_registration import register_versions


class RegistrationTests(unittest.TestCase):
    @patch("version_registration.time.sleep")
    def test_only_reset_batch_replayed(self, sleep):
        client = Mock()
        query = client.table.return_value.upsert
        query.return_value.execute.side_effect = [
            None, httpx.WriteError("Connection reset by peer"), None, None
        ]
        rows = [{"content_hash": str(i)} for i in range(201)]
        register_versions(client, rows)
        self.assertEqual([x.args[0] for x in query.call_args_list],
                         [rows[:100], rows[100:200], rows[100:200], rows[200:]])
        for call in query.call_args_list:
            self.assertEqual(call.kwargs, dict(on_conflict="content_hash", ignore_duplicates=True))
        sleep.assert_called_once_with(1)
        client.rpc.assert_not_called()

    @patch("version_registration.time.sleep")
    def test_persistent_and_permanent_failures_stop_publication(self, sleep):
        for error, count in [(httpx.ReadTimeout("timeout"), 3), (ValueError("invalid"), 1)]:
            client = Mock()
            execute = client.table.return_value.upsert.return_value.execute
            execute.side_effect = error
            with self.assertRaises(type(error)):
                register_versions(client, [{"content_hash": "abc"}])
            self.assertEqual(execute.call_count, count)
        self.assertEqual([x.args[0] for x in sleep.call_args_list], [1, 2])
