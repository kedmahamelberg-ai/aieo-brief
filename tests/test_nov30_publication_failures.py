import copy
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from english_publication import EnglishPublication, non_latin, needs_translation
from check_saved_news import newly_available, publication_busy
from government_brief_schedule import changed_live_feed


class PublicationFailures(unittest.TestCase):
    def test_hawaii_english_article_remains_readable_without_a_model(self):
        row = {'event_id': 'hawaii', 'key': 'event:hawaii', 'kind': 'news',
               'headline': 'Hawaiʻi lawmakers examine AI use in government and workforce development',
               'what_happened': 'Hawaiʻi lawmakers discussed artificial intelligence in public services.',
               'body_paragraphs': ['The briefing examined how Hawaiʻi can train workers to use artificial intelligence.'],
               'has_editorial': True}
        original = copy.deepcopy(row)
        with tempfile.TemporaryDirectory() as root:
            english = EnglishPublication(root, allow_model=False)
            with patch.object(english, 'translate', side_effect=AssertionError('No model call')):
                public = english.apply(row)
        self.assertEqual(public['english_status'], 'checked')
        self.assertTrue(public['has_editorial'])
        self.assertEqual(public['body_paragraphs'], row['body_paragraphs'])
        self.assertEqual(row, original)
        self.assertFalse(non_latin('Hawaiʻi and Oʼahu'))
        for text in ('Hawaiʻi 人工智能', 'исследование', 'الذكاء الاصطناعي'):
            self.assertTrue(non_latin(text))
            self.assertTrue(needs_translation(text))

    def test_held_translation_does_not_trigger_endless_rebuilds(self):
        row = {'event_id': 'held', 'kind': 'news', 'headline': '人工智能',
               'what_happened': 'An account.', 'body_paragraphs': ['A detail.'], 'has_editorial': True}
        with tempfile.TemporaryDirectory() as root:
            english = EnglishPublication(root, allow_model=False)
            displayed = english.apply(row)
            self.assertEqual(newly_available([displayed], {'stories': [displayed]}), [])
            self.assertEqual(newly_available([row], {'stories': [displayed]}), ['held'])

    def test_checkpoint_does_not_conflict_with_itself_or_another_publisher(self):
        own = {'id': 1, 'name': 'Publish Saved News Checkpoints', 'status': 'in_progress'}
        self.assertFalse(publication_busy([own], lambda url: [], '1'))
        self.assertTrue(publication_busy([own, {**own, 'id': 2}], lambda url: [], '1'))
        gov = {'id': 3, 'name': 'Update Brief Government AI Announcements', 'status': 'in_progress', 'jobs_url': 'jobs'}
        self.assertTrue(publication_busy([gov], lambda url: [{'name': 'publish / deploy', 'status': 'in_progress'}], '1'))
        self.assertFalse(publication_busy([gov], lambda url: [{'name': 'collect', 'status': 'in_progress'}], '1'))

    def test_temporary_feed_failure_retries_then_checks_the_actual_data(self):
        error = HTTPError('https://example.org', 503, 'Temporary', {}, None)
        data = {'as_of': '2026-11-30T07:00:00Z', 'items': []}
        with patch('government_brief_schedule.urlopen', side_effect=[error, io.BytesIO(json.dumps(data).encode())]) as request, patch('government_brief_schedule.sleep') as sleep:
            self.assertFalse(changed_live_feed({}))
            self.assertEqual(request.call_count, 2)
            sleep.assert_called_once_with(2)

    def test_persistent_failure_is_bounded_and_still_fails(self):
        error = HTTPError('https://example.org', 503, 'Temporary', {}, None)
        with patch('government_brief_schedule.urlopen', side_effect=error) as request, patch('government_brief_schedule.sleep') as sleep:
            with self.assertRaises(HTTPError): changed_live_feed({})
            self.assertEqual(request.call_count, 3)
            self.assertEqual(sleep.call_count, 2)

    def test_permanent_and_invalid_payload_errors_are_not_retried(self):
        for result in (HTTPError('https://example.org', 403, 'Forbidden', {}, None), io.BytesIO(b'not JSON')):
            with patch('government_brief_schedule.urlopen', side_effect=[result]) as request, patch('government_brief_schedule.sleep') as sleep:
                with self.assertRaises((HTTPError, ValueError)): changed_live_feed({})
                self.assertEqual(request.call_count, 1)
                sleep.assert_not_called()
