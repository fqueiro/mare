"""Turn the fetch's status into a pass or a failure, and describe the open problems.

    uv run python -m mare.check --data <data folder> --since <run start, UTC ISO> [--body FILE]

Fails (exit 1) when a series has a problem that began in this run, so a broken
or stalled source causes one failed run, and one email, rather than a failure
every hour. Problems that go on are listed in FILE, the body of the repository's
"Data problems" issue, which stays open until every series is current again.
An empty FILE means no open problems.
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
    status = json.loads((a.data / "status.json").read_text(encoding="utf-8"))
    names = {s.id: s.name["en"] for s in config.load().series}
    problems = {k: v for k, v in status.items() if v["state"] != "ok"}
    new = [k for k, v in problems.items() if v.get("since", "") >= a.since]
    # Feeds that failed in this run (news, calendar): listed, not failing the run,
    # since each feed is independent and the next run usually recovers it.
    feeds = []
    for name in ("news.json", "calendar.json"):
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
        sys.exit(f"{len(new)} new problem(s): {', '.join(new)}")


if __name__ == "__main__":
    main()
