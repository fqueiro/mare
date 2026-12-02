"""The weekly analysis, run unattended: the routine on the owner's machine.

    uv run python -m mare.analysis_routine start [--dry]
    uv run python -m mare.analysis_routine resume <run>
    uv run python -m mare.analysis_routine check-replies
    uv run python -m mare.analysis_routine status

analysis/method.md describes the stages and analysis/runner/README.md the sealed
WSL distribution, mare-sandbox, where every agent session runs. This module runs
on Windows. It starts the sessions, moves files in and out of the distribution as
data, emails the owner and publishes after the owner's reply. It never runs on
Windows anything an agent wrote: the pieces' checks (check_piece.py,
check_piece_en.py) run inside the distribution, under bubblewrap, with no network,
a read-only file system and an empty home folder.

start
    The weekly run (Mondays 08:00, once scheduled). Makes a run id from the date,
    pulls the data branch and creates /work/<run> in the distribution with,
    read-only: principles.md, method.md and stages/; context/, the owner's rules
    and notes listed in analysis/context.toml (a missing file or section stops the
    run); and inputs/, what stage 1 reads (news.json, news_local.json, the last
    seven briefings, the published analyses' titles, the dashboard's series/ and
    the repository's tracking.toml). It writes the model's sign-in into
    ~runner/.claude/.credentials.json when that file is missing or holds another
    token, from the Windows user variable MARE_CLAUDE_OAUTH_TOKEN, which reaches
    the distribution through WSLENV for that write alone. Then it runs stages 1
    to 7 and emails the draft to the owner. With --dry it stops before stage 1.

resume <run>
    Continues a run from its first step not done, after a failure or a crash.
    The steps done are recorded in the run's state, since stages 3 and 5, and the
    writer's two rounds, write files of the same names.

check-replies
    For each run awaiting approval, reads the owner's replies in the email's
    thread: only messages with Gmail's SENT label (an outsider's message threaded
    into the conversation cannot carry it), newer than the draft, and not sent by
    the routine; their quoted part is dropped. A short session with no tools
    classifies them. Approval runs stage 8a when there are changes, then 8b, both
    checks, the copy-out and scripts/publish_analysis.py --commit
    --checked-in-sandbox, and confirms in the thread; a rejection closes the run
    with a one-line acknowledgement; a reply that cannot be read, or a rejection
    that asks for changes, gets one question in the thread. Runs every 30 minutes,
    once scheduled.

status
    Lists the runs, their state and the token's expiry.

Each stage is one `claude -p` session in /work/<run>, its brief from
analysis/stages/ with the placeholders filled, its stream kept in
~/.local/share/mare/analysis/runs/<run>/logs/ and its tokens and duration in
run_log.json beside it. After each stage the routine checks that the stage's
files exist and parse; a stage that fails is retried once from its saved inputs
(a copy of the piece folder taken before it); a second failure writes a [mare]
alert for Hal (~/.task-logs/alerts, as mare/health.py does), saves the state and
stops. The publishable files are copied out, as data, into runs/<run>/out/.
"""

import argparse
import base64
import hashlib
import html
import importlib.util
import io
import json
import os
import posixpath
import re
import shutil
import subprocess
import sys
import tarfile
import threading
import time
import tomllib
import traceback
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from pathlib import Path
from zoneinfo import ZoneInfo

from . import health

ROOT = Path(__file__).resolve().parent.parent
ANALYSIS = ROOT / "analysis"
STAGES = ANALYSIS / "stages"
LOCAL = Path.home() / ".local" / "share" / "mare"
DATA = LOCAL / "data"
RUNS = LOCAL / "analysis" / "runs"
TOKEN_RECORD = LOCAL / "analysis" / "token.json"
ALERTS = health.ALERTS
LISBON = ZoneInfo("Europe/Lisbon")
SITE = "https://fqueiro.github.io/mare"

# The sealed distribution (analysis/runner/README.md).
DISTRO = "mare-sandbox"
WORK = "/work"
RUNNER_HOME = "/home/runner"
CLAUDE = f"{RUNNER_HOME}/.local/bin/claude"
PYTHON = f"{RUNNER_HOME}/venv/bin/python"     # the briefs' {python}: the owner's default tools
SYSTEM_PYTHON = "/usr/bin/python3"             # root-owned: runs the routine's own helpers
CREDENTIALS = f"{RUNNER_HOME}/.claude/.credentials.json"
TOKEN_VAR = "MARE_CLAUDE_OAUTH_TOKEN"
TOKEN_DAYS = 365          # `claude setup-token` makes a one-year token
TOKEN_WARN_DAYS = 30      # Hal is warned this long before it runs out

MODEL = "claude-opus-5-5"  # every session's model; without it the runner falls back to its default, a lighter one
RESUME_ANALYST = True     # stage 5 continues stage 3's session, so the analyst revises with its memory
SESSION_HOURS = 3         # a stage session's time limit
REPLY_MINUTES = 15        # the reply classifier's
CHECK_MINUTES = 10        # a piece check's
BRIEFINGS = 7             # the briefings copied in: the last seven days'
MAX_FILE = 30_000_000     # the largest file copied out
OWN_HEADER = "X-Mare-Routine"   # on every message the routine sends, so it never reads one as the owner's
RUN_ID = re.compile(r"\d{4}-\d{2}-\d{2}(?:-[a-z0-9]+)*")
DATED_SLUG = re.compile(r"(\d{4}-\d{2}-\d{2})-[a-z0-9]+(?:-[a-z0-9]+)*")
PLACEHOLDER = re.compile(r"\{([a-z_]+)\}")
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

DECISIONS = ("approve", "approve_with_changes", "reject", "unclear")
DECISION_SCHEMA = {
    "type": "object",
    "required": ["decision", "changes", "note"],
    "additionalProperties": False,
    "properties": {
        "decision": {"type": "string", "enum": list(DECISIONS)},
        "changes": {"type": "array", "items": {"type": "string"}},
        "note": {"type": "string"},
    },
}

# The steps of a run, in order (plan() picks those that apply). The stages are
# agent sessions; the rest are the routine's own.
STEP_NAMES = {
    "prepare": "the copy-in",
    "1": "stage 1 (the issue)",
    "notify_no_issue": "the no-issue email",
    "notify_blocked": "the blocked-analysis email",
    "2": "stage 2 (the lookups)",
    "3": "stage 3 (the analysis)",
    "4": "stage 4 (the referee)",
    "5": "stage 5 (the revision)",
    "6": "stage 6 (the writer)",
    "7": "stage 7 (the final check)",
    "6.2": "stage 6 again (a fresh writer, with the final check's fixes)",
    "7.2": "stage 7 again (the final check of the second draft)",
    "copy_out": "the copy-out of the draft",
    "email": "the approval email",
    "8a": "stage 8a (the owner's changes)",
    "8b": "stage 8b (the translation)",
    "copy_out_en": "the copy-out for publication",
    "publish": "publication",
    "confirm": "the confirmation email",
    "acknowledge": "the acknowledgement of the rejection",
}
AFTER_APPROVAL = ("8a", "8b", "copy_out_en", "publish", "confirm", "acknowledge")
APPROVALS = ("approve", "approve_with_changes")


class RoutineError(Exception):
    """A failure the routine reports and stops on. Its message is the routine's own text, which
    an alert may quote; `detail` (a command's error output, which can name files an agent
    made) goes to the logs only."""

    def __init__(self, message: str, detail: str = ""):
        super().__init__(message)
        self.detail = detail


class Busy(Exception):
    """Another process holds the run."""


def _load_publisher():
    """scripts/publish_analysis.py, whose rules for a piece the routine applies before emailing it."""
    spec = importlib.util.spec_from_file_location("publish_analysis", ROOT / "scripts" / "publish_analysis.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


pa = _load_publisher()


def say(msg: str) -> None:
    print(f"{datetime.now(LISBON):%Y-%m-%d %H:%M:%S} {msg}", flush=True)


def now_utc() -> datetime:
    return datetime.now(UTC)


# ---------------------------------------------------------------- pure parts: briefs and context

def fill_brief(template: str, values: dict[str, str]) -> str:
    """The brief with its {name} placeholders filled, in one pass, so that a value holding
    braces (a lookup's topic) is never expanded in turn. Braces around anything but a bare
    lower-case name (the JSON examples in the briefs) are left alone; a placeholder with no
    value is an error."""
    missing = sorted({m.group(1) for m in PLACEHOLDER.finditer(template)} - values.keys())
    if missing:
        raise RoutineError(f"the brief has placeholders with no value: {', '.join(missing)}")
    return PLACEHOLDER.sub(lambda m: values[m.group(1)], template)


def brief_header(run: str) -> str:
    """The routine's line before every brief: where the brief's relative paths resolve."""
    w = f"{WORK}/{run}"
    return (f"(From the routine, run {run}: in this brief, ../principles.md and ../method.md are "
            f"{w}/principles.md and {w}/method.md, and stages/ is {w}/stages/. These, and the {w}/context "
            f"and {w}/inputs folders, are read-only copies.)\n\n")


def split_stage8(text: str) -> tuple[str, str]:
    """Stage 8's file holds two briefs, run as separate sessions: its title with 8a, and with 8b."""
    a = re.search(r"^## 8a\b.*$", text, re.MULTILINE)
    b = re.search(r"^## 8b\b.*$", text, re.MULTILINE)
    if not (a and b and a.start() < b.start()):
        raise RoutineError('stages/8_after_approval.md must hold a "## 8a" heading and then a "## 8b" heading')
    head = text[: a.start()]
    return head + text[a.start(): b.start()].rstrip() + "\n", head + text[b.start():]


def extract_sections(text: str, names: list[str]) -> str:
    """The named top-level ("# ") sections of a Markdown file, in the order named, each with
    its heading and everything down to the next top-level heading. A "# " line inside a code
    fence is not a heading. A missing or repeated section is an error."""
    sections: dict[str, list[str]] = {}
    current = None
    fence = False
    for line in text.replace("\r\n", "\n").split("\n"):
        if re.match(r"\s*(```|~~~)", line):
            fence = not fence
        elif not fence and line.startswith("# "):
            current = line[2:].strip()
            if current in sections:
                raise RoutineError(f"the section {current!r} appears twice")
            sections[current] = []
        if current is not None:
            sections[current].append(line)
    missing = [n for n in names if n not in sections]
    if missing:
        raise RoutineError(f"sections not found: {', '.join(missing)}")
    return "\n\n".join("\n".join(sections[n]).strip() for n in names) + "\n"


def _expand(path: str) -> Path:
    return Path(os.path.expanduser(path))


def _required(path: Path) -> bytes:
    if not path.is_file():
        raise RoutineError(f"{path} is missing")
    return path.read_bytes()


def context_files(toml_path: Path) -> dict[str, bytes]:
    """context/ for a run, from analysis/context.toml: the owner's rules (sections of the
    global guide) and notes. A missing file or section stops the run."""
    conf = tomllib.loads(toml_path.read_text(encoding="utf-8"))
    unknown = set(conf) - {"rules", "notes", "packages"}
    if unknown:
        raise RoutineError(f"{toml_path.name}: the routine does not know {sorted(unknown)}")
    out: dict[str, bytes] = {}
    r = conf["rules"]
    text = _required(_expand(r["source"])).decode("utf-8")
    try:
        out[f"context/{r['dest']}"] = extract_sections(text, r["sections"]).encode("utf-8")
    except RoutineError as e:
        raise RoutineError(f"{r['source']}: {e}") from None
    for kind in ("notes", "packages"):
        for item in conf.get(kind, []):
            p = _expand(item["source"])
            out[f"context/{kind}/{p.name}"] = _required(p)
    return out


def input_files(data: Path, root: Path) -> dict[str, bytes]:
    """inputs/ for a run: what stage 1 reads from the data branch, and tracking.toml."""
    out = {"inputs/news.json": _required(data / "news.json"),
           "inputs/news_local.json": _required(data / "news_local.json"),
           "inputs/tracking.toml": _required(root / "tracking.toml")}
    for p in sorted((data / "briefings").glob("*.json"))[-BRIEFINGS:]:
        out[f"inputs/briefings/{p.name}"] = p.read_bytes()
    for p in sorted((data / "analyses").glob("*/meta.json")):
        m = json.loads(p.read_text(encoding="utf-8"))
        keep = {k: m[k] for k in ("slug", "date", "title", "dek") if k in m}
        out[f"inputs/analyses/{p.parent.name}.json"] = json.dumps(keep, ensure_ascii=False, indent=1).encode()
    series = sorted((data / "series").glob("*.json"))
    if not series:
        raise RoutineError(f"{data / 'series'} holds no series")
    for p in series:
        out[f"inputs/series/{p.name}"] = p.read_bytes()
    return out


def copy_in_files(data: Path = DATA) -> dict[str, bytes]:
    files = {"principles.md": _required(ANALYSIS / "principles.md"), "method.md": _required(ANALYSIS / "method.md")}
    for p in sorted(STAGES.glob("*.md")):
        files[f"stages/{p.name}"] = p.read_bytes()
    files.update(context_files(ANALYSIS / "context.toml"))
    files.update(input_files(data, ROOT))
    return files


def make_tar(files: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    stamp = int(time.time())
    folders = set()
    for n in files:
        while (n := posixpath.dirname(n)) not in ("", "."):
            folders.add(n)
    with tarfile.open(fileobj=buf, mode="w", format=tarfile.PAX_FORMAT) as t:
        for d in sorted(folders):
            info = tarfile.TarInfo(d)
            info.type, info.mode, info.mtime = tarfile.DIRTYPE, 0o755, stamp
            t.addfile(info)
        for name, data in sorted(files.items()):
            info = tarfile.TarInfo(name)
            info.size, info.mode, info.mtime = len(data), 0o644, stamp
            t.addfile(info, io.BytesIO(data))
    return buf.getvalue()


# ---------------------------------------------------------------- pure parts: what stages hand over

def require(files: dict, names, refused: dict | None = None) -> list[str]:
    problems = []
    for n in names:
        if refused and n in refused:
            problems.append(f"{n}: {refused[n]}")
        elif files.get(n) is None:
            problems.append(f"{n} is missing")
        elif not files[n].strip():
            problems.append(f"{n} is empty")
    return problems


def parse_json(raw: bytes, name: str):
    try:
        return json.loads(raw.decode("utf-8")), []
    except (UnicodeDecodeError, ValueError) as e:
        return None, [f"{name} does not parse as JSON: {str(e)[:120]}"]


def lookups_parse(raw) -> tuple[list[dict], list[str]]:
    """Stage 1's lookups.json: two to four topics, each {"slug", "topic", "searches"}."""
    if not isinstance(raw, list) or not 2 <= len(raw) <= 4:
        return [], ["lookups.json must be a list of two to four topics"]
    problems, seen, out = [], set(), []
    for i, item in enumerate(raw, 1):
        if not isinstance(item, dict) or not {"slug", "topic", "searches"} <= item.keys():
            problems.append(f"lookups.json, topic {i}: must hold slug, topic and searches")
            continue
        slug, topic, searches = item["slug"], item["topic"], item["searches"]
        if not isinstance(slug, str) or not pa.SLUG.fullmatch(slug) or len(slug) > 40:
            problems.append(f"lookups.json, topic {i}: the slug must be lower-case letters, digits and hyphens, "
                            "at most 40 characters")
        elif slug in seen:
            problems.append(f"lookups.json, topic {i}: the slug {slug} is used twice")
        if not isinstance(topic, str) or not topic.strip() or len(topic) > 6000:
            problems.append(f"lookups.json, topic {i}: the topic must be text of at most 6000 characters")
        if isinstance(searches, bool) or not isinstance(searches, int) or not 1 <= searches <= 40:
            problems.append(f"lookups.json, topic {i}: searches must be a whole number from 1 to 40")
        if isinstance(slug, str):
            seen.add(slug)
        out.append({"slug": slug, "topic": topic, "searches": searches})
    return (out, []) if not problems else ([], problems)


def stage1_outcome(files: dict, refused: dict | None = None) -> tuple[list[str], bool, list[dict]]:
    """(problems, no issue this week, lookups) from what stage 1 wrote."""
    if refused:
        return [f"{n}: {why}" for n, why in refused.items()], False, []
    if files.get("no_issue.md") is not None:
        if files.get("lookups.json") is not None:
            return ["both no_issue.md and lookups.json were written; one or the other"], False, []
        return require(files, ["no_issue.md"]), True, []
    problems = require(files, ["issue.md", "lookups.json"])
    if problems:
        return problems, False, []
    raw, problems = parse_json(files["lookups.json"], "lookups.json")
    if problems:
        return problems, False, []
    lookups, problems = lookups_parse(raw)
    return problems, False, lookups


def figures_problems(raw: bytes) -> list[str]:
    figs, problems = parse_json(raw, "figures.json")
    if problems:
        return problems
    if not isinstance(figs, dict) or not figs:
        return ["figures.json must be a non-empty JSON object"]
    bad = [k for k, v in figs.items() if not (isinstance(v, dict) and isinstance(v.get("pt"), str)
                                               and isinstance(v.get("en"), str))]
    return [f'figures.json: {len(bad)} of {len(figs)} entries lack the text renderings "pt" and "en"'] if bad else []


def piece_title(raw: bytes | str) -> str | None:
    """The piece's title: its first non-blank line, which must be a "# " heading."""
    text = raw.decode("utf-8") if isinstance(raw, bytes) else raw
    first = next((x for x in text.replace("\r\n", "\n").split("\n") if x.strip()), None)
    m = pa.TITLE.fullmatch(first) if first is not None else None
    return m.group(1).strip() if m else None


def meta_problems(meta, run_date: str, title: str | None, slug: str | None = None,
                  english: bool = False) -> list[str]:
    """meta.json as stage 7 writes it ({"slug", "title_pt", "dek_pt"}) and 8b completes it ("dek_en")."""
    if not isinstance(meta, dict):
        return ["meta.json must be a JSON object"]
    keys = ["slug", "title_pt", "dek_pt"] + (["dek_en"] if english else [])
    problems = [f"meta.json lacks {k}" for k in keys if not isinstance(meta.get(k), str)]
    if problems:
        return problems
    m = DATED_SLUG.fullmatch(meta["slug"])
    if not m or len(meta["slug"]) > 90:
        problems.append(f"meta.json: the slug must be {run_date}- followed by lower-case words joined by "
                        "hyphens, at most 90 characters")
    elif m.group(1) != run_date:
        problems.append(f"meta.json: the slug must begin with the run's date, {run_date}")
    if slug is not None and meta["slug"] != slug:
        problems.append(f"meta.json: the slug changed from {slug}")
    if title is None:
        problems.append('piece.md does not begin with a "# " title line')
    elif meta["title_pt"].strip() != title:
        problems.append("meta.json: title_pt differs from piece.md's title line")
    for k in keys[1:]:
        problems += [f"meta.json: {p}" for p in pa.text_field(meta[k], k)]
        if len(meta[k]) > 400:
            problems.append(f"meta.json: {k} is longer than 400 characters")
    return problems


def stage7_outcome(files: dict, run_date: str) -> tuple[list[str], str | None, dict | None]:
    """(problems, "summary" or "fixes", meta) from what stage 7 wrote."""
    summary, fixes = files.get("summary.md") is not None, files.get("final_fixes.md") is not None
    if summary and fixes:
        return ["both summary.md and final_fixes.md were written; one or the other"], None, None
    if fixes:
        return require(files, ["final_fixes.md"]), "fixes", None
    problems = require(files, ["summary.md", "meta.json", "piece.md"])
    if problems:
        return problems, None, None
    meta, problems = parse_json(files["meta.json"], "meta.json")
    if problems:
        return problems, None, None
    problems = meta_problems(meta, run_date, piece_title(files["piece.md"]))
    return problems, ("summary" if not problems else None), meta


def decision_problems(d) -> list[str]:
    if not isinstance(d, dict):
        return ["the classifier returned no structured answer"]
    problems = []
    if d.get("decision") not in DECISIONS:
        problems.append(f"the decision must be one of {', '.join(DECISIONS)}")
    if not isinstance(d.get("changes"), list) or not all(isinstance(c, str) for c in d["changes"]):
        problems.append("changes must be a list of texts")
    return problems


def normalise_decision(d: dict) -> tuple[str, list[str]]:
    """The decision acted on: an approval that lists changes is one with changes; one with
    changes that lists none could not be read."""
    changes = [c.strip() for c in d["changes"] if c.strip()]
    decision = d["decision"]
    if decision == "approve" and changes:
        decision = "approve_with_changes"
    elif decision == "approve_with_changes" and not changes:
        decision = "unclear"
    return decision, changes


# ---------------------------------------------------------------- pure parts: the rules a draft meets

def markup_problems(text: str, name: str) -> list[str]:
    """Raw HTML, images and links that are not https, in a Markdown text emailed as HTML
    (summary.md): publish_analysis.py's rules for a piece, without its images."""
    problems = []
    text = text.replace("\r\n", "\n")
    for h in pa.HTML.finditer(text):
        problems.append(f"{name}, line {pa.line_of(text, h.start())}: raw HTML")
    for pattern, what in pa.BARE:
        for b in pattern.finditer(text):
            problems.append(f"{name}, line {pa.line_of(text, b.start())}: {what}")
    for a in pa.AUTOLINK.finditer(text):
        if not pa.https(a.group(1)):
            problems.append(f"{name}, line {pa.line_of(text, a.start())}: a link that is not https")
    for d in pa.DEFINITION.finditer(text):
        if not pa.https(d.group(1).strip("<>")):
            problems.append(f"{name}, line {pa.line_of(text, d.start())}: a link that is not https")
    for d in pa.DESTINATION.finditer(text):
        if pa.is_image(text, d.start()):
            problems.append(f"{name}, line {pa.line_of(text, d.start())}: an image")
        elif not pa.https(d.group(1).strip("<>")):
            problems.append(f"{name}, line {pa.line_of(text, d.start())}: a link that is not https")
    return problems


def draft_problems(out: Path, run_date: str) -> list[str]:
    """Why a draft copied out to `out` may not be emailed: meta.json's fields, the site's rules
    for the piece (publish_analysis.py: raw HTML, links that are not https, the charts it
    shows), and the same rules for summary.md."""
    meta, problems = parse_json((out / "meta.json").read_bytes(), "meta.json")
    if problems:
        return problems
    piece = (out / "piece.md").read_text(encoding="utf-8")
    problems = meta_problems(meta, run_date, piece_title(piece))
    p, _ = pa.check_piece(piece, "pt", str(meta.get("title_pt", "")).strip(), out)
    problems += p
    problems += markup_problems((out / "summary.md").read_text(encoding="utf-8"), "summary.md")
    if (out / "chart_requests.md").is_file():
        problems += markup_problems((out / "chart_requests.md").read_text(encoding="utf-8"), "chart_requests.md")
    return problems


def publication_problems(out: Path, run_date: str, slug: str) -> tuple[list[str], dict, str | None]:
    """Why the approved piece copied out to `out` may not be published: as draft_problems, for
    both languages, with the same charts in each."""
    meta, problems = parse_json((out / "meta.json").read_bytes(), "meta.json")
    if problems:
        return problems, {}, None
    piece = (out / "piece.md").read_text(encoding="utf-8")
    en = (out / "piece.en.md").read_text(encoding="utf-8")
    problems = meta_problems(meta, run_date, piece_title(piece), slug=slug, english=True)
    title_en = piece_title(en)
    if title_en is None:
        problems.append('piece.en.md does not begin with a "# " title line')
    p_pt, charts_pt = pa.check_piece(piece, "pt", str(meta.get("title_pt", "")).strip(), out)
    p_en, charts_en = pa.check_piece(en, "en", title_en or "", out)
    problems += p_pt + p_en
    if charts_pt != charts_en:
        problems.append("the pieces show different charts")
    return problems, meta, title_en


# ---------------------------------------------------------------- pure parts: the owner's replies

def header(m: dict, name: str) -> str:
    for h in (m.get("payload") or {}).get("headers") or []:
        if h.get("name", "").lower() == name.lower():
            return h.get("value", "")
    return ""


def owner_replies(thread: dict, after_ms: int, exclude: set[str]) -> list[dict]:
    """The owner's replies in a Gmail thread, oldest first: messages that carry the SENT label
    (sent from the owner's account; an outsider's message threaded into the conversation
    cannot carry it), are not drafts, are newer than `after_ms` (the draft's internalDate),
    and are not the routine's own (their ids in `exclude`, or its header)."""
    out = []
    for m in thread.get("messages") or []:
        labels = m.get("labelIds") or []
        if m.get("id") in exclude or "SENT" not in labels or "DRAFT" in labels:
            continue
        if int(m.get("internalDate", 0)) <= after_ms or header(m, OWN_HEADER):
            continue
        out.append(m)
    return sorted(out, key=lambda m: int(m["internalDate"]))


def _b64url(data: str) -> str:
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4)).decode("utf-8", "replace")


def _parts(p: dict):
    yield p
    for c in p.get("parts") or []:
        yield from _parts(c)


def message_text(m: dict) -> str:
    """A Gmail message's text: its first text/plain body part that is not an attachment, or
    else its HTML with Gmail's quoted part, styles and tags removed."""
    found: dict[str, str] = {}
    for p in _parts(m.get("payload") or {}):
        data = (p.get("body") or {}).get("data")
        if data and not p.get("filename"):
            found.setdefault(p.get("mimeType", ""), data)
    if "text/plain" in found:
        return _b64url(found["text/plain"])
    if "text/html" in found:
        h = _b64url(found["text/html"])
        h = re.split(r'(?i)<div[^>]*class="[^"]*gmail_quote|<blockquote', h, maxsplit=1)[0]
        h = re.sub(r"(?is)<(style|script)\b.*?</\1\s*>", " ", h)
        h = re.sub(r"(?i)<br\s*/?>|</p\s*>|</div\s*>", "\n", h)
        return html.unescape(re.sub(r"<[^>]+>", "", h))
    return ""


# The line that introduces the quoted email ("On ..., X wrote:", "Em ..., X escreveu:"),
# which mail programs may wrap over up to three lines; an Outlook header block; a
# forwarded or original-message marker; a signature delimiter.
ATTRIBUTION = re.compile(
    r"^[ \t]*(?:On|Em|No dia|Le|El|Am)\b[^\n]*(?:\n[^\n]*){0,2}?"
    r"(?:wrote|escreveu|a écrit|escribió|schrieb)[ \t]*:[ \t]*$", re.MULTILINE)
QUOTE_START = re.compile(
    r"^[ \t]*(?:-{2,}[ \t]*(?:Original Message|Mensagem original|Forwarded message|Mensagem encaminhada)"
    r"[ \t]*-{2,}|_{10,}|-- )[ \t]*$|^(?:From|De):[^\n]*\n(?:Sent|Enviad[ao]|Date|Data):",
    re.MULTILINE | re.IGNORECASE)


def reply_text(text: str) -> str:
    """The new text of a reply: everything before the quoted email, without quoted lines."""
    text = text.replace("\r\n", "\n")
    cuts = [m.start() for m in (ATTRIBUTION.search(text), QUOTE_START.search(text)) if m]
    text = text[: min(cuts)] if cuts else text
    return "\n".join(x for x in text.split("\n") if not x.lstrip().startswith(">")).strip()


# ---------------------------------------------------------------- pure parts: the state machine

def plan(state: dict) -> list[str]:
    """The steps a run takes, given what it has learnt so far."""
    steps = ["prepare", "1"]
    if state.get("no_issue"):
        return steps + ["notify_no_issue"]
    steps += ["2", "3"]
    if state.get("blocked"):
        return steps + ["notify_blocked"]
    steps += ["4", "5", "6", "7"]
    if state.get("fixes"):
        steps += ["6.2", "7.2"]
    steps += ["copy_out", "email"]
    decision = state.get("decision")
    if decision == "reject":
        steps.append("acknowledge")
    elif decision in APPROVALS:
        steps += (["8a"] if decision == "approve_with_changes" else []) + ["8b", "copy_out_en", "publish", "confirm"]
    return steps


def resume_point(state: dict) -> str | None:
    """The first step not done; None when the run waits for the owner or is over."""
    done = set(state.get("done", []))
    return next((s for s in plan(state) if s not in done), None)


def settled_status(state: dict) -> str:
    """The status of a run with no step left to take."""
    if state.get("no_issue"):
        return "no_issue"
    if state.get("blocked"):
        return "blocked"
    if state.get("decision") == "reject":
        return "rejected"
    if state.get("decision") in APPROVALS:
        return "published"
    return "awaiting_approval"


# ---------------------------------------------------------------- the run's records

class Run:
    """One run: its state (state.json), session log (run_log.json), logs and copied-out files
    under RUNS/<run>, and its folder /work/<run> in the distribution."""

    def __init__(self, run: str, state: dict):
        if not RUN_ID.fullmatch(run):
            raise RoutineError(f"{run!r} is not a run id")
        self.run, self.state = run, state
        self.dir = RUNS / run
        self.logs = self.dir / "logs"
        self.out = self.dir / "out"
        self.work = f"{WORK}/{run}"
        self.piece = f"{self.work}/piece"
        self._lock = threading.Lock()

    @classmethod
    def load(cls, run: str) -> "Run":
        p = RUNS / run / "state.json"
        if not p.is_file():
            raise RoutineError(f"no run {run} in {RUNS}")
        return cls(run, json.loads(p.read_text(encoding="utf-8")))

    def save(self) -> None:
        with self._lock:
            self.state["updated"] = now_utc().isoformat(timespec="seconds")
            _write_json(self.dir / "state.json", self.state)

    def log_session(self, entry: dict) -> None:
        with self._lock:
            p = self.dir / "run_log.json"
            log = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {"run": self.run, "sessions": []}
            log["sessions"].append(entry)
            log["totals"] = totals(log["sessions"])
            _write_json(p, log)

    def values(self, **extra: str) -> dict[str, str]:
        return {"folder": self.piece, "data": f"{self.work}/inputs", "context": f"{self.work}/context",
                "python": PYTHON, "date": self.state["date"], **extra}


def _write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    os.replace(tmp, path)


USAGE = ("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")


def totals(sessions: list[dict]) -> dict:
    t = {"sessions": len(sessions), "wall_hours": round(sum(s.get("wall_s", 0) for s in sessions) / 3600, 2),
         "tokens": 0, "cost_usd": 0.0}
    for s in sessions:
        r = s.get("result") or {}
        t["tokens"] += sum(int((r.get("usage") or {}).get(k) or 0) for k in USAGE)
        t["cost_usd"] = round(t["cost_usd"] + float(r.get("total_cost_usd") or 0), 2)
    return t


@contextmanager
def run_lock(run_dir: Path):
    """Holds the run for this process; Busy if another holds it. Windows releases the lock
    when the process ends, so a crash leaves none behind."""
    import msvcrt
    run_dir.mkdir(parents=True, exist_ok=True)
    with open(run_dir / ".lock", "a+b") as f:
        f.seek(0)
        try:
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            raise Busy(f"another process holds {run_dir.name}") from None
        try:
            yield
        finally:
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)


def alert(subject: str, body: str) -> Path:
    """A [mare] alert file for Hal, as mare/health.py writes them. Its text is the routine's own:
    it quotes nothing an agent wrote, since Hal acts on it."""
    return health.write_alert(ALERTS, f"[mare] {subject}", body, now_utc())


def fail(ctx: Run, step: str, problems: list[str], *, status: str = "failed", quote: bool = True,
         headline: str | None = None, detail: str = "") -> None:
    """Record a step's failure, write the alert, and leave the run for `resume`. The alert
    quotes the problems only when they are the routine's own text (`quote`)."""
    ctx.logs.mkdir(parents=True, exist_ok=True)
    listing = ctx.logs / f"problems-{step}-{now_utc():%Y%m%dT%H%M%SZ}.txt"
    listing.write_text("\n".join(problems) + "\n" + (f"\n{detail}\n" if detail else ""), encoding="utf-8",
                       newline="\n")
    ctx.state.update(status=status, step=step, problems=problems[:30])
    ctx.save()
    what = headline or f"Maré's weekly analysis, run {ctx.run}, stopped at {STEP_NAMES[step]}."
    shown = "\n".join(f"- {p[:300]}" for p in problems[:10]) if quote else f"({len(problems)} problems)"
    body = (f"{what}\n\nWhat failed:\n{shown}\n\nThe full list: {listing}\nLogs: {ctx.logs}\n"
            f"State: {ctx.dir / 'state.json'}\nThe run's folder in the WSL distribution {DISTRO}: {ctx.work}\n\n"
            f"Once the cause is fixed, continue from that step:\n"
            f"  cd ~/Dropbox/Other/mare && uv run python -m mare.analysis_routine resume {ctx.run}\n")
    path = alert(f"analysis run {ctx.run} stopped at {STEP_NAMES[step]}", body)
    say(f"stopped at {step}; alert written: {path}")


# ---------------------------------------------------------------- the distribution

def _env(token: bool = False) -> dict:
    """The environment for wsl.exe: never the token, never a WSLENV of the owner's, except for
    the one write of the sign-in, which receives the token alone."""
    env = {k: v for k, v in os.environ.items() if k not in (TOKEN_VAR, "WSLENV")}
    if token:
        if not os.environ.get(TOKEN_VAR):
            raise RoutineError(f"the Windows user variable {TOKEN_VAR} is not set")
        env[TOKEN_VAR] = os.environ[TOKEN_VAR]
        env["WSLENV"] = f"{TOKEN_VAR}/u"
    return env


def _wsl_cmd(cwd: str, args) -> list[str]:
    return ["wsl.exe", "-d", DISTRO, "-u", "runner", "--cd", cwd, "--exec", *args]


def wsl(*args: str, input: bytes | None = None, cwd: str = "/", timeout: float = 600,
        token: bool = False) -> subprocess.CompletedProcess:
    return subprocess.run(_wsl_cmd(cwd, args), input=input, capture_output=True, timeout=timeout,
                          env=_env(token), creationflags=NO_WINDOW, check=False)


def _tail(b: bytes, n: int = 400) -> str:
    return b.decode("utf-8", "replace").strip()[-n:]


def sh(script: str, what: str, timeout: float = 900) -> str:
    """One of the routine's own shell scripts (fixed text, validated run ids), run as runner."""
    r = wsl("/bin/sh", "-ec", script, timeout=timeout)
    if r.returncode:
        raise RoutineError(f"{what} failed in {DISTRO} (exit {r.returncode})", _tail(r.stderr))
    return r.stdout.decode("utf-8", "replace")


def helper(code: str, args: dict, what: str, *, timeout: float = 600, token: bool = False) -> dict:
    """One of the routine's own Python helpers, run by the distribution's system Python in
    isolated mode, its arguments embedded in the script and its answer JSON on stdout."""
    src = f"import json\nARGS = json.loads({json.dumps(args)!r})\n{code}"
    r = wsl(SYSTEM_PYTHON, "-I", "-", input=src.encode("utf-8"), timeout=timeout, token=token)
    if r.returncode:
        raise RoutineError(f"{what} failed in {DISTRO} (exit {r.returncode})", _tail(r.stderr))
    return json.loads(r.stdout)


def unlock_rm(*paths: str) -> str:
    """Shell text that removes folders of the run, read-only ones included."""
    return "; ".join(f"if [ -L {p} ]; then rm -f {p}; elif [ -e {p} ]; then chmod -R u+w {p}; rm -rf {p}; fi"
                     for p in paths)


# Reads files from a folder the agents could write to, as data: each must be a regular file,
# not a link, not hard-linked elsewhere, reached through no link, and not too large, so that a
# file an agent planted cannot lead the routine to the sign-in or anything else of runner's.
READER = r'''
import base64, os, stat
base = ARGS["base"]
if os.path.realpath(base) != base or not os.path.isdir(base):
    raise SystemExit(base + " is missing or reached through a link")
out = {"files": {}, "lists": {}}
for rel in ARGS["files"]:
    p = os.path.normpath(os.path.join(base, rel))
    if not p.startswith(base + "/"):
        out["files"][rel] = {"kind": "refused", "why": "outside the folder"}
        continue
    if not os.path.lexists(p):
        out["files"][rel] = {"kind": "missing"}
        continue
    if os.path.realpath(p) != p:
        out["files"][rel] = {"kind": "refused", "why": "a link, or reached through one"}
        continue
    try:
        fd = os.open(p, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError as e:
        out["files"][rel] = {"kind": "refused", "why": e.strerror}
        continue
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            out["files"][rel] = {"kind": "refused", "why": "not a regular file"}
        elif st.st_nlink != 1:
            out["files"][rel] = {"kind": "refused", "why": "a hard link"}
        elif st.st_size > ARGS["max"]:
            out["files"][rel] = {"kind": "refused", "why": "larger than the routine copies"}
        else:
            entry = {"kind": "file", "size": st.st_size}
            if ARGS["data"]:
                chunks, n = [], 0
                while n <= ARGS["max"]:
                    b = os.read(fd, 1 << 20)
                    if not b:
                        break
                    chunks.append(b)
                    n += len(b)
                entry["data"] = base64.b64encode(b"".join(chunks)).decode()
            out["files"][rel] = entry
    finally:
        os.close(fd)
for d in ARGS["lists"]:
    p = os.path.normpath(os.path.join(base, d))
    if not p.startswith(base + "/") or not os.path.isdir(p) or os.path.realpath(p) != p:
        out["lists"][d] = None
        continue
    out["lists"][d] = sorted(e.name for e in os.scandir(p)
                             if e.is_file(follow_symlinks=False) and e.name.endswith(ARGS["suffix"]))
print(json.dumps(out))
'''

# Writes files at the top of the piece folder (run_log.json, approval.md), replacing whatever
# an agent left under that name, a link included, without following it.
WRITER = r'''
import base64, os
base = ARGS["base"]
if os.path.realpath(base) != base or not os.path.isdir(base):
    raise SystemExit(base + " is missing or reached through a link")
for name, b64 in ARGS["files"].items():
    if "/" in name or name in (".", ".."):
        raise SystemExit("the writer writes at the top of the folder only")
    p = os.path.join(base, name)
    if os.path.lexists(p):
        if os.path.isdir(p) and not os.path.islink(p):
            raise SystemExit(name + " is a folder")
        os.unlink(p)
    fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644)
    with os.fdopen(fd, "wb") as f:
        f.write(base64.b64decode(b64))
print(json.dumps({"written": sorted(ARGS["files"])}))
'''

# Moves the first writer's files aside before a fresh writer starts.
ARCHIVER = r'''
import os
base = ARGS["base"]
if os.path.realpath(base) != base or not os.path.isdir(base):
    raise SystemExit(base + " is missing or reached through a link")
arch = os.path.join(base, "archive")
if os.path.lexists(arch) and (os.path.islink(arch) or not os.path.isdir(arch)):
    raise SystemExit("archive is not a folder")
dest = os.path.join(arch, ARGS["dest"])
os.makedirs(dest, exist_ok=True)
if os.path.realpath(dest) != dest:
    raise SystemExit("the archive folder is reached through a link")
moved = []
for name in ARGS["names"]:
    p = os.path.join(base, name)
    if os.path.lexists(p):
        os.rename(p, os.path.join(dest, name))
        moved.append(name)
print(json.dumps({"moved": moved}))
'''

# Writes the sign-in when the file is missing or holds another token. The token arrives in
# the environment (WSLENV) and leaves nothing but the action taken.
CREDENTIALS_WRITER = r'''
import os
p, token = ARGS["path"], os.environ.get(ARGS["var"], "")
if not token:
    raise SystemExit("the token did not reach the distribution")
current, mtime = None, None
if os.path.lexists(p):
    if os.path.islink(p) or not os.path.isfile(p):
        raise SystemExit("the credentials file is not a regular file")
    mtime = os.stat(p).st_mtime
    try:
        with open(p, encoding="utf-8") as f:
            current = json.load(f)
    except ValueError:
        current = None
same = (isinstance(current, dict) and isinstance(current.get("claudeAiOauth"), dict)
        and current["claudeAiOauth"].get("accessToken") == token)
if same:
    print(json.dumps({"action": "unchanged", "mtime": mtime}))
else:
    doc = {"claudeAiOauth": {"accessToken": token, "refreshToken": None, "expiresAt": ARGS["expires_ms"],
                             "scopes": ["user:inference"], "subscriptionType": None}}
    tmp = p + ".new"
    if os.path.lexists(tmp):
        os.unlink(tmp)
    os.makedirs(os.path.dirname(p), mode=0o700, exist_ok=True)
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(doc, f)
    os.chmod(tmp, 0o600)
    os.replace(tmp, p)
    st = os.stat(p)
    print(json.dumps({"action": "written", "mode": oct(st.st_mode & 0o777), "mtime": st.st_mtime}))
'''


def fetch(ctx: Run, files, lists=(), *, suffix: str = ".png", base: str | None = None):
    """Files of the piece folder (or of `base`, a folder in the distribution) as data:
    ({rel: bytes, or None if missing or refused}, {dir: [file names ending in `suffix`] or
    None}, {rel: why refused})."""
    r = helper(READER, {"base": base or ctx.piece, "files": list(files), "lists": list(lists), "max": MAX_FILE,
                        "data": True, "suffix": suffix}, "reading the piece folder")
    got, refused = {}, {}
    for rel, e in r["files"].items():
        got[rel] = base64.b64decode(e["data"]) if e["kind"] == "file" else None
        if e["kind"] == "refused":
            refused[rel] = e["why"]
    return got, r["lists"], refused


def put(ctx: Run, files: dict[str, bytes]) -> None:
    helper(WRITER, {"base": ctx.piece, "files": {k: base64.b64encode(v).decode() for k, v in files.items()}},
           f"writing {', '.join(files)} into the piece folder")


def clear_planted(ctx: Run) -> None:
    """Remove settings, hooks, MCP servers and instructions an agent may have planted where a
    later session would load them. The sessions also start with --setting-sources "" and
    --strict-mcp-config, so this is the second line."""
    names = [".claude", "CLAUDE.md", "CLAUDE.local.md", ".mcp.json"]
    sh(unlock_rm(*(f"{d}/{n}" for d in (WORK, ctx.work) for n in names)), "clearing planted settings")


def snapshot(ctx: Run, step: str) -> None:
    """Save the piece folder before a stage, so a retry starts from the same inputs. A
    snapshot left by this same step (the routine stopped during it) is restored instead."""
    if ctx.state.get("snapshot") == step:
        restore(ctx)
        return
    sh(f"{unlock_rm(ctx.work + '/snapshot')}; cp -a {ctx.piece} {ctx.work}/snapshot", "saving the piece folder")
    ctx.state["snapshot"] = step
    ctx.save()


def restore(ctx: Run) -> None:
    sh(f"test -d {ctx.work}/snapshot; {unlock_rm(ctx.piece)}; cp -a {ctx.work}/snapshot {ctx.piece}",
       "restoring the piece folder")


def drop_snapshot(ctx: Run) -> None:
    sh(unlock_rm(ctx.work + "/snapshot"), "removing the saved piece folder")
    ctx.state["snapshot"] = None


JAIL = ["--ro-bind", "/", "/", "--tmpfs", RUNNER_HOME, "--ro-bind", f"{RUNNER_HOME}/venv", f"{RUNNER_HOME}/venv",
        "--tmpfs", "/tmp", "--tmpfs", "/etc/claude-code", "--proc", "/proc", "--dev", "/dev",
        "--unshare-all", "--die-with-parent", "--new-session", "--clearenv",
        "--setenv", "PATH", "/usr/bin:/bin", "--setenv", "HOME", "/tmp", "--setenv", "LANG", "C.UTF-8",
        "--setenv", "MPLCONFIGDIR", "/tmp/mpl", "--chdir", "/"]


def jail_check(ctx: Run, script: str) -> list[str]:
    """Run a check the agents wrote (check_piece.py, check_piece_en.py) inside the distribution,
    under bubblewrap: no network, a read-only file system, an empty home (so no sign-in), and a
    writable copy of the piece folder (its data/ linked, read-only) in a private /tmp."""
    if script not in ("check_piece.py", "check_piece_en.py"):
        raise RoutineError(f"{script} is not a check the routine runs")
    inner = (f"mkdir /tmp/p && tar -C {ctx.piece} --exclude=./data -cf - . | tar -C /tmp/p -xf - "
             f"&& ln -s {ctx.piece}/data /tmp/p/data && cd /tmp/p && exec {PYTHON} -I -B -X utf8 {script}")
    secs = CHECK_MINUTES * 60
    r = wsl("/usr/bin/timeout", "-k", "10", str(secs), "/usr/bin/bwrap", *JAIL, "/bin/sh", "-c", inner,
            timeout=secs + 120)
    ctx.logs.mkdir(parents=True, exist_ok=True)
    log = ctx.logs / f"check-{script.removesuffix('.py')}-{now_utc():%Y%m%dT%H%M%SZ}.txt"
    log.write_bytes(r.stdout + b"\n--- stderr\n" + r.stderr)
    say(f"{script} in the sealed environment: exit {r.returncode}")
    if r.returncode == 0:
        return []
    return [f"{script} failed in the sealed environment (exit {r.returncode}); its output: {log}"]


HARNESS = f"{RUNNER_HOME}/chart-harness"          # scripts/build_chart_harness.py installs it
BROWSERS = f"{RUNNER_HOME}/.cache/ms-playwright"


def chart_check_dir(ctx: Run) -> str:
    return f"{ctx.work}/chartcheck"


def jail_charts(ctx: Run) -> list[str]:
    """The legibility test of the piece's charts (mare_charts check), in the jail of
    jail_check, with the chart harness and the browsers read-only and its pictures and report
    written to chart_check_dir: Chromium, the one engine that starts in the distribution."""
    out = chart_check_dir(ctx)
    sh(f"{unlock_rm(out)}; mkdir -p {out}", "preparing the chart check's folder")
    inner = (f"mkdir /tmp/p && tar -C {ctx.piece} --exclude=./data --exclude=./charts/check -cf - . | tar -C /tmp/p -xf - "
             f"&& cd /tmp/p && exec {PYTHON} -I -B -X utf8 -m mare_charts check charts --out /tmp/check")
    extra = ["--ro-bind", HARNESS, HARNESS, "--ro-bind", BROWSERS, BROWSERS, "--bind", out, "/tmp/check",
             "--setenv", "PLAYWRIGHT_BROWSERS_PATH", BROWSERS]
    secs = CHECK_MINUTES * 60
    r = wsl("/usr/bin/timeout", "-k", "10", str(secs), "/usr/bin/bwrap", *JAIL, *extra, "/bin/sh", "-c", inner,
            timeout=secs + 120)
    ctx.logs.mkdir(parents=True, exist_ok=True)
    log = ctx.logs / f"check-charts-{now_utc():%Y%m%dT%H%M%SZ}.txt"
    log.write_bytes(r.stdout + b"\n--- stderr\n" + r.stderr)
    say(f"the chart test in the sealed environment: exit {r.returncode}")
    if r.returncode == 0:
        return []
    return [f"the charts fail the legibility test (exit {r.returncode}); its report: {log}"]


# ---------------------------------------------------------------- sessions

def last_result(stream: bytes) -> dict | None:
    """The session's final result line (type "result") in its stream-json output, or the one
    result object of its json output."""
    text = stream.decode("utf-8", "replace")
    try:
        whole = json.loads(text)
    except ValueError:
        whole = None
    if isinstance(whole, dict) and (whole.get("type") == "result" or "is_error" in whole):
        return whole
    for line in reversed(text.splitlines()):
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            obj = json.loads(line)
        except ValueError:
            continue
        if isinstance(obj, dict) and obj.get("type") == "result":
            return obj
    return None


def session(ctx: Run, key: str, prompt: str, *, resume: str | None = None, tools: str | None = None,
            schema: dict | None = None, hours: float = SESSION_HOURS) -> dict:
    """One headless session in /work/<run>, the prompt on stdin. Its stream goes to
    logs/<key>.jsonl; the result line, with the session's tokens and duration, to run_log.json."""
    clear_planted(ctx)
    secs = int(hours * 3600)
    args = ["/usr/bin/timeout", "-k", "60", str(secs), CLAUDE, "-p",
            "--output-format", "json" if schema else "stream-json",
            "--setting-sources", "", "--strict-mcp-config", "--model", MODEL]
    if not schema:
        args.append("--verbose")
    if resume:
        args += ["--resume", resume, "--fork-session"]
    if tools is not None:
        args += ["--tools", tools]
    if schema:
        args += ["--json-schema", json.dumps(schema)]
    ctx.logs.mkdir(parents=True, exist_ok=True)
    if (ctx.logs / f"{key}.jsonl").exists():   # the step runs again after a resume: keep the earlier log
        key = f"{key}-{now_utc():%Y%m%dT%H%M%SZ}"
    log, err = ctx.logs / f"{key}.jsonl", ctx.logs / f"{key}.err"
    started, t0 = now_utc(), time.monotonic()
    say(f"session {key}: started")
    with open(log, "wb") as out, open(err, "wb") as e:
        p = subprocess.Popen(_wsl_cmd(ctx.work, args), stdin=subprocess.PIPE, stdout=out, stderr=e,
                             env=_env(), creationflags=NO_WINDOW)
        try:
            p.stdin.write(prompt.encode("utf-8"))
            p.stdin.close()
            code = p.wait(timeout=secs + 600)
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait()
            code = "timeout"
    result = last_result(log.read_bytes())
    entry = {"step": key, "started": started.isoformat(timespec="seconds"),
             "wall_s": round(time.monotonic() - t0), "exit": code}
    if result is not None:
        kept = dict(result)
        if isinstance(kept.get("result"), str) and len(kept["result"]) > 1500:
            kept["result"] = kept["result"][:1500] + " [...]"
        entry["result"] = kept
    ctx.log_session(entry)
    say(f"session {key}: exit {code}, {entry['wall_s'] // 60} min")
    return entry


def session_problems(entry: dict) -> list[str]:
    r = entry.get("result")
    if entry["exit"] != 0:
        return [f"the session exited {entry['exit']}" + ("" if r else " with no result line")]
    if r is None:
        return ["the session gave no result line"]
    if r.get("is_error"):
        return [f"the session ended in error ({r.get('subtype', '?')})"]
    return []


def brief(ctx: Run, name: str, **extra: str) -> str:
    return brief_header(ctx.run) + fill_brief((STAGES / name).read_text(encoding="utf-8"), ctx.values(**extra))


def run_stage(ctx: Run, step: str, prompt, check, *, resume: str | None = None) -> bool:
    """A stage with its retry: snapshot the piece folder, run the session, check what it
    wrote; on a problem restore the folder and run once more; on a second, fail."""
    snapshot(ctx, step)
    problems: list[str] = []
    for attempt in (1, 2):
        if attempt == 2:
            say(f"stage {step}: retrying from its saved inputs")
            restore(ctx)
        entry = session(ctx, f"{step}-{attempt}", prompt(), resume=resume)
        problems = session_problems(entry) or check()
        if not problems:
            ctx.state.setdefault("sessions", {})[step] = entry["result"].get("session_id")
            return True
        say(f"stage {step}, attempt {attempt}: " + "; ".join(problems)[:600])
    fail(ctx, step, problems)
    return False


# ---------------------------------------------------------------- the steps

def step_prepare(ctx: Run) -> bool:
    if not (DATA / ".git").exists():
        raise RoutineError(f"{DATA} is not a git checkout of the data branch")
    r = subprocess.run(["git", "-C", str(DATA), "pull", "-q", "--rebase"], capture_output=True, text=True,
                       creationflags=NO_WINDOW, check=False)
    if r.returncode:
        raise RoutineError("git pull of the data branch failed", r.stderr.strip()[-400:])
    files = copy_in_files()
    w = ctx.work
    sh(f"{unlock_rm(w)}; mkdir {w} {w}/piece", "creating the run's folder")
    r = wsl("/bin/tar", "-x", "-C", w, "-f", "-", input=make_tar(files), timeout=600)
    if r.returncode:
        raise RoutineError("the copy-in failed", _tail(r.stderr))
    sh(f"chmod -R a-w {w}/principles.md {w}/method.md {w}/stages {w}/context {w}/inputs",
       "making the copies read-only")
    ctx.state["copy_in"] = {"files": len(files), "bytes": sum(len(b) for b in files.values())}
    say(f"copied in {len(files)} files, {sum(len(b) for b in files.values()):,} bytes, to {w}")
    ensure_credentials()
    token_warning()
    return True


def step_1(ctx: Run) -> bool:
    def check():
        files, _, refused = fetch(ctx, ["issue.md", "lookups.json", "no_issue.md"])
        problems, no_issue, lookups = stage1_outcome(files, refused)
        if not problems:
            ctx.state["no_issue"], ctx.state["lookups"] = no_issue, lookups
        return problems
    return run_stage(ctx, "1", lambda: brief(ctx, "1_issue.md"), check)


def step_2(ctx: Run) -> bool:
    """The lookups, one session each, in parallel; those that fail are cleared and run once more."""
    done = set(ctx.state.setdefault("lookups_done", []))
    problems: dict[str, list[str]] = {}

    def one(lk: dict, attempt: int) -> tuple[str, list[str]]:
        slug = lk["slug"]
        prompt = brief(ctx, "2_lookup.md", topic=lk["topic"], slug=slug, searches=str(lk["searches"]))
        entry = session(ctx, f"2-{slug}-{attempt}", prompt)
        p = session_problems(entry)
        if not p:
            names = [f"data/dossier_{slug}.md", f"data/{slug}/sources.md"]
            files, _, refused = fetch(ctx, names)
            p = require(files, names, refused)
        return slug, p

    for attempt in (1, 2):
        todo = [lk for lk in ctx.state["lookups"] if lk["slug"] not in done]
        if not todo:
            return True
        if attempt == 2:
            say("stage 2: retrying " + ", ".join(lk["slug"] for lk in todo))
            sh(unlock_rm(*(p for lk in todo for p in (f"{ctx.piece}/data/{lk['slug']}",
                                                       f"{ctx.piece}/data/dossier_{lk['slug']}.md"))),
               "clearing the failed lookups")
        with ThreadPoolExecutor(max_workers=len(todo)) as ex:
            results = list(ex.map(lambda lk, a=attempt: one(lk, a), todo))
        for slug, p in results:
            if p:
                problems[slug] = p
            else:
                done.add(slug)
                problems.pop(slug, None)
        ctx.state["lookups_done"] = sorted(done)
        ctx.save()
    if not problems:
        return True
    fail(ctx, "2", [f"lookup {slug}: {x}" for slug, ps in problems.items() for x in ps])
    return False


def _check_analysis(ctx: Run) -> list[str]:
    """analysis.py, figures.json and findings.md written; the charts scenes the site accepts
    (or images, the approved exception), passing the legibility test."""
    names = ["analysis.py", "figures.json", "findings.md"]
    files, _, refused = fetch(ctx, names)
    problems = require(files, names, refused)
    if not problems:
        problems += figures_problems(files["figures.json"])
    scenes, images = chart_names(ctx)
    if not scenes and not images:
        problems.append("charts/ holds no chart (charts/<name>.json, or an image as the approved exception)")
    problems += scene_problems(ctx, scenes)
    if scenes and not problems:
        problems += jail_charts(ctx)
    return problems


def chart_names(ctx: Run) -> tuple[list[str], list[str]]:
    """The scenes and the images in charts/ whose names the site accepts."""
    _, js, _ = fetch(ctx, [], ["charts"], suffix=".json")
    _, ps, _ = fetch(ctx, [], ["charts"], suffix=".png")
    return ([n for n in js.get("charts") or [] if pa.SCENE.fullmatch(n)],
            [n for n in ps.get("charts") or [] if pa.CHART.fullmatch(n)])


def scene_problems(ctx: Run, scenes: list[str]) -> list[str]:
    """Each scene read as data and checked against the format's rules (mare_charts.schema)."""
    if not scenes:
        return []
    files, _, refused = fetch(ctx, [f"charts/{n}" for n in scenes])
    problems = require(files, list(files), refused)
    for rel, raw in files.items():
        if raw is None:
            continue
        try:
            pa.validate(json.loads(raw), rel)
        except (json.JSONDecodeError, pa.SceneError) as e:
            problems.append(f"{rel}: the site would reject it: {str(e)[:300]}")
    return problems


def step_3(ctx: Run) -> bool:
    """The analysis; or blocked.md, when a fact issue.md lists as blocking was not verified at its
    primary source, which ends the run with an email to the owner (stages/3_analysis.md)."""
    def check():
        files, _, _ = fetch(ctx, ["blocked.md"])
        if files.get("blocked.md") is not None:
            ctx.state["blocked"] = True
            return []
        return _check_analysis(ctx)
    return run_stage(ctx, "3", lambda: brief(ctx, "3_analysis.md"), check)


def step_4(ctx: Run) -> bool:
    def check():
        files, _, refused = fetch(ctx, ["referee.md"])
        return require(files, ["referee.md"], refused)
    return run_stage(ctx, "4", lambda: brief(ctx, "4_referee.md"), check)


def step_5(ctx: Run) -> bool:
    """The revision, by the analyst of stage 3 (method.md): with RESUME_ANALYST, stage 3's session
    resumed as a fork, so a retry starts from the same point; without it, a fresh session that
    knows the analysis from its files."""
    analyst = None
    if RESUME_ANALYST:
        analyst = (ctx.state.get("sessions") or {}).get("3")
        if not analyst:
            raise RoutineError("stage 3's session id is not recorded, so its analyst cannot revise "
                               "(RESUME_ANALYST in mare/analysis_routine.py)")
    return run_stage(ctx, "5", lambda: brief(ctx, "5_revision.md"), lambda: _check_analysis(ctx), resume=analyst)


def _check_writer(ctx: Run) -> list[str]:
    names = ["piece.md", "check_piece.py", "writer_notes.md"]
    files, _, refused = fetch(ctx, names)
    problems = require(files, names, refused)
    if not problems and piece_title(files["piece.md"]) is None:
        problems.append('piece.md does not begin with a "# " title line')
    return problems or jail_check(ctx, "check_piece.py")


def step_6(ctx: Run) -> bool:
    return run_stage(ctx, "6", lambda: brief(ctx, "6_writer.md"), lambda: _check_writer(ctx))


def _check_final(ctx: Run, step: str) -> list[str]:
    files, _, refused = fetch(ctx, ["summary.md", "final_fixes.md", "meta.json", "piece.md"])
    if refused:
        return [f"{n}: {why}" for n, why in refused.items()]
    problems, outcome, meta = stage7_outcome(files, ctx.state["date"])
    if not problems:
        ctx.state[f"outcome_{step}"] = outcome
        if outcome == "summary":
            ctx.state["slug"], ctx.state["title"] = meta["slug"], meta["title_pt"].strip()
    return problems


def _push_run_log(ctx: Run) -> None:
    p = ctx.dir / "run_log.json"
    if p.exists():
        put(ctx, {"run_log.json": p.read_bytes()})


def step_7(ctx: Run) -> bool:
    _push_run_log(ctx)
    if not run_stage(ctx, "7", lambda: brief(ctx, "7_final.md"), lambda: _check_final(ctx, "7")):
        return False
    ctx.state["fixes"] = ctx.state.get("outcome_7") == "fixes"
    return True


WRITER_FIXES = ("\n\n## The final check's fixes\n\nAn earlier draft of this piece, which you do not see, failed the "
                "final check, which asked for the changes below. Write your piece so that it meets them.\n\n")


def step_6_2(ctx: Run) -> bool:
    """A fresh writer, after the first draft failed the final check: the first writer's files
    go to archive/routine-round1/ (which the writer's brief says not to open), and the fixes
    are added to the brief."""
    if not ctx.state.get("fixes_text"):
        files, _, refused = fetch(ctx, ["final_fixes.md"])
        problems = require(files, ["final_fixes.md"], refused)
        if problems:
            raise RoutineError("; ".join(problems))
        ctx.state["fixes_text"] = files["final_fixes.md"].decode("utf-8", "replace")
        ctx.save()
    if not ctx.state.get("archived_round1"):
        helper(ARCHIVER, {"base": ctx.piece, "dest": "routine-round1",
                          "names": ["piece.md", "check_piece.py", "writer_notes.md", "final_fixes.md", "summary.md",
                                    "meta.json"]}, "moving the first draft aside")
        ctx.state["archived_round1"] = True
        ctx.save()
    def prompt() -> str:
        return brief(ctx, "6_writer.md") + WRITER_FIXES + ctx.state["fixes_text"].strip() + "\n"
    return run_stage(ctx, "6.2", prompt, lambda: _check_writer(ctx))


def step_7_2(ctx: Run) -> bool:
    _push_run_log(ctx)
    if not run_stage(ctx, "7.2", lambda: brief(ctx, "7_final.md"), lambda: _check_final(ctx, "7.2")):
        return False
    if ctx.state.get("outcome_7.2") == "fixes":
        fail(ctx, "7.2", [f"the second draft failed the final check too; its fixes are in {ctx.piece}/final_fixes.md"],
             status="needs_attention",
             headline=(f"Maré's weekly analysis, run {ctx.run}: the second draft failed the final check, "
                       "so no draft was emailed. The owner decides whether to look at it."))
        return False
    return True


def copy_out(ctx: Run, names: list[str], optional: list[str], chart_dirs: list[str], pictures: bool = False) -> list[str]:
    """Copy the publishable files out of the piece folder, as data, into runs/<run>/out/,
    replacing what was there: the named files, the PNG charts in `chart_dirs` and the scenes
    in charts/ whose names the site accepts, and with `pictures` the legibility test's
    picture of each scene at phone width (from jail_charts, into charts/check/)."""
    files, lists, refused = fetch(ctx, names + optional, chart_dirs)
    problems = require(files, names, refused)
    problems += [f"{n}: {why}" for n, why in refused.items() if n in optional]
    # Only the charts the pieces show: drafts' leftovers (an old PNG, a debug image) stay behind.
    shown = {m for p in ("piece.md", "piece.en.md") if files.get(p)
             for m in re.findall(r"\]\(\s*(charts/[^)\s]+)\s*\)", files[p].decode("utf-8", "replace"))}
    charts = [f"{d}/{c}" for d in chart_dirs for c in (lists.get(d) or []) if pa.CHART.fullmatch(c) and f"{d}/{c}" in shown]
    scenes = [n for n in chart_names(ctx)[0] if f"charts/{n}" in shown] if "charts" in chart_dirs else []
    charts += [f"charts/{n}" for n in scenes]
    cfiles, _, crefused = fetch(ctx, charts) if charts else ({}, {}, {})
    if pictures and scenes:
        want = [f"{n.removesuffix('.json')}.pt.390.png" for n in scenes]
        pics, _, prefused = fetch(ctx, want, base=chart_check_dir(ctx))
        problems += [f"the legibility test's picture {n} is missing" for n in want if pics.get(n) is None]
        cfiles |= {f"charts/check/{n}": d for n, d in pics.items()}
        crefused |= prefused
    tmp = ctx.dir / "out.new"
    shutil.rmtree(tmp, ignore_errors=True)
    for rel, data in [*files.items(), *cfiles.items()]:
        if data is None:
            continue
        if rel.endswith(".png") and not (data[:8] == b"\x89PNG\r\n\x1a\n" and data[12:16] == b"IHDR"):
            say(f"copy-out: {rel} is not a PNG file; left out")
            continue
        target = tmp / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    for d in chart_dirs:
        (tmp / d).mkdir(parents=True, exist_ok=True)
    for rel, why in crefused.items():
        say(f"copy-out: {rel} refused ({why}); left out")
    shutil.rmtree(ctx.out, ignore_errors=True)
    os.replace(tmp, ctx.out)
    say(f"copied out to {ctx.out}: {sorted(p.relative_to(ctx.out).as_posix() for p in ctx.out.rglob('*') if p.is_file())}")
    return problems


def step_copy_out(ctx: Run) -> bool:
    """The draft out, with fresh pictures of its charts; then its charts in all three browser
    engines on this machine. A problem in Firefox or WebKit alone is the drawing code's: Hal
    is told and the draft still goes, saying so; any other stops the email."""
    problems = jail_charts(ctx) if chart_names(ctx)[0] else []
    problems = problems or copy_out(ctx, ["piece.md", "summary.md", "writer_notes.md", "meta.json"],
                                    ["chart_requests.md"], ["charts"], pictures=True)
    problems = problems or draft_problems(ctx.out, ctx.state["date"])
    if problems:
        fail(ctx, "copy_out", problems, status="needs_attention", quote=False,
             headline=(f"Maré's weekly analysis, run {ctx.run}: the draft breaks the site's rules (raw HTML, "
                       "a link that is not https, a missing or rejected chart, charts failing the legibility "
                       "test, or a bad meta.json), so it was not emailed."))
        return False
    code, report = engine_test(ctx, ctx.out)
    ctx.state["engine_note"] = None
    if code == ENGINES_ONLY:
        alert(f"analysis run {ctx.run}: a chart problem in Firefox or WebKit only",
              f"The draft of run {ctx.run} passes the legibility test in Chromium, but not in Firefox or WebKit "
              f"(Safari): a problem in the site's drawing code (site/src/scripts/scene.ts, lib/scene.ts), not in the "
              f"analyst's charts. The draft was emailed; it must be fixed before publication, which runs the test "
              f"again.\n\nThe report: {report}\nRebuild and test the harness after a fix:\n"
              f"  cd ~/Dropbox/Other/mare && uv run python scripts/build_chart_harness.py\n")
        ctx.state["engine_note"] = ("Some charts do not yet draw correctly in Firefox or Safari; the site's code "
                                    "will be fixed before publication.")
    elif code:
        fail(ctx, "copy_out", [f"the charts fail the test on this machine (exit {code}): {report}"],
             status="needs_attention",
             headline=f"Maré's weekly analysis, run {ctx.run}: the draft's charts fail the legibility test.")
        return False
    return True


ENGINES_ONLY = 3   # scripts/test_charts.py: errors in Firefox or WebKit alone


def engine_test(ctx: Run, folder: Path) -> tuple[int, Path | None]:
    """The scenes in folder/charts drawn in Chromium, Firefox and WebKit on this machine
    (scripts/test_charts.py): (exit status, the report). Scenes are data; the harness is the
    site's own code."""
    scenes = sorted((folder / "charts").glob("*.json"))
    if not scenes:
        return 0, None
    out = ctx.dir / "chart-test"
    r = subprocess.run(["uv", "run", "--group", "charts", "python", str(ROOT / "scripts" / "test_charts.py"),
                        *map(str, scenes), "--out", str(out)], cwd=ROOT, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", creationflags=NO_WINDOW, check=False)
    ctx.logs.mkdir(parents=True, exist_ok=True)
    (ctx.logs / f"chart-test-{now_utc():%Y%m%dT%H%M%SZ}.txt").write_text(r.stdout + r.stderr, encoding="utf-8")
    say(f"the charts in Chromium, Firefox and WebKit on this machine: exit {r.returncode}")
    return r.returncode, out / "report.txt"


def step_notify_no_issue(ctx: Run) -> bool:
    problems = copy_out(ctx, ["no_issue.md"], [], [])
    if problems:
        raise RoutineError("; ".join(problems))
    text =(ctx.out / "no_issue.md").read_text(encoding="utf-8").strip()
    intro = (f"Stage 1 of this week's analysis (run {ctx.run}) found no issue that clears the bar, so there is "
             "no draft this week.")
    if markup_problems(text, "no_issue.md"):
        body = f"{intro} Its reasoning is in {ctx.out / 'no_issue.md'}; it holds markup or links the routine does not email.\n"
    else:
        body = f"{intro} Its reasoning:\n\n{text}\n"
    to = owner_address()
    msg = plain_message(to, f"[Maré] Sem análise esta semana ({ctx.state['date']})", body, ctx, "no_issue")
    send_once(ctx, "no_issue", msg, thread_id=None)
    drop_snapshot(ctx)
    return True


def step_notify_blocked(ctx: Run) -> bool:
    problems = copy_out(ctx, ["blocked.md", "issue.md"], [], [])
    if problems:
        raise RoutineError("; ".join(problems))
    text = (ctx.out / "blocked.md").read_text(encoding="utf-8").strip()
    intro = (f"This week's analysis (run {ctx.run}) stopped before writing: a fact the piece depends on could not "
             "be verified at its primary source, so there is no draft this week.")
    if markup_problems(text, "blocked.md"):
        body = f"{intro} The analyst's note is in {ctx.out / 'blocked.md'}; it holds markup or links the routine does not email.\n"
    else:
        body = f"{intro} The analyst's note:\n\n{text}\n"
    to = owner_address()
    msg = plain_message(to, f"[Maré] Análise bloqueada esta semana ({ctx.state['date']})", body, ctx, "blocked")
    send_once(ctx, "blocked", msg, thread_id=None)
    drop_snapshot(ctx)
    return True


def step_email(ctx: Run) -> bool:
    meta = json.loads((ctx.out / "meta.json").read_text(encoding="utf-8"))
    to = owner_address()
    subject = f"[Maré] Para aprovação: {meta['title_pt'].strip()}"
    msg = approval_email(ctx.out, to, subject, approval_intro(ctx), ctx)
    sent = send_once(ctx, "draft", msg, thread_id=None)
    ctx.state["email"] = {"subject": subject, **sent}
    drop_snapshot(ctx)
    return True


def step_8a(ctx: Run) -> bool:
    texts = ctx.state.get("owner_texts") or []
    if not texts:
        raise RoutineError("no reply of the owner's is recorded for stage 8a")
    body = "\n\n".join(f"## Reply of {t['date']}\n\n{t['text']}" for t in texts)
    put(ctx, {"approval.md": f"# The owner's reply to the approval email\n\n{body}\n".encode()})
    a, _ = split_stage8((STAGES / "8_after_approval.md").read_text(encoding="utf-8"))

    def check():
        files, _, refused = fetch(ctx, ["meta.json", "piece.md"])
        problems = require(files, ["meta.json", "piece.md"], refused)
        if not problems:
            meta, problems = parse_json(files["meta.json"], "meta.json")
            problems = problems or meta_problems(meta, ctx.state["date"], piece_title(files["piece.md"]),
                                                 slug=ctx.state["slug"])
        return problems or jail_check(ctx, "check_piece.py")
    return run_stage(ctx, "8a", lambda: brief_header(ctx.run) + fill_brief(a, ctx.values()), check)


def step_8b(ctx: Run) -> bool:
    _, b = split_stage8((STAGES / "8_after_approval.md").read_text(encoding="utf-8"))

    def check():
        names = ["meta.json", "piece.md", "piece.en.md", "check_piece_en.py"]
        files, _, refused = fetch(ctx, names)
        problems = require(files, names, refused)
        if not problems:
            meta, problems = parse_json(files["meta.json"], "meta.json")
            problems = problems or meta_problems(meta, ctx.state["date"], piece_title(files["piece.md"]),
                                                 slug=ctx.state["slug"], english=True)
            if piece_title(files["piece.en.md"]) is None:
                problems.append('piece.en.md does not begin with a "# " title line')
        return problems or (jail_check(ctx, "check_piece.py") + jail_check(ctx, "check_piece_en.py"))
    return run_stage(ctx, "8b", lambda: brief_header(ctx.run) + fill_brief(b, ctx.values()), check)


def step_copy_out_en(ctx: Run) -> bool:
    problems = copy_out(ctx, ["piece.md", "piece.en.md", "summary.md", "writer_notes.md", "meta.json"],
                        ["editor_notes.md"], ["charts", "charts/en"])
    if not problems:
        problems, _, _ = publication_problems(ctx.out, ctx.state["date"], ctx.state["slug"])
    if problems:
        fail(ctx, "copy_out_en", problems, status="needs_attention", quote=False,
             headline=(f"Maré's weekly analysis, run {ctx.run}: the approved piece breaks the site's rules, "
                       "so it was not published."))
        return False
    return True


def _git_data(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(DATA), *args], capture_output=True, text=True, encoding="utf-8",
                          errors="replace", creationflags=NO_WINDOW, check=False)


def upstream_has(slug: str) -> bool:
    """Whether the data branch on GitHub (the checkout's upstream, freshly fetched) holds the piece."""
    r = _git_data("fetch", "-q")
    if r.returncode:
        raise RoutineError("git fetch of the data branch failed", r.stderr.strip()[-400:])
    return _git_data("cat-file", "-e", f"@{{u}}:analyses/{slug}/meta.json").returncode == 0


def rebuild_site() -> None:
    r = subprocess.run(["gh", "workflow", "run", "update.yml", "-R", pa.REPO], capture_output=True, text=True,
                       creationflags=NO_WINDOW, check=False)
    if r.returncode:
        raise RoutineError("the piece is on the data branch, but the site's workflow did not start",
                           r.stderr.strip()[-400:])


def step_publish(ctx: Run) -> bool:
    """scripts/publish_analysis.py --commit, with the checks already run in the sandbox. Whether
    the piece is published is decided by the data branch on GitHub, so a publication that went
    through before the routine stopped is not repeated, and one whose push failed is finished."""
    slug = ctx.state["slug"]
    attempted = bool(ctx.state.get("publication"))
    if upstream_has(slug):
        if not attempted:
            raise RoutineError(f"analyses/{slug} is already on the data branch, from something other than this run")
        say(f"analyses/{slug} reached the data branch before the routine stopped")
        rebuild_site()
        return True
    code, report = engine_test(ctx, ctx.out)
    if code:
        fail(ctx, "publish", [f"the charts fail the test in Chromium, Firefox or WebKit (exit {code}): {report}"],
             status="needs_attention",
             headline=(f"Maré's weekly analysis, run {ctx.run}: approved, but its charts do not yet draw correctly "
                       "in every browser, so it was not published. Fix the site's drawing code, rebuild the harness "
                       "(scripts/build_chart_harness.py), then resume."))
        return False
    leftover = (DATA / "analyses" / slug).exists()
    if leftover and not attempted:
        raise RoutineError(f"analyses/{slug} exists in the local data checkout, from something other than this run")
    meta = json.loads((ctx.out / "meta.json").read_text(encoding="utf-8"))
    title_en = piece_title((ctx.out / "piece.en.md").read_text(encoding="utf-8"))
    day = datetime.now(LISBON).date().isoformat()
    ctx.state["publication"] = {"slug": slug, "date": day, "started": now_utc().isoformat(timespec="seconds")}
    ctx.save()
    cmd = [sys.executable, "-X", "utf8", str(ROOT / "scripts" / "publish_analysis.py"), str(ctx.out),
           "--slug", slug, "--date", day, "--title-pt", meta["title_pt"].strip(), "--title-en", title_en,
           "--dek-pt", meta["dek_pt"].strip(), "--dek-en", meta["dek_en"].strip(), "--data", str(DATA),
           "--commit", "--checked-in-sandbox"] + (["--replace"] if leftover else [])
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                       creationflags=NO_WINDOW, check=False)
    log = ctx.logs / f"publish-{now_utc():%Y%m%dT%H%M%SZ}.txt"
    log.write_text(r.stdout + "\n--- stderr\n" + r.stderr, encoding="utf-8")
    if r.returncode:
        fail(ctx, "publish", [f"publish_analysis.py exited {r.returncode}; its output: {log}"])
        return False
    if not upstream_has(slug):
        # An earlier attempt committed the piece but did not push it, so publish_analysis.py found
        # nothing to commit: push that commit now.
        for args in (("pull", "-q", "--rebase"), ("push", "-q")):
            g = _git_data(*args)
            if g.returncode:
                raise RoutineError(f"git {args[0]} of the data branch failed", g.stderr.strip()[-400:])
        if not upstream_has(slug):
            raise RoutineError(f"analyses/{slug} did not reach the data branch on GitHub")
        rebuild_site()
    say(f"published {slug}")
    return True


def step_confirm(ctx: Run) -> bool:
    slug = ctx.state["slug"]
    body = (f"Published. The piece is live within a few minutes at\n\n{SITE}/analises/{slug}/\n"
            f"{SITE}/en/analyses/{slug}/\n")
    if (ctx.out / "editor_notes.md").exists():
        body += f"\nThe editor's notes on your changes, including any not made, are in {ctx.out / 'editor_notes.md'}.\n"
    send_reply(ctx, "confirm", body)
    drop_snapshot(ctx)
    return True


def step_acknowledge(ctx: Run) -> bool:
    send_reply(ctx, "acknowledge", "Noted: the piece will not be published, and the run is closed.\n")
    drop_snapshot(ctx)
    return True


STEPS = {"prepare": step_prepare, "1": step_1, "notify_no_issue": step_notify_no_issue,
         "notify_blocked": step_notify_blocked, "2": step_2, "3": step_3,
         "4": step_4, "5": step_5, "6": step_6, "7": step_7, "6.2": step_6_2, "7.2": step_7_2,
         "copy_out": step_copy_out, "email": step_email, "8a": step_8a, "8b": step_8b,
         "copy_out_en": step_copy_out_en, "publish": step_publish, "confirm": step_confirm,
         "acknowledge": step_acknowledge}
assert set(STEPS) == set(STEP_NAMES)


def drive(ctx: Run, stop_after: str | None = None) -> bool:
    """Take the run's steps from its resume point until it waits for the owner, ends, or fails."""
    while (step := resume_point(ctx.state)) is not None:
        ctx.state.update(status="publishing" if step in AFTER_APPROVAL else "running", step=step)
        ctx.save()
        say(f"run {ctx.run}: {STEP_NAMES[step]}")
        try:
            ok = STEPS[step](ctx)
        except Exception as e:  # noqa: BLE001 -- any failure stops the run, with an alert and a non-zero exit
            traceback.print_exc()
            own = isinstance(e, RoutineError)
            message = str(e).strip().splitlines()[0][:400] if str(e).strip() else ""
            fail(ctx, step, [f"{type(e).__name__}: {message}"], quote=own,
                 detail=getattr(e, "detail", "") or traceback.format_exc())
            return False
        if not ok:
            return False
        ctx.state["done"].append(step)
        ctx.state.pop("problems", None)
        ctx.save()
        if step == stop_after:
            ctx.state.update(status="prepared", step=None)
            ctx.save()
            return True
    ctx.state.update(status=settled_status(ctx.state), step=None)
    ctx.save()
    say(f"run {ctx.run}: {ctx.state['status']}")
    return True


# ---------------------------------------------------------------- the sign-in

def _token_record() -> dict:
    return json.loads(TOKEN_RECORD.read_text(encoding="utf-8")) if TOKEN_RECORD.exists() else {}


def ensure_credentials() -> str:
    """Write the sign-in into the distribution when it is missing or holds another token, and
    record the date the token was first written (for the expiry warning). The token goes
    through WSLENV to that one helper; only a short hash of it is kept, to tell a new token."""
    token = os.environ.get(TOKEN_VAR)
    if not token:
        raise RoutineError(f"the Windows user variable {TOKEN_VAR} is not set")
    fingerprint = hashlib.sha256(token.encode()).hexdigest()[:12]
    rec = _token_record()
    known = rec.get("fingerprint") == fingerprint
    now = now_utc()
    first = datetime.fromisoformat(rec["first_written"]) if known else now
    expires_ms = int((first + timedelta(days=TOKEN_DAYS)).timestamp() * 1000)
    r = helper(CREDENTIALS_WRITER, {"path": CREDENTIALS, "var": TOKEN_VAR, "expires_ms": expires_ms},
               "writing the sign-in", token=True)
    if r["action"] == "unchanged" and not known:
        # The file held this token before the routine first saw it: written by hand, on its mtime.
        first = datetime.fromtimestamp(r["mtime"], UTC)
    if not known or r["action"] == "written":
        _write_json(TOKEN_RECORD, {"fingerprint": fingerprint, "first_written": first.isoformat(timespec="seconds"),
                                   "warned": rec.get("warned") if known else None})
    say(f"sign-in: {r['action']}" + (f" (mode {r['mode']})" if r.get("mode") else ""))
    return r["action"]


def token_expiry() -> datetime | None:
    rec = _token_record()
    return datetime.fromisoformat(rec["first_written"]) + timedelta(days=TOKEN_DAYS) if rec.get("first_written") else None


def token_warning() -> None:
    """Warn Hal once, a month before the token's year runs out."""
    expiry = token_expiry()
    rec = _token_record()
    if expiry is None or rec.get("warned") or now_utc() < expiry - timedelta(days=TOKEN_WARN_DAYS):
        return
    alert("the weekly analysis's Claude sign-in expires soon",
          f"The one-year token that Maré's weekly analysis signs in with (the Windows user variable {TOKEN_VAR}, "
          f"first written into the WSL distribution {DISTRO} on {rec['first_written'][:10]}) runs out about "
          f"{expiry:%Y-%m-%d}.\n\nTo renew it: run `claude setup-token` on the owner's account and set the user "
          f"variable {TOKEN_VAR} to the new token; the next run writes it into the distribution.\n")
    rec["warned"] = now_utc().isoformat(timespec="seconds")
    _write_json(TOKEN_RECORD, rec)


# ---------------------------------------------------------------- email

def gws_exe() -> Path:
    p = Path(os.environ["APPDATA"]) / "npm" / "node_modules" / "@googleworkspace" / "cli" / "node_modules" / ".bin_real" / "gws.exe"
    if not p.is_file():
        raise RoutineError(f"the native gws executable is not at {p}")
    return p


def gws(*args: str, cwd: Path | None = None, timeout: float = 180) -> dict:
    """The native gws executable (never the gws.cmd launcher, which re-parses arguments)."""
    if any("\n" in a or "\r" in a for a in args):
        raise RoutineError("refusing a gws argument with a line break")
    r = subprocess.run([str(gws_exe()), *args], capture_output=True, encoding="utf-8", errors="replace",
                       timeout=timeout, cwd=cwd, creationflags=NO_WINDOW, check=False)
    if r.returncode:
        raise RoutineError(f"gws {' '.join(a for a in args[:4])} exited {r.returncode}: {r.stderr.strip()[-300:]}")
    return json.loads(r.stdout) if r.stdout.strip() else {}


def _params(obj: dict) -> str:
    return json.dumps(obj, ensure_ascii=False)


def owner_address() -> str:
    """The Gmail account gws is signed in to, which is the owner's: read at run time, never stored."""
    return gws("gmail", "users", "getProfile", "--params", _params({"userId": "me"}))["emailAddress"]


def get_message(mid: str) -> dict:
    return gws("gmail", "users", "messages", "get", "--params",
               _params({"userId": "me", "id": mid, "format": "metadata",
                        "metadataHeaders": ["Message-ID", "References", "Subject"]}))


def find_sent(message_id: str) -> str | None:
    r = gws("gmail", "users", "messages", "list", "--params",
            _params({"userId": "me", "q": f"rfc822msgid:{message_id}"}))
    return (r.get("messages") or [{}])[0].get("id")


def html_of(md: str) -> str:
    """Markdown as HTML, with raw HTML read as text and pandoc denied files and the network."""
    return subprocess.run(["pandoc", "--sandbox", "-f", "markdown-raw_html", "-t", "html"], input=md,
                          capture_output=True, text=True, encoding="utf-8", check=True,
                          creationflags=NO_WINDOW).stdout


def approval_intro(ctx: Run) -> str:
    p = ctx.dir / "run_log.json"
    t = json.loads(p.read_text(encoding="utf-8"))["totals"] if p.exists() else None
    cost = (f" The run took {t['wall_hours']:.1f} hours of agent time and {t['tokens'] / 1e6:.1f} million tokens."
            if t else "")
    note = f"\n\n{ctx.state['engine_note']}" if ctx.state.get("engine_note") else ""
    return (f"**For approval: Maré's analysis of the week ({ctx.state['date']}).** The final check's summary comes "
            "first, then the piece in Portuguese as it would appear on the site, its charts as a phone shows them; "
            "the English version is made after you approve, and nothing is published before.\n\nReply in this "
            f"thread to approve the piece, to approve it with changes (say which), or to reject it.{cost}{note}\n")


CHART_REQUESTS_INTRO = ("**Chart requests.** The analyst needed something the chart format lacks, and drew the "
                        "nearest it could. Nothing changes unless you ask: to have one built, ask for it in a "
                        "session, which adds it to the site's drawing code and tests it in every browser.")


def approval_email(out: Path, to: str, subject: str, intro: str, ctx: Run) -> EmailMessage:
    """The approval email: an English intro, summary.md, the Portuguese piece with a picture
    of each chart as a phone shows it (the legibility test's, for a scene; the image itself,
    for an approved exception), then the analyst's chart requests, if any."""
    summary = (out / "summary.md").read_text(encoding="utf-8").strip()
    summary = re.sub(r"\n+Files: .*\Z", "", summary, flags=re.DOTALL)   # local file links mean nothing in a mail
    source = (out / "piece.md").read_text(encoding="utf-8").strip()
    piece = source
    pics = {f"charts/{n}": out / "charts" / n for n in sorted(set(re.findall(r"charts/([\w.-]+\.png)", piece)))}
    pics |= {f"charts/{s}.json": out / "charts" / "check" / f"{s}.pt.390.png"
             for s in sorted(set(re.findall(r"charts/([\w-]+)\.json", piece)))}
    missing = [k for k, p in pics.items() if not p.is_file()]
    if missing:
        raise RoutineError(f"charts or their pictures missing from the copy-out: {missing}")
    cids = {k: make_msgid(domain="mare.local") for k in pics}
    for k, cid in cids.items():
        piece = piece.replace(f"({k})", f"(cid:{cid[1:-1]})")
    requests = (out / "chart_requests.md").read_text(encoding="utf-8").strip() if (out / "chart_requests.md").is_file() else ""
    tail = f"\n\n----\n\n{CHART_REQUESTS_INTRO}\n\n{requests}" if requests else ""
    body = html_of(intro) + html_of(summary) + "<hr>" + html_of(piece) + (html_of(tail) if tail else "")
    body = body.replace("<img ", '<img style="max-width:100%;height:auto" ')
    page = ('<!doctype html><html><body style="font-family:Georgia,serif;font-size:16px;line-height:1.5;'
            f'max-width:680px;color:#1f2933">{body}</body></html>')
    msg = EmailMessage()
    msg["From"] = to
    msg["To"] = to
    msg["Subject"] = subject
    msg["Date"] = formatdate(localtime=True)
    msg[OWN_HEADER] = f"{ctx.run} draft"
    msg.set_content(intro + "\n\n" + summary + "\n\n----\n\n" + source + tail)
    msg.add_alternative(page, subtype="html")
    html_part = msg.get_payload()[1]
    for k, cid in cids.items():
        html_part.add_related(pics[k].read_bytes(), maintype="image", subtype="png", cid=cid, filename=pics[k].name)
    return msg


def plain_message(to: str, subject: str, body: str, ctx: Run, key: str, reply_to: dict | None = None) -> EmailMessage:
    msg = EmailMessage()
    msg["From"] = to
    msg["To"] = to
    msg["Subject"] = subject if re.match(r"(?i)re:", subject) or reply_to is None else f"Re: {subject}"
    msg["Date"] = formatdate(localtime=True)
    msg[OWN_HEADER] = f"{ctx.run} {key}"
    if reply_to:
        msg["In-Reply-To"] = reply_to["message_id"]
        msg["References"] = " ".join(x for x in (reply_to.get("references"), reply_to["message_id"]) if x)
    msg.set_content(body)
    return msg


def send_once(ctx: Run, key: str, msg: EmailMessage, thread_id: str | None) -> dict:
    """Send a message once: its Message-ID is recorded before it goes, so a run that stopped
    mid-send finds it in Gmail instead of sending it again. Returns its ids and internalDate."""
    sends = ctx.state.setdefault("sends", {})
    rec = sends.get(key) or {}
    if rec.get("id"):
        return rec
    if rec.get("message_id"):
        found = find_sent(rec["message_id"])
        if found:
            say(f"the {key} email had gone out before the routine stopped")
            return _record_sent(ctx, key, found)
    rec = {"message_id": make_msgid(domain="mare.local")}
    msg["Message-ID"] = rec["message_id"]
    sends[key] = rec
    ctx.save()
    folder = ctx.dir / "mail"
    folder.mkdir(parents=True, exist_ok=True)
    name = f"{now_utc():%Y%m%dT%H%M%SZ}-{key}.eml"
    (folder / name).write_bytes(msg.as_bytes())
    r = gws("gmail", "users", "messages", "send", "--params", _params({"userId": "me"}),
            "--json", _params({"threadId": thread_id} if thread_id else {}),
            "--upload", name, "--upload-content-type", "message/rfc822", cwd=folder)
    if not r.get("id"):
        raise RoutineError(f"gmail returned no message id for the {key} email")
    say(f"sent the {key} email")
    return _record_sent(ctx, key, r["id"])


def _record_sent(ctx: Run, key: str, mid: str) -> dict:
    m = get_message(mid)
    rec = {"id": mid, "thread_id": m["threadId"], "message_id": header(m, "Message-ID"),
           "references": header(m, "References"), "internal_date": int(m["internalDate"])}
    ctx.state["sends"][key] = rec
    ctx.state.setdefault("sent_ids", [])
    if mid not in ctx.state["sent_ids"]:
        ctx.state["sent_ids"].append(mid)
    ctx.save()
    return rec


def send_reply(ctx: Run, key: str, body: str) -> dict:
    """A short message in the approval thread, answering the owner's latest reply."""
    email = ctx.state["email"]
    reply_to = ctx.state.get("reply_to") or {"message_id": email["message_id"], "references": email.get("references")}
    msg = plain_message(owner_address(), email["subject"], body, ctx, key, reply_to=reply_to)
    return send_once(ctx, key, msg, thread_id=email["thread_id"])


# ---------------------------------------------------------------- replies

REPLY_ASK = {
    "unclear": ("The routine could not tell from your reply whether to publish the piece. Reply \"approve\", "
                "\"approve\" with the changes you want, or \"reject\".\n"),
    "reject": ("You rejected the piece and also asked for changes. To publish it with those changes, reply "
               "\"approve\" and list them; to close the run, reply \"reject\".\n"),
}


def classify(ctx: Run, text: str, n: int) -> dict:
    """The owner's replies classified in a short session with no tools, the text in the prompt."""
    prompt = fill_brief((STAGES / "reply.md").read_text(encoding="utf-8"), {"reply": text})
    problems: list[str] = []
    for attempt in (1, 2):
        entry = session(ctx, f"reply{n}-{attempt}", prompt, tools="", schema=DECISION_SCHEMA,
                        hours=REPLY_MINUTES / 60)
        problems = session_problems(entry)
        if not problems:
            d = entry["result"].get("structured_output")
            problems = decision_problems(d)
            if not problems:
                return d
    raise RoutineError("the reply classifier failed twice: " + "; ".join(problems))


def handle_replies(ctx: Run) -> bool:
    """Read the run's thread and act on the owner's new replies. False when what followed
    stopped with an alert."""
    email = ctx.state["email"]
    thread = gws("gmail", "users", "threads", "get", "--params",
                 _params({"userId": "me", "id": email["thread_id"], "format": "full"}))
    exclude = set(ctx.state.get("sent_ids", [])) | set(ctx.state.get("handled_ids", []))
    new = owner_replies(thread, int(email["internal_date"]), exclude)
    if not new:
        return True
    texts =[{"id": m["id"], "date": datetime.fromtimestamp(int(m["internalDate"]) / 1000, LISBON)
              .strftime("%Y-%m-%d %H:%M"), "text": reply_text(message_text(m))} for m in new]
    owner_texts = (ctx.state.get("owner_texts") or []) + texts
    combined = "\n\n".join(f"Reply of {t['date']}:\n{t['text'] or '(no new text)'}" for t in owner_texts)
    n = len(ctx.state.get("decisions", [])) + 1
    say(f"run {ctx.run}: {len(new)} new repl{'y' if len(new) == 1 else 'ies'} from the owner")
    ensure_credentials()
    try:
        raw = classify(ctx, combined, n)
    except RoutineError as e:
        # Not retried every half hour: each try is two sessions.
        ctx.state["status"] = "needs_attention"
        ctx.save()
        alert(f"analysis run {ctx.run}: the owner's reply could not be classified",
              f"Maré's weekly analysis, run {ctx.run}: {e}. The session logs are in {ctx.logs}.\n\nTo read the "
              f"thread again once fixed:\n  cd ~/Dropbox/Other/mare && uv run python -m mare.analysis_routine "
              f"resume {ctx.run}\nthen wait for check-replies.\n")
        return False
    decision, changes = normalise_decision(raw)
    latest = new[-1]
    ctx.state["handled_ids"] = sorted(set(ctx.state.get("handled_ids", [])) | {m["id"] for m in new})
    ctx.state["owner_texts"] = owner_texts
    ctx.state["reply_to"] = {"message_id": header(latest, "Message-ID"), "references": header(latest, "References")}
    ctx.state.setdefault("decisions", []).append({"at": now_utc().isoformat(timespec="seconds"), "raw": raw,
                                                  "decision": decision})
    ctx.save()
    say(f"run {ctx.run}: the owner's reply reads as {decision}")
    asked = ctx.state.get("asked", False)
    if decision in APPROVALS or (decision == "reject" and (not changes or asked)):
        ctx.state.update(decision=decision, changes=changes)
        ctx.save()
        return drive(ctx)
    if not asked:
        send_reply(ctx, f"ask{n}", REPLY_ASK["reject" if decision == "reject" else "unclear"])
        ctx.state["asked"] = True
        ctx.save()
        return True
    else:
        ctx.state["status"] = "needs_attention"
        ctx.save()
        alert(f"analysis run {ctx.run}: the owner's reply could not be read",
              f"Maré's weekly analysis, run {ctx.run}: after one question in the approval thread, the owner's reply "
              "still did not say whether to publish the piece, so the routine stopped asking.\n\n"
              f"The decisions as read are in {ctx.dir / 'state.json'}. To have the thread read again (after the "
              f"owner replies once more):\n  cd ~/Dropbox/Other/mare && uv run python -m mare.analysis_routine "
              f"resume {ctx.run}\nOr the owner handles the piece in an attended session.\n")
        return False


# ---------------------------------------------------------------- commands

def new_run_id(day: str, dry: bool) -> str:
    base = f"{day}-dry" if dry else day
    run, n = base, 1
    while (RUNS / run).exists() or wsl("/usr/bin/test", "-e", f"{WORK}/{run}").returncode == 0:
        n += 1
        run = f"{base}-{n}"
    return run


def cmd_start(dry: bool) -> int:
    day = datetime.now(LISBON).date().isoformat()
    run = new_run_id(day, dry)
    ctx = Run(run, {"run": run, "date": day, "status": "running", "step": None, "done": [], "dry": dry,
                    "created": now_utc().isoformat(timespec="seconds")})
    ctx.dir.mkdir(parents=True)
    ctx.save()
    say(f"run {run}" + (" (dry: stops before stage 1)" if dry else ""))
    with run_lock(ctx.dir):
        return 0 if drive(ctx, stop_after="prepare" if dry else None) else 1


def cmd_resume(run: str) -> int:
    ctx = Run.load(run)
    with run_lock(ctx.dir):
        ctx = Run.load(run)
        step = resume_point(ctx.state)
        if step is None:
            if ctx.state.get("status") == "needs_attention" and settled_status(ctx.state) == "awaiting_approval":
                ctx.state["status"] = "awaiting_approval"
                ctx.save()
                say(f"run {run} awaits the owner's reply again: check-replies will read the thread")
                return 0
            say(f"run {run} is {ctx.state['status']}: nothing to resume")
            return 0
        if ctx.state.get("dry") and step != "prepare":
            say(f"run {run} was a dry run: start a real one")
            return 1
        say(f"resuming run {run} at {STEP_NAMES[step]}")
        if step != "prepare":
            ensure_credentials()
        return 0 if drive(ctx) else 1


def cmd_check_replies() -> int:
    token_warning()
    failed = 0
    for p in sorted(RUNS.glob("*/state.json")) if RUNS.exists() else []:
        run = p.parent.name
        if json.loads(p.read_text(encoding="utf-8")).get("status") != "awaiting_approval":
            continue
        try:
            with run_lock(p.parent):
                ctx = Run.load(run)
                if ctx.state.get("status") != "awaiting_approval":
                    continue
                try:
                    if not handle_replies(ctx):
                        failed += 1
                except Exception as e:  # noqa: BLE001 -- reported, alerted once, and the exit is non-zero
                    traceback.print_exc()
                    failed += 1
                    msg = f"{type(e).__name__}: {str(e).strip()[:300]}"
                    if ctx.state.get("reply_error") != msg:   # one alert per distinct problem, not one per half hour
                        ctx.state["reply_error"] = msg
                        ctx.save()
                        alert(f"analysis run {run}: reading the owner's reply failed",
                              f"Maré's weekly analysis, run {run}: check-replies failed: {msg}\n\nIt runs again every "
                              f"30 minutes. Logs: {ctx.logs}\n")
                else:
                    if ctx.state.pop("reply_error", None):
                        ctx.save()
        except Busy:
            say(f"run {run} is busy in another process")
    return 1 if failed else 0


def cmd_status() -> int:
    rows = []
    for p in sorted(RUNS.glob("*/state.json")) if RUNS.exists() else []:
        s = json.loads(p.read_text(encoding="utf-8"))
        nxt = resume_point(s)
        rows.append((s["run"], s.get("status", "?"), nxt or "-", (s.get("updated") or "")[:16].replace("T", " "),
                     s.get("title") or ""))
    if not rows:
        print(f"no runs in {RUNS}")
    for r in rows:
        print(f"{r[0]:16} {r[1]:18} next: {r[2]:12} {r[3]:16} {r[4]}")
    expiry = token_expiry()
    if expiry:
        print(f"sign-in token: first written {_token_record()['first_written'][:10]}, runs out about {expiry:%Y-%m-%d}")
    else:
        print("sign-in token: not yet seen by the routine")
    return 0


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="command", required=True)
    s = sub.add_parser("start", help="the weekly run")
    s.add_argument("--dry", action="store_true", help="prepare the run folder and the sign-in, then stop before stage 1")
    r = sub.add_parser("resume", help="continue a run from its first step not done")
    r.add_argument("run")
    sub.add_parser("check-replies", help="read the owner's replies to the approval emails and act on them")
    sub.add_parser("status", help="list the runs and their state")
    a = ap.parse_args()
    try:
        if a.command == "start":
            code = cmd_start(a.dry)
        elif a.command == "resume":
            code = cmd_resume(a.run)
        elif a.command == "check-replies":
            code = cmd_check_replies()
        else:
            code = cmd_status()
    except Busy as e:
        say(str(e))
        code = 1
    sys.exit(code)


if __name__ == "__main__":
    main()
