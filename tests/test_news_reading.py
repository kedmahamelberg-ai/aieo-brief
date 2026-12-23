"""News wording must pass readability and then original-source grounding."""
import copy
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
import tempfile
from jinja2 import ChoiceLoader, DictLoader, Environment, FileSystemLoader

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import editorial_corrections
import news_reading
from source_evidence_quality import assess_body
from test_editorial_recovery import engine, news, fixture, accepted_review
from validate_public_site import validate_news_layout, validate_news_boxes


class NewsReading(unittest.TestCase):
    def test_impact_boxes_distinguish_missing_evidence_from_measured_results(self):
        for field in ('for_humans', 'for_ai'):
            for wording in ('The source describes no effect on students.',
                            'The story identifies no specific effect on AI tools.',
                            'The source gives no specific change for readers.',
                            'For AI tools, the source states none.'):
                self.assertIn(field, news_reading.style_problem({field: wording}))
            for wording in ('', 'Researchers measured no change in test scores.',
                            'The trial found no effect on reading speed.'):
                self.assertFalse(news_reading.style_problem({field: wording}))

    def test_multisource_population_scope(self):
        draft, sources = fixture()
        sources.append(dict(sources[0], source_number=2,
                            evidence='More than 300 people attended, including international organizations.'))
        with patch.object(engine, 'call_json', return_value=accepted_review()) as model:
            engine.review_scope(draft, sources, news=True)
        prompt = model.call_args.args[0]
        self.assertIn('keep each count with its source, qualifier and group', prompt)
        self.assertIn('More than 300 people attended', prompt)

    def test_review_keeps_the_population_and_middle_value(self):
        draft, sources = fixture()
        sources[0]['evidence'] += ' Out of eleven journals, nine formed the group with a median of 244 days.'
        with patch.object(engine, 'call_json', return_value=accepted_review()) as model:
            engine.review_scope(draft, sources, news=True)
        prompt = model.call_args.args[0]
        self.assertIn('Keep each statistic with the group it describes', prompt)
        self.assertIn('describe the middle value in order', prompt)
        self.assertIn('nine formed the group', prompt)

    def test_box_verdict_placeholders_and_source_bound_context(self):
        for text in ('Human outcome: none is stated; context.',
                     'Change to AI tools or their use: none is stated; context.'):
            self.assertTrue(news_reading.style_problem({'for_ai': text}))
        row = {'key': 'event:7a69d208-4c78-40a4-959d-68fe3255a763', 'kind': 'news',
               'sources': [{'url': 'https://www.semafor.com/article/12/14/2026/microsoft-president-joins-growing-calls-for-ai-regulation'}]}
        editorial_corrections.apply_corrections([row], ROOT)
        news_reading.prepare_display([row])
        validate_news_boxes(row)
        self.assertIn('lawmakers', row['for_humans'])
        self.assertIn('Microsoft', row['for_ai'])
        row['sources'] = []
        with self.assertRaisesRegex(ValueError, 'source changed'):
            editorial_corrections.apply_corrections([row], ROOT)

    def test_french_percent_range_keeps_both_endpoints_without_inventing_values(self):
        draft,sources=fixture()
        sources[0]['evidence'] += ' Entre 60 et 75 % des adultes; gains potentiels de +0,2 à 0,6 % par an.'
        draft['what_happened']='Between 60% and 75% of adults used AI, with possible annual gains of 0.2% to 0.6%.'
        engine.validate_draft(draft,sources)
        for wording in ('74% of adults used AI.', 'Possible annual gains were 0.3%.'):
            draft['what_happened']=wording
            with self.subTest(wording=wording),self.assertRaises(engine.EditorialError) as caught:
                engine.validate_draft(draft,sources)
            self.assertEqual(caught.exception.code,'unsupported_number')

    def test_french_dot_grouping_requires_an_explicit_person_count(self):
        aliases=engine.source_numeric_aliases('Plus de 71.600 adultes ont répondu.')
        self.assertIn('71,600',aliases)
        self.assertIn('71600',aliases)
        for text in ('71.600%', '71.600 metres', '71.600'):
            self.assertNotIn('71,600',engine.source_numeric_aliases(text))

    def test_half_hour_alias_is_exact_and_excludes_longer_durations(self):
        draft,sources=fixture()
        sources[0]['evidence'] += ' 响应时长从原来的半小时压缩至5分钟以内。'
        draft['what_happened']='The reported response time fell from 30 minutes to under five.'
        engine.validate_draft(draft,sources)
        draft['what_happened']='The reported response time fell from 60 minutes to under five.'
        with self.assertRaises(engine.EditorialError) as caught:engine.validate_draft(draft,sources)
        self.assertEqual(caught.exception.code,'unsupported_number')
        self.assertNotIn('30',engine.source_numeric_aliases('一个半小时'))
        self.assertNotIn('30',engine.source_numeric_aliases('半天'))

    def test_internal_country_abbreviation_is_not_a_second_box_sentence(self):
        text='Some foreign models might become harder for U.S. developers to access, potentially increasing their use of proprietary products from a handful of domestic labs.'
        self.assertLessEqual(len(text.split()),25)
        self.assertEqual(news_reading.style_problem({'for_humans':text}),'')
        self.assertTrue(news_reading.style_problem({'for_humans':'Access is limited in the U.S. Developers need alternatives.'}))
        self.assertTrue(news_reading.style_problem({'for_humans':'Some developers face limits. They need alternatives.'}))
        self.assertTrue(news_reading.style_problem({'for_humans':' '.join(['word']*26)+'.'}))

    def test_source_full_width_percent_keeps_exact_value_and_unit(self):
        draft, sources = fixture()
        sources[0]['evidence'] += ' 服务零售额同比增长5％。'
        draft['what_happened'] = 'Service retail sales grew by 5%.'
        engine.validate_draft(draft, sources)
        draft['what_happened'] = 'Service retail sales grew by 50%.'
        with self.assertRaises(engine.EditorialError) as caught:
            engine.validate_draft(draft, sources)
        self.assertEqual(caught.exception.code, 'unsupported_number')

    def test_chinese_suffix_count_needs_classifier_and_preserves_boundary(self):
        draft, sources = fixture()
        sources[0]['evidence'] += ' 开幕式代表千余人参加。'
        draft['what_happened'] = 'More than 1,000 representatives attended the opening.'
        engine.validate_draft(draft, sources)
        draft['what_happened'] = 'More than 10,000 representatives attended the opening.'
        with self.assertRaises(engine.EditorialError) as caught:
            engine.validate_draft(draft, sources)
        self.assertEqual(caught.exception.code, 'unsupported_number')
        for text in ('千余', '千万不能', '数千余年', '三千余人', '两千余人', '数千余人'):
            self.assertNotIn('1000', engine.source_numeric_aliases(text))

    def test_model_label_does_not_authorize_parameter_expansion(self):
        draft, sources = fixture()
        sources[0]['evidence'] += ' The company uses its 70B model.'
        for wording in ('70 billion parameters', '70-billion-parameter model'):
            draft['what_happened'] = 'The company uses a model with ' + wording + '.'
            with self.subTest(wording=wording), self.assertRaises(engine.EditorialError) as caught:
                engine.validate_draft(draft, sources)
            self.assertEqual(caught.exception.code, 'unsupported_number')
        sources[0]['evidence'] += ' It explicitly has 70 billion parameters.'
        engine.validate_draft(draft, sources)

    def test_neutral_vocabulary_contract_reaches_writer_and_final_reviewer(self):
        import claim_grounding
        self.assertIn(news_reading.VOCABULARY_INSTRUCTIONS, news_reading.INSTRUCTIONS)
        self.assertIn(news_reading.VOCABULARY_INSTRUCTIONS, claim_grounding.INSTRUCTIONS)
        draft, sources = fixture()
        with patch.object(engine, 'call_json', return_value=accepted_review()) as model:
            engine.review_scope(draft, sources, news=True)
        self.assertIn(news_reading.VOCABULARY_INSTRUCTIONS, model.call_args.args[0])
        self.assertIn('Every such substantive clause still needs original-source support',
                      model.call_args.args[0])

    def test_vocabulary_convention_does_not_accept_added_system_capability(self):
        draft, sources = fixture()
        review = accepted_review()
        review['no_unstated_effects'] = False
        review['reason'] = 'Neutral vocabulary does not support a new capability or benefit.'
        with patch.object(engine, 'call_json', return_value=review):
            with self.assertRaises(engine.EditorialError):
                engine.review_scope(draft, sources, news=True)

    def test_changed_publisher_source_does_not_inherit_old_article_lock(self):
        eid='00000000-0000-0000-0000-000000000001'
        release={'evidence':[{'event_id':eid,'event_date':'2026-11-20','sources':[{'url':'https://publisher.example/new'}]}],
                 'complete_content':False,'content_sha256':'edition','release_id':'2026-W47'}
        sym={'evidence':[{'event_id':eid}]}
        source={'source_number':1,'publisher':'Source','headline':'Article','evidence':'Complete source text.'}
        with tempfile.TemporaryDirectory() as folder, patch.object(news,'ROOT',Path(folder)), \
             patch.object(news,'corrections',return_value={'event:'+eid:{'what_happened':'Earlier article'}}), \
             patch.object(news,'is_locked',return_value=True), \
             patch.object(news,'reviewed_source_url_sets',return_value={'event:'+eid:{('https://publisher.example/old',)}}), \
             patch.object(news,'fixed_relationship',return_value={'axes':{'evidence_complete':True}}), \
             patch.object(news,'source_payload',return_value=[source]), \
             patch.object(news,'fingerprint',return_value='input'),patch.object(news,'version_valid',return_value=False):
            selected,_,_=news.candidates(release,sym,({}, {}, {},{}))
        self.assertEqual([item['eid'] for item in selected],[eid])

    def test_fused_comma_is_rejected_in_all_public_news_copy(self):
        for field in ('what_happened', 'body_paragraphs', 'for_ai'):
            with self.subTest(field=field):
                draft = {field: ['The model has weights,the settings learned during training.']
                         if field == 'body_paragraphs' else 'The model has weights,the settings learned during training.'}
                self.assertIn('space after the comma', news_reading.draft_punctuation_problem(draft))
        self.assertEqual(news_reading.draft_punctuation_problem({'what_happened': 'The company raised $1,234.'}), '')

    def test_chinese_event_ordinal_does_not_hide_a_supported_article(self):
        draft, sources = fixture()
        sources[0]['evidence'] += ' 第十四届论坛呼吁合作。'
        draft['what_happened'] = 'The 14th forum called for cooperation.'
        self.assertEqual(engine.validate_draft(draft, sources)['what_happened'], draft['what_happened'])
        draft['what_happened'] = 'The 15th forum called for cooperation.'
        with self.assertRaises(engine.EditorialError) as caught:
            engine.validate_draft(draft, sources)
        self.assertEqual(caught.exception.code, 'unsupported_number')

    def test_box_only_correction_allows_a_first_summary_but_withholding_stays_locked(self):
        eid='00000000-0000-0000-0000-000000000001'
        release={'evidence':[{'event_id':eid,'event_date':'2026-11-08'}],
                 'complete_content':False,'content_sha256':'edition','release_id':'2026-W45'}
        sym={'evidence':[{'event_id':eid}]}
        source={'source_number':1,'publisher':'Source','headline':'Article','evidence':'Complete source text.'}
        for correction, expected in (({'for_ai':'No AI outcome is described.','location_label':'Japan','box_effects':{'human':'none','ai':'none'}},1),
                                     ({'has_editorial':False},0), ({},0)):
            with self.subTest(correction=correction), tempfile.TemporaryDirectory() as folder:
                root=Path(folder)
                with patch.object(news,'ROOT',root), patch.object(news,'corrections',return_value={'event:'+eid:correction}), \
                     patch.object(news,'is_locked',return_value=True), patch.object(news,'fixed_relationship',return_value={'axes':{'evidence_complete':True}}), \
                     patch.object(news,'source_payload',return_value=[source]), patch.object(news,'fingerprint',return_value='input'), \
                     patch.object(news,'version_valid',return_value=False):
                    selected,_,_=news.candidates(release,sym,({}, {}, {},{}))
                self.assertEqual(len(selected),expected)

    def test_all_weekly_pages_put_limits_last_and_hide_internal_status(self):
        archive=json.loads((ROOT/'data/archive/stories.json').read_text())['stories']
        rows=[copy.deepcopy(r) for r in archive if r.get('kind')=='news' and r.get('edition')=='2026-W45']
        editorial_corrections.apply_corrections(rows)
        news_reading.prepare_display(rows)
        env=Environment(loader=ChoiceLoader([DictLoader({
            'base.html':'{% block content %}{% endblock %}',
            'components.html':'{% macro actions(a,b=false) %}{% endmacro %}{% macro ad(a) %}{% endmacro %}',
            'conversation.html':'{% macro conversation(a) %}{% endmacro %}'
        }),FileSystemLoader(str(ROOT/'templates'))]),autoescape=True)
        template=env.get_template('story.html')
        for row in rows:
            with self.subTest(key=row['key']):
                html=template.render(story=row,related=[],local=lambda x:x)
                self.assertNotIn('Evidence incomplete',html)
                self.assertNotIn('Evidence incomplete',(row['human_label'],row['ai_label']))
                validate_news_layout(html)
                if row['event_id'] in ('542e3c89-8ff0-4db5-8976-93960a906859',
                                        '5b24ae60-bccc-48c8-ba54-4996bb4b3f89',
                                        '91aa2239-be4b-40e1-817a-0c4a79792a9f',
                                        '02fa8350-ffe4-4622-bff6-3889ac3c987a'):
                    self.assertTrue(row['has_editorial'])
                    self.assertIn('<h2>What happened</h2>',html)

    def test_display_restores_neutral_labels_and_keeps_the_reading(self):
        row={'kind':'news','human_direction':'gain','human_label':'Benefits reported',
             'for_humans':'Staff say the tool saves time.', 'ai_direction':'unresolved',
             'ai_label':'Evidence incomplete','for_ai':'The plan proposes wider AI use in public services.'}
        news_reading.prepare_display([row])
        self.assertEqual(row['ai_label'],'Context')
        self.assertEqual(row['ai_direction'],'unresolved')
        self.assertEqual(row['for_ai'],'The plan proposes wider AI use in public services.')
        self.assertEqual(row['human_label'],'Benefits')

    def test_reviewed_effects_replace_stale_benefits_independently(self):
        row={'kind':'news','key':'example','human_direction':'gain','ai_direction':'gain',
             'for_humans':'People could lose access to services.',
             'for_ai':'The firm could reach more customers.',
             'box_effects':{'human':'loss','ai':'gain'}}
        news_reading.prepare_display([row])
        self.assertEqual((row['human_label'],row['ai_label']),('Risks','Benefits'))
        validate_news_boxes(row)
        row['human_label']='Benefits'
        with self.assertRaises(ValueError):validate_news_boxes(row)

    def test_news_cannot_pass_without_both_independent_box_readings(self):
        draft,sources=fixture()
        for effects in (None, {'human':'loss'}, {'human':'loss','ai':'gain'}):
            review=accepted_review()
            review['box_effects']=effects
            with self.subTest(effects=effects),patch.object(engine,'call_json',return_value=review):
                with self.assertRaises(engine.EditorialError):
                    engine.review_scope(draft,sources,news=True)

    def test_final_source_review_carries_effects_to_display(self):
        draft,sources=fixture()
        review=accepted_review()
        with patch.object(engine,'call_json',return_value=review):
            proof=engine.review_scope(draft,sources,news=True)
        self.assertEqual(proof['box_effects'],{'human':'loss','ai':'none'})
        row={'kind':'news',**draft,'box_effects':proof['box_effects'],
             'human_direction':'gain','ai_direction':'gain'}
        news_reading.prepare_display([row])
        self.assertEqual((row['human_label'],row['ai_label']),('Risks','Context'))

    def test_missing_effect_review_cannot_write_to_database(self):
        import hashlib
        from unittest.mock import Mock
        draft,_=fixture()
        proof={'scope_review':{'grounding':{
            'version':engine.claim_grounding.VERSION,
            'public_sha256':hashlib.sha256(json.dumps(engine.claim_grounding.units(draft),sort_keys=True,ensure_ascii=False).encode()).hexdigest()}}}
        client=Mock()
        with self.assertRaises(ValueError):news.persist(client,{'reuse':False},{},draft,proof)
        client.table.assert_not_called()

    def test_boxes_stay_short_without_turning_plans_into_results(self):
        for value in ('The author says AI could help workers.',
                      'The columnist argues AI may take jobs.',
                      'AI may help. Workers still need checks.',
                      'AI '+'can '*24+'help.'):
            self.assertTrue(news_reading.style_problem({'for_humans':value}),value)
        self.assertFalse(news_reading.style_problem({
            'for_humans':'AI could save workers time, but wrong answers may cause harm.'}))

    def test_live_problem_articles_have_complete_labels_and_mixed_risks(self):
        rows=copy.deepcopy(json.loads((ROOT/'data/archive/stories.json').read_text())['stories'])
        editorial_corrections.apply_corrections(rows)
        news_reading.prepare_display(rows)
        by_id={r.get('event_id'):r for r in rows}
        small=by_id['abc3e322-ff0e-4bda-8007-eea965a10fcc']
        self.assertEqual((small['human_label'],small['ai_label']),('Benefits and risks','Context'))
        market=by_id['4ce57a9c-cfde-45cf-bc27-2a7936acd845']
        self.assertEqual((market['human_label'],market['ai_label']),('Risks','Risks'))
        court=by_id['2c1a78f9-bb97-48a9-8042-da3f0eae4437']
        self.assertEqual((court['human_label'],court['ai_label']),('Risks','Benefits'))

    def test_empty_reading_does_not_claim_the_source_has_no_effect(self):
        env=Environment(loader=ChoiceLoader([DictLoader({
            'base.html':'{% block content %}{% endblock %}',
            'components.html':'{% macro actions(a,b=false) %}{% endmacro %}{% macro ad(a) %}{% endmacro %}',
            'conversation.html':'{% macro conversation(a) %}{% endmacro %}'
        }),FileSystemLoader(str(ROOT/'templates'))]),autoescape=True)
        row={'kind':'news','headline':'Example','sources':[{'url':'https://example.com','publisher':'Source'}],
             'market_label':'Canada · USA','markets':['CA','US'],'has_editorial':False,
             'human_direction':'none','ai_direction':'none','for_humans':'','for_ai':''}
        news_reading.prepare_display([row])
        html=env.get_template('story.html').render(story=row,related=[],local=lambda x:x)
        self.assertNotIn('The article does not describe',html)
        self.assertIn('A checked Brief article is not available yet.',html)
        self.assertNotIn('Canada · USA',html)
        self.assertNotIn('Discovery market does not mean the event happened there.',html)
        self.assertIn('href="https://example.com"',html)
        self.assertNotIn('class="axis-grid"',html)
        row['location_label']='Research locations: Brazil · USA'
        html=env.get_template('story.html').render(story=row,related=[],local=lambda x:x)
        self.assertNotIn('Research locations: Brazil · USA',html)
        self.assertNotIn('Discovery feeds: Canada · USA',html)

    def test_missing_labels_in_html_are_rejected(self):
        raw='<section class="axis-grid"><div class="axis-note gain"><h3>FOR PEOPLE</h3><p>Text.</p></div><div class="axis-note none"><h3>FOR AI TOOLS AND COMPANIES</h3><strong>Context</strong><p>Text.</p></div></section>'
        with self.assertRaises(ValueError):validate_news_layout(raw)

    def test_publication_rejects_early_limits_and_status_badges(self):
        for raw in ('<div class="axis-grid"><strong>Evidence incomplete</strong></div>',
                    '<h2>Reading notes</h2><div class="axis-grid"><h3>FOR PEOPLE</h3><h3>FOR AI TOOLS AND COMPANIES</h3><summary>Original sources</summary></div>'):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                validate_news_layout(raw)

    def test_news_rewrite_is_followed_by_full_source_review(self):
        good, sources = fixture()
        bad = copy.deepcopy(good)
        bad['for_humans'] = 'Governance improves operational capabilities at scale.'
        public = {k: copy.deepcopy(good[k]) for k in good if k != 'support'}
        with patch.object(engine, 'call_json', side_effect=[bad, public, accepted_review()]) as model:
            result, _ = engine.write_story({}, {}, sources)
        self.assertEqual(result['for_humans'], good['for_humans'])
        self.assertEqual([c.kwargs['stage'] for c in model.call_args_list],
                         ['draft', 'reading_level', 'scope_review'])
        self.assertIn(sources[0]['evidence'][:42], model.call_args_list[-1].args[0])

    def test_review_rejects_unexplained_language_even_when_facts_pass(self):
        draft, sources = fixture()
        for value in (False, None):
            review = accepted_review()
            if value is None:
                review.pop('plain_english')
            else:
                review['plain_english'] = value
            with self.subTest(value=value), patch.object(engine, 'call_json', return_value=review):
                with self.assertRaises(engine.EditorialError):
                    engine.review_scope(draft, sources)

    def test_news_gate_rejects_meta_copy_jargon_and_dense_sentences(self):
        for value in ('This explains the topic in plain terms.',
                      'AI operators gain deployment capabilities.',
                      'People ' + 'often ' * 28 + 'benefit.'):
            with self.subTest(value=value):
                self.assertTrue(news_reading.style_problem({'for_humans': value}))
        self.assertFalse(news_reading.style_problem({'for_humans': '', 'for_ai': ''}))

    def test_readable_edit_still_fails_if_meaning_changes(self):
        good, sources = fixture()
        bad = copy.deepcopy(good)
        bad['for_humans'] = 'Governance matters.'
        changed = {k: copy.deepcopy(good[k]) for k in good if k != 'support'}
        changed['for_humans'] = 'AI makes every musician rich.'
        review = accepted_review(changed)
        review.update(no_unstated_effects=False, reason='Invented benefit for all musicians.')
        with patch.object(engine, 'call_json', side_effect=[copy.deepcopy(bad), changed, review] * 3):
            with self.assertRaises(engine.EditorialError):
                engine.write_story({}, {}, sources)

    def test_every_current_edition_story_has_both_reviewed_boxes(self):
        archive = json.loads((ROOT / 'data/archive/stories.json').read_text())['stories']
        current = {r['key'] for r in archive if r.get('kind') == 'news' and r.get('edition') == '2026-W45'}
        audit = json.loads((ROOT / 'data/editorial/concise-box-corrections-2026-11-13.json').read_text())
        # The archive can retire a story while retaining its historical audit.
        self.assertTrue(current.issubset({r['key'] for r in audit['news']}))
        self.assertEqual(len(audit['news']), 74)
        for row in audit['news']:
            with self.subTest(key=row['key']):
                self.assertTrue(row['after']['for_humans'])
                self.assertTrue(row['after']['for_ai'])
                self.assertFalse(news_reading.style_problem(row['after']))
                self.assertTrue(row['retained_source_sha256'])
                self.assertEqual(editorial_corrections.is_locked(row['key']), row['key'] not in editorial_corrections.recoverable_keys())
                item=next((r for r in archive if r['key']==row['key']),None)
                if item is None:
                    continue
                item=copy.deepcopy(item)
                editorial_corrections.apply_corrections([item])
                news_reading.prepare_display([item])
                validate_news_boxes(item)
                if row['reading_scope'] == 'full_article_unavailable' and not item.get('has_editorial'):
                    self.assertFalse(item['has_editorial'])
                    self.assertFalse(item['body_paragraphs'])
                    self.assertFalse(item['evidence_complete'])

    def test_access_gates_and_navigation_cannot_pass_as_complete_articles(self):
        cases = ['La suite de cet article est réservée à nos abonnés. ' * 4,
                 '正文\n更多内容请看：\n全文｜报告 ' * 4,
                 '当前位置：首页>正文\nProduced By CMS ' * 4,
                 '相关链接：\n' + '\n'.join('- 政府部门' for _ in range(25))]
        for text in cases:
            with self.subTest(text=text):
                self.assertFalse(assess_body({'body_text': text, 'content_basis': 'full_source'})['usable_complete_body'])
        notice = 'The library invites students to discuss artificial intelligence on Wednesday. The notice gives the time, venue and entry requirements.'
        self.assertTrue(assess_body({'body_text': notice, 'content_basis': 'full_source'})['usable_complete_body'])


if __name__ == '__main__':
    unittest.main()
