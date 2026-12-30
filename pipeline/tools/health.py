"""Is Kestrel healthy? Run by health.yml every six hours. Keeps ONE open GitHub issue, "Kestrel needs attention", assigned to the
owner, while something is wrong, and closes it when nothing is. A weekly job that failed gets one second try first.

  health.py key                 how long the NASA key has left (the only step that sees the key; prints a date, never the key)
  health.py report <data dir>   everything else; reads KEY_ENDS, writes the issue
"""
import base64
import json
import os
import sys
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, "pipeline")
TITLE = "Kestrel needs attention"
KEY_WARN_DAYS = 21
# file: (name, hours without a success before it is a problem)
JOBS = {"radar.yml": ("Radar", 24), "tiles.yml": ("Tiles", 24), "slow-read.yml": ("Slow movers", 36),
        "publish-status.yml": ("Daily pipeline", 48), "weekly.yml": ("Weekly sources", 9 * 24)}


def key_end(token: str) -> datetime:
    """An Earthdata key carries its own end date in its middle part."""
    mid = token.split(".")[1]
    return datetime.fromtimestamp(json.loads(base64.urlsafe_b64decode(mid + "=" * (-len(mid) % 4)))["exp"], timezone.utc)


def key_problem(ends: str, now: datetime) -> list[str]:
    if not ends:
        return ["NASA key: its end date could not be read."]
    left = (datetime.fromisoformat(ends) - now).days
    if left < 0:
        return [f"NASA key ENDED on {ends[:10]}. Radar has stopped. Make a new one and replace the EARTHDATA_TOKEN secret."]
    return [f"NASA key ends on {ends[:10]}. Make a new one and replace the EARTHDATA_TOKEN secret."] if left <= KEY_WARN_DAYS else []


def job_problem(name: str, hours: int, runs: list[dict], now: datetime) -> tuple[list[str], bool]:
    """runs: finished runs, newest first. Returns (problems, try it again now?). Only the weekly job is tried again: the rest return by themselves."""
    when = lambda r: datetime.fromisoformat(r["created_at"].replace("Z", "+00:00"))  # noqa: E731
    good = [when(r) for r in runs if r["conclusion"] == "success"]
    out = [] if good and now - good[0] <= timedelta(hours=hours) else [f"{name}: no successful run in the last {hours} hours."]
    bad = [r["conclusion"] in ("failure", "timed_out", "startup_failure") for r in runs[:2]]
    weekly = hours > 7 * 24
    if weekly and bad == [True, True]:
        out.append(f"{name}: failed, and so did the second try. {runs[0]['html_url']}")
    return out, weekly and bad[:1] == [True] and bad != [True, True]


def api(path: str, method: str = "GET", body: dict | None = None):
    req = urllib.request.Request(f"https://api.github.com/repos/{os.environ['GITHUB_REPOSITORY']}/{path}", method=method,
                                 data=json.dumps(body).encode() if body else None,
                                 headers={"Authorization": f"Bearer {os.environ['GH_TOKEN']}", "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        raw = r.read()
    return json.loads(raw) if raw else None


def report(data: Path) -> list[str]:
    from watchtower.cli import ANCHORS
    from watchtower.ledger import chain
    now = datetime.now(timezone.utc)
    problems = key_problem(os.environ.get("KEY_ENDS", ""), now)
    try:
        print("records:", chain.verify_published(data, ANCHORS))
    except Exception as e:
        problems.append(f"Public forecast record FAILED its check: {e}")
    for f, (name, hours) in JOBS.items():
        runs = [r for r in api(f"actions/workflows/{f}/runs?branch=main&per_page=40")["workflow_runs"] if r["conclusion"] not in (None, "cancelled", "skipped")]
        found, again = job_problem(name, hours, runs, now)
        problems += found
        if again:
            api(f"actions/workflows/{f}/dispatches", "POST", {"ref": "main"})
            print(name, "failed: started a second try")
    problems += [f"Source {x['source_id']}: its last read failed ({x['error']}). The site shows its older data."
                 for x in json.loads((data / "status.json").read_text())["loads"] if x.get("ok") is False]
    return problems


def publish(problems: list[str]) -> None:
    mine = [i for i in api("issues?state=open&per_page=100") if i["title"] == TITLE and i["user"]["login"] == "github-actions[bot]"]
    text = "\n".join(f"- {p}" for p in problems)
    if problems and not mine:
        api("issues", "POST", {"title": TITLE, "body": text, "assignees": [os.environ["GITHUB_REPOSITORY"].split("/")[0]]})
    elif problems and mine[0]["body"] != text:
        new = [p for p in problems if f"- {p}" not in (mine[0]["body"] or "").splitlines()]
        api(f"issues/{mine[0]['number']}", "PATCH", {"body": text})
        if new:                                   # a comment sends a notification; an edit does not
            api(f"issues/{mine[0]['number']}/comments", "POST", {"body": "New:\n" + "\n".join(f"- {p}" for p in new)})
    elif not problems and mine:
        api(f"issues/{mine[0]['number']}", "PATCH", {"state": "closed"})


if __name__ == "__main__":
    if sys.argv[1] == "key":
        try:
            t = os.environ["EARTHDATA_TOKEN"].strip().strip("\"'").strip()
            print("ends=" + key_end(t[7:].strip() if t.lower().startswith("bearer ") else t).isoformat())
        except Exception:                         # never print the reason: it could quote the key
            print("ends=")
    else:
        found = report(Path(sys.argv[2]))
        print("\n".join(found) or "all well")
        publish(found)
