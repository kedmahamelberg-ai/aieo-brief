"""Existing approved images stay visible when a different publication day is selected."""
import copy
import sys
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import government_briefs as gov

class GovernmentDailyPhotosTests(unittest.TestCase):
    def setUp(self):
        self.photo = {'path':'assets/spotlight/quebec.jpg', 'sha256':'same-approved-photo',
                      'source_url':'https://commons.wikimedia.org/wiki/File:Existing_approved_photo.jpg',
                      'license':'CC0 1.0 Universal', 'credit':'Existing approved photographer',
                      'alt':'Archive country context; not the announcement.'}
        self.registry = {'photos':{'quebec':self.photo}}
    def row(self, ident, day, country='Canada', code='CA'):
        return {'id':ident,'date':day,'country':country,'country_code':code,
                'url':'https://www.canada.ca/en/news/example.html',
                'headline':country+' announces AI research','summary':'An AI research announcement.'}
    def cards(self, rows):
        with patch.object(gov,'load',return_value={'records':{r['id']:r for r in rows}}), \
             patch.object(gov,'photo_registry',return_value=self.registry), \
             patch.object(gov,'named_photos',return_value=[]):
            return gov.cards()
    def test_an_older_day_keeps_its_image_after_a_newer_day_uses_it(self):
        rows=[self.row('new','2026-12-06'),self.row('old-a','2026-10-23'),
              self.row('old-b','2026-10-23')]
        before=copy.deepcopy(rows)
        cards=self.cards(rows)
        for day in ('2026-12-06','2026-10-23'):
            visible=[c for c in cards if c['date']==day and c.get('show_feed_photo')]
            self.assertEqual(len(visible),1)
            self.assertEqual(visible[0]['government_photo']['sha256'],self.photo['sha256'])
        self.assertEqual(rows,before)
        self.assertTrue(all(c['government_photo'] for c in cards))
    def test_daily_reuse_preserves_rights_and_does_not_borrow_another_country_image(self):
        cards=self.cards([self.row('day-a','2026-10-23'),self.row('day-b','2026-10-24'),
                          self.row('no-photo','2026-10-23','Poland','PL')])
        for card in cards:
            if card['country_code']=='PL':
                self.assertIsNone(card['government_photo'])
                self.assertFalse(card.get('show_feed_photo',False))
            else:
                self.assertTrue(card['show_feed_photo'])
                for field in ('path','source_url','license','credit','sha256','alt'):
                    self.assertEqual(card['government_photo'][field],self.photo[field])
