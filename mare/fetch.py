"""Fetch every tracked series into a data folder and record whether each is current.

    uv run python -m mare.fetch --data <data folder> [--only id1,id2]

Writes, inside the data folder:
    series/<id>.json   the observations, one country per key, Portugal under "PT"
    status.json        per series: state (ok, overdue, error), the latest period,
                       the date the next one is due, when the values last changed,
                       and since when a problem has lasted

A series whose fetch fails keeps its last good file; the problem goes into
status.json, and `python -m mare.check` turns new problems into a failed run.
Files are rewritten only when their content changes, so an unchanged run
commits nothing. Each series' outcome is printed as soon as it is known.

The fetches share a time budget (BUDGET): the workflow cancels a job after 30
minutes, and a cancelled job saves and reports nothing. Once the budget is spent,
the series not yet fetched are recorded as errors, keep their files, and are
fetched by the next run.
"""

import argparse
import json
import math
import sys
import time
from datetime import UTC, date, datetime
from pathlib import Path

from . import config, periods, sources
from .sources import derived, module

BUDGET = 20 * 60  # seconds of fetching per run; leaves the rest of the job's 30 minutes to the other steps


def now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def dump_series(doc: dict) -> str:
    """JSON with one observation per line, so the data branch diffs read well."""
    head = {k: v for k, v in doc.items() if k != "values"}
    lines = ["{", f'"meta": {json.dumps(head, ensure_ascii=False)},', '"values": {']
    geos = list(doc["values"])
    for i, g in enumerate(geos):
        obs = doc["values"][g]
        rows = ",\n".join(f"  [{json.dumps(p)}, {v!r}]" for p, v in obs)
        lines.append(f'"{g}": [\n{rows}\n]' + ("," if i < len(geos) - 1 else ""))
    lines += ["}", "}", ""]
    return "\n".join(lines)


def validate(sid: str, values: dict, old: dict | None) -> None:
    pt = values.get("PT")
    if not pt:
        raise ValueError(f"{sid}: no observations for Portugal")
    # A NaN or infinity would be written as such, which is not JSON: the site's
    # build and the next run would both fail to read the file.
    for g, obs in values.items():
        bad = next((p for p, v in obs if not math.isfinite(v)), None)
        if bad is not None:
            raise ValueError(f"{sid}: non-finite value for {g} in {bad}")
    if old and old["values"].get("PT"):
        before, after = old["values"]["PT"][-1][0], pt[-1][0]
        if after < before:
            raise ValueError(f"{sid}: latest period went back from {before} to {after}")
        if len(pt) < 0.8 * len(old["values"]["PT"]):
            raise ValueError(f"{sid}: history shrank from {len(old['values']['PT'])} to {len(pt)} points")


def _from_file(s, path: Path, prev: dict, today: date) -> dict:
    """Status of a series fetched elsewhere (runner = "local"), from its file alone."""
    entry = {k: prev[k] for k in ("changed_at", "last_period", "due") if k in prev}
    if not path.exists():
        return entry | {"state": "error", "message": "fetched on the owner's machine (runner = local); no data file yet"}
    last = json.loads(path.read_text(encoding="utf-8"))["values"]["PT"][-1][0]
    if last != prev.get("last_period"):
        entry["changed_at"] = now()
    due = periods.due(last, s.freq, s.lag)
    entry |= {"last_period": last, "due": due.isoformat()}
    if today > due:
        return entry | {"state": "overdue", "message": f"next value was due by {due}, latest is {last}"}
    return entry | {"state": "ok"}


def run(data: Path, only: set[str] | None, tracking_path: Path = config.TRACKING, runner: str = "all") -> dict:
    """Fetch the tracked series into `data`.

    runner: "all" fetches everything; "ci" (GitHub Actions) skips series whose
    fetch has runner = "local", whose source refuses GitHub's servers, and reads
    their status from the files the owner's machine pushed; "local" fetches only
    those series and writes their files but not status.json, so the two never
    edit the same file.
    """
    tracking = config.load(tracking_path)
    (data / "series").mkdir(parents=True, exist_ok=True)
    sources.DATA = data
    status_path = data / "status.json"
    status = json.loads(status_path.read_text(encoding="utf-8")) if status_path.exists() else {}
    today = date.today()
    t0 = time.monotonic()

    def carry(entry: dict, prev: dict) -> None:
        """Keep since and notified while a problem lasts, even when it changes
        between overdue and error, so it is reported once, after two runs."""
        if entry["state"] != "ok":
            same = prev.get("state", "ok") != "ok"
            entry["since"] = prev.get("since") if same else now()
            if same and prev.get("notified"):
                entry["notified"] = True

    def done(sid: str, entry: dict) -> None:
        status[sid] = entry
        print(f"{entry['state']:8} {sid:16} {entry.get('last_period', '-'):12} {entry.get('message', '')}", flush=True)

    # Derived series read the files of others, so they come last.
    ordered = sorted(tracking.series, key=lambda s: s.fetch["source"] == "derived")
    for s in ordered:
        if only and s.id not in only:
            continue
        is_local = s.fetch.get("runner") == "local"
        if runner == "local" and not is_local:
            continue
        path = data / "series" / f"{s.id}.json"
        prev = status.get(s.id, {})
        if runner == "ci" and is_local:
            entry = _from_file(s, path, prev, today)
            carry(entry, prev)
            done(s.id, entry)
            continue
        entry = {k: prev[k] for k in ("changed_at", "last_period", "due") if k in prev}
        # Derived series are computed from files on disk, so the budget spares them.
        if s.fetch["source"] != "derived" and time.monotonic() - t0 > BUDGET:
            entry |= {"state": "error", "message": f"not fetched: the run's {BUDGET // 60}-minute fetch budget was spent"}
            carry(entry, prev)
            done(s.id, entry)
            continue
        try:
            old = json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
            src = module(s.fetch["source"])
            values = src.fetch(s, tracking.comparators(s) if s.compare else [])
            validate(s.id, values, old)
            name = src.credit(s.fetch) if hasattr(src, "credit") else src.NAME
            source = {"name": name, "url": src.page(s.fetch)}
            if src is derived:
                names = sorted({module(tracking.get(i).fetch["source"]).NAME for i in derived.inputs(s.fetch)})
                source = {"name": " + ".join(names), "url": source["url"], "derived": True}
            doc = {
                "id": s.id, "freq": s.freq, "unit": s.unit, "source": source,
                "values": {g: [[p, v] for p, v in obs] for g, obs in values.items()},
            }
            text = dump_series(doc)
            if not path.exists() or path.read_text(encoding="utf-8") != text:
                path.write_text(text, encoding="utf-8", newline="\n")
                entry["changed_at"] = now()
            last = values["PT"][-1][0]
            due = periods.due(last, s.freq, s.lag)
            entry |= {"last_period": last, "due": due.isoformat()}
            if today > due:
                entry |= {"state": "overdue", "message": f"next value was due by {due}, latest is {last}"}
            else:
                entry |= {"state": "ok"}
        except Exception as e:  # recorded per series; mare.check fails the run on it
            entry |= {"state": "error", "message": f"{type(e).__name__}: {e}"}
        carry(entry, prev)
        done(s.id, entry)
    ids = {s.id for s in tracking.series}
    status = {k: status[k] for k in sorted(status) if k in ids}
    if runner == "local":
        return status
    # A series dropped from tracking.toml loses its file too (only on a full run).
    if not only:
        for f in (data / "series").glob("*.json"):
            if f.stem not in ids:
                f.unlink()
                print(f"removed  {f.stem:16} (no longer in {tracking_path.name})")
    text = json.dumps(status, indent=1, ensure_ascii=False) + "\n"
    if not status_path.exists() or status_path.read_text(encoding="utf-8") != text:
        status_path.write_text(text, encoding="utf-8", newline="\n")
    return status


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", required=True, type=Path, help="the data folder (a checkout of the data branch)")
    ap.add_argument("--only", help="comma-separated series ids")
    ap.add_argument("--tracking", type=Path, default=config.TRACKING, help="another tracking file, for testing entries")
    ap.add_argument("--runner", choices=("all", "ci", "local"), default="all",
                    help="ci skips runner = local series; local fetches only those (see run)")
    a = ap.parse_args()
    if not a.data.is_dir():
        sys.exit(f"data folder {a.data} does not exist")
    run(a.data, set(a.only.split(",")) if a.only else None, a.tracking, a.runner)


if __name__ == "__main__":
    main()
