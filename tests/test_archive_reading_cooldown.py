import json
from datetime import date
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import generate_research_summaries as research


class ArchiveReadingCooldown(unittest.TestCase):
    def setUp(self):
        self.paper = dict(key='paper:archive-test', date='2026-10-28', source='pnas',
                          doi='10.1073/pnas.2628851123', metadata_sha256='a'*64,
                          url='https://doi.org/10.1073/pnas.2628851123',
                          pdf_url='https://example.org/article.pdf', abstract='private')
        self.hold = research.archive_hold(self.paper, 'pdf_unavailable')

    def test_expired_paper_not_reopened_by_feed_rollover(self):
        paper = self.paper
        self.assertEqual(research.merge_recent({}, [paper], '2026-12-27'), [])
        retry = json.loads(json.dumps({paper['key']: {'archive_hold': self.hold}}))
        self.assertNotIn('abstract', self.hold)
        self.assertEqual(research.pending({'papers': [paper]}, {}, retry), [])
        self.assertFalse(research.held_for_reading(paper, {paper['key']: {'has_editorial': True}}, retry))
        for change in (dict(full_text_probe='read'), dict(doi='other'), dict(metadata_sha256='new'),
                       dict(pdf_url='https://example.org/new.pdf'), dict(arxiv_id='2612.12345v2')):
            updated = dict(paper, **change)
            self.assertEqual(research.pending({'papers': [updated]}, {}, retry), [updated])

    def test_reader_change_and_expiry(self):
        for change in (dict(pdf_reader_version=-1), dict(full_text_retry_after=date.today().isoformat())):
            retry = {self.paper['key']: {'archive_hold': dict(self.hold, **change)}}
            self.assertFalse(research.held_for_reading(self.paper, {}, retry))
        self.assertEqual(research.archive_hold(self.paper, 'read'), {})
        self.assertEqual(research.archive_hold(self.paper, 'other_failure'), {})
