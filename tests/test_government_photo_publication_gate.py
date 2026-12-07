"""Exercise the real publication gate for per-day approved-photo uniqueness."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import validate_public_site as gate

class GovernmentPhotoPublicationGate(unittest.TestCase):
    def run_gate(self,days):
        with tempfile.TemporaryDirectory() as folder:
            site=Path(folder)
            (site/'data').mkdir()
            (site/'assets').mkdir()
            (site/'assets/approved.jpg').write_bytes(b'existing-approved-photo')
            (site/'governments-say').mkdir()
            records=[];cards=[]
            for i,day in enumerate(days):
                key='government:'+str(i);path='story/'+str(i)+'/index.html'
                page=site/path;page.parent.mkdir(parents=True)
                page.write_text('<h1>AI research</h1><figure class="government-photo"></figure><p class="deck">Source-supported text.</p>')
                photo={'path':'assets/approved.jpg','license':'CC0 1.0 Universal',
                       'source_url':'https://example.test/approved','license_url':'https://example.test/CC0','credit':'Approved creator'}
                records.append({'key':key,'section':'governments','country':'Canada','country_code':'CA',
                                'headline':'AI research','deck':'Source-supported text.','date':day,
                                'path':path,'government_photo':photo,'show_feed_photo':True})
                cards.append('<article data-key="'+key+'"><h3>AI research</h3><figure class="government-photo"></figure><p class="story-deck">Source-supported text.</p></article>')
            (site/'data/current.json').write_text(json.dumps({'stories':[],'research':[],'story_count':0,
                                                            'research_count':0,'government_count':len(records),'governments':records}))
            (site/'data/public-items.json').write_text('{}')
            (site/'index.html').write_text('')
            (site/'governments-say/index.html').write_text(''.join(cards))
            # Keep unrelated news/weekly fixtures outside this focused integration.
            # Reaching the next required section proves the actual photo gate passed.
            with patch.object(gate,'validate_home_news_coverage',return_value={}):
                gate.validate(site)
    def test_existing_approved_photo_can_appear_on_two_different_days(self):
        with self.assertRaisesRegex(ValueError,'Weekly overview missing'):
            self.run_gate(['2026-12-06','2026-10-23'])
    def test_duplicate_photo_within_one_day_is_still_rejected(self):
        with self.assertRaisesRegex(ValueError,'Repeated government feed photograph within a publication day'):
            self.run_gate(['2026-10-23','2026-10-23'])
