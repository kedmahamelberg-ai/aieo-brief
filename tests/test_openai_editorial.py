import copy
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import ai_runtime as ai
import editorial_engine as engine


class OpenAIEditorial(unittest.TestCase):
    def setUp(self):
        env=patch.dict(os.environ, {'AIEO_AI_PROVIDER':'openai','AIEO_AI_MODEL':'gpt-5-nano'})
        env.start(); self.addCleanup(env.stop)
        ai.selected_policy.cache_clear(); self.addCleanup(ai.selected_policy.cache_clear)

    def test_news_review_context_is_bounded_and_only_for_reviewed_attempts(self):
        self.assertEqual(engine.news_revision_context({}), '')
        context = engine.news_revision_context({'prior_review_feedback': '631 teams ' + 'x'*3500})
        self.assertIn('631 teams', context)
        self.assertIn('each impact box', context)
        self.assertNotIn('x'*3001, context)

    def test_whole_article_reaches_writer_without_lossy_intermediate_notes(self):
        body=('A full source paragraph in Chinese 中文 and French français. ' * 200)+'The concluding limitation must stay.'
        with patch.object(engine, 'call_json') as model:
            compiled, trace=engine.compile_evidence([{'source_number':1,'evidence':body}])
        model.assert_not_called()
        self.assertIn(body, str(compiled))
        self.assertFalse(trace)

    def test_api_errors_and_schema_are_not_replaced_with_local_generation(self):
        with patch.object(ai, 'completion', side_effect=ai.AIError('API unavailable')) as request:
            with self.assertRaises(ai.AIError):engine.call_json('Article to read')
        self.assertEqual(request.call_count, 1)
        self.assertEqual(request.call_args.args[1], engine.SCHEMA)

    def test_review_budget_depends_on_real_field_count_and_diagnostics_retain_stage(self):
        error=ai.AIError('Safe explanation',code='model_output_limit',max_completion_tokens=32768,completion_tokens=32768,reasoning_tokens=32768)
        schema={'properties':{'field_reviews':{'minItems':9}}}
        with patch.object(ai,'completion',side_effect=error) as request:
            with self.assertRaises(ai.AIError):engine.call_json('Private source',schema,stage='scope_review')
        self.assertEqual(request.call_args.kwargs['max_completion_tokens'],32768)
        self.assertEqual([call.kwargs['reasoning_effort'] for call in request.call_args_list],['medium','low'])
        with patch.object(ai,'completion',side_effect=ai.AIError('Unavailable')) as paper_request:
            with self.assertRaises(ai.AIError):engine.call_json('Complete paper',schema,stage='scope_review',paper=True)
        self.assertEqual(paper_request.call_args.kwargs['max_request_bytes'],800000)
        diagnostic=engine.failure_diagnostic(error,'generation')
        self.assertEqual(diagnostic['code'],'model_output_limit')
        self.assertEqual(diagnostic['stage'],'scope_review')
        self.assertEqual(diagnostic['reasoning_tokens'],32768)
        self.assertNotIn('Safe explanation',str(diagnostic))
        with patch.object(ai,'completion',side_effect=ai.AIError('Unavailable')) as request:
            with self.assertRaises(ai.AIError):engine.call_json('Source',{'properties':{'field_reviews':{'minItems':1}}},stage='scope_review')
        self.assertNotIn('max_completion_tokens',request.call_args.kwargs)

    def test_output_limit_retry_still_requires_a_complete_review(self):
        schema={'properties':{'field_reviews':{'minItems':9}}}
        answer={'choices':[{'message':{'content':'{"field_reviews": []}'}}]}
        with patch.object(ai,'completion',side_effect=[ai.AIError('unfinished',code='model_output_limit'),answer]) as request:
            result=engine.call_json('Private source',schema,stage='scope_review')
        self.assertEqual(result,{'field_reviews':[]})
        self.assertEqual([call.kwargs['reasoning_effort'] for call in request.call_args_list],['medium','low'])

    def test_paper_gets_focused_second_edit_for_unexplained_method_name(self):
        from test_editorial_recovery import fixture, accepted_review
        draft, sources = fixture()
        named = copy.deepcopy(draft)
        named['editorial_headline'] = 'EM-DETR study highlights concern about AI and income'
        responses = [copy.deepcopy(named), copy.deepcopy(named),
                     copy.deepcopy(draft), accepted_review(draft)]
        with patch.object(engine, 'call_json', side_effect=responses) as model:
            result, _ = engine.write_story({}, {}, sources, kind='paper')
        self.assertEqual(result['editorial_headline'], draft['editorial_headline'])
        self.assertEqual([call.kwargs['stage'] for call in model.call_args_list],
                         ['draft', 'reading_level', 'reading_level', 'scope_review'])

    def test_full_paper_draft_has_reasoning_room_without_repeated_source_input(self):
        answer={'choices':[{'message':{'content':'{}'}}]}
        with patch.object(ai,'completion',return_value=answer) as request:
            self.assertEqual(engine.call_json('Complete paper',stage='draft',paper=True),{})
        self.assertEqual(request.call_count,1)
        self.assertEqual(request.call_args.kwargs['max_completion_tokens'],16384)
        with patch.object(ai,'completion',return_value=answer) as request:
            engine.call_json('News source',stage='draft',paper=False)
        self.assertNotIn('max_completion_tokens',request.call_args.kwargs)
        with patch.object(ai,'completion',side_effect=ai.AIError('unfinished',code='model_output_limit')) as request:
            with self.assertRaises(ai.AIError):
                engine.call_json('Complete paper',stage='draft',paper=True)
        self.assertEqual(request.call_count,1)
