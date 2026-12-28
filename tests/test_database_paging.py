import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from brief_database import paged


class StablePages(unittest.TestCase):
    def test_partial_pages_and_concurrent_writes(self):
        for table, key in (("brief_story_versions", "story_version_id"),
                           ("brief_stories", "story_id"),
                           ("brief_event_evidence_readiness", "event_id")):
            with self.subTest(table=table):
                client = Mock()
                ids = ["d", "b", "c", "a"]
                queries = []
                def request(name):
                    self.assertEqual(name, table)
                    q = Mock()
                    queries.append(q)
                    q.select.return_value = q.order.return_value = q.limit.return_value = q.gt.return_value = q
                    def execute():
                        q.order.assert_called_once_with(key)
                        q.limit.assert_called_once_with(500)
                        after = q.gt.call_args.args[1] if q.gt.called else ""
                        result = sorted(v for v in ids if v > after)[:2]
                        if len(queries) == 1:
                            ids.remove("a")
                            ids.reverse()
                            ids.append("e")
                        return SimpleNamespace(data=[{key: v} for v in result])
                    q.execute.side_effect = execute
                    return q
                client.table.side_effect = request
                self.assertEqual([x[key] for x in paged(client, table, key)], list("abcde"))
                queries[0].gt.assert_not_called()
                for q, cursor in zip(queries[1:], "bde"):
                    q.gt.assert_called_once_with(key, cursor)
                self.assertEqual(len(queries), 4)

    def test_stalled_cursor_stops_publication(self):
        client = Mock()
        q = client.table.return_value
        q.select.return_value = q.order.return_value = q.limit.return_value = q.gt.return_value = q
        q.execute.return_value.data = [{"story_id": "same"}]
        with self.assertRaisesRegex(ValueError, "did not advance"):
            list(paged(client, "brief_stories", "story_id"))
