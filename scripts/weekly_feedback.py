"""Identify a single owner-requested private correction. No publication authority."""
import json
import os
import re
from pathlib import Path
from urllib.request import Request, urlopen

from weekly_review_gate import REPOSITORY, RELEASE_ID

OWNER_ID = 209744145
OWNER_LOGIN = "kedmahamelberg-ai"
ENVIRONMENT = "weekly-editorial"


def api(path):
    req = Request("https://api.github.com/repos/" + REPOSITORY + path,
                  headers={"Authorization": "Bearer " + os.environ["GITHUB_TOKEN"],
                           "Accept": "application/vnd.github+json"})
    with urlopen(req, timeout=25) as response:
        return json.load(response)


def feedback(run_id):
    if not re.fullmatch(r"[1-9][0-9]*", run_id):
        raise ValueError("Invalid parent run")
    base = "/actions/runs/" + run_id
    run = api(base)
    if (run.get("path") != ".github/workflows/prepare-weekly-review.yml"
            or run.get("head_branch") != "main" or run.get("run_attempt") != 1
            or run.get("conclusion") != "failure"
            or (run.get("head_repository") or {}).get("full_name") != REPOSITORY):
        return None
    votes = [r for r in api(base + "/approvals")
             if any(env.get("name") == ENVIRONMENT for env in r.get("environments", []))]
    if len(votes) != 1:
        return None
    vote = votes[0]
    user = vote.get("user") or {}
    text = (vote.get("comment") or "").strip()
    if (vote.get("state") != "rejected" or user.get("login") != OWNER_LOGIN
            or user.get("id") != OWNER_ID or not text or len(text) > 2000
            or re.search(r"\b(stop|hold|cancel|pause|withdraw|do not send|do not resend|do not revise)\b", text, re.I)):
        return None
    jobs = api(base + "/jobs?per_page=100")
    results = {job["name"]: job["conclusion"] for job in jobs["jobs"]}
    if (results.get("email") != "success" or results.get("approve") != "failure"
            or results.get("publish") != "skipped"):
        return None
    artifacts = api(base + "/artifacts?per_page=100")
    names = [a["name"] for a in artifacts["artifacts"] if not a["expired"]]
    if len(names) != 1:
        return None
    week = names[0].removeprefix("weekly-review-").removesuffix("-" + run_id)
    if not RELEASE_ID.fullmatch(week) or names != [f"weekly-review-{week}-{run_id}"]:
        return None
    return week, text


def checked_parent(run_id, release_id, path):
    note = feedback(run_id)
    if not note or note[0] != release_id:
        raise ValueError("No matching owner correction for this week")
    draft = json.loads(path.read_text())
    if (draft.get("release_id") != release_id or draft.get("revision_of")
            or draft.get("publication_blocked") is not True
            or draft.get("requires_human_approval") is not True
            or draft["overview"]["release_id"] != release_id
            or draft["overview"].get("editorial_status") != "ready"):
        raise ValueError("Wrong or previously revised weekly draft")
    return draft["overview"], note[1]


if __name__ == "__main__":
    if feedback(os.environ["REJECTED_RUN"]):
        with Path(os.environ["GITHUB_OUTPUT"]).open("a") as out:
            out.write("revise=true\n")


def correct_overview(prior, note, news, research, release, root, call):
    """Reuse the cited evidence and require a fresh independent review."""
    import copy
    from weekly_editorials import (art_candidates, create_section, eligible, ready_valid,
                                   validate_section, validate_citation_alignment)
    if any(prior.get(k) != release[k] for k in ("release_id", "period_start", "period_end")):
        raise ValueError("Weekly correction dates changed")
    result = copy.deepcopy(prior)
    history = json.loads((root / "data/weekly-overviews/history.json").read_text())["overviews"]
    changed = False
    for kind, rows in (("markets", news), ("research", research)):
        before = prior[kind]
        validate_section(before)
        available = {x["key"]: x for x in eligible(rows, release)}
        if not ready_valid(before, available):
            raise ValueError("Rejected draft evidence changed")
        selected = [available[key] for key in before["source_hashes"]]
        if kind == "markets":
            codes = {entry["story"]["path"]: entry["code"] for entry in before["entries"]}
            selected = [{**x, "selected_market": codes[x["path"]]} for x in selected]
            if any(row["selected_market"] not in row["markets"] for row in selected):
                raise ValueError("Rejected draft geography changed")
        pictures = art_candidates(root, history, selected, release["release_id"], kind,
                                  preferred_key=before["image_key"])
        pictures = [x for x in pictures if x["key"] == before["image_key"]]
        if len(pictures) != 1:
            raise ValueError("Original weekly artwork unavailable")
        section = create_section(kind, selected, pictures, {"kind": kind, "image_reason_visible": before.get("image_reason_visible", True)}, call,
                                 correction={"comment": note, "title": before["title"],
                                             "text": before["summary"]})
        validate_section(section)
        validate_citation_alignment(section["prose"], selected)
        changed |= any(section[f].split() != before[f].split() for f in ("title", "summary"))
        result[kind] = section
        history.append({kind: section})
    if not changed:
        raise ValueError("Withholding unchanged rejected draft")
    return result
