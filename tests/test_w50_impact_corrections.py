import json
from pathlib import Path
import unittest
from build_site import apply_current_source_corrections
from news_reading import prepare_display, style_problem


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

    def test_hangzhou_correction_requires_both_reviewed_sources(self):
        item = {'key': 'event:60a7f4bc-a9d5-4a8c-8bb3-ca9dab149e5a',
                'kind': 'news', 'edition': '2026-W50', 'has_editorial': True,
                'sources': [{'url':'https://cn.chinadaily.com.cn/a/202612/11/WS6b1b9f2fe4b0e14252fd0db2.html'},
                            {'url':'https://ori.hangzhou.com.cn/ornews/content/2026-12/11/content_9413464.htm'}],
                'for_humans':'Sharing could help smaller firms.', 'for_ai':'',
                'human_direction':'gain', 'ai_direction':'none',
                'box_effects':{'human':'gain','ai':'none'}}
        apply_current_source_corrections([item], '2026-W50')
        prepare_display([item])
        self.assertIn('sharing foundational AI models and datasets', item['for_ai'])
        self.assertEqual(item['ai_direction'], 'gain')

    def test_colonoscopy_box_shows_benefit_and_risk(self):
        item = {'key': 'event:1bd3a4e2-390a-4761-ac02-0d1aaa652656',
                'kind': 'news', 'edition': '2026-W50', 'has_editorial': True,
                'sources': [{'url': 'https://bidmc.org/news-stories/all-news-stories/news/2026/12/doctors-ai-endoscopy-lessons-from-autopilot'}],
                'for_humans': '', 'for_ai': '', 'human_direction': 'none',
                'ai_direction': 'none', 'box_effects': {'human': 'none', 'ai': 'none'}}
        apply_current_source_corrections([item], '2026-W50')
        prepare_display([item])
        self.assertIn('more precancerous polyps', item['for_humans'])
        self.assertIn('fell after prolonged use', item['for_humans'])
        self.assertEqual(item['box_effects'], {'human': 'mixed', 'ai': 'mixed'})
        self.assertEqual(item['human_label'], 'Benefits and risks')

    def test_all_w50_impact_corrections_pass_public_box_style(self):
        root = Path(__file__).resolve().parents[1]
        for name in ('w50-impact-corrections-2026-12-14.json',
                     'w50-impact-followup-2026-12-14.json'):
            entries = json.loads((root / 'data/editorial' / name).read_text())['news']
            for entry in entries:
                with self.subTest(key=entry['key']):
                    self.assertEqual(style_problem(entry['after']), '')

    def test_proposed_outcome_instruction_keeps_qualification(self):
        from news_reading import INSTRUCTIONS
        self.assertIn('concrete proposed outcome', INSTRUCTIONS)
        self.assertIn('if when not yet realised', INSTRUCTIONS)
