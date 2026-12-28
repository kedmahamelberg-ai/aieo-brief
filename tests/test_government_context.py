import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import government_briefs as gov


class GovernmentScopeTests(unittest.TestCase):
    def test_exact_input_only_and_no_new_eligibility(self):
        item = dict(id='sample', country='Canada', country_code='CA',
                    published_date='2026-12-23', url='https://example.org/a',
                    ai_announcement=dict(status='included', headline='AI example',
                                         summary='One project', evidence_quote='AI project'))
        sha = gov.fingerprint(item)
        review = dict(input_fingerprint=sha, source_url=item['url'],
                      headline='Overall programme and AI example', summary='Reviewed scope',
                      body_paragraphs=['Wider scope', 'Smaller example'])
        with patch.dict(gov.CONTEXT, {'sample': review}):
            self.assertEqual(gov.monitor_record(item, sha)['summary'], 'Reviewed scope')
            self.assertEqual(gov.monitor_record(item, sha)['body_paragraphs'],
                             review['body_paragraphs'])
            for change in (dict(url='https://example.org/b'), dict(source_revision_pending=True),
                           dict(ai_announcement={**item['ai_announcement'], 'evidence_quote':'Changed AI project'})):
                changed = dict(item, **change)
                self.assertEqual(gov.monitor_record(changed, sha)['summary'], 'One project')
                self.assertEqual(gov.monitor_record(changed, sha)['body_paragraphs'], [])
            snap = dict(items=[item], as_of='2026-12-24')
            state = gov.refresh(snap, {})
            state['records']['sample']['body_paragraphs'] = []
            refreshed = gov.refresh(snap, state)
            self.assertEqual(refreshed['records']['sample']['body_paragraphs'],
                             review['body_paragraphs'])
            self.assertEqual(gov.refresh(snap, refreshed)['records'], refreshed['records'])
            item['ai_announcement']['status'] = 'excluded'
            self.assertFalse(gov.refresh(snap, state)['records'])

    def test_programme_and_project_are_separate(self):
        s = gov.CONTEXT['39226cb1df16c6887f2c']['summary']
        self.assertIn('C$389.5 million', s)
        self.assertIn('247', s)
        self.assertIn('support over 9,900 jobs', s)
        self.assertIn('C$900,000', s)
        self.assertIn('projects 12 new jobs from Marcon', s)

    def test_translation_scope_and_joint_donation(self):
        s = gov.CONTEXT['f06b3b0e8849f672829a']['summary']
        self.assertIn('strongly recommends', s)
        self.assertIn('must revise high-impact', s)
        self.assertIn('1,500 AI literacy licenses and 100 robotics kits',
                      gov.CONTEXT['f92dc01dbb75fcaa1779']['summary'])

    def test_featured_announcements_keep_card_and_full_article_separate(self):
        for ident, review in gov.CONTEXT.items():
            with self.subTest(ident=ident):
                paragraphs = review['body_paragraphs']
                self.assertGreaterEqual(len(paragraphs), 2)
                self.assertNotEqual(review['summary'], paragraphs[0])
                self.assertTrue(gov.within_brief_limits(review))

    def test_canada_examples_follow_portfolio_estimate(self):
        body = gov.CONTEXT['39226cb1df16c6887f2c']['body_paragraphs']
        self.assertIn('C$389.5 million', body[0])
        self.assertIn('support more than 9,900 jobs', body[0])
        self.assertNotIn('12 jobs', body[0])
        examples = ' '.join(body[1:])
        for term in ('C$272.7 million', 'Marcon Metalfab', '12 jobs',
                     'COTA Aviation', 'Port of Stewart'):
            self.assertIn(term, examples)
