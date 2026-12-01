import copy
import json
import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from build_site import merge_held_news_routes, retain_withheld_news
from article_urls import assign_article_urls

class HeldNewsRoutes(unittest.TestCase):
    def test_existing_retail_notice_receives_a_newly_recorded_historical_address(self):
        root=Path(__file__).resolve().parents[1]
        held=json.loads((root/'data/editorial/held-news-routes.json').read_text())['stories']
        seed=next(x for x in held if x['key']=='event:7d5a4590-1b80-4d7e-a283-d36c553ecd1f')
        alias='story/retail-artificial-intelligence-worker-protections/index.html'
        cached=copy.deepcopy(seed)
        cached['legacy_paths']=[path for path in cached['legacy_paths'] if path!=alias]
        original=copy.deepcopy(cached)
        merged=merge_held_news_routes([cached],[seed])
        assign_article_urls(merged,copy.deepcopy(merged))
        self.assertIn(alias,merged[0]['legacy_paths'])
        self.assertEqual(merged[0]['path'],cached['path'])
        self.assertTrue(merged[0]['withdrawn'])
        self.assertFalse(merged[0]['has_editorial'])
        self.assertEqual(merged[0]['body_paragraphs'],[])
        self.assertEqual(cached,original)

    def test_held_manifest_does_not_replace_a_recovered_articles_prose_or_canonical(self):
        old={'key':'event:recovered','path':'story/current-address/index.html',
             'legacy_paths':['story/older-address/index.html'],
             'has_editorial':True,'body_paragraphs':['Checked article text']}
        seed={'key':old['key'],'path':'story/held-address/index.html',
              'legacy_paths':['story/shared-address/index.html'],
              'has_editorial':False,'body_paragraphs':[],'withdrawn':True}
        row=merge_held_news_routes([old],[seed])[0]
        self.assertEqual(row['path'],old['path'])
        self.assertEqual(row['body_paragraphs'],old['body_paragraphs'])
        self.assertTrue(row['has_editorial'])
        self.assertNotIn('withdrawn',row)
        self.assertEqual(set(row['legacy_paths']),{
            'story/older-address/index.html','story/held-address/index.html',
            'story/shared-address/index.html'})

    def test_missing_held_record_is_restored_without_mutating_the_manifest(self):
        seed={'key':'event:missing','path':'story/held-address/index.html',
              'legacy_paths':[],'withdrawn':True,'body_paragraphs':[]}
        rows=merge_held_news_routes([],[seed])
        self.assertEqual(rows,[seed])
        rows[0]['legacy_paths'].append('story/shared-address/index.html')
        self.assertEqual(seed['legacy_paths'],[])

    def test_removed_current_item_keeps_path_without_unsupported_prose(self):
        old=[{"key":"event:held","kind":"news","edition":"2026-W48","path":"story/old-address/index.html","slug":"old-address","sources":[{"url":"https://example.org/source"}],"has_editorial":True,"body_paragraphs":["Old unchecked account"],"what_happened":"Old claim","for_ai":"Old benefit"}]
        before=copy.deepcopy(old)
        kept=retain_withheld_news(old,set(),"2026-W48")["event:held"]
        self.assertEqual(old,before)
        self.assertEqual(kept["path"],old[0]["path"])
        self.assertEqual(kept["sources"],old[0]["sources"])
        self.assertTrue(kept["withdrawn"])
        self.assertFalse(kept["has_editorial"])
        self.assertEqual(kept["body_paragraphs"],[])
        self.assertEqual(kept["for_ai"],"")
    def test_current_and_past_articles_are_preserved(self):
        old=[{"key":"event:current","kind":"news","edition":"2026-W48","body_paragraphs":["Checked"]},{"key":"event:past","kind":"news","edition":"2026-W47","body_paragraphs":["Past"]}]
        self.assertEqual(list(retain_withheld_news(old,{"event:current"},"2026-W48").values()),old)

if __name__=="__main__":unittest.main()
