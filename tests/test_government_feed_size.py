import io
import sys
import unittest
from pathlib import Path
from unittest.mock import patch, Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import government_brief_schedule as schedule
import verify_live_government_coverage as coverage


class GovernmentFeedSize(unittest.TestCase):
    def test_december_rollover_and_limit(self):
        self.assertEqual(schedule.MAX_SNAPSHOT_BYTES, coverage.MAX_SNAPSHOT_BYTES)
        self.assertGreaterEqual(schedule.MAX_SNAPSHOT_BYTES, 25_014_125)
        for payload in (b'{}', b'{} '):
            session = Mock()
            session.get.return_value.content = payload
            with patch.object(schedule, 'urlopen', return_value=io.BytesIO(payload)), patch.object(schedule, 'MAX_SNAPSHOT_BYTES', 2):
                if len(payload) == 2:
                    self.assertEqual(schedule.read_live_feed(), {})
                    coverage.get(session, coverage.FEED, max_bytes=2)
                else:
                    with self.assertRaisesRegex(ValueError, 'exceeds'):
                        schedule.read_live_feed()
                    with self.assertRaisesRegex(ValueError, 'exceeds'):
                        coverage.get(session, coverage.FEED, max_bytes=2)
