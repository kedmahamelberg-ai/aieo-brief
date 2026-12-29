"""A focused paper correction must reach review without another generic edit."""
import copy
import unittest
from unittest.mock import patch

from test_editorial_recovery import engine, fixture


class FocusedPaperReadability(unittest.TestCase):
    def test_generated_papers_review_the_focused_correction_once(self):
        draft, sources = fixture()
        edited = {k: copy.deepcopy(v) for k, v in draft.items() if k != 'support'}
        edited['editorial_headline'] = 'Survey records musicians concerns about payment and AI'
        rejected = engine.EditorialError(
            'source_scope_review_failed', 'Scope review failed.',
            stage='scope_review', failed_checks=['plain_english'],
            feedback='Explain the study in everyday words.')
        initial_public = {k: copy.deepcopy(v) for k, v in draft.items() if k != 'support'}
        with patch.object(engine, 'call_json', side_effect=[copy.deepcopy(draft), initial_public, edited]) as model, \
             patch.object(engine, 'review_scope', side_effect=[rejected, {'grounding': {}}]) as review:
            result, _ = engine.write_story({}, {}, sources, kind='paper')
        self.assertEqual(model.call_count, 3)
        for call in model.call_args_list:
            self.assertIn(engine.RESEARCH_BUDGET, call.args[0])
        for edit in model.call_args_list[1:]:
            fields = edit.args[1]['properties']
            self.assertEqual(fields['claim_status']['enum'], ['study'])
            self.assertEqual(fields['limitation']['minLength'], 1)
            self.assertNotIn('support', fields)
            self.assertIn('110 words', edit.args[0])
            self.assertIn('200 words', edit.args[0])

        self.assertIn('specific readability rejection', model.call_args.args[0])
        self.assertIn(sources[0]['evidence'], model.call_args.args[0])
        self.assertEqual(model.call_args.kwargs['stage'], 'reading_level')
        self.assertEqual(review.call_count, 2)
        self.assertEqual(review.call_args.args[0], result)
        self.assertEqual(result['editorial_headline'], edited['editorial_headline'])
        self.assertEqual(result['support'], draft['support'])

    def test_long_readability_uses_existing_notes_and_verifies_original(self):
        draft, sources = fixture()
        notes = copy.deepcopy(sources)
        sources[0]['evidence'] += 'x' * 390000 + 'full source end'
        public = {k: v for k, v in draft.items() if k != 'support'}
        rejected = engine.EditorialError(
            'source_scope_review_failed', 'Scope review failed.', stage='scope_review',
            failed_checks=['plain_english'], feedback='Use everyday words.')
        with patch.object(engine, 'compile_evidence', return_value=(notes, [{'segment': 1}])), \
             patch.object(engine, 'call_json', side_effect=[draft, public, public]) as model, \
             patch.object(engine, 'review_scope', side_effect=[rejected, {'grounding': {}}]) as review:
            engine.write_story({}, {}, sources, kind='paper')
        prompt = model.call_args.args[0]
        self.assertIn('PAPER SEGMENT NOTES', prompt)
        self.assertIn(notes[0]['evidence'], prompt)
        self.assertLess(len(prompt.encode()), 384000)
        self.assertEqual(review.call_count, 2)
        for call in review.call_args_list:
            self.assertEqual(call.args[1][0]['evidence'], sources[0]['evidence'])

    def test_a_rejected_reviewed_seed_still_stops_without_a_model_rewrite(self):
        draft, sources = fixture()
        rejected = engine.EditorialError(
            'source_scope_review_failed', 'Scope review failed.',
            stage='scope_review', failed_checks=['plain_english'],
            feedback='A source-bound correction is needed.')
        with patch.object(engine, 'call_json') as model, \
             patch.object(engine, 'review_scope', side_effect=rejected) as review:
            with self.assertRaises(engine.EditorialError) as caught:
                engine.write_story({'draft_seed': draft}, {}, sources, kind='paper')
        self.assertIs(caught.exception, rejected)
        self.assertEqual(review.call_count, 1)
        model.assert_not_called()


if __name__ == '__main__':
    unittest.main()
