# Weekly social approval production

Starting with source edition 2026-W50 (publication 2026-W51), prepare 28 topic slots: Monday–Sunday at 08:00, 12:00, 16:00 and 20:00 Europe/Amsterdam. Each slot has LinkedIn, Facebook, Instagram and Substack Note drafts. Wednesday 12:00 is research; the other 27 slots are distinct source-backed news stories. The existing weekly Substack article remains a separate draft.

Prepare Social Approval Batch starts on a successful collection/publication handoff. Sunday at 16:00 the target becomes the following publication week. Before rendering, strict coverage verification requires the complete collection and live article bodies. Durable edition state prevents duplicate preparation; approved or published weeks remain closed. Email Social Approval Batch delivers the package to the configured owner for review. Approval is still required before scheduling or publishing.

Before approval, inspect actual platform queues and start after the last scheduled post. Never overwrite an existing scheduled item. For W51, LinkedIn and Meta showed no scheduled posts, with the latest published posts Sunday 13 December at 18:00. Substack's Posts scheduled tab was empty; its separate Notes queue still needs confirmation before scheduling Notes. The proposed first slot is Monday 14 December at 08:00.

The first slide must always be a question, including research posts. Package validation rejects a statement on any first slide.

Prefer people and faces, then useful photographic metaphors. Check each crop and source license. Photographs unrelated to the reported event must be clearly labeled illustrative. Avoid unrelated crisis, protest, celebrity or victim images. Curated sources are pinned by SHA-256, with permanent source and byte-history deduplication.

LinkedIn identities must have official evidence, an exact profile/page URL and a current verification date in config/social-linkedin-identities.json. Put mentions after the hashtags. Caption text beginning with @ does not create an active mention: select the exact verified account in LinkedIn's native picker after approval, then check the saved post and record its selected profile URLs. Unverified identities must remain untagged. Package validation rejects missing, stale or mismatched identity evidence and incomplete saved-mention verification.

Validation: python3 -m unittest discover -s tests. The approval artifact includes prepared media, copy, verified target URLs, sources and link checks. Human review must confirm the final visual meaning, native mentions, platform queues and schedule before publication.
