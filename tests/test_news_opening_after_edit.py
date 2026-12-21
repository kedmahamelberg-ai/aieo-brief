"""Final readability edits must retain vocabulary without inventing AI claims."""
import copy
import sys
from pathlib import Path
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import editorial_engine as engine
import news_reading


def fixture():
    source = ('Researchers surveyed 142 musicians about AI. '
              'A large majority raised concerns about payment. '
              'The survey cannot represent every musician.')
    draft = {
        'editorial_headline': 'Musician survey highlights concern about AI and income',
        'editorial_deck': 'Respondents describe worries about how their work is valued.',
        'what_happened': 'A survey asked 142 music professionals about AI.',
        'why_it_matters': 'The responses raise questions about fair payment.',
        'for_humans': 'Participants describe concerns.', 'for_ai': '',
        'body_paragraphs': ['The findings describe what respondents said, with limits on wider conclusions.'],
        'claim_status': 'study', 'limitation': 'The sample does not represent every musician.',
        'support': [{'field': field, 'source_number': 1,
                     'quote': 'A large majority raised concerns about payment.'}
                    for field in engine.SUPPORT_FIELDS],
    }
    return draft, [{'source_number': 1, 'headline': 'Musician survey', 'evidence': source}]


class NewsOpeningAfterEditTests(unittest.TestCase):
    def test_readability_contract_limits_explanations_to_supplied_evidence(self):
        for phrase in ('only if the supplied source supports that explanation',
                       'replace the jargon with a plain description',
                       'Never supply a definition from outside knowledge',
                       'difference between registration and attendance'):
            self.assertIn(phrase, news_reading.INSTRUCTIONS)

    def setUp(self):
        provider = patch.object(engine.ai_runtime, 'uses_openai', return_value=False)
        provider.start()
        self.addCleanup(provider.stop)

    def test_readability_edit_cannot_erase_definition_before_full_review(self):
        draft, sources = fixture()
        original_sources = copy.deepcopy(sources)
        with patch.object(engine.news_reading, 'style_problem', side_effect=['Edit needed', '', '']), \
             patch.object(engine, 'call_json', return_value=copy.deepcopy(draft)), \
             patch.object(engine, 'review_scope', return_value={'grounding': {}}) as review:
            result, _ = engine.write_story({'draft_seed': draft}, {}, sources, kind='news')
        self.assertIn('artificial intelligence (AI)', result['what_happened'])
        self.assertIn('artificial intelligence (AI)', review.call_args.args[0]['what_happened'])
        self.assertEqual(sources, original_sources)
        self.assertEqual(result['support'], draft['support'])

    def test_paraphrase_edit_is_checked_again_after_definition_restored(self):
        draft, sources = fixture()
        real_validate = engine.validate_draft
        calls = []
        def validate(item, original, kind):
            calls.append(copy.deepcopy(item))
            if len(calls) == 1:
                raise engine.EditorialError('source_wording_copied', 'Paraphrase needed', feedback='fixture wording')
            return real_validate(item, original, kind)
        with patch.object(engine.news_reading, 'style_problem', return_value=''), \
             patch.object(engine, 'call_json', return_value=copy.deepcopy(draft)), \
             patch.object(engine, 'validate_draft', side_effect=validate), \
             patch.object(engine, 'review_scope', return_value={'grounding': {}}) as review:
            result, _ = engine.write_story({'draft_seed': draft}, {}, sources, kind='news')
        self.assertEqual(len(calls), 2)
        self.assertIn('artificial intelligence (AI)', calls[-1]['what_happened'])
        self.assertIn('artificial intelligence (AI)', review.call_args.args[0]['what_happened'])

    def test_spelled_out_and_mixed_openings_define_the_first_use_once(self):
        for opening, expected in [
            ('Artificial intelligence can help.', 'Artificial intelligence (AI) can help.'),
            ('The panel discussed artificial intelligence and AI policy.',
             'The panel discussed artificial intelligence (AI) and AI policy.'),
            ('The AI panel discussed artificial intelligence.',
             'The artificial intelligence (AI) panel discussed artificial intelligence.'),
            ('OpenAI launched a service.', 'OpenAI launched a service.'),
        ]:
            draft={'what_happened':opening}
            for _ in range(2):
                self.assertEqual(news_reading.expand_opening_ai(draft)['what_happened'],expected)
        self.assertEqual(news_reading.expand_opening_ai({}),{})

    def test_helper_is_idempotent_and_does_not_infer_ai_from_a_chatbot(self):
        draft = {'what_happened': 'The group tested a chatbot.', 'support': [{'quote': 'AI'}]}
        before = copy.deepcopy(draft)
        self.assertEqual(news_reading.expand_opening_ai(draft), before)
        draft['what_happened'] = 'The group tested AI and then discussed AI.'
        once = copy.deepcopy(news_reading.expand_opening_ai(draft))
        self.assertEqual(news_reading.expand_opening_ai(draft), once)
        self.assertEqual(draft['what_happened'].count('artificial intelligence (AI)'), 1)
        self.assertEqual(draft['support'], before['support'])


if __name__ == '__main__': unittest.main()
