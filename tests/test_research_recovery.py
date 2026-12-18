"""Research repair must retain evidence checks and the full published backlog."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import research_recovery as recovery
from research_pdf import abstract_from_text
from research_reading import READING_VERSION, restore_reading_scope
import editorial_engine as engine
from generate_research_summaries import reviewed_repairs, actionable, rejection_fingerprint, merge_recent, pending, research_work_order, unchanged_record, version_bound_paper_seed


class ResearchRecovery(unittest.TestCase):
    def test_reviewed_repairs_require_specific_rejection_and_current_metadata(self):
        p = {'key':'a','metadata_sha256':'m'}
        seed = {'metadata_sha256':'m','supersedes_rejected_fingerprint':'old',
                'draft':{'headline':'changed'},'paper_text_sha256':'digest'}
        retry = {'a':{'rejected_fingerprint':'old'}}
        self.assertEqual(reviewed_repairs([p], retry, {'a':seed}), {'a'})
        self.assertFalse(reviewed_repairs([], retry, {'a':seed}))
        self.assertFalse(reviewed_repairs([p], {}, {'a':seed}))
        self.assertFalse(reviewed_repairs([p], retry, {'a':{**seed,'metadata_sha256':'new'}}))

    def test_quote_choices_are_exact_bounded_passages(self):
        evidence = 'An exact sentence about the experiment. ' + 'Long evidence phrase ' * 80
        sources = [{'source_number': 1, 'evidence': evidence}]
        schema = engine.draft_schema(sources, 'preprint')
        quotes = engine.research_quotes(sources)
        self.assertEqual(schema['properties']['support']['items']['properties']['quote_id']['enum'], list(range(len(quotes))))
        self.assertNotIn('quote', schema['properties']['support']['items']['properties'])
        self.assertTrue(quotes)
        for quote in quotes:
            self.assertTrue(12 <= len(quote) <= 400)
            self.assertIn(quote, engine.normalized(evidence))
        news_support = engine.draft_schema(sources, 'news')['properties']['support']['items']['properties']
        self.assertNotIn('quote', news_support)
        self.assertNotIn('source_number', news_support)
        self.assertEqual(news_support['quote_id']['enum'], list(range(len(engine.support_catalog(sources)))))

    def test_pdf_abstract_requires_title_and_complete_boundaries(self):
        abstract = 'Researchers compare a new method with a baseline. The tests report improvements for the evaluated model.'
        text = 'Study title\nAuthor names\nAbstract\n' + abstract + '\n1 Introduction\nUnrelated body detail.'
        self.assertEqual(abstract_from_text(text, 'Study title'), abstract)
        self.assertEqual(abstract_from_text(text, 'Different title'), '')
        self.assertEqual(abstract_from_text(text.split('1 Introduction')[0], 'Study title'), '')

    def test_pdf_fallback_after_abstract_page_failure(self):
        get = Mock(side_effect=recovery.requests.Timeout)
        with patch.object(recovery, 'read_pdf_abstract', return_value='Verified abstract text. ' * 6):
            result = recovery.recover(self.paper(), get)
        self.assertEqual(result['abstract_format'], 'pdf')
        self.assertEqual(result['abstract_source_url'], 'https://arxiv.org/pdf/2609.35767v1')

    def paper(self):
        return {'key': 'paper:one', 'arxiv_id': '2609.35767v1', 'original_headline': 'Study title',
                'date': '2026-08-01', 'has_editorial': False}

    def test_exact_version_html_recovers_only_the_abstract(self):
        html = '<meta name="citation_title" content="Study title"><blockquote class="abstract mathjax"><span>Abstract:</span> Researchers test whether a model can revise its images. The reported tests compare their method with a baseline.</blockquote><p>Navigation must stay out.</p>'
        get = Mock(return_value=Mock(text=html))
        result = recovery.recover(self.paper(), get)
        get.assert_called_once_with('https://arxiv.org/abs/2609.35767v1')
        self.assertNotIn('Navigation', result['abstract'])
        self.assertNotIn('Abstract:', result['abstract'])
        self.assertEqual(result['pdf_url'], 'https://arxiv.org/pdf/2609.35767v1')
        get.return_value.text = html.replace('Study title', 'Unrelated paper')
        self.assertIsNone(recovery.recover(self.paper(), get))

    def test_abstract_refresh_requires_unchanged_versioned_pdf_and_catalog(self):
        from generate_research_summaries import matches_reviewed_draft, digest, research_quotes, SOURCE_REJECTIONS
        self.assertIn('research_length', SOURCE_REJECTIONS)
        sources = [{'evidence': 'The complete paper includes the test conditions.'}]
        paper = dict(arxiv_id='2612.27215v1', original_headline='Paper title',
                     pdf_url='https://arxiv.org/pdf/2612.27215v1', metadata_sha256='updated')
        seed = dict(metadata_sha256='old', verified_arxiv_id=paper['arxiv_id'],
                    original_headline=paper['original_headline'], paper_text_sha256='text',
                    support_catalog_sha256=digest(research_quotes(sources)), draft={'headline':'Test'})
        reading = dict(status='read', format='pdf', url=paper['pdf_url'], text_sha256='text')
        self.assertTrue(matches_reviewed_draft(seed, paper, reading, sources))
        for key in ('status', 'text_sha256', 'url', 'format'):
            self.assertFalse(matches_reviewed_draft(seed, paper, {**reading,key:'changed'}, sources))
        for key in ('arxiv_id', 'original_headline', 'pdf_url'):
            self.assertFalse(matches_reviewed_draft(seed, {**paper,key:'changed'}, reading, sources))
        self.assertFalse(matches_reviewed_draft(seed, paper, reading, [{'evidence':'Other evidence here.'}]))

    def test_full_paper_seed_requires_exact_immutable_version_and_quotes(self):
        quote = 'sublinear excess misclassification error and sublinear abstention error'
        paper = {'arxiv_id': '2611.37947v1',
                 'original_headline': 'Agnostic Online Learning with Reliable Abstention'}
        seed = {'verified_arxiv_id': paper['arxiv_id'],
                'original_headline': paper['original_headline'],
                'draft': {'support': [{'source_number': 1, 'quote': quote}] * 3}}
        reading = {'status': 'read', 'format': 'arxiv_html',
                   'url': 'https://arxiv.org/html/2611.37947v1',
                   'text': 'This paper proves ' + quote + ' under stated assumptions.'}
        self.assertTrue(version_bound_paper_seed(seed, paper, reading))
        self.assertFalse(version_bound_paper_seed(seed, {**paper, 'arxiv_id': '2611.37947v2'}, reading))
        self.assertFalse(version_bound_paper_seed(seed, paper, {**reading, 'url': 'https://arxiv.org/html/other'}))
        self.assertFalse(version_bound_paper_seed({**seed, 'draft': {'support': [
            {'source_number': 1, 'quote': 'This quote is absent from the source.'}] * 3}}, paper, reading))

    def test_pnas_record_recovers_exact_open_arxiv_manuscript(self):
        title = 'Efficient and accurate steering of large language models through attention-guided feature learning'
        doi = '10.1073/pnas.2609978123'
        abstract = 'The paper studies attention-guided feature learning for steering language models. ' * 12
        html = ('<meta name="citation_title" content="' + title +
                '"><blockquote class="abstract"><span>Abstract:</span> ' + abstract + '</blockquote>')
        paper = {'key': 'paper:steering', 'source': 'pnas', 'doi': doi,
                 'original_headline': title, 'url': 'https://doi.org/' + doi}
        get = Mock(return_value=Mock(text=html))
        result = recovery.recover(paper, get)
        get.assert_called_once_with('https://arxiv.org/abs/2602.00333v1')
        self.assertEqual(result['arxiv_id'], '2602.00333v1')
        self.assertEqual(result['pdf_url'], 'https://arxiv.org/pdf/2602.00333v1')
        self.assertEqual(result['abstract_source_url'], 'https://arxiv.org/abs/2602.00333v1')
        self.assertIn('matching arXiv manuscript', result['research_label'])
        self.assertEqual(result['access'], 'Open matching manuscript on arXiv')

    def test_archive_backlog_survives_discovery_and_network_failure(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'data/archive').mkdir(parents=True)
            (root / 'data/research').mkdir()
            paper = self.paper()
            (root / 'data/archive/stories.json').write_text(json.dumps({'stories': [paper]}))
            (root / 'data/research/public.json').write_text(json.dumps({'papers': []}))
            with patch.object(recovery, 'recover', return_value={**paper, 'abstract': 'Retained evidence'}), patch.object(recovery.time, 'sleep'):
                rows, status = recovery.recover_unfinished(root, [], Mock())
            self.assertEqual(rows[0]['key'], paper['key'])
            self.assertEqual(status['recovered'], 1)
            with patch.object(recovery, 'recover', side_effect=recovery.requests.Timeout), patch.object(recovery.time, 'sleep'):
                rows, status = recovery.recover_unfinished(root, [], Mock())
            self.assertEqual(rows, [paper])
            self.assertEqual(status['unavailable'], 1)
            (root / 'data/research/public.json').write_text(json.dumps({'papers': [{**paper, 'has_editorial': True, 'research_reading_version': READING_VERSION, 'evidence_scope':'paper_text'}]}))
            self.assertEqual(recovery.unfinished(root), [])

    def test_repaired_old_paper_reaches_archive_build(self):
        paper = {**self.paper(), 'has_editorial': True}
        self.assertIn(paper, merge_recent({}, [paper], '2026-09-30'))

    def test_new_publisher_pdf_reopens_abstract_summary_before_retry_date(self):
        paper={**self.paper(),'metadata_sha256':'same','abstract':'Verified abstract text.',
               'pdf_url':'https://pnas.org/doi/pdf/10.1073/pnas.2628851123'}
        prior={**paper,'has_editorial':True,'pdf_url':'','evidence_scope':'abstract',
               'full_text_retry_after':'2099-01-01','research_reading_version':READING_VERSION}
        from brief_contract import PROMPT_VERSION
        from editorial_engine import ENGINE_VERSION
        prior.update(prompt_version=PROMPT_VERSION,editorial_engine_version=ENGINE_VERSION)
        with patch('generate_research_summaries.ai_runtime.uses_openai',return_value=False):
            self.assertEqual(pending({'papers':[paper]},{paper['key']:prior}),[paper])

    def test_model_change_preserves_completed_paper_but_source_only_stays_pending(self):
        paper={**self.paper(),'metadata_sha256':'same','abstract':'Verified abstract text.',
               'pdf_url':'https://arxiv.org/pdf/2609.35767v1'}
        from brief_contract import PROMPT_VERSION
        from editorial_engine import ENGINE_VERSION
        completed={**paper,'has_editorial':True,'evidence_scope':'paper_text',
                   'research_reading_version':READING_VERSION,
                   'prompt_version':PROMPT_VERSION,'editorial_engine_version':ENGINE_VERSION,
                   'model_revision':'gpt-5-nano:low:aieo-openai-json-v1'}
        with patch('generate_research_summaries.ai_runtime.uses_openai',return_value=True), \
             patch('generate_research_summaries.ai_runtime.identity',return_value={'revision':'gpt-6-luna:low:aieo-openai-json-v1'}):
            self.assertEqual(pending({'papers':[paper]},{paper['key']:completed}),[])
            self.assertEqual(pending({'papers':[paper]},{paper['key']:{**completed,'has_editorial':False}}),[paper])

    def test_rejected_research_waits_for_changed_evidence_or_seed(self):
        paper={**self.paper(),'metadata_sha256':'same','abstract':'Verified abstract text.'}
        seed={'draft':{'headline':'Source-grounded draft'}}
        with patch('generate_research_summaries.ai_runtime.uses_openai',return_value=False):
            fp=rejection_fingerprint(paper,seed)
            retry={paper['key']:{'rejected_fingerprint':fp}}
            self.assertEqual(actionable([paper],retry,{paper['key']:seed}),[])
            self.assertEqual(actionable([{**paper,'metadata_sha256':'new'}],retry,{paper['key']:seed}),
                             [{**paper,'metadata_sha256':'new'}])
            self.assertEqual(actionable([paper],retry,{paper['key']:{'draft':{'headline':'Revised'}}}),[paper])

    def test_visible_source_only_pages_precede_new_papers_despite_retry_count(self):
        pending_paper={'key':'paper:old','date':'2026-10-26'}
        new_paper={'key':'paper:new','date':'2026-10-30'}
        old={'paper:old':{'has_editorial':False}}
        retry={'paper:old':{'attempts':3}}
        self.assertEqual(research_work_order([new_paper,pending_paper],old,retry,[])[0],pending_paper)

    def test_discovery_metadata_cannot_downgrade_a_verified_full_paper(self):
        prior={**self.paper(),'has_editorial':True,'evidence_scope':'paper_text',
               'summary_basis':'Summary of the paper','full_text_status':'read',
               'paper_pages':7,'paper_text_sha256':'a'*64,
               'pdf_url':'https://arxiv.org/pdf/2609.35767v1'}
        discovery={**self.paper(),'evidence_scope':'abstract','pdf_url':'',
                   'institutions':['Verified University']}
        merged=unchanged_record(prior,discovery)
        self.assertEqual(merged['evidence_scope'],'paper_text')
        self.assertEqual(merged['pdf_url'],prior['pdf_url'])
        self.assertEqual(merged['institutions'],['Verified University'])
        damaged={**merged,'evidence_scope':'abstract'}
        self.assertEqual(restore_reading_scope(damaged)['evidence_scope'],'paper_text')
        damaged['paper_text_sha256']=''
        self.assertEqual(restore_reading_scope(damaged)['evidence_scope'],'abstract')

    def test_current_research_build_repairs_only_proven_paper_scopes(self):
        from build_site import papers
        from validate_public_site import validate_research_reading
        for paper in papers():
            if paper.get('has_editorial'):
                validate_research_reading(paper)

    def test_publication_persists_proof_backed_scope_repair(self):
        from build_site import persist_repaired_research_scopes
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'public.json'
            valid={**self.paper(),'summary_basis':'Summary of the paper',
                   'evidence_scope':'abstract','full_text_status':'read',
                   'paper_pages':3,'paper_text_sha256':'b'*64}
            unproven={**valid,'key':'paper:unproven','paper_text_sha256':''}
            path.write_text(json.dumps({'papers':[valid,unproven]}))
            self.assertEqual(persist_repaired_research_scopes(path),1)
            rows=json.loads(path.read_text())['papers']
            self.assertEqual([row['evidence_scope'] for row in rows],['paper_text','abstract'])
            self.assertEqual(persist_repaired_research_scopes(path),0)

if __name__ == '__main__':
    unittest.main()
