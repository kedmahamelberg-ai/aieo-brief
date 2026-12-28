"""Allow one archive push retry across a timestamp-only government check."""
import json
import subprocess

GOV = "data/governments/public.json"
CLOCKS = {"last_checked_at", "monitor_as_of"}


def same_content(before, after):
    return (isinstance(before, dict) and isinstance(after, dict)
            and isinstance(before.get("records"), dict)
            and all(isinstance(d.get(k), str) for d in (before, after) for k in CLOCKS)
            and before != after
            and {k: v for k, v in before.items() if k not in CLOCKS}
            == {k: v for k, v in after.items() if k not in CLOCKS})


def git(*args):
    return subprocess.check_output(["git", *args], text=True).strip()


def retry():
    base = git("rev-parse", "HEAD^")
    git("fetch", "--quiet", "origin", "main")
    tip = git("rev-parse", "FETCH_HEAD")
    if git("diff", "--name-only", base, tip) != GOV:
        raise SystemExit("Archive push failed outside a government timestamp update")
    git("merge-base", "--is-ancestor", base, tip)
    if not same_content(*(json.loads(git("show", rev + ":" + GOV)) for rev in (base, tip))):
        raise SystemExit("Government content changed during publication")
    git("rebase", tip)
    git("push", "origin", "HEAD:main")


if __name__ == "__main__":
    retry()
