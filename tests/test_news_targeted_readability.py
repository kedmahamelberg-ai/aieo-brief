import copy
import sys
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import editorial_engine as engine
from test_editorial_recovery import fixture


class TargetedReadability(unittest.TestCase):
    def test_wording_rejection_edits_existing_draft_then_rechecks_every_field(self):
        draft,sources=fixture()
        edited={k:copy.deepcopy(v) for k,v in draft.items() if k!='support'}
        edited['editorial_headline']='Survey finds musicians are concerned about AI and payment'
        rejected=engine.EditorialError('source_scope_review_failed','Wording needs repair',
            stage='scope_review',failed_checks=['plain_english'],feedback='Use clearer words in the title.')
        with patch.object(engine,'call_json',side_effect=[draft,edited]) as model, patch.object(engine,'review_scope',side_effect=[rejected,{'grounding':{}}]) as review:
            result,_=engine.write_story({}, {}, sources)
        self.assertEqual([call.kwargs['stage'] for call in model.call_args_list], ['draft','reading_level'])
        self.assertIn(sources[0]['evidence'],model.call_args_list[1].args[0])
        self.assertEqual(result['support'],draft['support'])
        self.assertEqual(result['editorial_headline'],edited['editorial_headline'])
        self.assertEqual(review.call_count,2)

    def test_persistent_wording_error_keeps_existing_attempt_bound_and_rejected_draft(self):
        draft,sources=fixture()
        edited={k:copy.deepcopy(v) for k,v in draft.items() if k!='support'}
        rejected=engine.EditorialError('source_scope_review_failed','Still unclear',
            stage='scope_review',failed_checks=['plain_english'],feedback='Unclear wording.')
        with patch.object(engine,'call_json',side_effect=[draft,edited,edited]) as model, patch.object(engine,'review_scope',side_effect=rejected) as review:
            with self.assertRaises(engine.EditorialError) as caught: engine.write_story({}, {}, sources)
        self.assertEqual(model.call_count,3)
        self.assertEqual(review.call_count,3)
        self.assertEqual(caught.exception.rejected_draft['body_paragraphs'],draft['body_paragraphs'])

    def test_source_reviewed_seed_factual_rejection_remains_locked(self):
        draft,sources=fixture()
        rejected=engine.EditorialError('claim_grounding_failed','Unsupported claim',
            stage='scope_review',feedback='The source does not support this claim.')
        with patch.object(engine,'call_json') as model, patch.object(engine,'review_scope',side_effect=rejected):
            with self.assertRaises(engine.EditorialError): engine.write_story({'draft_seed':draft}, {}, sources)
        model.assert_not_called()
