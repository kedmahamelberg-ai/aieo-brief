# W49 accepted article source proofs

`legacy-content-proofs.json` binds earlier accepted Brief versions to the
exact event record, source URLs, and complete-source body fingerprints in the
Observatory export. It contains hashes only, not article text or model output.

The three release keys were reconstructed from these published Observatory
commits with `complete_content.build_cohort` and `complete_content.brief_export`:

- `532ceb0` (initial December 7 W49 publication)
- `5addd18` (December 7 reviewed source revision)
- `4d4d79f` (December 11 independent relationship rereading)

The proof is accepted only when the stored Brief version's original editorial
fingerprint also matches. New versions record their own
`editorial_content_fingerprint` in `evidence_basis_summary` and do not need
another legacy entry. An event or full-source change still invalidates reuse.
