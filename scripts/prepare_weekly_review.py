#!/usr/bin/env python3
"""Create a private review artifact for a weekly Brief edition.

This is deliberately separate from the public site build. It prepares a
source-linked draft artifact without writing the archive or deploying the site.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

from build_site import ROOT, cards, inputs, papers
from editorial_corrections import apply_corrections
from brief_database import dbmaps
from weekly_overviews import prepare_weekly_overviews
from weekly_editorials import eligible, ready_valid
from weekly_review_delivery import REPOSITORY, email_content, require_reviewable
from weekly_review_gate import approved_for_release, reopen_requested


def main() -> None:
    release, symbiosis = inputs()
    release_id = str(release.get("release_id", ""))
    expected_release_id = os.environ.get("EXPECTED_RELEASE_ID")
    if expected_release_id and release_id != expected_release_id:
        raise ValueError("Observatory release changed after the weekly review gate")
    if approved_for_release(ROOT, release_id) and not reopen_requested():
        output = os.environ.get("GITHUB_OUTPUT")
        if output:
            with Path(output).open("a", encoding="utf-8") as handle:
                handle.write(f"release_id={release_id}\nready=false\nneeds_review=false\n")
        print(f"Skipping {release_id}: the owner-approved edition is already published.")
        return
    registry, readiness, editorial = dbmaps(False)
    news = cards(release, symbiosis, registry, readiness, editorial)
    research = papers()
    apply_corrections(news, ROOT)
    apply_corrections(research, ROOT)
    # This returns a candidate in memory only.  write_archive=False is the
    # non-negotiable boundary between a review and a public release.
    parent = os.getenv("REJECTED_RUN", "")
    if parent:
        from weekly_feedback import checked_parent, correct_overview
        from editorial_engine import call_json
        previous, note = checked_parent(parent, release_id, Path("rejected/weekly-review-draft.json"))
        overview = correct_overview(previous, note, news, research, release, ROOT, call_json)
    else:
        overview, _ = prepare_weekly_overviews(
            news, research, release, ROOT, write_archive=False, allow_model=True
        )
    ready = overview.get("editorial_status") == "ready"
    payload = {
        "schema_version": "aieo_weekly_review_draft_v1",
        "release_id": overview.get("release_id"),
        "period_start": overview.get("period_start"),
        "period_end": overview.get("period_end"),
        "requires_human_approval": ready,
        "publication_blocked": True,
        "email_blocked": True,
        "reopen_approved": reopen_requested(),
        "overview": overview,
    }
    if parent:
        payload["revision_of"] = parent
    if ready:
        require_reviewable(payload)
    path = Path("weekly-review-draft.json")
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    )
    run_id = os.environ.get("GITHUB_RUN_ID", "")
    run_url = ("https://github.com/" + REPOSITORY + "/actions/runs/" + run_id
               if run_id.isdigit() else "https://github.com/" + REPOSITORY + "/actions")
    Path("weekly-review-preview.html").write_text(
        email_content(payload, run_url, image_mode="data")["html"], encoding="utf-8"
    )
    approved_path = ROOT / "data/weekly-overviews/approved" / (str(payload["release_id"]) + ".json")
    approved = json.loads(approved_path.read_text(encoding="utf-8")) if approved_path.exists() else {}
    needs_review = ready and (not approved_path.exists() or any(
        not ready_valid(approved.get(kind, {}), {row["key"]: row for row in eligible(rows, release)})
        for kind, rows in (("markets", news), ("research", research))
    ))
    output = os.environ.get("GITHUB_OUTPUT")
    if output:
        with Path(output).open("a") as handle:
            handle.write("release_id=" + str(payload["release_id"]) + "\n")
            handle.write("ready=" + str(ready).lower() + "\n")
            handle.write("needs_review=" + str(needs_review).lower() + "\n")
            handle.write("draft_sha256=" + hashlib.sha256(path.read_bytes()).hexdigest() + "\n")
    print("Prepared review artifact for " + str(payload["release_id"]))
    print("Publication remains blocked pending human approval.")


if __name__ == "__main__":
    main()
