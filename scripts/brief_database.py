import json,os
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def paged(client, table, columns, page_size=500):
    """Read by stable primary key even when writers insert or reorder rows."""
    key = {
        "brief_stories": "story_id",
        "brief_story_versions": "story_version_id",
        "brief_event_evidence_readiness": "event_id",
    }[table]
    after = None
    while True:
        query = client.table(table).select(columns).order(key).limit(page_size)
        if after is not None:
            query = query.gt(key, after)
        rows = query.execute().data or []
        if not rows:
            break
        cursor = rows[-1][key]
        if cursor is None or cursor == after:
            raise ValueError(f"{table} page did not advance")
        yield from rows
        # The server may apply a smaller cap than requested. Only an empty
        # result after the cursor proves the end of the available records.
        after = cursor


def dbmaps(mock):
    if mock:
        stories = json.loads((ROOT/"data/mock/stories.json").read_text())
        readiness = json.loads((ROOT/"data/mock/readiness.json").read_text())
        editorial = json.loads((ROOT/"data/mock/editorial.json").read_text())
        return stories, readiness, editorial

    from supabase import create_client
    client = create_client(
        os.environ["SUPABASE_URL"],
        os.environ["SUPABASE_SECRET_KEY"],
    )
    stories = {
        str(row["event_id"]): row
        for row in paged(
            client,
            "brief_stories",
            "story_id,event_id,slug,status,current_headline,current_deck,current_takeaway",
        )
        if row.get("event_id")
    }
    readiness = {
        str(row["event_id"]): row
        for row in paged(
            client,
            "brief_event_evidence_readiness",
            "event_id,source_count,full_source_count,headline_only_count,editorial_evidence_level",
        )
        if row.get("event_id")
    }

    # Prefer the highest preview/published version for each story.
    editorial_by_story = {}
    rows = list(
        paged(
            client,
            "brief_story_versions",
            "story_version_id,story_id,event_id,version_number,editorial_headline,"
            "editorial_deck,body_markdown,what_happened,why_it_matters,for_humans,"
            "for_ai,relationship_configuration,human_direction,ai_direction,"
            "review_status,publication_status,evidence_basis_summary,created_at",
        )
    )
    rows.sort(key=lambda row: int(row.get("version_number") or 0), reverse=True)
    for row in rows:
        if row.get("publication_status") not in {"preview","published"}:
            continue
        sid = str(row.get("story_id"))
        if sid not in editorial_by_story:
            editorial_by_story[sid] = row

    editorial = {}
    for event_id, story in stories.items():
        version = editorial_by_story.get(str(story.get("story_id")))
        if version:
            editorial[event_id] = version

    return stories, readiness, editorial


def recovered_public_source_links():
    """Use a verified alternate HTML page as a citation only with its current body."""
    from supabase import create_client
    client = create_client(os.environ["SUPABASE_URL"], os.environ["SUPABASE_SECRET_KEY"])
    attempts = (client.table("brief_article_fetch_attempts")
                .select("article_id,source_url,attempted_at,metadata")
                .eq("outcome", "stored")
                .contains("metadata", {"recovered_from_alternate": True})
                .order("attempted_at", desc=True).limit(500).execute().data or [])
    accepted = {}
    for row in attempts:
        metadata = row.get("metadata") or {}
        if metadata.get("candidate_kind") not in {
                "publisher_linked_canonical", "publisher_linked_full_story",
                "publisher_linked_full_story_redirect"}:
            continue
        accepted.setdefault(str(row["article_id"]), {
            "discovery_url": row.get("source_url"),
            "url": metadata.get("final_url"),
        })
    if not accepted:
        return {}
    snapshots = (client.table("brief_article_content_snapshots")
                 .select("article_id,source_url,text_sha256")
                 .eq("is_current", True)
                 .in_("article_id", list(accepted)).execute().data or [])
    for snapshot in snapshots:
        aid = str(snapshot["article_id"])
        if aid in accepted and accepted[aid]["url"] == snapshot.get("source_url"):
            accepted[aid]["body_sha256"] = snapshot.get("text_sha256")
    return {aid: row for aid, row in accepted.items() if row.get("body_sha256")}


def current_maps(client, event_ids):
    stories = {
        str(row["event_id"]): row
        for row in paged(
            client,
            "brief_stories",
            "story_id,event_id,slug,status,current_headline,current_deck,current_takeaway",
        )
        if row.get("event_id")
    }
    readiness = {
        str(row["event_id"]): row
        for row in paged(
            client,
            "brief_event_evidence_readiness",
            "event_id,source_count,full_source_count,source_excerpt_count,"
            "discovery_snippet_count,headline_only_count,editorial_evidence_level",
        )
        if row.get("event_id")
    }

    evidence = {eid: [] for eid in event_ids}
    event_id_list = list(event_ids)
    for i in range(0, len(event_id_list), 25):
        batch = event_id_list[i:i+25]
        rows = (
            client.table("brief_event_source_evidence")
            .select(
                "event_id,event_title,event_summary,event_date,article_id,is_canonical_source,"
                "source_headline,publisher,source_url,published_at,evidence_basis,evidence_text,"
                "evidence_at,evidence_ref,extraction_quality"
            )
            .in_("event_id", batch)
            .execute()
            .data or []
        )
        for row in rows:
            evidence.setdefault(str(row["event_id"]), []).append(row)

    latest_versions = {}
    for i in range(0, len(list(stories.values())), 25):
        batch_story_ids = [str(row["story_id"]) for row in list(stories.values())[i:i+25]]
        if not batch_story_ids:
            continue
        rows = (
            client.table("brief_story_versions")
            .select(
                "story_version_id,story_id,event_id,version_number,review_status,editorial_headline,editorial_deck,body_markdown,what_happened,why_it_matters,for_humans,for_ai,relationship_configuration,human_direction,ai_direction,generated_artifact_id,"
                "publication_status,evidence_basis_summary,created_at"
            )
            .in_("story_id", batch_story_ids)
            .order("version_number", desc=True)
            .execute()
            .data or []
        )
        for row in rows:
            sid = str(row["story_id"])
            if sid not in latest_versions:
                latest_versions[sid] = row

    return stories, readiness, evidence, latest_versions
