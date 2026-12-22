from datetime import datetime, timezone
from unittest.mock import Mock, patch
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from check_saved_news import newly_available, publication_busy, POLICY, government_recovery_due


class SavedNews(unittest.TestCase):
    @patch('check_saved_news.time.sleep')
    def test_transient_live_checkpoint(self, sleep):
        from check_saved_news import live_checkpoint
        import requests
        for path in ('/data/current.json', '/governments-say/'):
            session = Mock()
            bad = Mock(status_code=503)
            good = Mock(status_code=200)
            session.get.side_effect = [bad, good]
            self.assertIs(live_checkpoint(session, path, 123), good)
            self.assertEqual(session.get.call_count, 2)
            self.assertEqual(session.get.call_args_list[0], session.get.call_args_list[1])
            bad.close.assert_called_once()
            good.raise_for_status.assert_called_once()
        for code, count in ((403, 1), (404, 1), (503, 3)):
            session = Mock()
            response = session.get.return_value
            response.status_code = code
            response.raise_for_status.side_effect = requests.HTTPError()
            with self.assertRaises(requests.HTTPError):
                live_checkpoint(session, '/data/current.json', 123)
            self.assertEqual(session.get.call_count, count)
        self.assertEqual(sleep.call_count, 4)

    @patch('check_saved_news.time.sleep')
    def test_gateway_errors_do_not_mask_access_denial(self, sleep):
        import requests
        from check_saved_news import live_checkpoint
        session = Mock()
        responses = [Mock(status_code=code) for code in (502, 504, 403)]
        responses[-1].raise_for_status.side_effect = requests.HTTPError('denied')
        session.get.side_effect = responses
        with self.assertRaisesRegex(requests.HTTPError, 'denied'):
            live_checkpoint(session, '/governments-say/', 123)
        self.assertEqual([c.args for c in sleep.call_args_list], [(1,), (2,)])
        self.assertEqual(session.get.call_count, 3)

    def test_exact_reviewed_boxes_only_and_no_replay(self):
        from check_saved_news import reviewed_box_updates, attempted_checkpoint
        old = dict(event_id='a', key='event:a', edition='w', has_editorial=True,
                   body_paragraphs=['text'], sources=[{'url':'original'}],
                   for_humans='old', for_ai='context')
        new = dict(old, for_humans='new')
        review = dict(key='event:a', source_urls=['original'],
                      before=dict(for_humans='old', for_ai='context'),
                      after=dict(for_humans='new', for_ai='context'))
        def due(row):
            return reviewed_box_updates([new], dict(release_id='w', stories=[row]), [review])
        self.assertEqual(due(old), ['a'])
        for row in [new, dict(old, for_ai='edited'), dict(old, edition='v'),
                    dict(old, sources=[]), dict(old, has_editorial=False)]:
            self.assertEqual(due(row), [])
        run = dict(head_sha='rev', name='Publish Saved News Checkpoints',
                   status='completed', jobs_url='jobs')
        self.assertTrue(attempted_checkpoint([run], lambda _: [dict(name='publish / build', conclusion='failure')], 'rev'))
        self.assertFalse(attempted_checkpoint([run], lambda _: [dict(name='publish', conclusion='skipped')], 'rev'))

    @patch('check_saved_news.changed_live_feed', return_value=False)
    def test_saved_import_survives_failed_publish(self, changed):
        session = Mock()
        session.get.return_value.text = ('<p id="government-sync" data-last-checked="2026-12-18T17:53:51Z" '
                                         'data-monitor-as-of="2026-12-18T17:50:17Z"></p>')
        now = datetime(2026, 12, 18, 20, 35, tzinfo=timezone.utc)
        state = dict(policy=POLICY, last_checked_at='2026-12-18T19:53:00Z',
                     monitor_as_of='2026-12-18T19:42:01Z', records={'ca': {}}, checked={'ca': 'hash'})
        def due(runs=(), **changes):
            return government_recovery_due(session, runs, lambda _: [{'name': 'publish / build',
                                            'conclusion': 'failure'}], {**state, **changes}, now)
        self.assertTrue(due())
        self.assertFalse(due(last_checked_at='2026-12-18T17:53:51Z'))
        self.assertFalse(due(last_checked_at='2026-12-18T20:33:00Z'))
        self.assertFalse(due(monitor_as_of='2026-12-18T16:00:00Z'))
        self.assertFalse(due([dict(name='Update Brief Government AI Announcements', status='queued')]))
        self.assertFalse(due([dict(name='Publish Saved News Checkpoints', status='completed',
                                   created_at='2026-12-18T20:15:00Z', jobs_url='jobs')]))
        changed.return_value = True
        self.assertFalse(due())
        session.get.return_value.text = 'missing sync'
        self.assertFalse(due())

    def test_only_new_finished_articles_trigger_publication(self):
        def row(eid, complete):
            return {'event_id': eid, 'has_editorial': complete,
                    'what_happened': 'Account' if complete else '',
                    'body_paragraphs': ['Checked detail'] if complete else []}
        self.assertEqual(newly_available([row('old', True), row('new', True), row('pending', False)],
                                        {'stories': [row('old', True), row('new', False)]}), ['new'])
        self.assertEqual(newly_available([row('old', True)], {'stories': [row('old', True)]}), [])

    def test_an_active_publisher_is_not_duplicated(self):
        self.assertTrue(publication_busy([{'name': 'Build and Publish AIEO Brief',
                                          'status': 'queued'}], lambda url: []))
        run = {'name': 'Follow Observatory Editions', 'status': 'in_progress', 'jobs_url': 'jobs'}
        self.assertFalse(publication_busy([run], lambda url: [{'name': 'editorial / update', 'status': 'in_progress'}]))
        self.assertTrue(publication_busy([run], lambda url: [{'name': 'publish / build', 'status': 'in_progress'}]))


if __name__ == '__main__':
    unittest.main()
