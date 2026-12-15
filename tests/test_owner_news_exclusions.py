import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from owner_news_exclusions import EXCLUDED_EVENT_IDS
from source_chronology import public_event_ids


class OwnerNewsExclusionsTests(unittest.TestCase):
    def test_removed_story_is_excluded_but_other_news_remains(self):
        excluded = next(iter(EXCLUDED_EVENT_IDS))
        release = {"evidence": [
            {"event_id": excluded, "event_date": "2026-12-10", "sources": []},
            {"event_id": "unrelated-story", "event_date": "2026-12-10", "sources": []},
        ]}
        self.assertEqual(public_event_ids(release), {"unrelated-story"})
        self.assertEqual(public_event_ids(release, include_owner_excluded=True),
                         {excluded, "unrelated-story"})


if __name__ == "__main__":
    unittest.main()
