import sys
import unittest
from pathlib import Path
from unittest.mock import Mock
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from publication_status import active_publication_ids, deferred_verification


class PublicationStatus(unittest.TestCase):
    def run_record(self, name='Follow Observatory Editions', **kw):
        return dict(id=17, name=name, status='in_progress', head_branch='main', **kw)

    def test_mismatch_during_other_actual_build_is_explicitly_unverified(self):
        fetch=Mock(return_value=[{'name':'publish / build','status':'in_progress'}])
        report=deferred_verification(ValueError('425 expected;424 live'),[self.run_record()],fetch,99)
        self.assertEqual(report['publication_run_ids'],[17])
        self.assertEqual(report['status'],'deferred')
        self.assertFalse(report['verification_passed'])
        self.assertIn('425',report['observed_mismatch'])

    def test_completed_publication_does_not_defer_a_real_missing_article(self):
        run=self.run_record();run['status']='completed'
        fetch=Mock(side_effect=AssertionError('No job query needed'))
        self.assertIsNone(deferred_verification(ValueError('missing'),[run],fetch))
        fetch.assert_not_called()

    def test_check_only_wrapper_is_not_a_publisher(self):
        fetch=Mock(return_value=[{'name':'check','status':'in_progress'},
                                 {'name':'publish','status':'completed','conclusion':'skipped'}])
        self.assertIsNone(deferred_verification('missing',[self.run_record()],fetch))

    def test_foreign_branch_and_this_run_cannot_hide_a_mismatch(self):
        run=self.run_record();run['head_branch']='fix/test'
        fetch=Mock(side_effect=AssertionError('No job query needed'))
        self.assertEqual(active_publication_ids([run,self.run_record()],fetch,current_run_id=17),[])
        fetch.assert_not_called()

    def test_direct_production_publisher_is_detected(self):
        fetch=Mock(side_effect=AssertionError('Direct publisher needs no job query'))
        self.assertEqual(active_publication_ids([self.run_record('Build and Publish AIEO Brief')],fetch),[17])

    def test_unavailable_job_evidence_is_not_a_deferral(self):
        fetch=Mock(side_effect=ValueError('bad API response'))
        with self.assertRaises(ValueError):
            deferred_verification('missing',[self.run_record()],fetch)
