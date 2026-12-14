import unittest
from build_site import apply_current_source_corrections
from news_reading import prepare_display


class W50ImpactCorrectionsTests(unittest.TestCase):
    def test_tunis_potential_effects_are_visible_and_source_bound(self):
        item = {'key': 'event:73a15abf-073a-4b1a-8998-dd187aa38963',
                'kind': 'news', 'edition': '2026-W50', 'has_editorial': True,
                'sources': [{'url': 'https://www.spa.gov.sa/fr/N2749620'}],
                'for_humans': '', 'for_ai': '', 'human_direction': 'none',
                'ai_direction': 'none', 'box_effects': {'human': 'none', 'ai': 'none'}}
        apply_current_source_corrections([item], '2026-W50')
        prepare_display([item])
        self.assertIn('if the conference recommendations are adopted', item['for_humans'])
        self.assertIn('Arabic-language AI', item['for_ai'])
        self.assertEqual(item['box_effects'], {'human': 'gain', 'ai': 'gain'})
        self.assertEqual(item['human_label'], 'Benefits')
        self.assertEqual(item['ai_label'], 'Benefits')
        other = dict(item, sources=[{'url': 'https://example.org/different'}],
                     for_humans='', for_ai='', box_effects={'human':'none','ai':'none'})
        apply_current_source_corrections([other], '2026-W50')
        self.assertEqual(other['for_humans'], '')
        self.assertEqual(other['for_ai'], '')

    def test_proposed_outcome_instruction_keeps_qualification(self):
        from news_reading import INSTRUCTIONS
        self.assertIn('concrete proposed outcome', INSTRUCTIONS)
        self.assertIn('if when not yet realised', INSTRUCTIONS)
