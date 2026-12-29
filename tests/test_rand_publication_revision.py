from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import build_site


class RandPublicationRevision(unittest.TestCase):
    def test_only_exact_metadata_change_can_reuse_review(self):
        # W52 Observatory PR 76 fixes the publisher day and RAND translation.
        # Full article 3290d0d34a14ebc6917fbc37bd6e180c, no change to prose.
        basis = dict(prompt_version=build_site.PROMPT_VERSION, release_id='2026-W52',
                     source_release_sha256='b8b359a3f13cf57f118bb5d5e25bf02a7cdf000d00765f7fb8c617ff1fb011c8',
                     editorial_source_fingerprint='984fd8d7fd535ee14ebb231457ca2a287f36b62ad3cf7372a201d437a3d4ed2c',
                     editorial_content_fingerprint='fda4e237f6918bf6895673cce475019614344d83a9ec58438dbcbbf8fa14331a')
        version = dict(publication_status='published', evidence_basis_summary=basis)
        row = dict(event_id='982cdb0b-e943-4b6e-9027-4bc094ea9515')
        release = dict(release_id='2026-W52', content_sha256='new')
        def valid():
            return build_site.version_valid(version, row, release, dict(event_id=row['event_id']))
        with patch.object(build_site, 'editorial_content_fingerprint',
                          return_value='05feed803abdd12886f32039c4599c18c12867271be01eefa0bbf31a09931152') as current:
            self.assertTrue(valid())
            for key in ('editorial_source_fingerprint', 'editorial_content_fingerprint',
                        'source_release_sha256', 'release_id'):
                with patch.dict(basis, {key: 'changed'}):
                    self.assertFalse(valid())
            current.return_value = 'changed-body-or-event'
            self.assertFalse(valid())
