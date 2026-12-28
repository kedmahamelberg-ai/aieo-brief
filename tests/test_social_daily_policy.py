import copy
import json
import sys
import tempfile
import unittest
from collections import Counter
from datetime import datetime, date
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import prepare_social_review as social
from social_policy import publication_week, schedule_errors, DAILY_TIMES, ZONE
from social_linkedin import mentions_for, mention_errors


class DailySocialPolicy(unittest.TestCase):
    def fixtures(self, monday=date(2026,12,14)):
        from datetime import timedelta
        release=(monday-timedelta(days=1)).strftime('%G-W%V')
        news=[dict(kind='news',edition=release,period_start=str(monday-timedelta(days=7)),period_end=str(monday-timedelta(days=1)),date=str(monday-timedelta(days=2)),markets=[],path=f'story/report-{n}/index.html',headline=f'Report {n}',deck='A reported development',what_happened='A source describes the result.',body_paragraphs=['Source context.'],sources=[{'url':'https://example.org/source'}],has_editorial=True) for n in range(35)]
        paper=dict(kind='research',date=str(monday-timedelta(days=3)),path='research/paper/',headline='A paper',what_happened='A reported test.',sources=[{'url':'https://example.org/paper'}])
        return release,news,news+[paper]

    def test_sunday_completed_collection_starts_next_week_without_waiting_for_midnight(self):
        release,news,items=self.fixtures()
        with tempfile.TemporaryDirectory() as d,patch.object(social,'ROOT',Path(d)):
            with self.assertRaisesRegex(ValueError,'not ended'):
                social.due(items,{},datetime(2026,12,13,15,59,tzinfo=ZONE))
            self.assertEqual(social.due(items,{},datetime(2026,12,13,16,tzinfo=ZONE)),(True,release))
            self.assertEqual(publication_week(datetime(2026,12,13,16,tzinfo=ZONE)),'2026-W51')

    def test_four_slots_every_day_and_dst_correct_on_all_four_platforms(self):
        for monday in (date(2026,12,14),date(2027,7,5)):
            release,news,items=self.fixtures(monday)
            with tempfile.TemporaryDirectory() as d,patch.object(social,'ROOT',Path(d)):
                topics=social.topic_plan(items,monday,news)
                batch=social.build(topics,{},Path(d),release,monday,monday,monday)
            self.assertEqual(len(topics),28)
            self.assertEqual(len(batch['items']),112)
            self.assertEqual(set(Counter(topic['date'] for topic in topics).values()),{4})
            self.assertTrue(all({t['time'] for t in topics if t['date']==day}==set(DAILY_TIMES) for day in {t['date'] for t in topics}))
            self.assertEqual(schedule_errors(batch),[])
            self.assertTrue(all(i['scheduled_at'].endswith('+01:00' if monday.month==12 else '+02:00') for i in batch['items']))
            bad=copy.deepcopy(batch)
            bad['items'][0]['scheduled_at']=bad['items'][4]['scheduled_at']
            self.assertTrue(schedule_errors(bad))

    def test_w53_respects_december_28_extension_and_keeps_wednesday_research(self):
        monday = date(2026, 12, 28)
        release, news, items = self.fixtures(monday)
        with tempfile.TemporaryDirectory() as d, patch.object(social, 'ROOT', Path(d)):
            self.assertEqual(social.due(items, {}, datetime(2026, 12, 27, 16, tzinfo=ZONE)), (True, '2026-W52'))
            topics = social.topic_plan(items, monday, news)
            batch = social.build(topics, {}, Path(d), release, date(2026, 12, 21), date(2026, 12, 27), monday)
        self.assertEqual(batch['publishing_week'], '2026-W53')
        self.assertEqual(batch['source_dates'], '2026-12-21 to 2026-12-27')
        self.assertEqual(batch['substack_post']['proposed_at'], '2026-12-29T12:00:00+01:00')
        self.assertEqual(schedule_errors(batch), [])
        self.assertEqual([(t['date'], t['time']) for t in topics if t['kind'] == 'Research'],
                         [('2026-12-30', '12:00')])
        days = ['2026-12-29', '2026-12-30', '2026-12-31', '2027-01-01', '2027-01-02', '2027-01-03', '2027-01-04']
        expected = [f'{day}T{hour}:00+01:00' for day in days for hour in DAILY_TIMES]
        for platform in ('linkedin', 'facebook', 'instagram', 'substack_note'):
            posts = [i for i in batch['items'] if i['platform'] == platform]
            self.assertEqual(sorted(i['scheduled_at'] for i in posts), expected)
            if platform == 'instagram':
                self.assertEqual(sorted(i['story']['scheduled_at'] for i in posts), expected)
        overlap = copy.deepcopy(batch)
        overlap['topics'][-1]['date'] = '2026-12-28'
        self.assertTrue(schedule_errors(overlap))
        batch['substack_post']['proposed_at'] = '2026-12-28T12:00:00+01:00'
        self.assertTrue(schedule_errors(batch))

    def test_private_lookalike_is_not_accepted_and_native_mentions_need_saved_proof(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);(root/'config').mkdir()
            target=dict(name='Example University',aliases=['Example University'],profile_url='https://www.linkedin.com/school/example-university/',verified_on='2026-12-13',verification_urls=['https://example.edu/'],identity_evidence='Official university website links this exact page.')
            path=root/'config/social-linkedin-identities.json';path.write_text(json.dumps({'identities':[target]}))
            mentions=mentions_for({'fact':'Example University reported a finding.'},root,date(2026,12,13))
            item=dict(platform='linkedin',caption='#TheBrief\n\n@Example University',linkedin_mentions=mentions)
            self.assertEqual(mention_errors(item),[])
            self.assertTrue(mention_errors(item,{}))
            self.assertEqual(mention_errors(item,dict(linkedin_mentions_verified_after_save=True,saved_linkedin_mention_urls=[target['profile_url']])),[])
            target['profile_url']='https://example.net/fake';path.write_text(json.dumps({'identities':[target]}))
            with self.assertRaisesRegex(ValueError,'verification'):mentions_for({'fact':'Example University'},root,date(2026,12,13))

    def test_statement_on_a_first_slide_is_rejected(self):
        release,news,items=self.fixtures()
        with tempfile.TemporaryDirectory() as d,patch.object(social,'ROOT',Path(d)):
            topics=social.topic_plan(items,date(2026,12,14),news)
            batch=social.build(topics,{},Path(d),release,date(2026,12,7),date(2026,12,13),date(2026,12,14))
        self.assertTrue(all(topic['hook'].endswith('?') for topic in topics))
        self.assertEqual(schedule_errors(batch),[])
        batch['topics'][0]['hook']='A statement.'
        self.assertIn('Every first slide must be a question.',schedule_errors(batch))

    def test_sunday_delivery_targets_the_completed_next_week(self):
        import social_review_delivery as delivery
        state={'editions':{'2026-W50':dict(publication_week='2026-W51',status=delivery.STATUS,artifact_url='https://github.com/'+delivery.REPO+'/actions/runs/123/artifacts/456',run_id='123')}}
        with tempfile.TemporaryDirectory() as d,patch.object(delivery,'ROOT',Path(d)):
            self.assertIsNone(delivery.delivery_plan(state,{},datetime(2026,12,13,15,59,tzinfo=ZONE)))
            self.assertEqual(delivery.delivery_plan(state,{},datetime(2026,12,13,16,tzinfo=ZONE))['publication_week'],'2026-W51')

    def test_hyphenated_names_do_not_tag_an_unrelated_institution(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);(root/'config').mkdir()
            (root/'config/social-linkedin-identities.json').write_text(json.dumps({'identities':[dict(name='Meta',aliases=['Meta'],profile_url='https://www.linkedin.com/company/meta/',verified_on='2026-12-13',verification_urls=['https://about.meta.com/'],identity_evidence='Official identity verified.')]}))
            self.assertEqual(mentions_for({'fact':'The Meta-Space research project.'},root,date(2026,12,13)),[])

    def test_pinned_photo_bytes_must_match_reviewed_digest(self):
        with tempfile.TemporaryDirectory() as d:
            output=Path(d);(output/'sources').mkdir();(output/'sources/photo.jpg').write_bytes(b'changed')
            photo=dict(source_url='https://commons.wikimedia.org/wiki/File:Example.jpg',sha256='0'*64,local_source='sources/photo.jpg',download_url='https://upload.wikimedia.org/example.jpg')
            with self.assertRaisesRegex(ValueError,'bytes changed'):
                social.curated_photos({'photo':photo},{'source_urls':[],'sha256':[]},output,output/'absent.zip')

    def test_people_policy_rejects_unrelated_protest_and_preserves_a_workshop(self):
        def page(title):return {'title':title,'imageinfo':[{'extmetadata':{}}]}
        self.assertFalse(social.illustrative_candidate(page('People at a protest encampment'),'people'))
        self.assertTrue(social.illustrative_candidate(page('People in a professional workshop'),'people'))
        self.assertTrue(social.illustrative_candidate(page('Forest path'),'metaphor'))


if __name__=='__main__':unittest.main()
