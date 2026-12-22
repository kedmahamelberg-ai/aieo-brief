"""Release accepted news checkpoints without starting a writer or model."""
from __future__ import annotations

import json
import os
import time
from datetime import datetime, timezone, timedelta
from pathlib import Path

import requests

from government_brief_schedule import changed_live_feed
from government_briefs import POLICY
from verify_live_government_coverage import GovernmentCards
from brief_database import dbmaps
from english_publication import EnglishPublication
from build_site import cards, inputs, apply_current_source_corrections
from check_observatory_update import brief_url

ROOT = Path(__file__).resolve().parents[1]


def live_checkpoint(session, path, stamp):
    """Retry only transient public reads, never a build or model operation."""
    url = brief_url() + path
    for attempt in range(3):
        response = session.get(url, params={'checkpoint_check': stamp},
                               headers={'Cache-Control': 'no-cache'}, timeout=30)
        if response.status_code not in (502, 503, 504) or attempt == 2:
            response.raise_for_status()
            return response
        print(f'Checkpoint GET {path} returned {response.status_code}. Retrying read.')
        response.close()
        time.sleep(2 ** attempt)


def newly_available(current, published):
    live = {item['event_id']: item for item in published.get('stories', [])}
    return [item['event_id'] for item in current
            if item.get('has_editorial') and item.get('what_happened')
            and item.get('body_paragraphs')
            and not live.get(item['event_id'], {}).get('has_editorial')]


def reviewed_box_updates(display, published, reviews):
    """Republish only a reviewed, exact transition on the same live story."""
    live = {row['event_id']: row for row in published.get('stories', [])}
    by_key = {r['key']: r for r in reviews if r.get('before')}
    pending = []
    for row in display:
        review = by_key.get(row.get('key'))
        old = live.get(row.get('event_id'))
        if not review or not old or old.get('key') != row.get('key'):
            continue
        if not all(item.get('has_editorial') and item.get('body_paragraphs')
                   and item.get('edition') == published.get('release_id')
                   and [s.get('url') for s in item.get('sources', [])] == review['source_urls']
                   for item in (old, row)):
            continue
        if (all(old.get(k) == review['before'][k] and row.get(k) == review['after'][k]
                for k in ('for_humans', 'for_ai'))
                and any(old[k] != row[k] for k in ('for_humans', 'for_ai'))):
            pending.append(row['event_id'])
    return pending


def attempted_checkpoint(runs, fetch_jobs, sha):
    return any(sha and run.get('head_sha') == sha
               and run.get('name') == 'Publish Saved News Checkpoints'
               and run.get('status') == 'completed'
               and any(j.get('name', '').startswith('publish /') and j.get('conclusion') != 'skipped'
                       for j in fetch_jobs(run['jobs_url'])) for run in runs)


def publication_busy(runs, fetch_jobs, current_run_id=None):
    for run in runs:
        if run.get('status') == 'completed' or (current_run_id is not None and str(run.get('id')) == str(current_run_id)):
            continue
        if run.get('name') in ('Build and Publish AIEO Brief', 'Publish Saved News Checkpoints'):
            return True
        if run.get('name') in ('Follow Observatory Editions', 'Update Brief Government AI Announcements',
                               'Refresh Brief Research'):
            jobs = fetch_jobs(run['jobs_url'])
            if any(job.get('status') in ('queued', 'in_progress')
                   and job.get('name', '').startswith('publish /') for job in jobs):
                return True
    return False


def saved_government_behind(state, html, now):
    """Only recover a proven older deployment, after allowing for CDN propagation."""
    parser = GovernmentCards()
    parser.feed(html)
    sync = parser.sync or {}
    if (state.get('policy') != POLICY or state.get('pending') or state.get('failures')
            or not state.get('records') or set(state['records']) != set(state.get('checked') or {})):
        return False
    try:
        saved, live, source, deployed = [
            datetime.fromisoformat(value.replace('Z', '+00:00'))
            for value in (state['last_checked_at'], sync['data-last-checked'],
                          state['monitor_as_of'], sync['data-monitor-as-of'])]
    except (AttributeError, KeyError, ValueError):
        return False
    return (all(d.tzinfo for d in (saved, live, source, deployed))
            and live < saved <= now - timedelta(minutes=10) and deployed <= source)


def government_recovery_due(session, runs, jobs, state, now):
    if any(run['name'] == 'Update Brief Government AI Announcements'
           and run['status'] != 'completed' for run in runs):
        return False
    response = live_checkpoint(session, '/governments-say/', int(now.timestamp()))
    if not saved_government_behind(state, response.text, now):
        return False
    # Hold a prior checkpoint publication attempt for investigation. Never
    # loop on a failed build or a CDN that is still serving an old page.
    for run in runs:
        if (run['name'] == 'Publish Saved News Checkpoints' and run['status'] == 'completed'
                and datetime.fromisoformat(run['created_at'].replace('Z', '+00:00'))
                >= datetime.fromisoformat(state['last_checked_at'].replace('Z', '+00:00'))
                and any(job['name'].startswith('publish /') and job.get('conclusion') != 'skipped'
                        for job in jobs(run['jobs_url']))):
            print('Prior saved publication found. Leave the mismatch visible to parity verification.')
            return False
    # A newer Monitor edit belongs to the normal importer. This path only
    # republishes a saved checkpoint whose records and fingerprints still match.
    return not changed_live_feed(state)


def main():
    repository = os.environ.get('GITHUB_REPOSITORY', 'kedmahamelberg-ai/aieo-brief')
    headers = {'Accept': 'application/vnd.github+json',
               'Authorization': 'Bearer ' + os.environ['GITHUB_TOKEN']}
    with requests.Session() as session:
        response = session.get('https://api.github.com/repos/' + repository
                               + '/actions/runs?per_page=100', headers=headers, timeout=30)
        response.raise_for_status()
        def jobs(url):
            result = session.get(url, headers=headers, timeout=30)
            result.raise_for_status()
            return result.json()['jobs']
        runs = response.json()['workflow_runs']
        recover = False
        busy = publication_busy(runs, jobs, os.environ.get('GITHUB_RUN_ID'))
        pending = []
        blocked = []
        if not busy:
            release, relationship = inputs()
            registry, readiness, editorial = dbmaps(False)
            proof_path = ROOT / 'data/editorial/release-source-fingerprints.json'
            proofs = json.loads(proof_path.read_text()) if proof_path.exists() else {}
            current = cards(release, relationship, registry, readiness, editorial,
                            legacy_proofs=proofs)
            apply_current_source_corrections(current, release['release_id'])
            # Compare exactly what the publisher can display, including its
            # cached English gate. A held translation cannot be fixed by a rebuild.
            english = EnglishPublication(ROOT, allow_model=False)
            display = [english.apply(item) for item in current]
            blocked = [item['event_id'] for item, public in zip(current, display)
                       if item.get('has_editorial') and not public.get('has_editorial')]
            result = live_checkpoint(session, '/data/current.json', int(time.time()))
            published = result.json()
            pending = newly_available(display, published)
            from editorial_corrections import W51_IMPACT
            reviewed = reviewed_box_updates(display, published,
                json.loads((ROOT / W51_IMPACT).read_text())['news'])
            if reviewed and not attempted_checkpoint(runs, jobs, os.environ.get('GITHUB_SHA')):
                pending.extend(reviewed)
            if not pending and os.environ.get('GITHUB_EVENT_NAME') != 'push':
                state = json.loads((ROOT / 'data/governments/public.json').read_text())
                recover = government_recovery_due(session, runs, jobs, state, datetime.now(timezone.utc))
    publish = bool(pending) or recover
    report = {'recover_saved_government': recover, 'publication_busy': busy, 'accepted_articles_not_live': None if busy else len(pending),
              'event_ids': pending, 'display_blocked_ids': blocked, 'needs_publish': publish}
    print(json.dumps(report, indent=2))
    if os.environ.get('GITHUB_OUTPUT'):
        with open(os.environ['GITHUB_OUTPUT'], 'a') as output:
            output.write('needs_publish=' + str(publish).lower() + '\n')
    if os.environ.get('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'], 'a') as output:
            output.write('Checkpoint comparison skipped: another publisher is active.\n' if busy
                         else 'Republish saved government checkpoint.\n' if recover
                         else 'Accepted news checkpoint: ' + str(len(pending))
                         + ' completed articles awaiting publication.\n'
                         + str(len(blocked)) + ' saved articles held by the English display check.\n')


if __name__ == '__main__':
    main()
