import copy
import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from brief_contract import editorial_source_fingerprint

class SeedSourceIdentity(unittest.TestCase):
    def test_seed_does_not_invalidate_public_source(self):
        event = {"event_id": "notice", "sources": [{"url": "https://example.org/notice"}]}
        relationship = {"axes": {"human": {"direction": "none"}}, "evidence_basis_summary": {"source_fingerprints": {"one": "abc"}}}
        seeded = {**copy.deepcopy(event), "draft_seed": {"editorial_headline": "Reviewed event"}}
        self.assertEqual(editorial_source_fingerprint(event, relationship), editorial_source_fingerprint(seeded, relationship))
        changed = copy.deepcopy(relationship)
        changed["evidence_basis_summary"]["source_fingerprints"]["one"] = "different-body"
        self.assertNotEqual(editorial_source_fingerprint(event, relationship), editorial_source_fingerprint(seeded, changed))
        self.assertNotEqual(editorial_source_fingerprint(event, relationship), editorial_source_fingerprint({**event, "sources": [{"url": "https://example.org/other"}]}, relationship))

if __name__ == "__main__":
    unittest.main()
