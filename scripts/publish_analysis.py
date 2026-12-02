"""Publish an approved weekly analysis to the data branch, where the site's build reads it.

    uv run python scripts/publish_analysis.py <piece folder> --slug SLUG --date YYYY-MM-DD
        --title-pt TITLE --title-en TITLE --dek-pt DEK --dek-en DEK [--data DIR] [--replace] [--commit]
        [--checked-in-sandbox]

The piece folder is the analysis's working folder (analysis/method.md), which must
hold piece.md, piece.en.md, the charts they show, check_piece.py and
check_piece_en.py. A chart is a scene, charts/<name>.json, shown by both pieces
(analysis/charts/README.md), or an image the owner approved as an exception,
charts/<file>.png in Portuguese and charts/en/<file>.png in English. The script

1. runs check_piece.py and check_piece_en.py in the folder, with Python in
   isolated mode, and refuses to publish if either fails. With
   --checked-in-sandbox, which the weekly routine (mare/analysis_routine.py)
   alone uses, it runs neither and does not require them: the routine ran both
   in the sealed environment, since the scripts were written by agents and the
   owner's machine never runs them, and its folder holds only the pieces,
   charts and meta.json it copied out;
2. checks both pieces against the site's rules (site/src/lib/analyses.ts), with
   regular expressions standing in for the build's Markdown parser and so
   stricter than it wherever the two could differ, since a piece the build
   rejects stops the whole site updating: a "# " title line first, equal to the
   title given, and no other top-level heading; no raw HTML; every link https;
   every image one of the folder's charts, the two pieces showing the same
   charts in the same order; a scene alone in its paragraph and accepted by the
   format's rules (analysis/charts/mare_charts/schema.py, which mirrors the
   site's); no task-list boxes;
3. copies piece.md (as piece.pt.md), piece.en.md and the charts the pieces show,
   and nothing else, into <data>/analyses/<slug>/, writes meta.json there, and
   prints what it wrote. data/, archive/, the scripts and the research copies
   stay in the folder.

The data folder defaults to ~/.local/share/mare/data, the checkout of the data
branch. With --commit the script pulls it (git pull --rebase) before writing,
then commits analyses/<slug>/ alone, pulls again, pushes and starts the site's
workflow, so the piece appears within minutes. Without --commit it touches no git state, so a scratch
copy of the data branch can be given with --data to try a piece. An existing
analyses/<slug>/ is replaced only with --replace.
"""

import argparse
import json
import re
import shutil
import subprocess
import sys
from datetime import date, datetime
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "analysis" / "charts"))
from mare_charts.schema import SceneError, validate  # the repository's own library

OUT = Path.home() / ".local" / "share" / "mare"
REPO = "fqueiro/mare"
LISBON = ZoneInfo("Europe/Lisbon")
LANGS = ("pt", "en")
SOURCE = {"pt": "piece.md", "en": "piece.en.md"}
CHECK = {"pt": "check_piece.py", "en": "check_piece_en.py"}
PREFIX = {"pt": "charts/", "en": "charts/en/"}

# The same patterns as site/src/lib/analyses.ts.
SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
CHART = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*\.png")
SCENE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*\.json")
ALONE = re.compile(r"[ \t]*!\[[^\]\n]*\]\(\s*charts/[A-Za-z0-9_-]+\.json\s*\)[ \t]*")
# Characters XML does not allow: the site's feeds would refuse a title or dek holding one.
NOT_XML = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff￾￿]")

# Anything CommonMark could read as raw HTML: a tag, a closing tag, a comment,
# a processing instruction, a declaration or CDATA. It also matches inside code
# spans, which the build would allow; stricter is the safe side.
HTML = re.compile(r"<(?:[A-Za-z][A-Za-z0-9-]*(?=[\s/>]|$)|/[A-Za-z]|!--|\?|![A-Za-z\[])")
# The start of a line with any block-quote and list markers before its content,
# since a heading, a task box or a link definition can sit inside either.
LEAD = r"^(?:[ \t]*(?:>|[-*+]|\d+[.)]))*[ \t]*"
DESTINATION = re.compile(r"\]\(\s*(<[^>\n]*>|[^\s)]+)")       # every inline link or image target
DEFINITION = re.compile(LEAD + r"\[[^\]\n]+\]:[ \t]*\n?[ \t]*(<[^>\n]*>|\S+)", re.MULTILINE)   # [label]: target
AUTOLINK = re.compile(r"<([A-Za-z][A-Za-z0-9+.-]{1,31}:[^\s<>]*)>")
# GFM turns these into links in plain text: http:// and www. become http links,
# an e-mail address a mailto: link.
BARE = [
    (re.compile(r"http://", re.IGNORECASE), "an http:// address"),
    (re.compile(r"(?<![/\w.@-])www\.", re.IGNORECASE), 'a bare "www." address, which becomes an http link'),
    (re.compile(r"[A-Za-z0-9._+-]+@[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)+"),
     "an e-mail address, which becomes a mailto: link"),
    (re.compile(r"\b(?:mailto|xmpp):", re.IGNORECASE), "a mailto: or xmpp: address"),
]
TASK = re.compile(r"(?:^|[\s>])(?:[-*+]|\d+[.)])[ \t]+\[[ xX]\](?=\s|$)", re.MULTILINE)
TITLE = re.compile(r" {0,3}# +(.*?)(?: +#+)? *")
H1 = re.compile(LEAD + r"#(?:[ \t]|$)", re.MULTILINE)
SETEXT_H1 = re.compile(LEAD + r"=+[ \t]*$", re.MULTILINE)


def line_of(text: str, pos: int) -> int:
    return text.count("\n", 0, pos) + 1


def is_image(text: str, close: int) -> bool:
    """Whether the "](" at `close` ends an image: its matching "[" follows a "!"."""
    depth = 0
    i = close
    while i >= 0:
        c = text[i]
        escaped = i > 0 and text[i - 1] == "\\"
        if c == "]" and not escaped:
            depth += 1
        elif c == "[" and not escaped:
            depth -= 1
            if depth == 0:
                return i > 0 and text[i - 1] == "!"
        i -= 1
    return False


def https(url: str) -> bool:
    u = urlsplit(url)
    return u.scheme.lower() == "https" and bool(u.netloc)


def check_piece(text: str, lang: str, title: str, folder: Path) -> tuple[list[str], list[str]]:
    """Problems with one piece, and the charts it shows in order."""
    name = SOURCE[lang]
    problems: list[str] = []
    text = text.replace("\r\n", "\n")
    lines = text.split("\n")
    first = next((i for i, x in enumerate(lines) if x.strip()), None)
    m = TITLE.fullmatch(lines[first]) if first is not None else None
    if not m:
        problems.append(f'{name}: must begin with a "# " title line')
    elif m.group(1).strip() != title:
        problems.append(f"{name}: the title line {m.group(1).strip()!r} differs from the title given, {title!r}")
    rest_at = len("\n".join(lines[: first + 1])) if first is not None else 0
    for h in H1.finditer(text, rest_at):
        problems.append(f'{name}, line {line_of(text, h.start())}: a second "# " heading; the title line is the only one')
    for h in SETEXT_H1.finditer(text):
        problems.append(f'{name}, line {line_of(text, h.start())}: an "===" underline, which makes a top-level heading')
    for h in HTML.finditer(text):
        problems.append(f"{name}, line {line_of(text, h.start())}: raw HTML: {text[h.start():h.start() + 40]!r}")
    for t in TASK.finditer(text):
        problems.append(f"{name}, line {line_of(text, t.start())}: a task-list box, which the site does not render")
    for pattern, what in BARE:
        for b in pattern.finditer(text):
            problems.append(f"{name}, line {line_of(text, b.start())}: {what}: {text[b.start():b.start() + 40]!r}")
    for a in AUTOLINK.finditer(text):
        if not https(a.group(1)):
            problems.append(f"{name}, line {line_of(text, a.start())}: a link that is not https: {a.group(1)!r}")
    for d in DEFINITION.finditer(text):
        target = d.group(1).strip("<>")
        if not https(target):
            problems.append(f"{name}, line {line_of(text, d.start())}: a link that is not https: {target!r}")
    charts: list[str] = []
    for d in DESTINATION.finditer(text):
        target = d.group(1).strip("<>")
        where = f"{name}, line {line_of(text, d.start())}"
        if not is_image(text, d.start()):
            if not https(target):
                problems.append(f"{where}: a link that is not https: {target!r}")
            continue
        if target.endswith(".json"):
            problems += scene_problems(text, d.start(), target, where, folder, charts)
            continue
        file = target[len(PREFIX[lang]):]
        if not target.startswith(PREFIX[lang]) or not CHART.fullmatch(file):
            problems.append(f"{where}: an image must be charts/<name>.json or {PREFIX[lang]}<file>.png, not {target!r}")
        elif not (folder / PREFIX[lang] / file).is_file():
            problems.append(f"{where}: {target} is missing from the folder")
        elif not png(folder / PREFIX[lang] / file):
            problems.append(f"{where}: {target} is not a PNG file")
        elif file in charts:
            problems.append(f"{where}: {target} is shown twice")
        else:
            charts.append(file)
    return problems, charts


def scene_problems(text: str, at: int, target: str, where: str, folder: Path, charts: list[str]) -> list[str]:
    """A scene chart: charts/<name>.json, alone in its paragraph, present, accepted by the format's rules."""
    file = target[len("charts/"):]
    if not target.startswith("charts/") or not SCENE.fullmatch(file):
        return [f"{where}: a native chart must be charts/<name>.json, not {target!r}"]
    lines = text.split("\n")
    n = line_of(text, at) - 1
    if not ALONE.fullmatch(lines[n]) or (n > 0 and lines[n - 1].strip()) or (n + 1 < len(lines) and lines[n + 1].strip()):
        return [f"{where}: {target} must stand alone in its paragraph, with blank lines around it"]
    path = folder / "charts" / file
    if not path.is_file():
        return [f"{where}: {target} is missing from the folder"]
    if file in charts:
        return [f"{where}: {target} is shown twice"]
    try:
        validate(json.loads(path.read_text(encoding="utf-8")), target)
    except (json.JSONDecodeError, SceneError) as e:
        return [f"{where}: the site would reject {target}: {e}"]
    charts.append(file)
    return []


def png(path: Path) -> bool:
    head = path.read_bytes()[:16]
    return head[:8] == b"\x89PNG\r\n\x1a\n" and head[12:16] == b"IHDR"


def text_field(value: str, what: str) -> list[str]:
    if not value.strip():
        return [f"{what} is empty"]
    if NOT_XML.search(value):
        return [f"{what} holds a control character"]
    return []


def git(data: Path, *args: str) -> str:
    r = subprocess.run(["git", "-C", str(data), *args], capture_output=True, text=True, encoding="utf-8",
                       check=False)
    if r.returncode:
        raise RuntimeError(f"git {' '.join(args)} failed: {r.stderr.strip()}")
    return r.stdout


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder", type=Path, help="the analysis's working folder")
    ap.add_argument("--slug", required=True, help="the piece's address: lower-case letters, digits and hyphens")
    ap.add_argument("--date", required=True, help="the publication date, YYYY-MM-DD")
    for lang in LANGS:
        ap.add_argument(f"--title-{lang}", required=True, help=f"the title, as in {SOURCE[lang]}'s first line")
        ap.add_argument(f"--dek-{lang}", required=True, help="one or two sentences for the archive and the front page")
    ap.add_argument("--data", type=Path, default=OUT / "data", help="the data branch's folder (default %(default)s)")
    ap.add_argument("--replace", action="store_true", help="replace an analysis already published under this slug")
    ap.add_argument("--commit", action="store_true", help="pull first, then commit and push the data branch")
    ap.add_argument("--checked-in-sandbox", action="store_true",
                    help="for the weekly routine only: the piece checks ran in the sealed environment, so neither "
                         "is run nor required here")
    a = ap.parse_args()
    folder = a.folder.resolve()
    title = {lang: getattr(a, f"title_{lang}").strip() for lang in LANGS}
    dek = {lang: getattr(a, f"dek_{lang}").strip() for lang in LANGS}

    problems: list[str] = []
    if not SLUG.fullmatch(a.slug):
        problems.append(f"slug {a.slug!r} must be lower-case letters, digits and hyphens")
    try:
        day = date.fromisoformat(a.date)
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", a.date):
            raise ValueError
        if day > datetime.now(LISBON).date():
            problems.append(f"date {a.date} is later than today in Lisbon")
    except ValueError:
        problems.append(f"date {a.date!r} is not a calendar date YYYY-MM-DD")
    for lang in LANGS:
        problems += text_field(title[lang], f"--title-{lang}") + text_field(dek[lang], f"--dek-{lang}")
    for need in [*SOURCE.values(), *([] if a.checked_in_sandbox else CHECK.values())]:
        if not (folder / need).is_file():
            problems.append(f"{folder / need} is missing")
    if not (a.data / "status.json").is_file():
        problems.append(f"{a.data} has no status.json: it is not the data branch's folder")
    if problems:
        sys.exit("refused:\n" + "\n".join(f"- {p}" for p in problems))

    # 1. The piece's own checks: every number traced to figures.json, spelling and voice.
    for lang in LANGS:
        if a.checked_in_sandbox:
            print(f"{CHECK[lang]}: run in the sealed environment by the weekly routine")
            continue
        r = subprocess.run([sys.executable, "-I", "-X", "utf8", CHECK[lang]], cwd=folder,
                           capture_output=True, text=True, encoding="utf-8", check=False)
        out = (r.stdout + r.stderr).strip()
        print(f"{CHECK[lang]}: {out.splitlines()[-1] if out else '(no output)'}")
        if r.returncode:
            problems.append(f"{CHECK[lang]} failed (exit {r.returncode}):\n{out}")
    # 2. The site's rules.
    charts: dict[str, list[str]] = {}
    for lang in LANGS:
        text = (folder / SOURCE[lang]).read_text(encoding="utf-8")
        p, charts[lang] = check_piece(text, lang, title[lang], folder)
        problems += p
    if charts["pt"] != charts["en"]:
        problems.append(f"the pieces show different charts: {charts['pt']} in Portuguese, {charts['en']} in English")
    if problems:
        sys.exit("refused:\n" + "\n".join(f"- {p}" for p in problems))

    # 3. Copy.
    if a.commit:
        if not (a.data / ".git").exists():
            sys.exit(f"{a.data} is not a git checkout of the data branch")
        git(a.data, "pull", "-q", "--rebase")
    dest = a.data / "analyses" / a.slug
    # When it was first published, which orders two pieces of one day on the site: a
    # republication keeps the original time, so correcting a piece does not move it.
    published = datetime.now(LISBON).isoformat(timespec="seconds")
    if dest.exists():
        if not a.replace:
            sys.exit(f"refused: {dest} exists; give --replace to publish over it")
        old = dest / "meta.json"
        if old.is_file():
            published = json.loads(old.read_text(encoding="utf-8")).get("published") or published
        shutil.rmtree(dest)
    written = []
    for lang in LANGS:
        target = dest / f"piece.{lang}.md"
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(folder / SOURCE[lang], target)
        written.append(target)
        for c in charts[lang]:
            # A scene holds both languages: copied once, from charts/.
            sub = "charts/" if SCENE.fullmatch(c) else PREFIX[lang]
            target = dest / sub / c
            if target.exists():
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(folder / sub / c, target)
            written.append(target)
    meta = {"slug": a.slug, "date": a.date, "published": published, "title": title, "dek": dek, "charts": charts["pt"]}
    target = dest / "meta.json"
    target.write_text(json.dumps(meta, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    written.append(target)
    print(f"wrote {dest}:")
    for w in written:
        print(f"  {w.relative_to(dest).as_posix():40} {w.stat().st_size:>9,} bytes")
    print(json.dumps(meta, ensure_ascii=False, indent=1))

    if a.commit:
        rel = f"analyses/{a.slug}"
        git(a.data, "add", "-A", "--", rel)
        if not git(a.data, "status", "--porcelain", "--", rel).strip():
            print(f"{rel} on the data branch already holds this piece: nothing to commit")
            return
        git(a.data, "commit", "-q", "-m", f"Analysis {a.slug}", "--", rel)
        git(a.data, "pull", "-q", "--rebase")
        git(a.data, "push", "-q")
        print(f"committed and pushed {rel} on the data branch")
        # Rebuild the site now rather than at the next scheduled run, as mare/briefing.py does.
        r = subprocess.run(["gh", "workflow", "run", "update.yml", "-R", REPO], capture_output=True, text=True,
                           check=False)
        if r.returncode:
            sys.exit(f"pushed, but the site's workflow did not start: {r.stderr.strip()}")
        print("started the site's workflow")


if __name__ == "__main__":
    main()
