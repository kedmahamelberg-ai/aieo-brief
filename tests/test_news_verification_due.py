import sys
import unittest
from pathlib import Path
from unittest.mock import Mock
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from news_verification_due import verification_due


class NewsVerificationDue(unittest.TestCase):
    def test_independent_schedule_always_checks_coverage(self):
        fetch=Mock(side_effect=AssertionError('No API needed'))
        self.assertTrue(verification_due('schedule',{},fetch))
        fetch.assert_not_called()

    def test_noop_checkpoint_and_government_checks_do_not_repeat_verification(self):
        fetch=Mock(return_value=[{'name':'check','conclusion':'success'},
                                {'name':'publish','conclusion':'skipped'}])
        self.assertFalse(verification_due('workflow_run',{'workflow_run':{'id':123}},fetch))
        fetch.assert_called_once_with(123)

    def test_partial_writer_failure_with_successful_deployment_is_checked(self):
        fetch=Mock(return_value=[{'name':'editorial / update','conclusion':'failure'},
                                {'name':'publish / deploy','conclusion':'success'}])
        self.assertTrue(verification_due('workflow_run',{'workflow_run':{'id':123}},fetch))

    def test_failed_deployment_is_not_treated_as_new_live_data(self):
        fetch=Mock(return_value=[{'name':'deploy','conclusion':'failure'}])
        self.assertFalse(verification_due('workflow_run',{'workflow_run':{'id':123}},fetch))

    def test_government_deployment_does_not_repeat_unrelated_news_failure(self):
        fetch=Mock(side_effect=AssertionError('Government parity owns this publication'))
        event={'workflow_run':{'id':123,'name':'Update Brief Government AI Announcements'}}
        self.assertFalse(verification_due('workflow_run',event,fetch))
        fetch.assert_not_called()

    def test_actual_news_checkpoint_still_verifies_its_deployed_partial_progress(self):
        fetch=Mock(return_value=[{'name':'publish / deploy','conclusion':'success'}])
        event={'workflow_run':{'id':124,'name':'Publish Saved News Checkpoints'}}
        self.assertTrue(verification_due('workflow_run',event,fetch))
        fetch.assert_called_once_with(124)
