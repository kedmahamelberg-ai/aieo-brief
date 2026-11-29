"""Identify the replacement Pages build before discarding an outdated artifact."""
import json
import os
from pathlib import Path
import subprocess
import time
from urllib.request import Request, urlopen


def successor(runs, current_run, main_sha):
    return next((run for run in runs if run["id"] != current_run
                 and run.get("head_sha") == main_sha and run.get("head_branch") == "main"
                 and run.get("event") in {"workflow_run", "push", "workflow_dispatch"}
                 and run.get("status") in {"queued", "pending", "in_progress", "waiting", "requested"}), None)


def main():
    repo = os.environ["GITHUB_REPOSITORY"]
    for attempt in range(4):
        subprocess.run(["git", "fetch", "--quiet", "origin", "main"], check=True)
        sha = subprocess.check_output(["git", "rev-parse", "origin/main"], text=True).strip()
        path = f"repos/{repo}/actions/workflows/build-brief-preview.yml/runs?branch=main&head_sha={sha}&per_page=100"
        request = Request("https://api.github.com/" + path, headers={"User-Agent": "AIEO-Brief-Pages"})
        with urlopen(request, timeout=15) as response:
            runs = json.load(response)["workflow_runs"]
        run = successor(runs, int(os.environ["GITHUB_RUN_ID"]), sha)
        if run:
            url = f"https://github.com/{repo}/actions/runs/{run['id']}"
            message = f"A newer research checkpoint changed during this build. Its replacement publication is {url}."
            print(message)
            with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a") as summary:
                summary.write(message + "\n")
            return
        if attempt < 3:
            time.sleep(5)
    raise SystemExit("Conflicting research data on main has no confirmed replacement build")


if __name__ == "__main__":
    main()
