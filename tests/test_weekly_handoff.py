import copy
import json
import sys
import unittest
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
from unittest.mock import patch
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'scripts'))
from brief_contract import validate_pair, relationship_fingerprint
from check_observatory_update import needs_update, expected_period, missing_news_summaries, needs_editorial_retry, needs_daily_refresh
from build_site import inputs
from source_chronology import public_directional_counts


class WeeklyHandoff(unittest.TestCase):
    def setUp(self):
        self.release = json.loads((ROOT/'data/preview/release.json').read_text())
        self.sym = json.loads((ROOT/'data/preview/symbiosis.json').read_text())
        self.published = {'release_id': self.release['release_id'],
            'source_release_sha256': self.release['content_sha256'],
            'source_relationship_sha256': relationship_fingerprint(self.sym),
            'directional_counts': validate_pair(self.release, self.sym),
            'story_count': len(self.release['evidence'])}

    def test_reviewed_box_directions_use_the_same_policy_as_published_articles(self):
        from check_observatory_update import expected_brief_counts
        self.published['stories'] = [dict(event_id=str(row['event_id']), kind='news',
            human_direction=row['axes']['human']['direction'], ai_direction=row['axes']['ai']['direction'],
            for_humans='A reviewed effect for people.', for_ai='A reviewed effect for AI.',
            box_effects={'human':'none', 'ai':'none'}) for row in self.sym['evidence']]
        expected = expected_brief_counts(self.release, self.sym, self.published)
        self.published['directional_counts'] = expected
        self.assertFalse(needs_update(self.release, self.sym, self.published))
        self.assertEqual(expected['human']['none'], len(self.release['evidence']))
        self.published['directional_counts']['human']['gain'] += 1
        self.assertTrue(needs_update(self.release, self.sym, self.published))

    def test_balanced_duplicate_or_missing_live_story_ids_require_update(self):
        self.published['stories'] = [dict(event_id=str(row['event_id'])) for row in self.sym['evidence']]
        self.published['stories'][1] = dict(self.published['stories'][0])
        self.assertTrue(needs_update(self.release, self.sym, self.published))

    def test_approved_direction_changes_do_not_repeat_generation(self):
        row = self.sym['evidence'][0]
        before = row['axes']['human']['direction']
        after = 'loss' if before != 'loss' else 'gain'
        approved = {'event:' + str(row['event_id']): {'human_direction': after}}
        self.published['directional_counts']['human'][before] -= 1
        self.published['directional_counts']['human'][after] += 1
        with patch('check_observatory_update.corrections', return_value=approved):
            self.assertFalse(needs_update(self.release, self.sym, self.published))
            self.published['directional_counts']['human'][after] += 1
            self.assertTrue(needs_update(self.release, self.sym, self.published))

    def test_new_approved_direction_requires_publication(self):
        row = self.sym['evidence'][0]
        before = row['axes']['ai']['direction']
        after = 'loss' if before != 'loss' else 'gain'
        approved = {'event:' + str(row['event_id']): {'ai_direction': after}}
        with patch('check_observatory_update.corrections', return_value=approved):
            self.assertTrue(needs_update(self.release, self.sym, self.published))

    def test_unpublished_old_source_correction_does_not_change_counts(self):
        event = self.release['evidence'][0]
        event['event_date'] = '2026-09-30'
        event['sources'] = [{'url': 'https://example.org/news/2023/old-story'}]
        self.published['story_count'] -= 1
        self.published['directional_counts'] = public_directional_counts(self.release, self.sym)
        approved = {'event:' + str(event['event_id']): {'human_direction': 'loss'}}
        with patch('check_observatory_update.corrections', return_value=approved):
            self.assertFalse(needs_update(self.release, self.sym, self.published))

    def test_monday_and_sunday_bounds(self):
        zone = ZoneInfo('Europe/Amsterdam')
        self.assertEqual(expected_period(datetime(2026,9,7,2,17,tzinfo=zone)), ('2026-08-31','2026-09-06'))
        self.assertEqual(expected_period(datetime(2026,9,6,12,tzinfo=zone)), ('2026-08-24','2026-08-30'))

    def test_sunday_collection_cutoff_matches_upstream_in_both_seasons(self):
        for stamp, expected in (
            ('2026-12-13T14:59:59+00:00', ('2026-11-30', '2026-12-06')),
            ('2026-12-13T15:00:00+00:00', ('2026-12-07', '2026-12-13')),
            ('2026-07-12T13:59:59+00:00', ('2026-06-29', '2026-07-05')),
            ('2026-07-12T14:00:00+00:00', ('2026-07-06', '2026-07-12')),
            ('2026-03-29T14:00:00+00:00', ('2026-03-23', '2026-03-29')),
            ('2026-10-25T15:00:00+00:00', ('2026-10-19', '2026-10-25')),
            ('2027-01-03T15:00:00+00:00', ('2026-12-28', '2027-01-03')),
            ('2026-12-14T00:00:00+01:00', ('2026-12-07', '2026-12-13')),
        ):
            with self.subTest(stamp=stamp):
                self.assertEqual(expected_period(datetime.fromisoformat(stamp)), expected)

    def test_same_release_does_not_repeat_heavy_work(self):
        self.assertFalse(needs_update(self.release, self.sym, self.published))
        self.sym['generated_at'] = '2099-01-01T12:00:00Z'
        self.assertFalse(needs_update(self.release, self.sym, self.published))

    def test_new_day_refreshes_calendar_without_rewriting_the_same_edition(self):
        now = datetime(2026, 11, 21, 8, tzinfo=ZoneInfo('UTC'))
        self.published['daily_selection'] = {'selection_date': '2026-11-20'}
        self.assertTrue(needs_daily_refresh(self.published, now))
        self.assertFalse(needs_update(self.release, self.sym, self.published))
        self.assertFalse(needs_editorial_retry(self.release, self.published, {}, now))
        self.published['daily_selection']['selection_date'] = '2026-11-21'
        self.assertFalse(needs_daily_refresh(self.published, now))

    def test_calendar_refresh_uses_amsterdam_midnight_and_summer_time(self):
        cases = [
            ('2026-11-20T22:59:00+00:00', '2026-11-20', False),
            ('2026-11-20T23:00:00+00:00', '2026-11-20', True),
            ('2026-07-20T22:00:00+00:00', '2026-07-20', True),
            ('2026-07-20T22:00:00+00:00', '2026-07-21', False),
        ]
        for timestamp, day, expected in cases:
            with self.subTest(timestamp=timestamp, day=day):
                self.assertEqual(needs_daily_refresh({'daily_selection': {'selection_date': day}},
                                 datetime.fromisoformat(timestamp)), expected)

    def test_missing_calendar_marker_requests_one_migration_refresh(self):
        now = datetime(2026, 11, 21, 8, tzinfo=ZoneInfo('UTC'))
        for value in (None, {}):
            self.assertTrue(needs_daily_refresh({'daily_selection': value}, now))

    def test_withheld_old_source_matches_public_counts_without_retry_loop(self):
        event = self.release['evidence'][0]
        event['event_date'] = '2026-09-30'
        event['sources'] = [{'url': 'https://example.org/news/2023/old-story'}]
        self.published['story_count'] = len(self.release['evidence']) - 1
        self.published['directional_counts'] = public_directional_counts(self.release, self.sym)
        self.assertFalse(needs_update(self.release, self.sym, self.published))
        self.published['stories'] = [{'event_id': event['event_id'],
                                      'evidence_complete': True, 'has_editorial': False}]
        self.assertEqual(missing_news_summaries(self.release, self.published), 0)

    def test_deferred_editorial_resumes_after_two_hours_and_rejections_retry_daily(self):
        event = self.release['evidence'][0]
        self.published['stories'] = [{'event_id': event['event_id'],
                                      'evidence_complete': True, 'has_editorial': False}]
        now = datetime(2026, 11, 1, 12, tzinfo=ZoneInfo('Europe/Amsterdam'))
        self.assertEqual(missing_news_summaries(self.release, self.published), 1)
        self.assertTrue(needs_editorial_retry(self.release, self.published, {}, now))
        status = {'release_id': self.release['release_id'], 'updated_at': '2026-11-01T08:00:00Z'}
        self.assertFalse(needs_editorial_retry(self.release, self.published, status, now))
        status['counts']={'selected':0,'deferred':0,'blocked_rejections':1}
        self.assertFalse(needs_editorial_retry(self.release, self.published, status, now))
        status['counts']={'deferred':39}
        self.assertTrue(needs_editorial_retry(self.release, self.published, status, now))
        status['updated_at']='2026-11-01T09:30:00Z'
        self.assertFalse(needs_editorial_retry(self.release, self.published, status, now))
        status['updated_at'] = '2026-10-31T08:00:00Z'
        self.assertTrue(needs_editorial_retry(self.release, self.published, status, now))
        status['updated_at'] = '2026-11-01T08:00:00Z'
        status['counts']={'needs_model':60,'needs_rebind':0,'selected':2,'deferred':0}
        self.assertTrue(needs_editorial_retry(self.release, self.published, status, now))
        self.published['stories'][0]['has_editorial'] = True
        self.assertFalse(needs_editorial_retry(self.release, self.published, status, now))
        self.published['stories'][0]['has_editorial'] = False
        self.published['stories'][0]['evidence_complete'] = False
        self.assertFalse(needs_editorial_retry(self.release, self.published, status, now))
        self.published['release_id'] = '2026-W00'
        self.assertEqual(missing_news_summaries(self.release, self.published), 0)

    def test_new_same_week_source_gets_first_editorial_pass(self):
        event = self.release['evidence'][0]
        self.published['stories'] = [{'event_id': event['event_id'],
                                      'evidence_complete': True, 'has_editorial': False}]
        now = datetime(2026, 12, 11, 14, tzinfo=ZoneInfo('Europe/Amsterdam'))
        assessed = len(self.release['evidence']) - 1
        status = {'release_id': self.release['release_id'],
                  'updated_at': '2026-12-11T12:50:00Z',
                  'counts': {'unchanged': 0, 'source_not_ready': 0,
                             'source_date_mismatch': 0, 'needs_model': assessed,
                             'needs_rebind': 0, 'selected': assessed,
                             'deferred': 0, 'blocked_rejections': 0}}
        self.assertTrue(needs_editorial_retry(self.release, self.published, status, now))
        status['counts']['needs_model'] += 1
        status['counts']['selected'] += 1
        status['counts']['blocked_rejections'] = 1
        self.assertFalse(needs_editorial_retry(self.release, self.published, status, now))

    def test_same_week_correction_is_picked_up(self):
        self.sym['evidence'][0]['axes']['human']['direction'] = 'loss' if self.sym['evidence'][0]['axes']['human']['direction']!='loss' else 'gain'
        self.assertTrue(needs_update(self.release, self.sym, self.published))

    def test_reviewed_writer_push_rechecks_candidates_without_daily_delay(self):
        event = self.release['evidence'][0]
        self.published['stories'] = [{'event_id': event['event_id'],
                                      'evidence_complete': True, 'has_editorial': False}]
        status = {'release_id': self.release['release_id'],
                  'updated_at': '2026-11-23T13:00:00Z',
                  'counts': {'selected': 0, 'deferred': 0, 'blocked_rejections': 1}}
        with patch.dict('os.environ', {'GITHUB_EVENT_NAME': 'schedule'}):
            self.assertFalse(needs_editorial_retry(self.release, self.published, status))
        with patch.dict('os.environ', {'GITHUB_EVENT_NAME': 'push'}):
            # A test process running in push CI must retain normal scheduling
            # semantics unless the application explicitly passes the trigger.
            self.assertFalse(needs_editorial_retry(self.release, self.published, status))
            self.assertTrue(needs_editorial_retry(self.release, self.published, status,
                                                 reviewed_writer_change=True))
            self.published['stories'][0]['has_editorial'] = True
            self.assertFalse(needs_editorial_retry(self.release, self.published, status,
                                                  reviewed_writer_change=True))

    def test_missing_or_different_published_week_requests_update(self):
        self.assertTrue(needs_update(self.release, self.sym, {}))
        self.published['release_id'] = '2026-W34'
        self.assertTrue(needs_update(self.release, self.sym, self.published))

    def test_mixed_weeks_and_missing_rows_are_blocked(self):
        bad = copy.deepcopy(self.sym); bad['release_id']='2026-W36'
        with self.assertRaises(ValueError): needs_update(self.release, bad, self.published)
        bad = copy.deepcopy(self.sym); bad['evidence'].pop()
        with self.assertRaises(ValueError): needs_update(self.release, bad, self.published)
        self.release['counts']['ai_relevant_event_records'] += 1
        with self.assertRaises(ValueError): needs_update(self.release, self.sym, self.published)

    def test_single_sided_evidence_is_allowed(self):
        self.sym['evidence'][0]['axes']['human']['direction']='gain'
        self.sym['evidence'][0]['axes']['ai']['direction']='unresolved'
        self.assertEqual(sum(validate_pair(self.release, self.sym)['human'].values()),len(self.release['evidence']))

    def test_temporary_deployment_mismatch_is_retried(self):
        from test_complete_content_import import example_export
        good=example_export();bad=copy.deepcopy(good);bad['relationship']['release_id']='2026-W34'
        with patch('build_site.fetch',side_effect=[bad,good]) as fetch, patch('build_site.time.sleep'):
            release, sym = inputs()
        self.assertEqual(release['release_id'], sym['release_id'])
        self.assertEqual(fetch.call_count,2)
        self.assertTrue(all(call.args[0].endswith('/data/brief/current.json') for call in fetch.call_args_list))
