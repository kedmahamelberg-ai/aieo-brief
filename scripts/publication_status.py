"""Identify real production publication work; no model or database access."""
WRAPPERS = frozenset({'Follow Observatory Editions', 'Publish Saved News Checkpoints',
                      'Update Brief Government AI Announcements', 'Refresh Brief Research'})


def active_publication_ids(runs, fetch_jobs, current_run_id=None):
    active = []
    for run in runs:
        if (run.get('status') == 'completed'
                or (current_run_id is not None and str(run.get('id')) == str(current_run_id))
                or run.get('head_branch', 'main') != 'main'):
            continue
        if run.get('name') == 'Build and Publish AIEO Brief':
            active.append(run['id'])
        elif run.get('name') in WRAPPERS:
            if any(job.get('status') != 'completed'
                   and job.get('name', '').startswith('publish /')
                   for job in fetch_jobs(run['id'])):
                active.append(run['id'])
    return active


def deferred_verification(error, runs, fetch_jobs, current_run_id=None):
    publishers = active_publication_ids(runs, fetch_jobs, current_run_id)
    if not publishers:
        return None
    return {'status': 'deferred', 'verification_passed': False,
            'reason': 'publication_in_progress', 'publication_run_ids': publishers,
            'observed_mismatch': str(error),
            'next_check': 'Existing publisher-completion trigger or independent government parity checkpoint'}
