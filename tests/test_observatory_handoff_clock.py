"""Repository clock handoff retains source gates and serial generation."""
import unittest
from pathlib import Path
import yaml
ROOT=Path(__file__).resolve().parents[1]

def workflow(name):
    return yaml.load((ROOT/'.github/workflows'/name).read_text(),Loader=yaml.BaseLoader)

class ObservatoryHandoffClock(unittest.TestCase):
    def test_external_checkpoint_completion_wakes_existing_serial_handoff(self):
        handoff=workflow('follow-observatory.yml')
        trigger=handoff['on']['workflow_run']
        self.assertEqual(trigger['workflows'],[workflow('publish-saved-news.yml')['name']])
        self.assertEqual(trigger['types'],['completed'])
        self.assertEqual(trigger['branches'],['main'])
        gate=handoff['jobs']['check']['if']
        self.assertIn("github.event.workflow_run.conclusion == 'success'",gate)
        self.assertIn("github.event.workflow_run.head_branch == 'main'",gate)
        self.assertEqual(handoff['concurrency']['group'],'brief-observatory-handoff')
        self.assertEqual(handoff['concurrency']['cancel-in-progress'],'false')
        self.assertEqual(workflow('generate-brief-editorial.yml')['concurrency']['group'],'brief-generation')
    def test_clock_only_compares_and_existing_source_rejection_gates_control_writer(self):
        handoff=workflow('follow-observatory.yml')
        check=handoff['jobs']['check']
        self.assertEqual(check['steps'][-1]['run'],'python scripts/check_observatory_update.py')
        writer=handoff['jobs']['editorial']
        self.assertEqual(writer['if'],"needs.check.outputs.needs_update == 'true' || needs.check.outputs.needs_editorial_retry == 'true'")
        self.assertEqual(writer['uses'],'./.github/workflows/generate-brief-editorial.yml')
        self.assertEqual(writer['with'],{'news_only':'true','news_limit':'0'})
        self.assertIn('.github/workflows/follow-observatory.yml',handoff['on']['push']['paths'])
        self.assertEqual(handoff['on']['schedule'],[{'cron':'41 * * * *'}])
