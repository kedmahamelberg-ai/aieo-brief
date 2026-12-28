import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from social_scope import scope_errors, topic_scope_errors


class ScopeTests(unittest.TestCase):
    overview = 'The agency expects the portfolio to support over 9,900 jobs. One project could create 12 jobs.'

    def test_project_alone_cannot_replace_the_source(self):
        for fact in ['A recipient expects 12 new jobs.', 'AI will create 9,900 jobs.',
                     'The portfolio supports more than 9,900 jobs.']:
            self.assertTrue(topic_scope_errors(dict(brief_overview=self.overview, fact=fact)))
        self.assertFalse(scope_errors(self.overview, 'The agency expects the investment to support more than 9,900 jobs. It projects 12 new jobs for one recipient.'))
        self.assertFalse(scope_errors('A single firm is hiring.', 'A firm expects 12 new jobs.'))

    def test_high_impact_and_joint_gift(self):
        self.assertTrue(scope_errors('The board strongly recommends review. High-impact work requires revision.', 'Staff must review all translations.'))
        self.assertTrue(scope_errors('Donated 1,500 AI licenses and 100 robotics kits.', 'A separate donation of 100 robotics kits.'))
