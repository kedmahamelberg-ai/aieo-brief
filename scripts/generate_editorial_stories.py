#!/usr/bin/env python3
"""Resumable editorial writing; each successful version is saved independently.
No complete body, no invented rewrite. Existing publisher-linked entries stay readable.
"""
from __future__ import annotations
import argparse,json,os,time,uuid,hashlib
import ai_runtime
import claim_grounding
from editorial_corrections import corrections,is_locked,reviewed_source_url_sets
from collections import Counter
from datetime import datetime,timezone
from pathlib import Path
from supabase import create_client
from brief_contract import PROMPT_VERSION,digest,editorial_source_fingerprint,editorial_content_fingerprint,fixed_relationship,validate_pair,safe_url
from brief_database import current_maps
from build_site import inputs,version_valid
from editorial_engine import write_story,failure_diagnostic,EditorialError,ENGINE_VERSION,VALIDATION_CODES
from source_evidence_quality import assess_body
from source_supplements import verified_text
from source_chronology import older_source_year
ROOT=Path(__file__).resolve().parents[1]
MODEL=ai_runtime.identity()['model'] if ai_runtime.uses_openai() else os.environ.get('BRIEF_EDITORIAL_MODEL','Qwen3-4B-Q4_K_M')
MODEL_REVISION=ai_runtime.identity()['revision'] if ai_runtime.uses_openai() else os.environ.get('BRIEF_EDITORIAL_MODEL_REVISION','2f3b082b1356a6123f7ed71e65aea340da25d53c')
SOURCE_REJECTIONS={'source_scope_review_failed','claim_grounding_failed','draft_quote_unsupported',
                   'unsupported_number','source_wording_copied','evidence_reading_budget_exceeded',
                   'model_context_budget_exceeded','grounding_context_budget'}
FEEDBACK_REPAIR_CODES={'source_scope_review_failed','claim_grounding_failed'}
# A focused correction may end in a different deterministic validation error.
# Keep that same input held instead of reopening it because its code changed.
SOURCE_REJECTIONS |= set(VALIDATION_CODES.values())

def source_payload(rows, allowed=None, fingerprints=None):
    result=[]
    for row in sorted(rows,key=lambda r:(not r.get('is_canonical_source'),str(r.get('article_id')))):
        aid=str(row.get('article_id') or '')
        if allowed is not None and aid not in allowed:continue
        evidence=str(row.get('evidence_text') or '').strip()
        quality=assess_body({'body_text':evidence,'content_basis':row.get('evidence_basis')})
        if row.get('evidence_basis')!='full_source' or not quality['usable_complete_body']:continue
        if fingerprints is not None and fingerprints.get(aid)!=quality.get('body_sha256'):continue
        result.append({'source_number':len(result)+1,'publisher':str(row.get('publisher') or ''),'headline':str(row.get('source_headline') or ''),'published_at':str(row.get('published_at') or ''),'evidence_basis':'full_source','evidence':evidence,'evidence_ref':row.get('evidence_ref'),'source_url':row.get('source_url'),'quality':quality})
    return result

def fingerprint(event,axes,sources):
    basis={'engine_version':ENGINE_VERSION,'prompt_version':PROMPT_VERSION,'model_revision':MODEL_REVISION,'event_id':event.get('effective_event_id') or event.get('event_id'),'title':event.get('event_title'),'axes':axes,'sources':[{'publisher':s['publisher'],'headline':s['headline'],'hash':digest(s['evidence'])} for s in sources]}
    # Only reopen blocked long-source drafts when the complete-reading policy changes.
    # Existing published versions are validated against the same source, not regenerated.
    if sum(len(source['evidence'].encode('utf-8')) for source in sources)>64000:
        basis['long_source_reading_version']='7000x40-v2-full-review'
    if event.get('draft_seed') is not None:basis['draft_seed']=event['draft_seed']
    return digest(basis)
def same_input(latest,fp):return ((latest or {}).get('evidence_basis_summary') or {}).get('input_fingerprint')==fp

def retain_rejection(client,item,error):
    # This existing provenance table has RLS enabled and no public policies.
    # Retain bounded validation feedback for each attempt, never in Git or logs.
    # A later successful generation replaces this entry with its accepted proof.
    if not isinstance(error,EditorialError):return
    client.table('brief_editorial_provenance').upsert({
        'input_sha256':item['fp'],
        'proof':{'rejected':True,'event_id':item['eid'],'run_id':os.environ.get('GITHUB_RUN_ID'),
                 'engine_version':ENGINE_VERSION,'diagnostic':failure_diagnostic(error,'generation'),
                 'private_retry_feedback':error.feedback[:3000],
                 'private_attempt_feedback':getattr(error,'retry_feedback',[])[:5],
                 'private_rejected_draft':getattr(error,'rejected_draft',None)},
    },on_conflict='input_sha256').execute()

def reviewed_first_article_seed(seed, latest, sources):
    """An exact source-bound seed may complete a locked stub, never replace an article."""
    return bool(not latest and seed.get("complete_locked_stub") is True and sources
                and [item.get("quality", {}).get("body_sha256") for item in sources]
                    == seed.get("evidence_sha256"))

def reviewed_article_only(sources,seed):
    """Match the corrected Observatory extraction while a legacy snapshot is retained."""
    sidebar=seed.get('reviewed_sidebar')
    if not sidebar or len(sources)!=1:
        return sources
    source=sources[0]
    if (source['source_url']!=sidebar['source_url']
            or source['quality']['body_sha256']!=sidebar['original_sha256']):
        return sources
    text=source['evidence']
    start,end=sidebar['start'],sidebar['end']
    if not 0<start<end<len(text) or not text[start:end].startswith('À lire aussi'):
        return sources
    cleaned=text[:start]+text[end:]
    quality=assess_body({'body_text':cleaned,'content_basis':'full_source'})
    if not quality['usable_complete_body'] or [quality['body_sha256']]!=seed.get('evidence_sha256'):
        return sources
    return [{**source,'evidence':cleaned,'quality':quality}]


def candidates(release,sym,maps,force=False):
    stories,readiness,evidence,versions=maps;axis={r['event_id']:r for r in sym['evidence']};selected=[]
    approved=corrections(ROOT)
    reviewed_sources=reviewed_source_url_sets(ROOT)
    seed_path=ROOT/'data/editorial/news-seeds.json'
    seeds=json.loads(seed_path.read_text()).get('seeds',{}) if seed_path.exists() else {}
    supplement_path=ROOT/'data/editorial/source-supplements.json'
    supplements=json.loads(supplement_path.read_text()).get('sources',{}) if supplement_path.exists() else {}
    proof_path=ROOT/'data/editorial/release-source-fingerprints.json'
    legacy_proofs=json.loads(proof_path.read_text()) if proof_path.exists() else {}
    q=ROOT/'data/editorial/retry-state.json';state=json.loads(q.read_text()) if q.exists() else {}
    counts={'unchanged':0,'source_not_ready':0,'source_date_mismatch':0,'new_registry':0,'needs_model':0,'needs_rebind':0,'blocked_rejections':0}
    for event in sorted(release['evidence'],key=lambda e:(str(e.get('event_date')),str(e.get('event_id'))),reverse=True):
        if older_source_year(event):
            counts['source_date_mismatch']+=1
            continue
        eid=str(event.get('effective_event_id') or event['event_id'])
        story=stories.get(eid)
        latest=versions.get(str((story or {}).get('story_id')))
        reviewed=reviewed_sources.get('event:'+eid)
        current_urls=tuple(source.get('url') for source in event.get('sources',[]))
        old_source_review=bool(reviewed and current_urls not in reviewed)
        seed = seeds.get(eid, {})
        first_sources = source_payload(evidence.get(eid, []),
            {str(src['article_id']) for src in event.get('sources', [])} if release.get('complete_content') else None,
            (axis[eid].get('evidence_basis_summary') or {}).get('source_fingerprints') if release.get('complete_content') else None
        ) if not latest and seed.get('complete_locked_stub') else []
        complete_stub = (not approved.get('event:'+eid, {}).get('withdrawn')
                         and reviewed_first_article_seed(seed, latest, first_sources))
        if is_locked('event:'+eid,ROOT) and not old_source_review and not complete_stub:
            correction=approved.get('event:'+eid,{})
            first_summary_fields={'headline','for_humans','for_ai','human_direction',
                                  'ai_direction','human_label','ai_label','box_effects','location_label'}
            first_summary_allowed=bool(correction) and not latest and set(correction)<=first_summary_fields
            if not first_summary_allowed:
                counts['unchanged']+=1;continue
            # A headline or box-only correction must not freeze a page before
            # its first source-checked article exists. Pending locks and an
            # explicit decision to withhold a summary still stay locked.
            if correction.get('headline'):event={**event,'event_title':correction['headline']}
        public_current=version_valid(latest,axis[eid],release,event,legacy_proofs)
        # A verified public version stays complete when the retry model changes.
        # Re-run only missing or source-invalid stories, preserving accepted work.
        if public_current:
            counts['unchanged']+=1
            continue
        relation=fixed_relationship(axis[eid])
        bound=bool(release.get('complete_content'))
        allowed={str(s['article_id']) for s in event.get('sources',[])} if bound else None
        fingerprints=(axis[eid].get('evidence_basis_summary') or {}).get('source_fingerprints',{}) if bound else None
        sources=source_payload(evidence.get(eid,[]),allowed,fingerprints)
        supplement=supplements.get(eid,{})
        if supplement:
            body=verified_text(supplement)
            quality=assess_body({'body_text':body,'content_basis':supplement.get('content_basis','full_source')})
            if (quality['usable_complete_body'] and quality['body_sha256']==supplement.get('evidence_sha256')
                    and safe_url(supplement.get('source_url'))):
                sources.append({'source_number':len(sources)+1,'publisher':supplement['publisher'],
                                'headline':supplement['headline'],'evidence_basis':'official_transcript' if supplement.get('evidence_text') else 'verified_copy',
                                'evidence':body,'source_url':supplement['source_url'],'quality':quality})
        if not sources or not relation['axes'].get('evidence_complete'):counts['source_not_ready']+=1;continue
        seed=seeds.get(eid,{})
        if not latest and seed.get('reviewed_sidebar'):
            sources=reviewed_article_only(sources,seed)
        if seed and [s.get('quality',{}).get('body_sha256') for s in sources]==seed.get('evidence_sha256'):
            event={**event,'draft_seed':seed['draft']}
        fp=fingerprint(event,relation['axes'],sources)
        reusable=not force and same_input(latest,fp) and latest.get('publication_status') in ('published','preview')
        if reusable and latest['evidence_basis_summary'].get('source_release_sha256')==release['content_sha256']:
            counts['unchanged']+=1;continue
        key='needs_rebind' if reusable else 'needs_model';counts[key]+=1
        if not story:counts['new_registry']+=1
        retry=state.get(fp,{})
        blocked=(not force and retry.get('stage')=='generation' and retry.get('last_code') in SOURCE_REJECTIONS)
        if blocked:counts['blocked_rejections']+=1
        selected.append({'event':event,'eid':eid,'relation':relation,'source_relationship':axis[eid],'sources':sources,'fp':fp,'latest':latest,'public_current':public_current,'story':story,'reuse':reusable,'blocked':blocked})
    # Fill missing public stories before revising stories that already have a
    # usable version. A model-version change can otherwise queue dozens of
    # rewrites ahead of a small number of headline-only pages.
    selected.sort(key=lambda x:(x['public_current'],state.get(x['fp'],{}).get('attempts',0),bool(x['latest']),not x['reuse']))
    return selected,counts,state

# W51 corrections apply to exact eligible source sets, including multi-source events.
# These are writing instructions only. No draft or approval is supplied.
W51_REWRITES = {
    "7f22f14e-e8f3-447b-b59b-b9318b0998ce": {
        "hashes": [
            "cd50e01983f38169746442ba766f40571de23233f3e5585f51e1dc02107ae93a"
        ],
        "note": "Keep the warning attributed to Carney. Separate the risk he describes from any concrete training offer. Do not predict how participants will act."
    },
    "7a69d208-4c78-40a4-959d-68fe3255a763": {
        "hashes": [
            "5ec7324780dfd255a8777c33d9071bc5bd4ff22618cf0db2214631a0a2a11e4e"
        ],
        "note": "Identify who called for rules, which rules and in what setting. A request for regulation does not show that regulators acted."
    },
    "5c107bb2-954d-4139-a349-4f24d6790328": {
        "hashes": [
            "2858195eb4269663f39bf0df59a171561670258130f783714619a8f01f1f9868"
        ],
        "note": "Describe the author’s criticism of how journals handle research. Use an actual publishing step, not the typewriter analogy or predicted savings."
    },
    "c82b0013-3f8b-43a1-9486-a75dfdba9fd0": {
        "hashes": [
            "c87cae40fdb88185f26f7b5dbccb7b88edf453ea623e3a71fbba16bb95330267"
        ],
        "note": "Explain which contests ended in Hefei and what entrants built. Replace slogans with one example. Keep the final and awards distinct."
    },
    "50742f12-0147-416a-a5c4-75a5a4c9a3d6": {
        "hashes": [
            "97eb7955b60101e30fd16a86ed58866bd9b4a60be2c435269b689e7400483183"
        ],
        "note": "Report what participants did at the camp. Attribute any objectives to the organisers. Omit claims of improved skills or smarter cities."
    },
    "017e6693-90fa-4e11-89ea-3bd547e253fc": {
        "hashes": [
            "75bc86aa66d52de1c0a99bde9884d5e263eefd09b62e7bb757fcfbd1ad01e0bd"
        ],
        "note": "Explain who formed the group in Hangzhou and what the group says it plans to do. State any first-of-its-kind claim with its exact scope."
    },
    "1fcf3af5-c372-4ba1-b033-e1efb7125fd3": {
        "hashes": [
            "2e7dd15e7642303416b802f0599a07d4f72c060b6f43c046b07b5de071303dc1",
            "c2cb0e3997006aa6c6c7861fb59dea521039f5f5fc75f260ee0df54bbf66657f"
        ],
        "note": "Check both accounts. Distinguish the meeting chair from Wang Yi and identify which representatives actually attended. Attribute statements individually."
    },
    "f39b486a-9e0a-4662-a17b-f8541d5bad78": {
        "hashes": [
            "2ceb01472c60131f69b2e9db87073c54764ee1fe8afd0179ca79b5b72a302ff9"
        ],
        "note": "Report the award and the scholar’s own study plans. Verify the scholarship year and separately support each affiliation. Do not conflate past roles with future study."
    },
    "537265dd-fc73-43c7-bc79-ce87be42473a": {
        "hashes": [
            "a793cc227d0f8bc6fcf39b4f0bf7600581305e83278360897e9c0001a0d43659"
        ],
        "note": "Explain what the panel weighed. Use a witness’s actual example. Keep the hearing distinct from legislation and avoid predicted effects."
    },
    "34c3092c-b2fa-4f21-8e44-fda1ca56a6d9": {
        "hashes": [
            "6bd57fc50ba8ee3c959cf5c89ac0a638a6bb8aeeccff537407e91b17526d65b8"
        ],
        "note": "Use one specific task an AI agent can perform. Explain what work the software does in ordinary verbs instead of market slogans."
    },
    "f1af7a01-3e6d-4708-beca-4ce9e119ff50": {
        "hashes": [
            "c9267f56170c17db0b7c00c3b555e213cee63b971a8915590eb8c9c18eb8ab81"
        ],
        "note": "Isolate the article about encryption from unrelated page links. Define encryption in context. Attribute each question and omit unreported security outcomes."
    },
    "efce3b09-b385-4c3c-a533-4925e79cadb6": {
        "hashes": [
            "2cfb8869a0263af5f23a39e8050d2fab83e9859ec89810fad0f5cd88992453f5"
        ],
        "note": "Attribute the launch and capabilities to their sources. Explain the intended user and task in everyday words. Avoid unsupported performance comparisons."
    },
    "e24a1f4a-7865-4c7d-a63c-79a8dab0e738": {
        "hashes": [
            "ab9090d2186283482f7944e3000bf15a4eb3abdc74d9146bad476a5bfba9b277"
        ],
        "note": "Use the training host, subject and participants explicitly named in the body. Do not turn the course aim into an educational result."
    },
    "cb2ea035-391d-471f-b0f4-bf665384ce69": {
        "hashes": [
            "552e6ac62ef9232544b0a555a37e3fa41b2a75709e8cf2c57a407115763ab02e"
        ],
        "note": "Describe the doctors’ task in familiar words and keep the comparison with airline pilots separate from any actual study findings."
    },
    "38285398-2555-49eb-8e76-309686d78d44": {
        "hashes": [
            "2aa363941c02b1e486b04a4dd85244e4742688f85b61a8d0846639c6310d6358"
        ],
        "note": "Make the report release the event. Give one attributed factory example only if the report supplies it. Avoid promises of productivity gains."
    },
    "9f21ed9f-1178-4e2e-b3aa-465a646bfa46": {
        "hashes": [
            "6d11704e6dd3ecce6c679aae9079a5cd2714eeae8d17f0ce82e405f264e2c1f1"
        ],
        "note": "Name the exact reporting tool and what its users can see. Explain any search terms in everyday language. Omit speculative marketing benefits."
    },
    "6f82e614-1884-4d8b-ac84-8b8a3f434c57": {
        "hashes": [
            "b5133f69b42c8731f1d9e5558ef3780e5fef0d62bc127e639266934faf2eb10a"
        ],
        "note": "Describe a single factory task and what the machine needs to sense. Replace abstract descriptions of physical intelligence with that example."
    },
    "ea4e83b4-2f4b-4cdd-b297-337cf180547a": {
        "hashes": [
            "141455e5f231971a192a4f387ba3734872a9734881db3622ae833ab93e921bb5"
        ],
        "note": "Name which participants disagreed over AI, what each said and what was decided. Keep unrelated trade and climate discussions out."
    }
}

def correction_for(item):
    plan = W51_REWRITES.get(item['eid'])
    if not plan or item.get('latest') or item.get('reuse') or item.get('public_current'):
        return None
    hashes = sorted((s.get('quality') or {}).get('body_sha256') or '' for s in item.get('sources', []))
    if hashes != plan['hashes']:
        return None
    return plan['note']

def recover_reviewed_feedback(items,state,client):
    """Permit one source-bound correction for an exact saved verifier rejection.

    The feedback is private and keyed by the same input fingerprint. Missing
    feedback, a changed source, and reading-budget failures remain blocked.
    A failed correction is recorded in retry-state and cannot loop hourly.
    """
    eligible=[item for item in items if item.get('blocked')
              and state.get(item['fp'],{}).get('last_code') in FEEDBACK_REPAIR_CODES
              and not state[item['fp']].get('w51_correction_attempted')
              and (not state[item['fp']].get('feedback_retry_attempted') or correction_for(item))]
    if not eligible:return 0
    rows=client.table('brief_editorial_provenance').select('input_sha256,proof').in_(
        'input_sha256',[item['fp'] for item in eligible]).execute().data or []
    proofs={row['input_sha256']:row.get('proof') or {} for row in rows}
    recovered=0
    for item in eligible:
        # A supplied draft already received its permitted wording edit in write_story.
        # Replaying it ignores writer feedback and repeats the identical rejected input.
        if isinstance(item.get('event',{}).get('draft_seed'),dict):continue
        proof=proofs.get(item['fp'],{})
        diagnostic=proof.get('diagnostic') or {}
        feedback=proof.get('private_retry_feedback')
        if (proof.get('rejected') is not True or proof.get('event_id')!=item['eid']
                or diagnostic.get('code')!=state[item['fp']]['last_code']
                or not isinstance(feedback,str) or not feedback.strip()):continue
        note=correction_for(item)
        if note:
            item['w51_correction']=True
            feedback=(note+' Keep each sentence to one source-supported point. '
                      'Use the specific problem in the article as the reason it matters. '
                      'Leave unsupported optional effects empty. Verifier feedback follows. '+feedback)
        item['event']={**item['event'],'prior_review_feedback':feedback[:3000]}
        item['blocked']=False
        item['feedback_retry']=True
        recovered+=1
    return recovered

def select_event_ids(items,raw,release):
    requested=[value.strip() for value in raw.split(',') if value.strip()]
    if not requested:return items
    if any(valid_uuid(value)!=value for value in requested):raise ValueError('Event IDs must be comma-separated UUIDs.')
    available={str(event.get('effective_event_id') or event['event_id']) for event in release['evidence']}
    missing=set(requested)-available
    if missing:raise ValueError('Requested event IDs are not in the completed edition: '+', '.join(sorted(missing)))
    selected=[item for item in items if item['eid'] in set(requested)]
    absent=set(requested)-{item['eid'] for item in selected}
    if absent:print('::warning::Requested event IDs already resolved or without a source-ready draft: '+', '.join(sorted(absent)),flush=True)
    return selected

def valid_uuid(v):
    try:return str(uuid.UUID(str(v)))
    except (ValueError,TypeError):return None

def persist(client,item,release,draft,proof):
    if not item.get('reuse'):
        grounding=(proof.get('scope_review') or {}).get('grounding') or {}
        public_sha=hashlib.sha256(json.dumps(claim_grounding.units(draft),sort_keys=True,ensure_ascii=False).encode()).hexdigest()
        if grounding.get('version')!=claim_grounding.VERSION or grounding.get('public_sha256')!=public_sha:
            raise EditorialError('publication_proof_mismatch','Draft lacks a matching final grounding proof.',stage='persistence')
        from news_reading import validate_effects
        effects=validate_effects((proof.get('scope_review') or {}).get('box_effects'),draft)
    story=item['story'];eid=item['eid'];latest=item['latest'];relation=item['relation']
    if not story:
        story={'story_id':str(uuid.uuid4()),'event_id':eid,'slug':'development-'+eid,'status':'active'}
        # The existing registry schema may use a different status vocabulary;
        # its database default is authoritative.
        story.pop('status')
        rows=client.table('brief_stories').insert(story).execute().data or []
        if not rows:raise RuntimeError('Story registry did not return the saved row.')
        story=rows[0]
    basis={'prompt_version':PROMPT_VERSION,'source_release_sha256':release['content_sha256'],'release_id':release['release_id'],'axes_sha256':digest(relation['axes']),'axes':relation['axes'],'input_fingerprint':item['fp'],'editorial_source_fingerprint':editorial_source_fingerprint(item['event'],item['source_relationship']),'editorial_content_fingerprint':editorial_content_fingerprint(item['event'],item['source_relationship']),'full_source_count':len(item['sources']),'model':MODEL,'claim_status':draft.get('claim_status','reporting'),'limitation':draft.get('limitation',''),'validation':'source_support_and_original_wording'}
    if not item['reuse']:
        basis['grounding_version']=claim_grounding.VERSION
        basis['access_recovery_validated']=bool(item['sources']) and all(
            source.get('quality',{}).get('usable_complete_body') is True for source in item['sources'])
    if not item['reuse']:
        # Labels come from the final independent reading of the finished boxes.
        basis['box_effects']=effects
    if item['reuse']:
        basis['claim_status']=latest['evidence_basis_summary'].get('claim_status','reporting');basis['limitation']=latest['evidence_basis_summary'].get('limitation','')
        generated_id=latest.get('generated_artifact_id');basis={**latest['evidence_basis_summary'],**basis}
    else:
        output={k:v for k,v in draft.items() if k!='support'}
        artifact={'entity_type':'brief_story','entity_id':str(story['story_id']),'task':'editorial_story','run_id':os.environ.get('GITHUB_RUN_ID'),'provider':'openai' if ai_runtime.uses_openai() else 'local_llama_cpp','model_name':MODEL,'model_revision':MODEL_REVISION,'prompt_version':PROMPT_VERSION,'classifier_version':'independent-directional-v1','input_sha256':item['fp'],'output_sha256':digest(output),'output_text':json.dumps(output,ensure_ascii=False),'output_json':output,'evidence_snapshot_ids':[ref for s in item['sources'] if (ref:=valid_uuid(s.get('evidence_ref')))],'human_review_status':'governed_preview'}
        client.table('brief_editorial_provenance').upsert({'input_sha256':item['fp'],'proof':proof},on_conflict='input_sha256').execute()
        rows=client.table('brief_generated_artifacts').insert(artifact).execute().data or []
        if not rows:raise RuntimeError('Draft provenance was not saved.')
        generated_id=rows[0]['generated_id']
    version={k:draft.get(k,'') for k in ('editorial_headline','editorial_deck','what_happened','why_it_matters','for_humans','for_ai')}
    version.update(story_id=story['story_id'],event_id=eid,version_number=int((latest or {}).get('version_number') or 0)+1,body_markdown=draft.get('body_markdown') or '\n\n'.join(draft['body_paragraphs']),relationship_configuration=relation['configuration'],human_direction=relation['human_direction'],ai_direction=relation['ai_direction'],evidence_basis_summary=basis,generated_artifact_id=generated_id,review_status='model_generated_governed',publication_status='preview',supersedes_story_version_id=(latest or {}).get('story_version_id'))
    client.table('brief_story_versions').insert(version).execute()
    client.table('brief_stories').update({'current_headline':draft['editorial_headline'],'current_deck':draft['editorial_deck'],'current_takeaway':draft['why_it_matters'],'last_updated_at':datetime.now(timezone.utc).isoformat()}).eq('story_id',story['story_id']).execute()

def main():
    p=argparse.ArgumentParser();p.add_argument('--limit',type=int,default=0);p.add_argument('--event-ids',default='');p.add_argument('--force',action='store_true');p.add_argument('--dry-run',action='store_true');p.add_argument('--max-runtime-minutes',type=int,default=45);p.add_argument('--strict',action='store_true');args=p.parse_args()
    if not 1<=args.max_runtime_minutes<=105 or not 0<=args.limit<=1000:raise ValueError('Use a 1–105 minute budget and a limit of 0–1000.')
    release,sym=inputs();validate_pair(release,sym)
    print('Reading completed Observatory edition: '+release['release_id'],flush=True)
    client=create_client(os.environ['SUPABASE_URL'],os.environ['SUPABASE_SECRET_KEY'])
    client.table('brief_editorial_provenance').select('input_sha256').limit(1).execute()
    ids=[str(e.get('effective_event_id') or e['event_id']) for e in release['evidence']]
    items,counts,state=candidates(release,sym,current_maps(client,ids),args.force)
    feedback_retries=recover_reviewed_feedback(items,state,client) if not args.force else 0
    if feedback_retries:counts['reviewed_feedback_retries']=feedback_retries
    active_fingerprints={item['fp'] for item in items}
    items=[item for item in items if not item.get('blocked')]
    items=select_event_ids(items,args.event_ids,release)
    pending=len(items)
    if args.limit:items=items[:args.limit]
    counts.update(selected=len(items),generated=0,rebound=0,failed=0,deferred=pending-len(items))
    if os.environ.get('GITHUB_OUTPUT'):
        with open(os.environ['GITHUB_OUTPUT'],'a') as f:f.write(f'needs_model={str(any(not x["reuse"] for x in items)).lower()}\npending={len(items)}\n')
    if args.dry_run:print(json.dumps(counts,indent=2));return 0
    if any(not item['reuse'] for item in items):ai_runtime.require_key()
    deadline=time.monotonic()+args.max_runtime_minutes*60;failures=[]
    for n,item in enumerate(items):
        if time.monotonic()>deadline-90:counts['deferred']+=len(items)-n;break
        stage='generation'
        print(f'[{n+1}/{len(items)}] Preparing news {item["eid"]}',flush=True)
        try:
            if item['reuse']:draft=item['latest'];proof={}
            else:draft,proof=write_story(item['event'],item['relation']['axes'],item['sources'],deadline=deadline)
            stage='persistence'
            persist(client,item,release,draft,proof);counts['rebound' if item['reuse'] else 'generated']+=1;state.pop(item['fp'],None)
            print(f'Saved {item["eid"]}: {draft["editorial_headline"]}',flush=True)
        except TimeoutError:counts['deferred']+=len(items)-n;break
        except Exception as e:
            diagnostic=failure_diagnostic(e,stage)
            counts['failed']+=1;state[item['fp']]={'attempts':state.get(item['fp'],{}).get('attempts',0)+1,'last_attempt':datetime.now(timezone.utc).isoformat(),'last_code':diagnostic['code'],'stage':stage}
            if item.get('feedback_retry') and diagnostic['code'] in SOURCE_REJECTIONS:
                state[item['fp']]['feedback_retry_attempted']=True
            if item.get('w51_correction') and stage=='generation':
                state[item['fp']]['w51_correction_attempted']=True
            if stage=='generation':
                try:retain_rejection(client,item,e)
                except Exception:print('Private rejection diagnostic could not be retained.',flush=True)
            failures.append({'event_id':item['eid'],**diagnostic})
            # Do not print PostgREST errors: they can contain private failing rows.
            print(f'Kept source link for {item["eid"]}; draft withheld: '+json.dumps(diagnostic,sort_keys=True),flush=True)
    path=ROOT/'data/editorial';path.mkdir(parents=True,exist_ok=True)
    # Keep bounded retry metadata only; no bodies, quotes or private errors enter Git.
    state={k:v for k,v in state.items() if k in active_fingerprints}
    (path/'retry-state.json').write_text(json.dumps(state,indent=2)+'\n')
    failure_counts=dict(Counter(x['code'] for x in failures))
    (path/'status.json').write_text(json.dumps({'release_id':release['release_id'],'engine_version':ENGINE_VERSION,'counts':counts,'failure_counts':failure_counts,'failed_items':failures,'updated_at':datetime.now(timezone.utc).isoformat()},indent=2)+'\n')
    print(json.dumps(counts,indent=2))
    if os.environ.get('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'],'a') as f:
            f.write('## Brief news generation\n\nEdition: **'+release['release_id']+'**.\n\n'+ '\n'.join(f'- {k.replace("_"," ")}: **{v}**' for k,v in counts.items())+'\n\nSaved drafts still require publication. Deferred items can resume; rejected drafts require corrected evidence or wording. Edition completion is checked separately against every live article.\n')
            if failures:f.write('\nDraft rejection reasons:\n\n'+'\n'.join(f'- `{code}`: **{count}**' for code,count in sorted(failure_counts.items()))+'\n\nSafe per-item details are in `data/editorial/status.json`.\n')
    if counts['failed'] and (args.strict or not counts['generated']+counts['rebound']):return 1
    return 0
if __name__=='__main__':raise SystemExit(main())
