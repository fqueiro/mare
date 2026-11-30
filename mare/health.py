"""Maré's daily health check, which hands problems to Hal instead of email.

    uv run python -m mare.health [--data <data branch checkout>] [--alerts <folder>]

Run by the owner's daily briefing task (briefing/run_briefing.ps1). It pulls the
data branch, reads status.json and the feeds' errors, asks GitHub for the
Update workflow's latest runs, and writes one alert file for Hal when something
needs a look:

- a series whose error has lasted more than ERROR_HOURS (INE's API fails for a
  few hours now and then; a day is a problem), or overdue for more than
  OVERDUE_DAYS (a source that stopped or moved its table); a value entered by
  hand (fetch manual = true) is listed as a reminder;
- the latest finished run of update.yml failed: the code broke (GitHub emails
  that case as well, at the owner's choice);
- no run has succeeded in the last RUN_HOURS;
- a news or calendar feed failed in the latest run.

The alert is the file <UTC yyyymmddThhmmssZ>_mare.txt in the alerts folder that
Hal Daily reads at 16:55 (~/.task-logs/alerts): a "Subject: [mare] ..." line, a
blank line, then the body. The /hal morning turn fixes what it can (Hal's
run-problems reference, the [mare] row). Nothing is written when all is well;
the check runs once a day, so a lasting problem is reported once a day.

The workflow itself no longer fails on data problems nor keeps an issue: a
failed run means broken code. Status messages hold no personal data (the
fetchers never quote answers that might), so they go into the alert as they are.
"""

import argparse
import json
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path

from . import config

REPO = "fqueiro/mare"
ERROR_HOURS = 24
OVERDUE_DAYS = 7
RUN_HOURS = 6
MESSAGE_CHARS = 200
DATA = Path.home() / ".local" / "share" / "mare" / "data"
ALERTS = Path.home() / ".task-logs" / "alerts"


def _time(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def _git(data: Path, *args: str) -> None:
    r = subprocess.run(["git", "-C", str(data), *args], capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(f"git {' '.join(args)} in {data}: {r.stderr.strip()}")


def _runs() -> list[dict]:
    r = subprocess.run(
        ["gh", "run", "list", "-R", REPO, "--workflow", "update.yml", "-L", "30",
         "--json", "status,conclusion,createdAt,url,event"],
        capture_output=True, text=True,
    )
    if r.returncode:
        raise RuntimeError(f"gh run list: {r.stderr.strip()}")
    runs = json.loads(r.stdout)
    if not runs:
        raise RuntimeError("gh run list returned no runs of update.yml")
    return runs


def problems(data: Path, runs: list[dict], now: datetime) -> list[str]:
    """The lines of the alert's body, empty when all is well."""
    status = json.loads((data / "status.json").read_text(encoding="utf-8"))
    tracked = {s.id: s for s in config.load().series}
    lines = []
    for sid, st in status.items():
        if st.get("state", "ok") == "ok" or sid not in tracked:
            continue
        since = _time(st["since"]) if st.get("since") else now
        manual = tracked[sid].fetch.get("manual")
        # Overdue counts from the date the value was due, an error from when it began.
        due = datetime.fromisoformat(st["due"]).replace(tzinfo=UTC) if st.get("due") else since
        late = st["state"] == "overdue" and now - due > timedelta(days=OVERDUE_DAYS)
        broken = st["state"] == "error" and now - since > timedelta(hours=ERROR_HOURS)
        if not (late or broken):
            continue
        what = "entered by hand: update the reference file" if manual else st["state"]
        msg = (st.get("message") or "")[:MESSAGE_CHARS]
        lines.append(f"- {sid} ({tracked[sid].name['en']}): {what} since {st.get('since', '?')[:16]}, "
                     f"latest {st.get('last_period', '-')}: {msg}")
    for name in ("news.json", "calendar.json", "news_local.json"):
        p = data / name
        if p.exists():
            for e in json.loads(p.read_text(encoding="utf-8")).get("errors") or []:
                lines.append(f"- feed {name}: {str(e)[:MESSAGE_CHARS]}")
    done = [r for r in runs if r["status"] == "completed"]
    if done and done[0]["conclusion"] not in ("success", "cancelled", "skipped"):
        lines.append(f"- the latest Update run {done[0]['conclusion']} ({done[0]['createdAt'][:16]}): {done[0]['url']}")
    ok = [r for r in done if r["conclusion"] == "success"]
    if not ok or now - _time(ok[0]["createdAt"]) > timedelta(hours=RUN_HOURS):
        last = ok[0]["createdAt"][:16] if ok else "none of the last 30"
        lines.append(f"- no Update run has succeeded in {RUN_HOURS} hours (last success: {last})")
    return lines


def write_alert(folder: Path, subject: str, body: str, now: datetime) -> Path:
    if not folder.is_dir():
        raise RuntimeError(f"no alerts folder {folder}: Hal reads alerts there")
    stem = f"{now.strftime('%Y%m%dT%H%M%SZ')}_mare"
    path, n = folder / f"{stem}.txt", 1
    while path.exists():
        path, n = folder / f"{stem}_{n}.txt", n + 1
    path.write_text(f"Subject: {subject}\n\n{body}", encoding="utf-8", newline="\n")
    return path


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", type=Path, default=DATA, help="checkout of the data branch")
    ap.add_argument("--alerts", type=Path, default=ALERTS, help="the folder Hal reads alerts from")
    a = ap.parse_args()
    _git(a.data, "pull", "-q", "--rebase")
    now = datetime.now(UTC)
    lines = problems(a.data, _runs(), now)
    if not lines:
        print("Maré is healthy: no alert")
        return
    subject = f"[mare] {len(lines)} problem{'s' if len(lines) > 1 else ''} on the dashboard"
    body = (
        "Maré (~/Dropbox/Other/mare) has problems that lasted past their grace period:\n\n"
        + "\n".join(lines)
        + "\n\nstatus.json is in ~/.local/share/mare/data; a run's log: gh run view <id> --log-failed -R "
        + REPO
        + ".\nHow to fix: Hal's run-problems reference, the [mare] row.\n"
    )
    print(f"alert written: {write_alert(a.alerts, subject, body, now)}")
    print(body)


if __name__ == "__main__":
    main()
