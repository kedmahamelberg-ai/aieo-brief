"""Decide whether the daily government import is due in Europe/Amsterdam."""
from __future__ import annotations
import argparse
import json
import os
from datetime import datetime, time, timedelta
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError
from time import sleep
from zoneinfo import ZoneInfo
from government_briefs import FEED, POLICY, candidate, fingerprint, monitor_record

AMSTERDAM = ZoneInfo("Europe/Amsterdam")
MAX_SNAPSHOT_BYTES = 64_000_000
SUMMER_CHECKS = {'15 8 * * *', '45 14 * * *'}
WINTER_CHECKS = {'15 9 * * *', '45 15 * * *'}


def verify_slot(now, event_name, schedule, import_changed=False):
    """Run two parity checks at 10:15 and 16:45 Amsterdam, including DST."""
    if import_changed or event_name != 'schedule':
        return True
    local = now.astimezone(AMSTERDAM)
    slots = SUMMER_CHECKS if local.dst() != timedelta(0) else WINTER_CHECKS
    return schedule in slots


def feed_has_changes(state, snapshot):
    """Check exact Monitor eligibility and input hashes without a second AI judgment."""
    if not isinstance(snapshot, dict) or not isinstance(snapshot.get("items"), list) or not snapshot.get("as_of"):
        raise ValueError("Monitor government snapshot is invalid")
    checked = state.get("checked") or {}
    records = state.get("records") or {}
    if not snapshot['items'] and (records or checked):
        raise ValueError('Monitor government snapshot is unexpectedly empty')
    seen = set()
    for item in snapshot["items"]:
        ident = str(item.get("id") or "")
        if not ident or ident in seen:
            continue
        seen.add(ident)
        if candidate(item):
            sha = fingerprint(item)
            if checked.get(ident) != sha or records.get(ident) != monitor_record(item, sha):
                return True
        elif ident in records or ident in checked:
            return True
    # The public Monitor snapshot is complete. An item withdrawn from that
    # snapshot must also be removed from the Brief, including its old URL.
    return bool((set(records) | set(checked)) - seen)


def read_live_feed(*, previous_etag=None):
    request = Request(FEED, headers={"Cache-Control": "no-cache", "User-Agent": "AIEO-Brief-daily-government-sync/1.0"})
    if previous_etag:
        request.add_header("If-None-Match", previous_etag)
    # A transient CDN/server outage must not abort the daily check on its first GET.
    # Retry only reads, with a fixed bound; persistent failures remain visible.
    for attempt in range(3):
        try:
            with urlopen(request, timeout=45) as response:
                etag = response.headers.get("ETag") if hasattr(response, "headers") else None
                payload = response.read(MAX_SNAPSHOT_BYTES + 1)
            break
        except HTTPError as error:
            if previous_etag and error.code == 304:
                error.close()
                return None
            if error.code not in (429, 500, 502, 503, 504) or attempt == 2:
                raise
        except (URLError, TimeoutError):
            if attempt == 2:
                raise
        sleep(2 ** (attempt + 1))
    if len(payload) > MAX_SNAPSHOT_BYTES:
        raise ValueError(f"Monitor government snapshot exceeds {MAX_SNAPSHOT_BYTES} bytes")
    snapshot = json.loads(payload)
    if isinstance(snapshot, dict) and isinstance(etag, str) and etag:
        snapshot["_response_etag"] = etag
    return snapshot


def changed_live_feed(state, now=None):
    """Allow a scheduled Monitor deployment to finish before declaring no changes."""
    snapshot = read_live_feed()
    if feed_has_changes(state, snapshot):
        return True
    local = (now or datetime.now(AMSTERDAM)).astimezone(AMSTERDAM)
    cutoff = snapshot.get('latest_source_collection_cutoff')
    if local.hour in (9, 15) and local.minute < 15 and cutoff:
        expected = local.replace(minute=0, second=0, microsecond=0)
        observed = datetime.fromisoformat(cutoff.replace('Z', '+00:00'))
        if observed.tzinfo is None:
            raise ValueError('Monitor collection cutoff must include a timezone')
        if observed < expected:
            # One read only. Keep the normal verifier and the 16:05 gate intact.
            print('Monitor still shows the previous collection. Rechecking once in 45 seconds.')
            sleep(45)
            return feed_has_changes(state, read_live_feed())
    # A correction can deploy while the checkpoint wake-up reads the old
    # feed. Revalidate once before skipping the import. Keep parity checks
    # independent and avoid downloading another unchanged snapshot.
    tag = snapshot.get('_response_etag')
    if tag and os.environ.get('GITHUB_EVENT_NAME') == 'workflow_run':
        sleep(12)
        latest = read_live_feed(previous_etag=tag)
        return latest is not None and feed_has_changes(state, latest)
    return False

def is_due(state, now):
    local = now.astimezone(AMSTERDAM)
    due_at = datetime.combine(local.date(), time(16, 5), AMSTERDAM)
    if local < due_at:
        return False
    # A changed import policy needs one catch-up even after an earlier same-day check.
    if state.get("policy") != POLICY:
        return True
    checked = state.get("last_checked_at")
    if not checked:
        return True
    checked_at = datetime.fromisoformat(checked.replace("Z", "+00:00"))
    if checked_at.tzinfo is None:
        raise ValueError("last_checked_at must include a timezone")
    return checked_at.astimezone(AMSTERDAM) < due_at


def import_due(state, now, check_feed=False):
    if is_due(state, now):
        return True
    return check_feed and changed_live_feed(state, now)

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--state", type=Path, default=Path("data/governments/public.json"))
    parser.add_argument("--force", action="store_true", help="Recheck a corrected Monitor feed after today's import")
    parser.add_argument("--check-feed", action="store_true", help="Import later same-day Monitor corrections on scheduled wake-ups")
    parser.add_argument("--verify-slot", action="store_true", help="Gate the twice-daily live parity check")
    args = parser.parse_args()
    if args.verify_slot:
        verify = verify_slot(datetime.now(AMSTERDAM), os.environ.get('GITHUB_EVENT_NAME', ''),
                             os.environ.get('GITHUB_EVENT_SCHEDULE', ''),
                             os.environ.get('IMPORT_CHANGED') == 'true')
        print('Government live parity check ' + ('is due' if verify else 'is not due'))
        if os.environ.get('GITHUB_OUTPUT'):
            with open(os.environ['GITHUB_OUTPUT'], 'a') as output:
                output.write('verify=' + str(verify).lower() + '\n')
        return 0
    state = json.loads(args.state.read_text()) if args.state.exists() else {}
    # A late Monitor collection can add yesterday's eligible records after the
    # preceding daily import. Check exact fingerprints on every wake-up; the
    # 16:05 daily check remains independently due.
    due = args.force or import_due(state, datetime.now(AMSTERDAM), args.check_feed)
    print("Daily government import " + ("is due" if due else "is not due or already checked"))
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a") as output:
            output.write("due=" + str(due).lower() + "\n")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
