import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import generate_editorial_stories as news


class NewsValidationRetryHoldTests(unittest.TestCase):
    def test_changed_validation_error_does_not_reopen_the_same_failed_input(self):
        eid = '1c7b5468-6f9b-449e-bbd5-470c904aa801'
        release = {'evidence': [{'event_id': eid, 'event_date': '2026-12-06'}],
                   'complete_content': False, 'content_sha256': 'edition', 'release_id': '2026-W49'}
        sym = {'evidence': [{'event_id': eid}]}
        source = {'source_number': 1, 'publisher': 'Publisher', 'headline': 'Article', 'evidence': 'Complete source text.'}
        for code in ['news_reading_level', 'news_box_effects', 'draft_field_missing']:
            state = {'same-input': {'attempts': 2, 'stage': 'generation', 'last_code': code}}
            with self.subTest(code=code), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                (root / 'data/editorial').mkdir(parents=True)
                (root / 'data/editorial/retry-state.json').write_text(json.dumps(state))
                with patch.object(news, 'ROOT', root), patch.object(news, 'corrections', return_value={}), \
                     patch.object(news, 'fixed_relationship', return_value={'axes': {'evidence_complete': True}}), \
                     patch.object(news, 'source_payload', return_value=[source]), \
                     patch.object(news, 'fingerprint', return_value='same-input'), \
                     patch.object(news, 'version_valid', return_value=False):
                    items, counts, retained = news.candidates(release, sym, ({}, {}, {}, {}))
                self.assertTrue(items[0]['blocked'])
                self.assertEqual(counts['blocked_rejections'], 1)
                client = Mock()
                self.assertEqual(news.recover_reviewed_feedback(items, retained, client), 0)
                client.table.assert_not_called()
                self.assertEqual(retained, state)
                self.assertEqual([item for item in items if not item.get('blocked')], [])


if __name__ == '__main__': unittest.main()
