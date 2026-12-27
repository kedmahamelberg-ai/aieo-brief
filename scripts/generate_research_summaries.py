#!/usr/bin/env python3
"""Summarize actual paper abstracts; distinguish preprints and limited evidence.
Only original prose and bibliographic metadata are written to the public research file.
"""
from __future__ import annotations
import argparse,json,os,time
import ai_runtime
from editorial_corrections import is_locked
from research_reading import ready_for_research_feed, waiting_for_full_text, with_pmc_pdf, complete_research_article, read_paper, needs_upgrade, restore_reading_scope, withhold_abstract_summary, verified_paper_reading, READING_VERSION, PDF_READER_VERSION, HTML_READER_VERSION, PMC_READER_VERSION
from collections import Counter
from datetime import datetime,timezone,timedelta,date
from pathlib import Path
from brief_contract import PROMPT_VERSION,digest,safe_url
from editorial_engine import write_story,failure_diagnostic,EditorialError,ENGINE_VERSION,RESEARCH_WRITING_VERSION,research_quotes
ROOT=Path(__file__).resolve().parents[1]
SOURCE_REJECTIONS={'source_scope_review_failed','claim_grounding_failed','draft_quote_unsupported',
                   'unsupported_number','source_wording_copied','research_unexplained_shorthand','research_length'}
from research_affiliations import apply_reviewed_affiliations, numbered_pdf_affiliations, prefer_primary_affiliations

PUBLIC_FIELDS=('key','doi','arxiv_id','original_headline','url','date','authors','institutions','affiliation_source_url','affiliation_checked_at','affiliation_fallback_checked_at','affiliation_fallback_version','source_verified_at','publisher','source','research_label','evidence_scope','access','journal_reference','license_urls','metadata_sha256','pdf_url','abstract_source_url','abstract_format')

def load():
    path=ROOT/'data/research/private/inputs.json'
    if not path.exists():raise ValueError('Collect recent research before generating summaries.')
    data=json.loads(path.read_text());p=ROOT/'data/research/public.json'
    public=json.loads(p.read_text()) if p.exists() else {'papers':[]}
    old = {}
    for row in public['papers']:
        row = withhold_abstract_summary(restore_reading_scope(row))
        old[row['key']] = row if ready_for_research_feed(row) else {**row, 'has_editorial': False}
    return data, old

def archive_hold(paper, status):
    """Keep the seven-day reader cooldown even after public feed expiry."""
    if status != 'pdf_unavailable' or not paper.get('metadata_sha256'):
        return {}
    return {**{k: paper.get(k) for k in ('metadata_sha256','doi','arxiv_id','pdf_url','url')},
            'full_text_status': status,
            'full_text_retry_after': (date.today()+timedelta(days=7)).isoformat(),
            'pdf_reader_version': PDF_READER_VERSION,
            'html_reader_version': HTML_READER_VERSION,
            'pmc_reader_version': PMC_READER_VERSION if paper.get('source')=='pnas' else 0}


def held_for_reading(paper, old, retry):
    key = paper['key']
    prior = old.get(key) or retry.get(key, {}).get('archive_hold') or {}
    return waiting_for_full_text(paper, prior)


def pending(data,old,retry=None):
    # A model change alone does not invalidate an already source-checked paper.
    return [p for p in data['papers'] if not is_locked(p['key'],ROOT) and not held_for_reading(p,old,retry or {}) and (p.get('abstract') or p.get('pdf_url') or p.get('arxiv_id')) and not (old.get(p['key'],{}).get('metadata_sha256')==p['metadata_sha256'] and old[p['key']].get('prompt_version')==PROMPT_VERSION and old[p['key']].get('has_editorial') and old[p['key']].get('editorial_engine_version')==ENGINE_VERSION and not needs_upgrade(old[p['key']]) and not (p.get('pdf_url') and p.get('pdf_url') != old[p['key']].get('pdf_url')))]

def version_bound_paper_seed(seed, paper, reading):
    """Use a reviewed draft only for its immutable, title-checked full manuscript."""
    arxiv_id=str(seed.get('verified_arxiv_id') or '')
    if (reading.get('status')!='read' or reading.get('format')!='arxiv_html'
            or not arxiv_id or arxiv_id!=paper.get('arxiv_id')
            or reading.get('url')!='https://arxiv.org/html/'+arxiv_id
            or seed.get('original_headline')!=paper.get('original_headline')):
        return False
    draft=seed.get('draft')
    support=draft.get('support') if isinstance(draft,dict) else None
    if not isinstance(support,list) or len(support)<3:
        return False
    text=reading.get('text','').casefold()
    return all(isinstance(item,dict) and item.get('source_number')==1
               and isinstance(item.get('quote'),str) and len(item['quote'])>=12
               and item['quote'].casefold() in text for item in support)


def matches_reviewed_draft(seed, paper, reading, sources):
    """An abstract refresh may change metadata without changing a versioned PDF."""
    if not seed.get('draft') or reading.get('status') != 'read':
        return False
    same_metadata = seed.get('metadata_sha256') == paper.get('metadata_sha256')
    if same_metadata and version_bound_paper_seed(seed, paper, reading):
        return True
    if not (seed.get('paper_text_sha256')
            and seed['paper_text_sha256'] == reading.get('text_sha256')
            and seed.get('support_catalog_sha256') == digest(research_quotes(sources))):
        return False
    if same_metadata:
        return True
    import re
    version = seed.get('verified_arxiv_id') or ''
    return bool(re.fullmatch(r'[0-9]{4}[.][0-9]{4,5}v[1-9][0-9]*', version)
                and paper.get('arxiv_id') == version
                and reading.get('format') == 'pdf'
                and reading.get('url') == paper.get('pdf_url') == 'https://arxiv.org/pdf/' + version
                and seed.get('original_headline')
                and seed['original_headline'] == paper.get('original_headline'))


def rejection_fingerprint(p, seed):
    """Changed source, reading policy, draft seed or writer permits fresh review."""
    return digest({'key':p['key'],'metadata':p.get('metadata_sha256'),
                   'pdf_url':p.get('pdf_url'),'abstract':p.get('abstract'),
                   'seed':seed,'prompt':PROMPT_VERSION,'engine':ENGINE_VERSION,
                   'reading_policy':{'version':READING_VERSION,'pdf':PDF_READER_VERSION,
                                     'html':HTML_READER_VERSION,'pmc':PMC_READER_VERSION},
                   'research_writing':RESEARCH_WRITING_VERSION,
                   'model':ai_runtime.identity()['revision'] if ai_runtime.uses_openai() else 'local'})


def retain_rejection(client, paper, reading, seed, error, stage):
    """Keep failed research evidence in the existing private provenance table.

    Public retry status stays diagnostic-only. Never put source text, model
    feedback or rejected prose in Git, public artifacts or console output.
    """
    if not isinstance(error, EditorialError):
        return False
    reading = reading or {}
    client.table('brief_editorial_provenance').upsert({
        'input_sha256': rejection_fingerprint(paper, seed),
        'proof': {
            'rejected': True, 'paper_key': paper['key'],
            'run_id': os.environ.get('GITHUB_RUN_ID'),
            'engine_version': ENGINE_VERSION,
            'metadata_sha256': paper['metadata_sha256'],
            'source_identity': {key: paper.get(key) for key in (
                'arxiv_id', 'doi', 'original_headline', 'url', 'pdf_url')},
            'paper_reading': {key: value for key, value in reading.items() if key != 'text'},
            'evidence': reading.get('text', ''),
            'draft_seed': seed,
            'diagnostic': failure_diagnostic(error, stage),
            'private_retry_feedback': error.feedback[:3000],
            'private_attempt_feedback': [str(message)[:600] for message in getattr(error, 'retry_feedback', [])[:5]],
            'private_rejected_draft': getattr(error, 'rejected_draft', None),
        },
    }, on_conflict='input_sha256').execute()
    return True

def actionable(papers, retry, seeds):
    if os.environ.get('BRIEF_RETRY_REJECTED_RESEARCH')=='true':return papers
    return [p for p in papers if not (retry.get(p['key'],{}).get('rejected_fingerprint')
            == rejection_fingerprint(p,seeds.get(p['key'],{})))]

def public_record(p):
    return {k:p.get(k) for k in PUBLIC_FIELDS if k in p}

def unchanged_record(prior, paper):
    # Discovery's evidence_scope describes its abstract input. It must never
    # overwrite the scope proven by a previously published paper reading.
    metadata=public_record(prefer_primary_affiliations(prior,paper))
    metadata.pop('evidence_scope',None)
    metadata.pop('pdf_url',None)
    return {**prior,**metadata}

def reviewed_repairs(todo, retry, seeds):
    """Prioritize changed drafts tied to the last rejection, after the retry gate."""
    result = set()
    for paper in todo:
        key = paper['key']
        seed = seeds.get(key, {})
        rejected = retry.get(key, {}).get('rejected_fingerprint')
        if (rejected and seed.get('supersedes_rejected_fingerprint') == rejected
                and seed.get('metadata_sha256') == paper.get('metadata_sha256')
                and seed.get('draft') and seed.get('paper_text_sha256')):
            result.add(key)
    return result


def research_work_order(papers,old,retry,priority):
    def rank(p):
        prior=old.get(p['key'])
        if prior and not prior.get('has_editorial'):
            return 0  # Repair a visible source-only page first.
        if prior and p.get('pdf_url') and p['pdf_url']!=prior.get('pdf_url'):
            return 1  # Reopen an abstract when the original PDF becomes available.
        if prior and needs_upgrade(prior):
            return 2
        return 3 if not prior else 4
    return sorted(papers,key=lambda p:(p['key'] not in priority,rank(p),retry.get(p['key'],{}).get('attempts',0),-date.fromisoformat(p['date']).toordinal(),p['key']))

def merge_recent(old,updates,end,days=28):
    cutoff=(date.fromisoformat(end)-timedelta(days=days-1)).isoformat()
    merged={key:r for key,r in old.items() if cutoff<=r.get('date','')<=end}
    merged.update({r['key']:r for r in updates if cutoff<=r.get('date','')<=end})
    # Repaired historical articles must reach the next site/archive build too.
    merged.update({r['key']:r for r in updates if r.get('has_editorial') and r.get('date','')<=end})
    return sorted(merged.values(),key=lambda r:(r['date'],r['key']),reverse=True)

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--dry-run',action='store_true');parser.add_argument('--max-runtime-minutes',type=int,default=15);args=parser.parse_args()
    if not 1<=args.max_runtime_minutes<=60:raise ValueError('Use a 1–60 minute research budget.')
    data,old=load()
    input_keys={p['key'] for p in data['papers']}
    # Retry previously published abstract-based records even when this week's
    # discovery export no longer contains them.
    repairs=[]
    for prior in old.values():
        if complete_research_article(prior) or prior.get('key') in input_keys:
            continue
        if not (prior.get('arxiv_id') or prior.get('pdf_url')):
            continue
        repairs.append({**prior,'abstract':'','publisher':prior.get('publisher',''),
                        'source':prior.get('source',''),'original_headline':prior.get('original_headline') or prior.get('headline','')})
    data['papers'].extend(repairs)
    # A newly verified locator releases the old URL's hold once. Keep it
    # stable across discovery runs, including after a successful reading.
    data['papers'] = [with_pmc_pdf(p) for p in data['papers']]
    retry_path=ROOT/'data/research/retry-state.json'
    retry=json.loads(retry_path.read_text()) if retry_path.exists() else {}
    seed_path=ROOT/'data/research/editorial-seeds.json'
    seeds=json.loads(seed_path.read_text()) if seed_path.exists() else {}
    todo=actionable(pending(data,old,retry),retry,seeds);todo_keys={p['key'] for p in todo}
    if os.environ.get('GITHUB_OUTPUT'):
        with open(os.environ['GITHUB_OUTPUT'],'a') as f:f.write(f'pending={len(todo)}\nneeds_model={str(bool(todo)).lower()}\n')
    if args.dry_run:print(json.dumps({'pending':len(todo),'records':len(data['papers'])}));return
    ai_runtime.require_key()
    from supabase import create_client
    client=create_client(os.environ['SUPABASE_URL'],os.environ['SUPABASE_SECRET_KEY'])
    deadline=time.monotonic()+args.max_runtime_minutes*60;counts={'generated':0,'failed':0,'metadata_only':0,'deferred':0,'unchanged':0}
    audit=[];selected=[];failures=[];repeated_model_failure=None;model_failure_streak=0
    def checkpoint():
        payload={'schema_version':'aieo_research_public_v1','period_start':data['period_start'],'period_end':data['period_end'],'generated_at':datetime.now(timezone.utc).isoformat(),'papers':merge_recent(old,selected,data['period_end'])}
        path=ROOT/'data/research/public.json';tmp=path.with_suffix('.tmp');tmp.write_text(json.dumps(payload,ensure_ascii=False,indent=2)+'\n');tmp.replace(path)
        retry_path.write_text(json.dumps(retry,indent=2)+'\n')
    priority_file=ROOT/'data/research/reading-priority.json'
    priority=json.loads(priority_file.read_text()) if priority_file.exists() else []
    reopened={p['key'] for p in todo if p.get('full_text_probe')=='read'}
    work=research_work_order(data['papers'],old,retry,set(priority) | reopened | reviewed_repairs(todo,retry,seeds))
    for n,p in enumerate(work):
        if not safe_url(p.get('url')):continue
        prior=old.get(p['key'],{})
        if held_for_reading(p,old,retry):
            counts['deferred']+=1
            if not prior:
                # The hold belongs to the archive. Never emit a placeholder.
                continue
            selected.append({**prior,'research_label':p.get('research_label') or prior.get('research_label')})
            continue
        reviewed_affiliations = apply_reviewed_affiliations(p)
        if not reviewed_affiliations:
            p = prefer_primary_affiliations(prior, p)
        if not reviewed_affiliations and not p.get('institutions') and prior.get('institutions'):
            p={**p,'institutions':prior['institutions'],
               'affiliation_source_url':prior.get('affiliation_source_url',''),
               'affiliation_checked_at':prior.get('affiliation_checked_at',''),
               'affiliation_fallback_checked_at':prior.get('affiliation_fallback_checked_at',''),
               'affiliation_fallback_version':prior.get('affiliation_fallback_version','')}
        if is_locked(p['key'],ROOT) and prior.get('has_editorial'):
            counts['unchanged']+=1;selected.append(prior);continue
        if p['key'] not in todo_keys and prior.get('metadata_sha256')==p['metadata_sha256'] and prior.get('has_editorial'):
            counts['unchanged']+=1;selected.append(unchanged_record(prior,p));continue
        base={**public_record(p),'has_editorial':False,'headline':p['original_headline'],'deck':'Open the original research record for the paper and its access options.','what_happened':'','why_it_matters':'','body_paragraphs':[],'limitation':'','summary_basis':'Original paper title','reading_minutes':1,
              'pmc_reader_version':PMC_READER_VERSION if p.get('source')=='pnas' else 0}
        fallback=prior if prior.get('has_editorial') and prior.get('metadata_sha256')==p['metadata_sha256'] else base
        if p['key'] not in todo_keys:
            counts['deferred']+=1;selected.append({**fallback,'summary_status':'review_needed'});checkpoint();continue
        if not (p.get('abstract') or p.get('pdf_url') or p.get('arxiv_id')):
            counts['metadata_only']+=1;selected.append({**fallback,'summary_status':'abstract_unavailable'});checkpoint();continue
        if time.monotonic()>deadline-90:counts['deferred']+=1;selected.append({**fallback,'summary_status':'pending'});checkpoint();continue
        retry[p['key']]={'attempts':retry.get(p['key'],{}).get('attempts',0)+1,'last_attempt':datetime.now(timezone.utc).isoformat()}
        stage='generation'
        reading=None
        print(f'[{n+1}/{len(work)}] Preparing research '+p['key'],flush=True)
        try:
            reading=read_paper(p)
            full=reading['status']=='read'
            if full and reading.get('format')=='pdf' and not reviewed_affiliations:
                names=numbered_pdf_affiliations(reading['text'])
                if names:
                    base['institutions']=names
                    base['affiliation_source_url']=reading['url']
                    if fallback is not base:
                        fallback={**fallback, 'institutions':names, 'affiliation_source_url':reading['url']}
            if not full and prior.get('evidence_scope')=='paper_text' and prior.get('metadata_sha256')==p['metadata_sha256']:
                counts['deferred']+=1;selected.append(prior);checkpoint();continue
            if not full:
                hold = archive_hold(p, reading['status'])
                if hold:
                    retry[p['key']]['archive_hold'] = hold
                counts['metadata_only']+=1
                selected.append({**base,'summary_status':'full_text_required',
                                 'full_text_status':reading['status'],
                                 'full_text_retry_after':(date.today()+timedelta(days=7)).isoformat()})
                checkpoint()
                print('Withheld abstract-only research summary '+p['key']+': '+reading['status'],flush=True)
                continue
            evidence=reading['text']
            sources=[{'source_number':1,'headline':p['original_headline'],'publisher':p['publisher'],'evidence':evidence,'evidence_basis':'paper_text'}]
            kind='paper'
            seed=seeds.get(p['key'],{})
            event={'event_title':p['original_headline'],'research_label':p.get('research_label','Research')}
            if full and matches_reviewed_draft(seed, p, reading, sources):
                event['draft_seed'] = seed['draft']
            draft,proof=write_story(event,{},sources,kind=kind,deadline=deadline)
            record={**base,**{k:draft[k] for k in ('what_happened','why_it_matters','body_paragraphs','limitation','claim_status')},'headline':draft['editorial_headline'],'deck':draft['editorial_deck'],'has_editorial':True,'summary_status':'ready','summary_basis':'Summary of the paper' if full else 'Summary of the abstract (from PDF)' if p.get('abstract_format')=='pdf' else 'Summary of the abstract','prompt_version':PROMPT_VERSION,'model_revision':ai_runtime.identity()['revision'] if ai_runtime.uses_openai() else 'local','reading_minutes':max(1,round(len(' '.join(draft['body_paragraphs']).split())/220))}
            record.update(editorial_engine_version=ENGINE_VERSION,research_reading_version=READING_VERSION,pdf_reader_version=PDF_READER_VERSION,
                          html_reader_version=HTML_READER_VERSION if p.get('arxiv_id') else 0,
                          pmc_reader_version=PMC_READER_VERSION if p.get('source')=='pnas' else 0,
                          evidence_scope='paper_text' if full else 'abstract',full_text_status=reading['status'],full_text_retry_after=(date.today()+timedelta(days=7)).isoformat())
            if full:
                record['paper_text_sha256']=reading['text_sha256']
                if reading.get('format')=='arxiv_html':
                    record.update(paper_source_url=reading['url'],paper_sections=reading['sections'])
                    if reading.get('arxiv_id'):
                        record['arxiv_id']=reading['arxiv_id']
                elif reading.get('format')=='pmc_xml':
                    record.update(paper_source_url=reading['url'],paper_sections=reading['sections'],
                                  paper_pmcid=reading['pmcid'],paper_doi=p['doi'])
                else:
                    record.update(pdf_url=reading['url'],paper_pages=reading['pages'])
            stage='persistence'
            client.table('brief_editorial_provenance').upsert({'input_sha256':digest({'paper':p['key'],'metadata':p['metadata_sha256'],'prompt':PROMPT_VERSION,'reading_version':READING_VERSION,'evidence_sha256':digest(evidence),'model_revision':ai_runtime.identity()['revision'] if ai_runtime.uses_openai() else 'local'}),'proof':{'abstract':p.get('abstract',''),'metadata_sha256':p['metadata_sha256'],'paper_reading':{k:v for k,v in reading.items() if k!='text'},'evidence':evidence,'validation':proof}},on_conflict='input_sha256').execute()
            selected.append(record);counts['generated']+=1
            retry.pop(p['key'],None)
            audit.append({'key':p['key'],'metadata_sha256':p['metadata_sha256'],'abstract':p.get('abstract',''),'validation':proof,'output_sha256':digest(record)})
            print('Saved research '+p['key'],flush=True)
            repeated_model_failure=None;model_failure_streak=0
        except TimeoutError as error:
            counts['deferred']+=1;selected.append({**fallback,'summary_status':'pending'})
            if isinstance(error,ai_runtime.AIBudgetExceeded):deadline=time.monotonic()
        except Exception as e:
            counts['failed']+=1;selected.append({**fallback,'summary_status':'retrying'})
            diagnostic=failure_diagnostic(e,stage)
            retry[p['key']]['last_diagnostic']=diagnostic
            failures.append({'key':p['key'],**diagnostic})
            if isinstance(e,EditorialError) and diagnostic['code'] in SOURCE_REJECTIONS:
                retry[p['key']]['rejected_fingerprint']=rejection_fingerprint(p,seeds.get(p['key'],{}))
            if isinstance(e, EditorialError):
                try:
                    retain_rejection(client,p,reading,seeds.get(p['key'],{}),e,stage)
                    retry[p['key']]['private_provenance_retained']=True
                except Exception:
                    # Preserve the original failure and input hold even when
                    # the provenance service is unavailable. No secret-bearing
                    # database error or rejected copy belongs in public logs.
                    retry[p['key']]['private_provenance_retained']=False
                    print('::warning::Private research rejection provenance could not be saved; original rejection remains held.',flush=True)
            print('Summary withheld for '+p['key']+': '+json.dumps(diagnostic,sort_keys=True),flush=True)
            if isinstance(e,ai_runtime.AIError):
                fingerprint=(diagnostic['stage'],diagnostic['code'])
                model_failure_streak=model_failure_streak+1 if fingerprint==repeated_model_failure else 1
                repeated_model_failure=fingerprint
                if e.fatal or model_failure_streak>=3:
                    # Stop paying for the same systemic failure across the queue.
                    # The remaining items are checkpointed as deferred below.
                    deadline=time.monotonic()
                    print('::warning::Research model processing stopped after repeated/systemic '+diagnostic['code']+'; remaining papers are saved for a later pass.',flush=True)
            else:
                repeated_model_failure=None;model_failure_streak=0
        checkpoint()
    retry={k:v for k,v in retry.items() if k in {p['key'] for p in data['papers']}}
    checkpoint()
    (ROOT/'data/research/private/validation.json').write_text(json.dumps(audit,ensure_ascii=False,indent=2)+'\n')
    failure_counts=dict(Counter(x['code'] for x in failures))
    (ROOT/'data/research/generation-status.json').write_text(json.dumps({**counts,'engine_version':ENGINE_VERSION,'failure_counts':failure_counts,'failed_items':failures,'updated_at':datetime.now(timezone.utc).isoformat()},indent=2)+'\n')
    print(json.dumps(counts,indent=2))
    if os.environ.get('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'],'a') as f:
            f.write('## Research\n\n'+'\n'.join(f'- {k}: **{v}**' for k,v in counts.items())+'\n\nAbstract-only summaries are labelled. Sources without an abstract remain original-paper links.\n')
            if failures:f.write('\nDraft rejection reasons:\n\n'+'\n'.join(f'- `{code}`: **{count}**' for code,count in sorted(failure_counts.items()))+'\n\nSafe per-item details are in `data/research/generation-status.json`.\n')
    if counts['failed'] and not counts['generated']:raise SystemExit(1)
if __name__=='__main__':main()
