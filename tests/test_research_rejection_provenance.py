import copy
import json
from pathlib import Path
import sys
import io
import tempfile
from contextlib import redirect_stdout
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import generate_research_summaries as research
from editorial_engine import EditorialError, failure_diagnostic


class ResearchRejectionProvenance(unittest.TestCase):
    def setUp(self):
        self.paper={'key':'paper:one','metadata_sha256':'metadata','arxiv_id':'2612.07929v1',
                    'original_headline':'Study title','url':'https://arxiv.org/abs/2612.07929v1',
                    'pdf_url':'https://arxiv.org/pdf/2612.07929v1'}
        self.reading={'status':'read','text':'Complete private source evidence.',
                      'text_sha256':'source-hash','pages':10,'format':'pdf'}
        self.error=EditorialError('source_scope_review_failed','Scope review failed.',
                stage='scope_review',failed_checks=['plain_english'],
                feedback='Private jargon feedback from the source reviewer.')
        self.error.rejected_draft={'editorial_headline':'Private rejected headline','support':[{'quote':'source wording'}]}
        self.error.retry_feedback=['First private correction','Final private correction']

    def test_exact_rejected_draft_feedback_source_and_seed_stay_private_and_bound(self):
        client=Mock();seed={'paper_text_sha256':'source-hash','draft':{'headline':'reviewed draft'}}
        before=copy.deepcopy((self.paper,self.reading,seed,self.error.rejected_draft))
        with patch.object(research.ai_runtime,'uses_openai',return_value=False):
            self.assertTrue(research.retain_rejection(client,self.paper,self.reading,seed,self.error,'generation'))
            row=client.table.return_value.upsert.call_args.args[0]
            self.assertEqual(row['input_sha256'],research.rejection_fingerprint(self.paper,seed))
        client.table.assert_called_once_with('brief_editorial_provenance')
        self.assertEqual(client.table.return_value.upsert.call_args.kwargs,{'on_conflict':'input_sha256'})
        proof=row['proof'];self.assertTrue(proof['rejected'])
        self.assertEqual(proof['private_rejected_draft'],self.error.rejected_draft)
        self.assertEqual(proof['private_retry_feedback'],self.error.feedback)
        self.assertEqual(proof['private_attempt_feedback'],self.error.retry_feedback)
        self.assertEqual(proof['evidence'],self.reading['text'])
        self.assertNotIn('text',proof['paper_reading'])
        self.assertEqual(proof['source_identity']['arxiv_id'],self.paper['arxiv_id'])
        self.assertEqual(before,(self.paper,self.reading,seed,self.error.rejected_draft))
        public=json.dumps(failure_diagnostic(self.error,'generation'))
        for value in [self.error.feedback,self.reading['text'],'Private rejected headline']:
            self.assertNotIn(value,public)

    def test_reading_failure_cannot_reuse_a_previous_papers_source(self):
        client=Mock()
        with patch.object(research.ai_runtime,'uses_openai',return_value=False):
            research.retain_rejection(client,self.paper,None,{},self.error,'reading')
        proof=client.table.return_value.upsert.call_args.args[0]['proof']
        self.assertEqual(proof['evidence'],'');self.assertEqual(proof['paper_reading'],{})

    def test_private_feedback_is_bounded_and_non_editorial_errors_are_not_copied(self):
        self.error.feedback='x'*4000;self.error.retry_feedback=['a']*8;client=Mock()
        with patch.object(research.ai_runtime,'uses_openai',return_value=False):
            research.retain_rejection(client,self.paper,self.reading,{},self.error,'generation')
        proof=client.table.return_value.upsert.call_args.args[0]['proof']
        self.assertEqual(len(proof['private_retry_feedback']),3000)
        self.assertEqual(len(proof['private_attempt_feedback']),5)
        client.reset_mock()
        self.assertFalse(research.retain_rejection(client,self.paper,self.reading,{},ValueError('not an editorial rejection'),'reading'))
        client.table.assert_not_called()

    def test_writer_keeps_the_rejected_input_held_even_if_private_storage_fails(self):
        self.check_writer_hold()

    def test_unexplained_shorthand_is_held_without_unchanged_paid_retries(self):
        self.error.code='research_unexplained_shorthand'
        self.error.stage='draft_validation'
        self.check_writer_hold()

    def check_writer_hold(self):
        paper={**self.paper,'date':'2026-12-04','publisher':'arXiv','source':'arxiv'}
        for storage_fails in [False,True]:
            with self.subTest(storage_fails=storage_fails), tempfile.TemporaryDirectory() as folder:
                root=Path(folder);(root/'data/research/private').mkdir(parents=True)
                client=Mock()
                if storage_fails:client.table.return_value.upsert.return_value.execute.side_effect=RuntimeError('PRIVATE DATABASE ERROR')
                data={'papers':[paper],'period_start':'2026-12-01','period_end':'2026-12-08'}
                with patch.object(research,'ROOT',root), patch.object(research,'load',return_value=(data,{})), \
                     patch.object(research,'pending',return_value=[paper]), patch.object(research,'actionable',return_value=[paper]), \
                     patch.object(research,'research_work_order',return_value=[paper]), \
                     patch.object(research,'apply_reviewed_affiliations',return_value=False), \
                     patch.object(research,'prefer_primary_affiliations',return_value=paper), \
                     patch.object(research,'read_paper',return_value=self.reading), \
                     patch.object(research,'write_story',side_effect=self.error), \
                     patch.object(research.ai_runtime,'require_key'), \
                     patch.object(research.ai_runtime,'uses_openai',return_value=False), \
                     patch.dict(sys.modules,{'supabase':SimpleNamespace(create_client=lambda *a:client)}), \
                     patch.dict(research.os.environ,{'SUPABASE_URL':'https://example.test','SUPABASE_SECRET_KEY':'test-only','GITHUB_OUTPUT':'','GITHUB_STEP_SUMMARY':''}), \
                     patch.object(sys,'argv',['research']), redirect_stdout(io.StringIO()) as output:
                    with self.assertRaises(SystemExit) as stopped:
                        research.main()
                    self.assertEqual(stopped.exception.code,1)
                retry=json.loads((root/'data/research/retry-state.json').read_text())[paper['key']]
                self.assertEqual(retry['last_diagnostic']['failed_checks'],['plain_english'])
                self.assertEqual(retry['private_provenance_retained'],not storage_fails)
                with patch.object(research.ai_runtime,'uses_openai',return_value=False):
                    self.assertEqual(retry['rejected_fingerprint'],research.rejection_fingerprint(paper,{}))
                    state={paper['key']:retry}
                    self.assertEqual(research.actionable([paper],state,{}),[])
                    changed={**paper,'metadata_sha256':'new-source-version'}
                    self.assertEqual(research.actionable([changed],state,{}),[changed])
                public=(root/'data/research/public.json').read_text()+output.getvalue()
                for private in [self.error.feedback,self.reading['text'],'Private rejected headline','PRIVATE DATABASE ERROR']:
                    self.assertNotIn(private,public)


if __name__=='__main__':unittest.main()
