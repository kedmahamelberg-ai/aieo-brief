"""Repository clock handoff retains source gates and serial generation."""
import re
import unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]

def workflow(name):
    return (ROOT/'.github/workflows'/name).read_text()

def job(text,name):
    return re.search(r'(?ms)^  '+re.escape(name)+r':\n(.*?)(?=^  [a-z][a-z_-]*:|\Z)',text).group(1)

class ObservatoryHandoffClock(unittest.TestCase):
    def test_external_checkpoint_completion_wakes_existing_serial_handoff(self):
        handoff=workflow('follow-observatory.yml')
        checkpoint_name=re.search(r'(?m)^name: (.+)$',workflow('publish-saved-news.yml')).group(1)
        self.assertIn("workflows: ['"+checkpoint_name+"']",handoff)
        self.assertRegex(handoff,r'workflow_run:\n    workflows:.*\n    types: \[completed\]\n    branches: \[main\]')
        gate=job(handoff,'check')
        self.assertIn("github.event.workflow_run.conclusion == 'success'",gate)
        self.assertIn("github.event.workflow_run.head_branch == 'main'",gate)
        self.assertIn('group: brief-observatory-handoff',handoff)
        self.assertIn('cancel-in-progress: false',handoff)
        self.assertIn('group: brief-generation',workflow('generate-brief-editorial.yml'))
    def test_clock_only_compares_and_existing_source_rejection_gates_control_writer(self):
        handoff=workflow('follow-observatory.yml')
        self.assertIn('run: python scripts/check_observatory_update.py',job(handoff,'check'))
        writer=job(handoff,'editorial')
        self.assertIn("if: needs.check.outputs.needs_update == 'true' || needs.check.outputs.needs_editorial_retry == 'true'",writer)
        self.assertIn('uses: ./.github/workflows/generate-brief-editorial.yml',writer)
        self.assertIn('news_only: true',writer)
        self.assertIn("news_limit: '0'",writer)
        self.assertIn("- '.github/workflows/follow-observatory.yml'",handoff)
        self.assertIn("cron: '41 * * * *'",handoff)

    def test_pending_private_review_alone_cannot_redeploy_public_site(self):
        publish=job(workflow('follow-observatory.yml'),'publish')
        condition=next(line for line in publish.splitlines() if line.strip().startswith('if:'))
        self.assertNotIn('needs_weekly_review',condition)
        for flag in ('needs_update','needs_daily_refresh','needs_editorial_retry'):
            self.assertIn(f"needs.check.outputs.{flag} == 'true'",condition)
        self.assertIn("BRIEF_WRITE_WEEKLY_OVERVIEWS: 'false'",workflow('build-brief-preview.yml'))
        self.assertIn('python scripts/prepare_weekly_review.py',workflow('prepare-weekly-review.yml'))

    def test_social_package_requires_deployment_and_an_actual_production_attempt(self):
        social=workflow('prepare-social-review.yml')
        self.assertIn('actions: read',social)
        self.assertIn('python3 scripts/news_verification_due.py',social)
        self.assertRegex(social,r"if: steps.publication.outputs.due == 'true'\s+id: completion")
        self.assertIn("steps.production.outcome == 'success' || steps.production.outcome == 'failure'",social)
        self.assertLess(social.index('verify_live_news_coverage.py'),social.index('id: production'))
