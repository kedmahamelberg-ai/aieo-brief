"""Register immutable snapshots without replaying the build or maintenance RPCs."""
import time

import httpx


def register_versions(client, versions):
    for start in range(0, len(versions), 100):
        batch = versions[start:start + 100]
        for attempt in range(3):
            try:
                # The server may have committed before the connection reset.
                client.table("brief_ux_content_versions").upsert(
                    batch, on_conflict="content_hash", ignore_duplicates=True
                ).execute()
                break
            except (httpx.NetworkError, httpx.TimeoutException, httpx.RemoteProtocolError):
                if attempt == 2:
                    raise
                print(f"Transient version registration failure at offset {start}. "
                      f"Retrying batch ({attempt + 1}/2).")
                time.sleep(2 ** attempt)
