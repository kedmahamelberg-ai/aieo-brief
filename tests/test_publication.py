import copy,json,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'scripts'))
from brief_contract import validate_pair,load_config,digest,PROMPT_VERSION
from build_site import cards,version_valid,clean_body_paragraphs,completed_news,recent_completed_news,apply_current_source_corrections
from generate_editorial_stories import source_payload,candidates
from source_evidence_quality import evidence_chunks
from editorial_engine import validate_draft,compile_evidence,review_scope,EditorialError
from validate_public_site import inspect_json,validate_home_news_coverage
class Publication(unittest.TestCase):
 def test_new_edition_keeps_previous_completed_articles_on_home(self):
  def article(key,edition,complete=True):
   return {'key':key,'kind':'news','edition':edition,'has_editorial':complete,
           'what_happened':'Account','body_paragraphs':['Checked detail']}
  current=[article('new','2026-W47')]
  archive=[article('new','2026-W47'),article('previous','2026-W46'),
           article('older','2026-W45'),article('unfinished','2026-W46',False)]
  self.assertEqual([x['key'] for x in recent_completed_news(current,archive)],['previous'])
 def test_home_reading_feed_excludes_unfinished_source_records(self):
  rows=[{'key':'ready','has_editorial':True,'what_happened':'Checked account','body_paragraphs':['Source detail']},
        {'key':'source-only','has_editorial':False,'what_happened':'','body_paragraphs':[]},
        {'key':'thin','has_editorial':True,'what_happened':'Checked account','body_paragraphs':[]}]
  self.assertEqual([row['key'] for row in completed_news(rows)],['ready'])
 def test_current_week_directional_labels_have_supporting_readings(self):
  from editorial_corrections import apply_corrections
  stories=json.loads((ROOT/'data/archive/stories.json').read_text())['stories']
  current=[copy.deepcopy(x) for x in stories if x.get('kind')=='news' and x.get('edition')=='2026-W45']
  apply_corrections(current,ROOT)
  self.assertTrue(current)
  corrected={'5977c536-b34d-40a0-92be-46e4c51b1a63','7f5ca246-99a6-4209-8914-478d532629f8',
             '5b24ae60-bccc-48c8-ba54-4996bb4b3f89','eab4592c-7b02-4e3a-9d56-b3f89fefdcf8'}
  self.assertFalse([(x['event_id'],side) for x in current if x['event_id'] in corrected
                    for side in ('human','ai') if not x.get('for_humans' if side=='human' else 'for_ai')])
  satire=next(x for x in current if x['event_id']=='5977c536-b34d-40a0-92be-46e4c51b1a63')
  self.assertEqual((satire['claim_status'],satire['ai_direction']),('opinion','none'))
  self.assertIn('fictional',satire['what_happened'].lower())
  children=next(x for x in current if x['event_id']=='7f5ca246-99a6-4209-8914-478d532629f8')
  self.assertEqual(children['ai_direction'],'none')
 def test_source_bound_direction_correction_keeps_reviewed_story(self):
  from editorial_corrections import reading_proof
  proof=reading_proof('event:5977c536-b34d-40a0-92be-46e4c51b1a63',ROOT)
  row={'event_id':proof['event_id'],'axes':{'human':{'direction':'mixed'},'ai':{'direction':'none'}},
       'evidence_basis_summary':{'source_fingerprints':proof['source_fingerprints']}}
  event={'sources':[{'url':url} for url in proof['source_urls']]}
  release={'release_id':'2026-W45','content_sha256':'revised-public-projection'}
  version={'publication_status':'published','evidence_basis_summary':{'prompt_version':PROMPT_VERSION,
           'axes_sha256':'prior-axes','release_id':'2026-W45','source_release_sha256':'prior-public-projection'}}
  self.assertTrue(version_valid(version,row,release,event))
  changed=copy.deepcopy(row);changed['evidence_basis_summary']['source_fingerprints']={'source':'changed'}
  self.assertFalse(version_valid(version,changed,release,event))
 def test_summary_reuse_requires_identical_event_and_relationship_provenance(self):
  from brief_contract import editorial_source_fingerprint, PROMPT_VERSION, digest
  event={'event_id':'one','sources':[{'article_id':'a'}]}
  row={'event_id':'one','axes':{'human':{'direction':'gain'}},'evidence_basis_summary':{'source_fingerprints':{'a':'original'}}}
  old='old-release-hash'; release={'release_id':'2026-W43','content_sha256':'new-release-hash'}
  version={'publication_status':'preview','evidence_basis_summary':{'prompt_version':PROMPT_VERSION,'axes_sha256':digest(row['axes']),'release_id':'2026-W43','source_release_sha256':old}}
  proof={old:{'one':editorial_source_fingerprint(event,row)}}
  self.assertTrue(version_valid(version,row,release,event,proof))
  changed=copy.deepcopy(row);changed['evidence_basis_summary']['source_fingerprints']['a']='changed'
  self.assertFalse(version_valid(version,changed,release,event,proof))
  self.assertFalse(version_valid(version,row,release,{**event,'event_title':'changed'},proof))
  version['evidence_basis_summary']['editorial_source_fingerprint']=proof[old]['one']
  self.assertTrue(version_valid(version,row,release,event))
  self.assertFalse(version_valid(version,row,{**release,'release_id':'other-week'},event))
 def test_checked_article_survives_new_axis_reading_only_with_same_full_sources(self):
  from brief_contract import editorial_content_fingerprint
  event={'event_id':'one','event_title':'An unchanged development',
         'sources':[{'article_id':'a','url':'https://example.org/full'}]}
  row={'event_id':'one','axes':{'human':{'direction':'gain','evidence':'Earlier reading'},
                                 'ai':{'direction':'none','evidence':'Earlier reading'}},
       'sources':[{'article_id':'a','url':'https://example.org/full'}],
       'evidence_basis_summary':{'source_fingerprints':{'a':'body-hash'},
                                 'source_quality':{'a':{'usable_complete_body':True,'body_sha256':'body-hash'}}}}
  release={'release_id':'2026-W49','content_sha256':'new-global-release'}
  version={'publication_status':'preview','evidence_basis_summary':{
      'prompt_version':PROMPT_VERSION,'release_id':'2026-W49',
      'source_release_sha256':'old-global-release',
      'axes_sha256':digest(row['axes']),
      'editorial_content_fingerprint':editorial_content_fingerprint(event,row)}}
  reread=copy.deepcopy(row)
  reread['axes']['human']['evidence']='A revised independent reading'
  reread['axes']['human']['direction']='mixed'
  self.assertTrue(version_valid(version,reread,release,event))
  changed=copy.deepcopy(reread)
  changed['evidence_basis_summary']['source_fingerprints']['a']='new-body-hash'
  self.assertFalse(version_valid(version,changed,release,event))
  self.assertFalse(version_valid(version,reread,release,{**event,'event_title':'A different development'}))
  self.assertFalse(version_valid(version,reread,{**release,'release_id':'2026-W50'},event))
 def test_legacy_recovery_requires_original_accepted_version_proof(self):
  from brief_contract import editorial_content_fingerprint
  event={'event_id':'one','sources':[{'article_id':'a','url':'https://example.org/full'}]}
  row={'event_id':'one','axes':{'human':{'direction':'mixed'},'ai':{'direction':'gain'}},
       'sources':[{'article_id':'a','url':'https://example.org/full'}],
       'evidence_basis_summary':{'source_fingerprints':{'a':'body-hash'}}}
  release={'release_id':'2026-W49','content_sha256':'new-release'}
  version={'publication_status':'preview','evidence_basis_summary':{
      'prompt_version':PROMPT_VERSION,'release_id':'2026-W49',
      'source_release_sha256':'old-release','axes_sha256':'old-axes',
      'editorial_source_fingerprint':'accepted-original-version'}}
  proof={'old-release':{'one':{
      'editorial_source_fingerprint':'accepted-original-version',
      'editorial_content_fingerprint':editorial_content_fingerprint(event,row)}}}
  with patch('build_site.legacy_content_proofs',return_value=proof):
   self.assertTrue(version_valid(version,row,release,event))
   changed=copy.deepcopy(row)
   changed['evidence_basis_summary']['source_fingerprints']['a']='changed-body'
   self.assertFalse(version_valid(version,changed,release,event))
   forged=copy.deepcopy(version)
   forged['evidence_basis_summary']['editorial_source_fingerprint']='other-version'
   self.assertFalse(version_valid(forged,row,release,event))
 def test_private_retry_feedback_is_not_source_identity(self):
  from brief_contract import editorial_content_fingerprint,editorial_source_fingerprint
  event={'event_id':'one','event_title':'Same reporting'}
  retry={**event,'prior_review_feedback':'Private correction advice','draft_seed':{'hint':'private'}}
  for fingerprint in (editorial_content_fingerprint,editorial_source_fingerprint):
   self.assertEqual(fingerprint(event,{}),fingerprint(retry,{}))
 def test_contaminated_legacy_content_requires_both_exact_proofs(self):
  from brief_contract import editorial_content_fingerprint
  event={'event_id':'one','event_title':'Same reporting'}
  row={'event_id':'one','axes':{'human':{'direction':'gain'},'ai':{'direction':'none'}},
       'sources':[{'article_id':'a'}],'evidence_basis_summary':{'source_fingerprints':{'a':'body'}}}
  release={'release_id':'2026-W50','content_sha256':'new'}
  version={'publication_status':'preview','evidence_basis_summary':{
      'prompt_version':PROMPT_VERSION,'release_id':'2026-W50','source_release_sha256':'old',
      'axes_sha256':'old','editorial_source_fingerprint':'accepted-source',
      'editorial_content_fingerprint':'contaminated-content'}}
  proof={'old':{'one':{'editorial_source_fingerprint':'accepted-source',
      'accepted_content_fingerprints':['contaminated-content'],
      'editorial_content_fingerprint':editorial_content_fingerprint(event,row)}}}
  with patch('build_site.legacy_content_proofs',return_value=proof):
   self.assertTrue(version_valid(version,row,release,event))
   for field in ('editorial_source_fingerprint','editorial_content_fingerprint'):
    forged=copy.deepcopy(version);forged['evidence_basis_summary'][field]='another-version'
    self.assertFalse(version_valid(forged,row,release,event))
   changed=copy.deepcopy(row);changed['evidence_basis_summary']['source_fingerprints']['a']='other-body'
   self.assertFalse(version_valid(version,changed,release,event))
 @classmethod
 def setUpClass(cls):
  cls.release=json.loads((ROOT/'data/preview/release.json').read_text());cls.sym=json.loads((ROOT/'data/preview/symbiosis.json').read_text());cls.seed=json.loads((ROOT/'data/preview/editorial.json').read_text())
 def test_110_independent_records(self):
  c=validate_pair(self.release,self.sym);self.assertEqual(sum(c['human'].values()),110);self.assertEqual(c['human'],{'gain':45,'loss':3,'mixed':26,'none':8,'unresolved':28});self.assertEqual(c['ai']['mixed'],38)
 def test_old_or_partial_classification_cannot_publish(self):
  for change in ('hash','missing','duplicate','axis'):
   sym=copy.deepcopy(self.sym)
   if change=='hash':sym['source_release_sha256']='old'
   elif change=='missing':sym['evidence'].pop()
   elif change=='duplicate':sym['evidence'][0]=sym['evidence'][1]
   else:sym['evidence'][0]['axes']['human']['direction']='enabling'
   with self.assertRaises(ValueError):validate_pair(self.release,sym)
 def test_stale_rewrite_falls_back_without_inventing_copy(self):
  seed=copy.deepcopy(self.seed);first=next(iter(seed));seed[first]['evidence_basis_summary']['axes_sha256']='old'
  records=cards(self.release,self.sym,{}, {},seed,True);row=next(x for x in records if x['event_id']==first)
  self.assertFalse(row['has_editorial']);self.assertEqual(row['headline'],row['original_headline'])
  self.assertEqual((row['for_humans'],row['for_ai'],row['reading_minutes']),('', '', 0))
  self.assertIn('No checked Brief article',row['deck'])
 def test_source_only_news_card_keeps_its_stable_brief_url(self):
  payload={'stories':[{'event_id':'e1','key':'event:e1','has_editorial':False,
                       'sources':[{'url':'https://publisher.example/article'}],'path':'story/unfinished/index.html'}],
           'complete_content':{'eligible_event_ids':['e1']}}
  article='<article data-story-card data-kind="news" data-key="event:e1" data-editorial-status="source-only"><h2><a href="story/unfinished/">Headline</a></h2></article>'
  self.assertEqual(validate_home_news_coverage(payload,'<div id="story-feed">'+article+'</div>')['source_linked_news'],1)
  with self.assertRaisesRegex(ValueError,'stable local story URL'):
   validate_home_news_coverage(payload,'<div id="story-feed">'+article.replace('story/unfinished/','https://publisher.example/article')+'</div>')
 def test_old_review_cannot_promote_new_source_only_record(self):
  row={'key':'event:91a3e3cb-d7c3-4247-b5ee-a4cd749a6294',
       'kind':'news','edition':'2026-W47','has_editorial':False,
       'sources':[{'url':'https://hitwest.ouest-france.fr/new-source'}],
       'what_happened':'','body_paragraphs':[]}
  self.assertEqual(apply_current_source_corrections([copy.deepcopy(row)],'2026-W47')[0],row)
 def test_old_review_cannot_rewrite_new_editorial_with_changed_source(self):
  row={'key':'event:91a3e3cb-d7c3-4247-b5ee-a4cd749a6294',
       'kind':'news','edition':'2026-W47','has_editorial':True,
       'sources':[{'url':'https://hitwest.ouest-france.fr/new-source'}],
       'what_happened':'A new source-checked account',
       'body_paragraphs':['New reading of this source.'],
       'for_humans':'New source-supported effect.'}
  self.assertEqual(apply_current_source_corrections([copy.deepcopy(row)],'2026-W47')[0],row)
 def test_w47_prose_corrections_apply_only_to_reviewed_sources(self):
  manifest=json.loads((ROOT/'data/editorial/w47-prose-corrections-2026-11-23.json').read_text())
  for correction in manifest['news']:
   with self.subTest(key=correction['key']):
    original={'key':correction['key'],'kind':'news','edition':'2026-W47',
              'has_editorial':True,'sources':[{'url':url} for url in correction['source_urls']]}
    actual=apply_current_source_corrections([copy.deepcopy(original)],'2026-W47')[0]
    for field,value in correction['after'].items():self.assertEqual(actual[field],value)
    changed=copy.deepcopy(original);changed['sources'][0]['url']='https://publisher.example/other-story'
    self.assertEqual(apply_current_source_corrections([changed],'2026-W47')[0],changed)
 def test_every_source_and_discovery_market_survives(self):
  records=cards(self.release,self.sym,{}, {},self.seed,True)
  self.assertEqual(sum(x['source_count'] for x in records),111)
  self.assertEqual(set(c for x in records for c in x['markets']),{'CA','CN','FR','GB','US'})
  self.assertTrue(all('evidence_text' not in json.dumps(x) for x in records))
 def test_server_keys_are_rejected(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d);(p/'config').mkdir();c=json.loads((ROOT/'config/site.json').read_text());c['supabase_publishable_key']='sb_secret_do_not_publish';(p/'config/site.json').write_text(json.dumps(c))
   with patch.dict('os.environ',{},clear=True),self.assertRaises(ValueError):load_config(p)
 def test_body_gate_uses_bytes_not_a_full_body_label(self):
  full={'evidence_basis':'full_source','evidence_text':'A source reporting a detailed account of the use of artificial intelligence in a workplace. '*8}
  partial={**full,'evidence_text':full['evidence_text']+' You have 67.94% of this article'}
  self.assertEqual(len(source_payload([full,partial])),1)
  self.assertEqual(source_payload([full])[0]['evidence'],full['evidence_text'].strip())
 def test_chunk_boundaries_cover_the_final_paragraph(self):
  text=('paragraph line\n'*2500)+'A crucial correction at the end.';chunks=evidence_chunks(text,limit=3600,overlap=160)
  covered=set()
  for c in chunks:covered.update(range(c['start'],c['end']))
  self.assertEqual(len(covered),len(text));self.assertTrue(chunks[-1]['text'].endswith('A crucial correction at the end.'))
 def test_compiled_quotes_remain_available_to_the_writer(self):
  source='A measured benefit was reported for the tested group. '*140
  with patch('editorial_engine.call_json',return_value={'note':'The tested group showed a benefit.','quotes':['A measured benefit was reported']}):
   compiled,trace=compile_evidence([{'source_number':1,'evidence':source}])
  self.assertTrue(trace);self.assertTrue(all(x['evidence_quotes'] for x in compiled));self.assertEqual(trace[-1]['end'],len(source))
 def draft(self):
  source='Researchers surveyed 142 musicians about AI. A large majority raised concerns about payment. The survey cannot represent every musician.'
  d={'editorial_headline':'Musician survey highlights concern about AI and income','editorial_deck':'Respondents describe worries about how their work is valued.','what_happened':'A survey asked 142 music professionals about AI.','why_it_matters':'The responses raise questions about fair payment.','for_humans':'Participants describe concerns.','for_ai':'The study asks about its use.','body_paragraphs':['The findings describe what respondents said, with limits on wider conclusions.'],'claim_status':'study','limitation':'A survey is not a population census.','support':[{'field':f,'source_number':1,'quote':'A large majority raised concerns about payment.'} for f in ('editorial_headline','what_happened','why_it_matters')]}
  return d,[{'source_number':1,'headline':'Musician study','evidence':source}]
 def test_chinese_budget_translates_exactly_without_authorizing_bare_or_wrong_values(self):
  for quantity,valid in [('30 million yuan',True),('30,000,000 yuan',True),
                         ('30 billion yuan',False),('30 yuan',False),
                         ('30 million yuan for 30 people',False)]:
   with self.subTest(quantity=quantity):
    d,s=self.draft();s[0]['evidence']+=' 项目计划提供3000万元支持。'
    d['body_paragraphs']=['The plan provides '+quantity+'.']
    if valid:validate_draft(d,s)
    else:
     with self.assertRaises(EditorialError) as caught:validate_draft(d,s)
     self.assertEqual(caught.exception.code,'unsupported_number')
 def test_unsupported_numbers_and_missing_support_are_rejected(self):
  d,s=self.draft();validate_draft(d,s)
  d['what_happened']='A survey asked 263 music professionals about AI.'
  with self.assertRaises(ValueError):validate_draft(d,s)
  d,s=self.draft();d['support'][0]['quote']='An invented sentence that is absent.'
  with self.assertRaises(ValueError):validate_draft(d,s)
 def test_placeholder_draft_and_public_data_are_rejected(self):
  d,s=self.draft();d['body_paragraphs'].append('limitation_note_placeholder')
  with self.assertRaises(EditorialError) as caught:validate_draft(d,s)
  self.assertEqual(caught.exception.code,'draft_placeholder')
  with self.assertRaisesRegex(ValueError,'Draft placeholder'):inspect_json({'items':[{'body_paragraphs':d['body_paragraphs']}]})
 def test_stored_placeholder_paragraph_is_dropped(self):
  body=['A sourced development.','limitation_note_placeholder','limitation_rating":"A stray model field."],','limitation_note: A duplicate caveat.','limitationynthetic_relevance_note: Duplicate caveat.','meaningful_limitation_summary_note: Another duplicate.','A supported detail.']
  self.assertEqual(clean_body_paragraphs(body),['A sourced development.','A supported detail.'])
 def test_legacy_archive_artifacts_are_removed_before_publication(self):
  from editorial_artifacts import DRAFT_MARKER,LEADING_ARTIFACT
  stories=json.loads((ROOT/'data/archive/stories.json').read_text())['stories']
  self.assertFalse([(story['key'],paragraph) for story in stories for paragraph in clean_body_paragraphs(story.get('body_paragraphs',[])) if DRAFT_MARKER.search(paragraph) or LEADING_ARTIFACT.match(paragraph)])
 def test_serialized_editorial_field_is_rejected_before_publication(self):
  for fragment in ('limitation_rating":"A stray model field."],','limitationynthetic_relevance_note: A duplicate caveat.','meaningful_limitation_summary_note: Another duplicate.'):
   d,s=self.draft();d['body_paragraphs'].append(fragment)
   with self.subTest(fragment=fragment):
    with self.assertRaises(EditorialError) as caught:validate_draft(d,s)
    self.assertEqual(caught.exception.code,'draft_placeholder')
    with self.assertRaisesRegex(ValueError,'Draft placeholder'):inspect_json({'items':[{'body_paragraphs':[fragment]}]})
 def test_scope_review_rejects_a_changed_percentage_population(self):
  d,s=self.draft()
  with patch('editorial_engine.call_json',return_value={'headline_supported':True,'population_preserved':False,'claim_status_preserved':True,'no_unstated_effects':True,'main_story_only':True,'reason':'The headline generalises a subgroup to all respondents.'}),self.assertRaises(ValueError):review_scope(d,s)
 def test_preprints_need_a_limit_and_study_status(self):
  d,s=self.draft();d['limitation']=''
  with self.assertRaises(ValueError):validate_draft(d,s,'preprint')
 def test_new_independent_axes_do_not_need_legacy_reviewed_flag(self):
  r=copy.deepcopy(self.release);eid=next(x['event_id'] for x in self.sym['evidence'] if x['axes']['evidence_complete']);r['evidence']=[next(x for x in r['evidence'] if x['event_id']==eid)];sym={'evidence':[next(x for x in self.sym['evidence'] if x['event_id']==eid)]}
  evidence={eid:[{'evidence_basis':'full_source','evidence_text':'This article contains specific information about an artificial intelligence deployment. '*8}]}
  with patch('generate_editorial_stories.ROOT',Path(tempfile.gettempdir())/'no-brief-retry-state'):
   selected,counts,_=candidates(r,sym,({}, {},evidence,{}))
  self.assertEqual(len(selected),1);self.assertEqual(counts['needs_model'],1)
 def test_grounded_empty_impacts_do_not_restore_old_axis_prose(self):
  from claim_grounding import VERSION
  seed=copy.deepcopy(self.seed);eid=next(iter(seed))
  seed[eid]['for_humans']='';seed[eid]['for_ai']=''
  legacy=next(x for x in cards(self.release,self.sym,{}, {},seed,True) if x['event_id']==eid)
  self.assertTrue(legacy['for_humans'] or legacy['for_ai'])
  seed[eid]['evidence_basis_summary']['grounding_version']=VERSION
  grounded=next(x for x in cards(self.release,self.sym,{}, {},seed,True) if x['event_id']==eid)
  self.assertEqual(grounded['for_humans'],'');self.assertEqual(grounded['for_ai'],'')
  # A blank reviewed impact cannot appear under a benefits label.
  self.assertEqual((grounded['human_label'],grounded['ai_label']),('Context','Context'))
 def test_changed_draft_cannot_be_saved_with_an_old_review(self):
  import hashlib
  from unittest.mock import Mock
  import claim_grounding
  from generate_editorial_stories import persist
  draft,_=self.draft();client=Mock()
  proof={'scope_review':{'grounding':{'version':claim_grounding.VERSION,'public_sha256':hashlib.sha256(json.dumps(claim_grounding.units(draft),sort_keys=True,ensure_ascii=False).encode()).hexdigest()}}}
  draft['editorial_deck']='An unreviewed new claim.'
  with self.assertRaises(EditorialError) as caught:persist(client,{'reuse':False},{},draft,proof)
  self.assertEqual(caught.exception.code,'publication_proof_mismatch');client.table.assert_not_called()
 def test_missing_review_cannot_reach_the_database(self):
  from unittest.mock import Mock
  from generate_editorial_stories import persist
  draft,_=self.draft();client=Mock()
  with self.assertRaises(EditorialError):persist(client,{'reuse':False},{},draft,{})
  client.table.assert_not_called()
if __name__=='__main__':unittest.main()
