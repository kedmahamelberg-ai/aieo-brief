from datetime import datetime, timezone
from unittest.mock import Mock, patch
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from check_saved_news import newly_available, publication_busy, POLICY, government_recovery_due


class SavedNews(unittest.TestCase):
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
