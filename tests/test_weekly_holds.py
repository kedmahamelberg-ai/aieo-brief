import sys
import unittest
from pathlib import Path
from unittest.mock import patch, Mock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import collect_research as discovery
import news_reading
from generate_research_summaries import pending

class WeeklyHolds(unittest.TestCase):
    def test_date_gate_keeps_changed_evidence_eligible(self):
        p=dict(key='paper:abc',pdf_url='https://pnas.org/one',metadata_sha256='a',source='pnas')
        prior=dict(p,full_text_status='pdf_unavailable',full_text_retry_after='2099-01-01')
        def todo(paper,record):
            return pending({'papers':[paper]},{p['key']:record})
        self.assertFalse(todo(p,prior))
        for change in (dict(pdf_url='https://pnas.org/two'),dict(metadata_sha256='b'),dict(arxiv_id='2501.12345v1')):
            self.assertTrue(todo(dict(p,**change),prior))
        for change in (dict(full_text_retry_after='2020-01-01'),dict(pmc_reader_version=0)):
            self.assertTrue(todo(p,dict(prior,**change)))

    def test_correction_is_not_original_research(self):
        row={'title':['Correction for Tang et al., A deep learning study'],'DOI':'10.1073/pnas.2638566123',
             'published':{'date-parts':[[2026,12,7]]},'update-to':[{'type':'correction','DOI':'10.1073/pnas.2420498122'}]}
        with patch.object(discovery,'get',return_value=Mock(**{'json.return_value':{'message':{'items':[row]}}})):
            self.assertEqual(discovery.crossref('pnas','2026-12-01','2026-12-20',1)[0]['research_label'],'Journal correction')
            row['update-to']=[]
            self.assertEqual(discovery.crossref('pnas','2026-12-01','2026-12-20',1)[0]['research_label'],'Journal article')

    def test_terms_outside_boxes(self):
        for d in ({'editorial_headline':'Investors focus on application returns'},
                  {'body_paragraphs':['Analytics lists impressions and clicks.']}):
            self.assertTrue(news_reading.draft_style_problem(d))
        self.assertFalse(news_reading.draft_style_problem({'editorial_deck':'First impressions matter.'}))

    def test_sidebar_requires_both_exact_bodies_and_url(self):
        from generate_editorial_stories import reviewed_article_only,source_payload
        first='First paragraph about the decision and the agencies responsible for implementing it. '*4
        last='Final paragraph explaining who signed the declaration and how countries will share information. '*4
        extra='À lire aussi\n\nAnother unrelated story\n\n'
        def payload(text):
            return source_payload([dict(source_url='https://example.org/a',evidence_text=text,evidence_basis='full_source')])
        old=payload(first+extra+last)
        clean=payload(first+last)
        spec=dict(source_url='https://example.org/a',original_sha256=old[0]['quality']['body_sha256'],
                  start=len(first),end=len(first+extra))
        seed=dict(reviewed_sidebar=spec,evidence_sha256=[clean[0]['quality']['body_sha256']])
        self.assertEqual(reviewed_article_only(old,seed),clean)
        self.assertEqual(reviewed_article_only(clean,seed),clean)
        for bad in (dict(original_sha256='wrong'),dict(source_url='other'),dict(end=spec['end']+1)):
            self.assertEqual(reviewed_article_only(old,dict(seed,reviewed_sidebar=dict(spec,**bad))),old)
