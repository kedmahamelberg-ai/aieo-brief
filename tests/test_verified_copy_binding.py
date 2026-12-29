import hashlib
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from brief_contract import PROMPT_VERSION, editorial_content_fingerprint
from build_site import version_valid
from generate_editorial_stories import verified_copy_fingerprint


class VerifiedCopy(unittest.TestCase):
    def test_only_exact_verified_body_can_follow_restored_lead(self):
        event = dict(sources=[dict(article_id='a', url='https://example.org/report')])
        text = 'Recovered introduction and full article'
        sha = hashlib.sha256(text.encode()).hexdigest()
        quality = dict(body_sha256=sha, usable_complete_body=True)
        source = dict(evidence_basis='verified_copy', evidence=text, quality=quality,
                      source_url=event['sources'][0]['url'])
        def row(h):
            return dict(event_id='e', axes={}, evidence_basis_summary=dict(
                source_fingerprints={'a': h}, source_quality={'a': dict(quality, body_sha256=h)}))
        item = dict(event=event, source_relationship=row('old'), sources=[source])
        proof = dict(source_sha256=[sha])
        fp = verified_copy_fingerprint(item, proof)
        self.assertEqual(fp, editorial_content_fingerprint(event, row(sha)))
        self.assertIsNone(verified_copy_fingerprint(item, {}))
        for change in (dict(source_url='other'), dict(evidence='changed'),
                       dict(quality={}), dict(evidence_basis='full_source')):
            self.assertIsNone(verified_copy_fingerprint(dict(item, sources=[dict(source, **change)]), proof))
        basis = dict(verified_copy_fingerprint=fp, access_recovery_validated=True,
                     release_id='edition', prompt_version=PROMPT_VERSION)
        version = dict(publication_status='preview', evidence_basis_summary=basis)
        release = dict(release_id='edition', content_sha256='new')
        self.assertTrue(version_valid(version, row(sha), release, event))
        self.assertFalse(version_valid(version, row('different'), release, event))
        basis['access_recovery_validated'] = False
        self.assertFalse(version_valid(version, row(sha), release, event))
