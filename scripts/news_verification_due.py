"""Skip chained coverage checks when the triggering workflow published nothing.

The independent hourly check always runs. Government imports have their own
full article/parity verifier and must not repeatedly fail the ordinary-news
check for unchanged drafts. Failed writers that deployed partial news progress
are still verified.
"""
import json
import os
from pathlib import Path
from urllib.request import Request, urlopen


def publication_occurred(jobs):
    return any(job.get('name', '').split(' / ')[-1] == 'deploy'
               and job.get('conclusion') == 'success' for job in jobs)


def verification_due(event_name, event, fetch_jobs):
    if event_name != 'workflow_run':
        return True
    # Legacy queued events can still arrive after the workflow trigger changes.
    # Government-only imports verify their own cards and complete article bodies;
    # the independent hourly news check continues to report incomplete news.
    if event['workflow_run'].get('name') == 'Update Brief Government AI Announcements':
        return False
    return publication_occurred(fetch_jobs(event['workflow_run']['id']))


def main():
    event = json.loads(Path(os.environ['GITHUB_EVENT_PATH']).read_text())
    def fetch_jobs(run_id):
        jobs = []
        for page in range(1, 11):
            url = ('https://api.github.com/repos/' + os.environ['GITHUB_REPOSITORY']
                   + '/actions/runs/' + str(int(run_id)) + '/jobs?per_page=100&page=' + str(page))
            request = Request(url, headers={'Authorization': 'Bearer ' + os.environ['GITHUB_TOKEN'],
                                           'Accept': 'application/vnd.github+json'})
            with urlopen(request, timeout=30) as response:
                batch = json.load(response)['jobs']
            jobs.extend(batch)
            if len(batch) < 100:
                return jobs
        raise ValueError('Publication job list exceeds bounded pagination')
    due = verification_due(os.environ['GITHUB_EVENT_NAME'], event, fetch_jobs)
    with open(os.environ['GITHUB_OUTPUT'], 'a') as output:
        output.write('due=' + str(due).lower() + '\n')
    print('Checking live coverage.' if due else 'No ordinary-news deployment to verify; the hourly news check and government parity check remain active.')


if __name__ == '__main__':
    main()
