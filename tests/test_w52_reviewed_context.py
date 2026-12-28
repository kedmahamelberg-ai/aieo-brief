import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from editorial_corrections import apply_corrections
from news_reading import prepare_display


class ReviewedContext(unittest.TestCase):
    def test_only_empty_context_in_the_reviewed_article(self):
        for note in json.loads((ROOT / 'data/editorial/w52-reviewed-context.json').read_text()):
            field = note['field']
            axis = 'human' if field == 'for_humans' else 'ai'
            row = dict(kind='news', key=note['key'], headline=note['headline'],
                       sources=[dict(url=note['source_urls'][0])], has_editorial=True,
                       box_effects=dict(ai='none', human='none'), for_ai='', for_humans='')
            for change in ({'sources': []}, {'has_editorial': False}, {'headline': 'Changed'},
                           {field: 'Reviewed wording'}, {'box_effects': {axis: 'gain'}}):
                item = dict(row, **change)
                apply_corrections([item], ROOT)
                self.assertEqual(item, dict(row, **change))
            prepare_display(apply_corrections([row], ROOT))
            self.assertEqual(row[field], note['text'])
            self.assertEqual(row[axis + '_label'], 'Context')
            self.assertLessEqual(len(row[field].split()), 25)

    def test_exact_unresolved_box_only(self):
        for review in json.loads((ROOT / 'data/editorial/w52-effect-reviews.json').read_text()):
            field = review['field']
            axis = 'human' if field == 'for_humans' else 'ai'
            row = dict(kind='news', key=review['key'], headline=review['headline'],
                       sources=[dict(url=review['source_urls'][0])], has_editorial=True,
                       box_effects={'human':'none', 'ai':'none', axis:'unresolved'},
                       **{field:review['before']})
            for change in ({'sources': []}, {'has_editorial': False}, {'headline': 'Changed'},
                           {field:'New text'}, {'box_effects':{axis:'gain'}}):
                item = dict(row, **change)
                apply_corrections([item], ROOT)
                self.assertEqual(item, dict(row, **change))
            prepare_display(apply_corrections([row], ROOT))
            self.assertEqual(row[field], review['after'])
            self.assertEqual(row[axis + '_direction'], review['direction'])
