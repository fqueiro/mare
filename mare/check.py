"""Decide whether a run should fail, and describe the open problems.

    uv run python -m mare.check --data <data folder> --since <run start, UTC ISO> [--body FILE]

A series' problem (an error or an overdue value) fails the run once it has
lasted into a second run, so a passing outage at a source (INE answers 502 a
few times a day) does not send an email; this grace of one run is an exception
to the no-fallback rule that the owner approved. It fails only once: the problem is then
marked notified in status.json, and later runs pass while it lasts. A series
entered by hand (fetch manual = true) is listed in the issue but never fails
the run. Run this
before the data are committed, so the mark is saved with them; the workflow
fails at its end, after the site is deployed, when this exits 1.

FILE receives every open problem as Markdown, the body of the repository's
"Data problems" issue, together with the news and calendar feeds that failed
in this run (listed, never failing the run). An empty FILE means no open problems.
"""

import argparse
import json
import sys
from pathlib import Path

from . import config


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", required=True, type=Path)
    ap.add_argument("--since", required=True, help="when this run started, e.g. 2026-11-28T13:00:00Z")
    ap.add_argument("--body", type=Path, help="write the open problems here, as Markdown")
    a = ap.parse_args()
    path = a.data / "status.json"
    status = json.loads(path.read_text(encoding="utf-8"))
    tracked = config.load().series
    names = {s.id: s.name["en"] for s in tracked}
    # Values the owner enters by hand (fetch manual = true) are a reminder in the
    # issue when late, never a failed run: no fetch can bring them in.
    manual = {s.id for s in tracked if s.fetch.get("manual")}
    problems = {k: v for k, v in status.items() if v["state"] != "ok"}
    # Lasted into a second run (began before this one) and not yet reported.
    new = [
        k for k, v in problems.items() if v.get("since", "") < a.since and not v.get("notified") and k not in manual
    ]
    for k in new:
        status[k]["notified"] = True
    if new:
        path.write_text(json.dumps(status, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    feeds = []
    for name in ("news.json", "calendar.json", "news_local.json"):
        p = a.data / name
        if p.exists():
            doc = json.loads(p.read_text(encoding="utf-8"))
            feeds += [f"{name}: {e}" for e in (doc.get("errors") or [])]
    if a.body:
        lines = []
        if problems:
            lines += ["Series that are not current. This issue closes itself when all are.", ""]
            lines += ["| Series | State | Since | Latest period | Detail |", "|---|---|---|---|---|"]
            for k, v in problems.items():
                detail = v.get("message", "").replace("|", "/")
                if k in manual:
                    detail = f"entered by hand: update the reference file. {detail}"
                lines.append(
                    f"| {names.get(k, k)} (`{k}`) | {v['state']} | {v.get('since', '')[:16]} "
                    f"| {v.get('last_period', '-')} | {detail} |"
                )
        if feeds:
            lines += ["", "Feeds that failed in the latest run:", ""] + [f"- {f}" for f in feeds]
        a.body.write_text("\n".join(lines).lstrip("\n") + ("\n" if lines else ""), encoding="utf-8")
    for k in problems:
        print(f"{'NEW ' if k in new else ''}{problems[k]['state']}: {k}: {problems[k].get('message', '')}")
    for f in feeds:
        print(f"feed: {f}")
    if new:
        sys.exit(f"{len(new)} problem(s) lasted into a second run: {', '.join(new)}")


if __name__ == "__main__":
    main()
