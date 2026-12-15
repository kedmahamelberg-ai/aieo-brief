import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from owner_news_exclusions import EXCLUDED_EVENT_IDS
from source_chronology import public_event_ids
from validate_public_site import validate_home_news_coverage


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

    def test_homepage_validator_accepts_only_explicit_owner_removal(self):
        excluded = next(iter(EXCLUDED_EVENT_IDS))
        story = {"event_id": "other", "key": "event:other", "has_editorial": True,
                 "what_happened": "A verified event", "body_paragraphs": ["Details"],
                 "path": "story/other/index.html"}
        html = ('<div id="story-feed"><article data-story-card data-kind="news" '
                'data-key="event:other" data-editorial-status="complete">'
                '<h2><a href="/story/other/">Other</a></h2></article></div>')
        payload = {"stories": [story], "complete_content": {
            "eligible_event_ids": [excluded, "other"]}}
        validate_home_news_coverage(payload, html)
        payload["complete_content"]["eligible_event_ids"].append("missing")
        with self.assertRaises(ValueError):
            validate_home_news_coverage(payload, html)


if __name__ == "__main__":
    unittest.main()
