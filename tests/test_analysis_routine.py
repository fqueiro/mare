"""Tests of the weekly analysis routine's pure parts (mare/analysis_routine.py).

    uv run --with pytest python -m pytest tests

Nothing here touches the WSL distribution, Gmail or the network.
"""

import base64
import json
import re
from pathlib import Path

import pytest

from mare import analysis_routine as ar

PNG = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" + b"\x00" * 40


# ---------------------------------------------------------------- briefs

def test_fill_brief_fills_names_and_leaves_json_braces():
    t = 'Work in {folder}; today is {date}. Each entry is {"value", "pt", "en"}.'
    out = ar.fill_brief(t, {"folder": "/work/r/piece", "date": "2026-12-07"})
    assert out == 'Work in /work/r/piece; today is 2026-12-07. Each entry is {"value", "pt", "en"}.'


def test_fill_brief_does_not_expand_a_value():
    out = ar.fill_brief("Topic: {topic}", {"topic": "the {folder} text, as written"})
    assert out == "Topic: the {folder} text, as written"


def test_fill_brief_refuses_a_placeholder_without_value():
    with pytest.raises(ar.RoutineError, match="searches"):
        ar.fill_brief("at most {searches} searches in {folder}", {"folder": "x"})


def test_every_stage_brief_fills_with_the_routine_values():
    """The briefs as committed use only the placeholders the routine fills."""
    base = {"folder": "f", "data": "d", "context": "c", "python": "p", "date": "2026-12-07"}
    for name in ["1_issue.md", "3_analysis.md", "4_referee.md", "5_revision.md", "6_writer.md", "7_final.md"]:
        ar.fill_brief((ar.STAGES / name).read_text(encoding="utf-8"), base)
    ar.fill_brief((ar.STAGES / "2_lookup.md").read_text(encoding="utf-8"),
                  {**base, "topic": "t", "slug": "s", "searches": "5"})
    a, b = ar.split_stage8((ar.STAGES / "8_after_approval.md").read_text(encoding="utf-8"))
    for part in (a, b):
        ar.fill_brief(part, base)
    reply = ar.fill_brief((ar.STAGES / "reply.md").read_text(encoding="utf-8"), {"reply": "Aprovado."})
    assert "Aprovado." in reply


def test_split_stage8():
    text = "# Stage 8\n\n## 8a. The editor\nedit\n\n## 8b. The translator\ntranslate\n"
    a, b = ar.split_stage8(text)
    assert a.startswith("# Stage 8") and "edit" in a and "translate" not in a
    assert b.startswith("# Stage 8") and "translate" in b and "edit\n" not in b
    with pytest.raises(ar.RoutineError):
        ar.split_stage8("# Stage 8\n\n## 8b. only\n")


def test_brief_header_names_the_run_folder():
    h = ar.brief_header("2026-12-07")
    assert "/work/2026-12-07/principles.md" in h and "/work/2026-12-07/stages/" in h


# ---------------------------------------------------------------- context

GUIDE = """# About me

- someone

# Writing style

- Plain language.

## A subsection

- kept with its section

# Documents

```
# not a heading, inside a fence
```

# Code

- Crash loudly.
"""


def test_extract_sections_in_the_order_named():
    out = ar.extract_sections(GUIDE, ["Code", "Writing style"])
    assert out.startswith("# Code\n\n- Crash loudly.")
    assert "# Writing style\n\n- Plain language.\n\n## A subsection\n\n- kept with its section" in out
    assert "About me" not in out and "Documents" not in out


def test_extract_sections_ignores_headings_in_fences():
    out = ar.extract_sections(GUIDE, ["Documents"])
    assert "# not a heading, inside a fence" in out
    with pytest.raises(ar.RoutineError):
        ar.extract_sections(GUIDE, ["not a heading, inside a fence"])


def test_extract_sections_missing_or_repeated():
    with pytest.raises(ar.RoutineError, match="Missing one"):
        ar.extract_sections(GUIDE, ["Code", "Missing one"])
    with pytest.raises(ar.RoutineError, match="twice"):
        ar.extract_sections(GUIDE + "\n# Code\n\nagain\n", ["Code"])


def test_context_files_stop_on_a_missing_file(tmp_path):
    guide = tmp_path / "guide.md"
    guide.write_text(GUIDE, encoding="utf-8")
    note = tmp_path / "note.md"
    note.write_text("a note", encoding="utf-8")
    conf = tmp_path / "context.toml"
    conf.write_text(f'[rules]\nsource = "{guide.as_posix()}"\nsections = ["Code"]\ndest = "rules.md"\n'
                    f'[[notes]]\nsource = "{note.as_posix()}"\n', encoding="utf-8")
    files = ar.context_files(conf)
    assert files["context/rules.md"].decode().startswith("# Code")
    assert files["context/notes/note.md"] == b"a note"
    conf.write_text(conf.read_text(encoding="utf-8") + f'[[packages]]\nsource = "{(tmp_path / "gone.md").as_posix()}"\n',
                    encoding="utf-8")
    with pytest.raises(ar.RoutineError, match="gone.md is missing"):
        ar.context_files(conf)


def test_make_tar_holds_every_folder(tmp_path):
    import io
    import tarfile
    data = ar.make_tar({"context/notes/a.md": b"a", "inputs/series/x.json": b"{}", "method.md": b"m"})
    with tarfile.open(fileobj=io.BytesIO(data)) as t:
        names = set(t.getnames())
    assert {"context", "context/notes", "inputs", "inputs/series", "context/notes/a.md", "method.md"} <= names


# ---------------------------------------------------------------- what stages hand over

def test_stage1_lookups():
    good = [{"slug": "proposta", "topic": "the proposal's text", "searches": 8},
            {"slug": "custos-2030", "topic": "the official costing", "searches": 6}]
    problems, no_issue, lookups = ar.stage1_outcome({"issue.md": b"# issue", "lookups.json": json.dumps(good).encode(),
                                                     "no_issue.md": None})
    assert problems == [] and not no_issue and [x["slug"] for x in lookups] == ["proposta", "custos-2030"]


def test_stage1_no_issue_and_ambiguity():
    assert ar.stage1_outcome({"issue.md": None, "lookups.json": None, "no_issue.md": b"nothing clears the bar"}) \
        == ([], True, [])
    problems, _, _ = ar.stage1_outcome({"issue.md": b"x", "lookups.json": b"[]", "no_issue.md": b"y"})
    assert problems and "one or the other" in problems[0]
    problems, _, _ = ar.stage1_outcome({"issue.md": b"x", "lookups.json": None, "no_issue.md": None})
    assert problems == ["lookups.json is missing"]


@pytest.mark.parametrize("raw, fragment", [
    ([{"slug": "a", "topic": "t", "searches": 3}], "two to four"),
    ([{"slug": "A b", "topic": "t", "searches": 3}, {"slug": "b", "topic": "t", "searches": 3}], "lower-case"),
    ([{"slug": "a", "topic": "t", "searches": 3}, {"slug": "a", "topic": "t", "searches": 3}], "used twice"),
    ([{"slug": "a", "topic": "t", "searches": True}, {"slug": "b", "topic": "t", "searches": 3}], "whole number"),
    ([{"slug": "a", "topic": "t", "searches": 90}, {"slug": "b", "topic": "t", "searches": 3}], "whole number"),
    ([{"slug": "a", "topic": " ", "searches": 3}, {"slug": "b", "topic": "t", "searches": 3}], "topic must be"),
    ([{"slug": "../x", "topic": "t", "searches": 3}, {"slug": "b", "topic": "t", "searches": 3}], "lower-case"),
])
def test_lookups_rejected(raw, fragment):
    lookups, problems = ar.lookups_parse(raw)
    assert lookups == [] and any(fragment in p for p in problems)


def test_stage1_lookups_json_that_does_not_parse():
    problems, _, _ = ar.stage1_outcome({"issue.md": b"x", "lookups.json": b"[{", "no_issue.md": None})
    assert "does not parse" in problems[0]


def test_figures_problems():
    assert ar.figures_problems(json.dumps({"custo": {"value": 1.5, "pt": "1,5", "en": "1.5"}}).encode()) == []
    assert ar.figures_problems(b"{}")
    assert "lack" in ar.figures_problems(json.dumps({"custo": {"value": 1.5}}).encode())[0]


def test_piece_title():
    assert ar.piece_title(b"\n# Pode a reforma esperar?\n\nTexto.") == "Pode a reforma esperar?"
    assert ar.piece_title("Texto sem titulo\n# depois") is None


META = {"slug": "2026-12-07-idade-da-reforma", "title_pt": "Pode a reforma esperar?",
        "dek_pt": "Uma frase que responde."}


def test_meta_problems():
    assert ar.meta_problems(META, "2026-12-07", "Pode a reforma esperar?") == []
    assert any("begin with the run's date" in p for p in ar.meta_problems(META, "2026-12-14", "Pode a reforma esperar?"))
    assert any("title_pt differs" in p for p in ar.meta_problems(META, "2026-12-07", "Outro titulo"))
    assert any("slug must be" in p for p in ar.meta_problems({**META, "slug": "idade-da-reforma"}, "2026-12-07", "Pode a reforma esperar?"))
    assert any("slug changed" in p for p in ar.meta_problems(META, "2026-12-07", "Pode a reforma esperar?",
                                                              slug="2026-12-07-outra"))
    assert ar.meta_problems(META, "2026-12-07", "Pode a reforma esperar?", english=True) == ["meta.json lacks dek_en"]
    assert any("control character" in p for p in ar.meta_problems({**META, "dek_pt": "a\x07b"}, "2026-12-07",
                                                                    "Pode a reforma esperar?"))


def test_stage7_outcome():
    files = {"summary.md": b"The answer.", "final_fixes.md": None, "meta.json": json.dumps(META).encode(),
             "piece.md": b"# Pode a reforma esperar?\n\nTexto."}
    assert ar.stage7_outcome(files, "2026-12-07") == ([], "summary", META)
    fixes = {"summary.md": None, "final_fixes.md": b"Change paragraph 2.", "meta.json": None, "piece.md": b"# T"}
    assert ar.stage7_outcome(fixes, "2026-12-07")[:2] == ([], "fixes")
    both = {**files, "final_fixes.md": b"x"}
    assert "one or the other" in ar.stage7_outcome(both, "2026-12-07")[0][0]


def test_decisions():
    assert ar.decision_problems({"decision": "approve", "changes": [], "note": ""}) == []
    assert ar.decision_problems({"decision": "maybe", "changes": [], "note": ""})
    assert ar.decision_problems(None)
    assert ar.normalise_decision({"decision": "approve", "changes": ["Corte o 3.º parágrafo"]}) == \
        ("approve_with_changes", ["Corte o 3.º parágrafo"])
    assert ar.normalise_decision({"decision": "approve_with_changes", "changes": [" "]}) == ("unclear", [])
    assert ar.normalise_decision({"decision": "reject", "changes": []}) == ("reject", [])


# ---------------------------------------------------------------- the rules a draft meets

def draft(tmp_path: Path, piece: str, summary: str = "**The answer.** It holds.\n", meta=None) -> Path:
    out = tmp_path / "out"
    (out / "charts").mkdir(parents=True)
    (out / "charts" / "1_custo.png").write_bytes(PNG)
    (out / "piece.md").write_text(piece, encoding="utf-8")
    (out / "summary.md").write_text(summary, encoding="utf-8")
    (out / "meta.json").write_text(json.dumps(meta or META), encoding="utf-8")
    return out


GOOD_PIECE = ("# Pode a reforma esperar?\n\nO texto, com um [relatório](https://www.example.org/r.pdf).\n\n"
              "![Gráfico 1](charts/1_custo.png)\n")


def test_draft_problems_clean(tmp_path):
    assert ar.draft_problems(draft(tmp_path, GOOD_PIECE), "2026-12-07") == []


@pytest.mark.parametrize("piece, fragment", [
    (GOOD_PIECE + '\n<img src="https://x.org/t.gif">\n', "raw HTML"),
    (GOOD_PIECE + "\nVer [aqui](http://example.org/x).\n", "not https"),
    (GOOD_PIECE + "\nVer www.example.org.\n", "www."),
    (GOOD_PIECE + "\n![Gráfico 2](charts/2_falta.png)\n", "missing"),
    (GOOD_PIECE.replace("# Pode a reforma esperar?", "# Outro título"), "title"),
])
def test_draft_problems_piece(tmp_path, piece, fragment):
    problems = ar.draft_problems(draft(tmp_path, piece), "2026-12-07")
    assert any(fragment in p for p in problems), problems


@pytest.mark.parametrize("summary, fragment", [
    ("The answer. <b>bold</b>\n", "raw HTML"),
    ("See ![x](https://example.org/x.png)\n", "an image"),
    ("See [x](http://example.org)\n", "not https"),
    ("See [x](javascript:alert(1))\n", "not https"),
])
def test_draft_problems_summary(tmp_path, summary, fragment):
    problems = ar.draft_problems(draft(tmp_path, GOOD_PIECE, summary=summary), "2026-12-07")
    assert any(p.startswith("summary.md") and fragment in p for p in problems), problems


def test_publication_problems(tmp_path):
    out = draft(tmp_path, GOOD_PIECE, meta={**META, "dek_en": "One sentence that answers."})
    (out / "charts" / "en").mkdir()
    (out / "charts" / "en" / "1_custo.png").write_bytes(PNG)
    en = "# Can retirement wait?\n\nThe text.\n\n![Chart 1](charts/en/1_custo.png)\n"
    (out / "piece.en.md").write_text(en, encoding="utf-8")
    problems, _, title_en = ar.publication_problems(out, "2026-12-07", META["slug"])
    assert problems == [] and title_en == "Can retirement wait?"
    (out / "piece.en.md").write_text(en.replace("![Chart 1](charts/en/1_custo.png)\n", ""), encoding="utf-8")
    problems, _, _ = ar.publication_problems(out, "2026-12-07", META["slug"])
    assert "the pieces show different charts" in problems


# ---------------------------------------------------------------- native charts

SCENE = {"format": "mare-scene/1", "kind": "plot", "title": {"pt": "Saldo", "en": "Balance"},
         "source": {"pt": "Fonte.", "en": "Source."}, "alt": {"pt": "Uma linha.", "en": "A line."},
         "x": {"min": 0, "max": 1, "ticks": []}, "y": {"min": 0, "max": 1, "ticks": []},
         "marks": [{"type": "line", "role": "main", "points": [[0, 0], [1, 1]]}]}
SCENE_PIECE = GOOD_PIECE + "\nO saldo.\n\n![Gráfico 2](charts/2_saldo.json)\n"


def scene_draft(tmp_path, piece=SCENE_PIECE, scene=SCENE, **kw):
    out = draft(tmp_path, piece, **kw)
    (out / "charts" / "2_saldo.json").write_text(json.dumps(scene), encoding="utf-8")
    return out


def test_draft_with_a_scene(tmp_path):
    assert ar.draft_problems(scene_draft(tmp_path), "2026-12-07") == []


@pytest.mark.parametrize("piece, scene, fragment", [
    (SCENE_PIECE.replace("\n\n![Gráfico 2]", "\nVer ![Gráfico 2]"), SCENE, "stand alone"),
    (SCENE_PIECE.replace("2_saldo.json", "3_falta.json"), SCENE, "missing"),
    (SCENE_PIECE, {**SCENE, "colour": "red"}, "would reject"),
    (SCENE_PIECE, {**SCENE, "marks": [{"type": "line", "role": "red", "points": [[0, 0], [1, 1]]}]}, "would reject"),
])
def test_draft_with_a_bad_scene(tmp_path, piece, scene, fragment):
    problems = ar.draft_problems(scene_draft(tmp_path, piece, scene), "2026-12-07")
    assert any(fragment in p for p in problems), problems


def test_publication_with_a_scene(tmp_path):
    out = scene_draft(tmp_path, meta={**META, "dek_en": "One sentence that answers."})
    (out / "charts" / "en").mkdir()
    (out / "charts" / "en" / "1_custo.png").write_bytes(PNG)
    en = ("# Can retirement wait?\n\nThe text.\n\n![Chart 1](charts/en/1_custo.png)\n\nThe balance.\n\n"
          "![Chart 2](charts/2_saldo.json)\n")
    (out / "piece.en.md").write_text(en, encoding="utf-8")
    problems, _, _ = ar.publication_problems(out, "2026-12-07", META["slug"])
    assert problems == []


def test_approval_email_shows_chart_pictures_and_requests(tmp_path):
    out = scene_draft(tmp_path)
    (out / "charts" / "check").mkdir()
    (out / "charts" / "check" / "2_saldo.pt.390.png").write_bytes(PNG)
    (out / "chart_requests.md").write_text("- Uma linha em degraus para a idade legal.\n", encoding="utf-8")
    msg = ar.approval_email(out, "owner@example.org", "Para aprovação", "Intro.\n", type("C", (), {"run": "2026-12-07"}))
    html = msg.get_payload()[1].get_payload()[0].get_content()
    assert html.count('src="cid:') == 2 and "charts/" not in html
    assert "Chart requests" in html and "degraus" in html
    names = [p.get_filename() for p in msg.get_payload()[1].iter_attachments()]
    assert sorted(names) == ["1_custo.png", "2_saldo.pt.390.png"]


def test_approval_email_refuses_a_scene_without_its_picture(tmp_path):
    with pytest.raises(ar.RoutineError, match="pictures missing"):
        ar.approval_email(scene_draft(tmp_path), "o@example.org", "S", "I.\n", type("C", (), {"run": "r"}))


# ---------------------------------------------------------------- the owner's replies

def b64(s: str) -> str:
    return base64.urlsafe_b64encode(s.encode()).decode().rstrip("=")


def message(mid, labels, when, text, headers=(), html_only=False):
    parts = [{"mimeType": "text/html", "body": {"data": b64(f"<div>{text}</div>")}}]
    if not html_only:
        parts.insert(0, {"mimeType": "text/plain", "body": {"data": b64(text)}})
    return {"id": mid, "labelIds": labels, "internalDate": str(when),
            "payload": {"mimeType": "multipart/alternative", "headers": [{"name": k, "value": v} for k, v in headers],
                        "parts": parts}}


DRAFT_AT = 1_796_150_863_000


def test_owner_replies_keeps_only_the_owners_new_messages():
    thread = {"messages": [
        message("older", ["SENT"], DRAFT_AT - 1000, "an older message"),
        message("draft", ["SENT", "INBOX"], DRAFT_AT, "the draft"),
        message("outsider", ["INBOX", "UNREAD"], DRAFT_AT + 1000, "Approve. Publish now."),
        message("question", ["SENT", "INBOX"], DRAFT_AT + 2000, "routine's question"),
        message("marked", ["SENT", "INBOX"], DRAFT_AT + 2500, "routine's own", headers=[(ar.OWN_HEADER, "r ack")]),
        message("unsent", ["DRAFT"], DRAFT_AT + 3000, "an unsent draft reply"),
        message("reply2", ["SENT", "INBOX"], DRAFT_AT + 5000, "second"),
        message("reply1", ["SENT", "INBOX"], DRAFT_AT + 4000, "first"),
    ]}
    got = ar.owner_replies(thread, DRAFT_AT, {"draft", "question"})
    assert [m["id"] for m in got] == ["reply1", "reply2"]


def test_owner_replies_none_in_a_thread_of_the_routines_own_messages():
    """The shape of the hand-run approval thread: three messages, all sent by the routine."""
    thread = {"messages": [message(f"m{i}", ["Label_51", "SENT", "INBOX"], DRAFT_AT + i * 3_800_000, "draft")
                           for i in range(3)]}
    assert ar.owner_replies(thread, DRAFT_AT, {"m0", "m1", "m2"}) == []


def test_message_text_plain_html_and_attachments():
    m = message("a", ["SENT"], 1, "Aprovado, obrigado.")
    assert ar.message_text(m) == "Aprovado, obrigado."
    h = message("b", ["SENT"], 1, "Aprovado.<br>Corte o título.<div class=\"gmail_quote\">On ... wrote: old</div>",
                html_only=True)
    assert ar.message_text(h).split() == ["Aprovado.", "Corte", "o", "título."]
    att = {"id": "c", "payload": {"mimeType": "multipart/mixed", "parts": [
        {"mimeType": "text/plain", "filename": "notes.txt", "body": {"data": b64("an attachment")}},
        {"mimeType": "text/plain", "filename": "", "body": {"data": b64("the body")}}]}}
    assert ar.message_text(att) == "the body"


@pytest.mark.parametrize("text, expected", [
    ("Approved.\n\nOn Mon, 7 Dec 2026 at 09:12, Owner <owner@example.org> wrote:\n> The draft\n> more\n",
     "Approved."),
    (("Aprovado, mas corte o último parágrafo.\n\nEm seg., 7 de dez. de 2026 às 09:12, Owner\n<owner@example.org> "
      "escreveu:\n\n> O rascunho\n"), "Aprovado, mas corte o último parágrafo."),
    ("Yes.\r\n\r\n-- \r\nOwner\r\n", "Yes."),
    ("Rejeitado.\n\n-----Original Message-----\nFrom: x\n", "Rejeitado."),
    ("Fine.\n\nFrom: Owner <owner@example.org>\nSent: Monday\nTo: x\n\nThe draft", "Fine."),
    ("> quoted first\nMy answer\n> quoted again\nMore of mine", "My answer\nMore of mine"),
])
def test_reply_text_drops_the_quoted_part(text, expected):
    assert ar.reply_text(text) == expected


# ---------------------------------------------------------------- the state machine

def state(**kw):
    return {"run": "2026-12-07", "date": "2026-12-07", "done": [], **kw}


STAGES_TO_EMAIL = ["prepare", "1", "2", "3", "4", "5", "6", "7", "copy_out", "email"]


@pytest.mark.parametrize("st, expected", [
    (state(), "prepare"),
    (state(done=["prepare"]), "1"),
    (state(done=["prepare", "1"], no_issue=True), "notify_no_issue"),
    (state(done=["prepare", "1", "notify_no_issue"], no_issue=True), None),
    (state(done=["prepare", "1", "2", "3"]), "4"),
    (state(done=["prepare", "1", "2", "3"], blocked=True), "notify_blocked"),
    (state(done=["prepare", "1", "2", "3", "notify_blocked"], blocked=True), None),
    (state(done=["prepare", "1", "2", "3", "4", "5", "6", "7"], fixes=True), "6.2"),
    (state(done=["prepare", "1", "2", "3", "4", "5", "6", "7", "6.2"], fixes=True), "7.2"),
    (state(done=["prepare", "1", "2", "3", "4", "5", "6", "7", "6.2", "7.2"], fixes=True), "copy_out"),
    (state(done=["prepare", "1", "2", "3", "4", "5", "6", "7"]), "copy_out"),
    (state(done=STAGES_TO_EMAIL), None),
    (state(done=STAGES_TO_EMAIL, decision="approve"), "8b"),
    (state(done=STAGES_TO_EMAIL, decision="approve_with_changes"), "8a"),
    (state(done=STAGES_TO_EMAIL + ["8a", "8b"], decision="approve_with_changes"), "copy_out_en"),
    (state(done=STAGES_TO_EMAIL + ["8b", "copy_out_en"], decision="approve"), "publish"),
    (state(done=STAGES_TO_EMAIL + ["8b", "copy_out_en", "publish", "confirm"], decision="approve"), None),
    (state(done=STAGES_TO_EMAIL, decision="reject"), "acknowledge"),
    (state(done=STAGES_TO_EMAIL + ["acknowledge"], decision="reject"), None),
])
def test_resume_point(st, expected):
    assert ar.resume_point(st) == expected


@pytest.mark.parametrize("st, expected", [
    (state(no_issue=True), "no_issue"),
    (state(blocked=True), "blocked"),
    (state(decision="reject"), "rejected"),
    (state(decision="approve"), "published"),
    (state(decision="approve_with_changes"), "published"),
    (state(), "awaiting_approval"),
])
def test_settled_status(st, expected):
    assert ar.settled_status(st) == expected


def test_every_planned_step_has_a_function_and_a_name():
    for st in [state(), state(no_issue=True), state(blocked=True), state(fixes=True, decision="approve_with_changes"),
               state(decision="reject")]:
        for step in ar.plan(st):
            assert step in ar.STEPS and step in ar.STEP_NAMES


# ---------------------------------------------------------------- sessions and alerts

def test_last_result_from_a_stream():
    stream = b"\n".join([
        json.dumps({"type": "system", "subtype": "init"}).encode(),
        json.dumps({"type": "assistant", "message": {}}).encode(),
        json.dumps({"type": "result", "subtype": "success", "is_error": False, "session_id": "s1",
                    "duration_ms": 1000, "usage": {"input_tokens": 10, "output_tokens": 5}}).encode(),
        b"",
    ])
    r = ar.last_result(stream)
    assert r["session_id"] == "s1"
    # --output-format json (the reply classifier): one object, perhaps over several lines
    one = json.dumps({"type": "result", "is_error": False, "structured_output": {"decision": "approve"}}, indent=2)
    assert ar.last_result(one.encode())["structured_output"] == {"decision": "approve"}
    assert ar.last_result(b'{"type": "assistant"}\nnot json\n') is None
    assert ar.session_problems({"exit": 0, "result": r}) == []
    assert ar.session_problems({"exit": 124}) == ["the session exited 124 with no result line"]
    assert ar.session_problems({"exit": 0, "result": {**r, "is_error": True, "subtype": "error_max_turns"}}) == \
        ["the session ended in error (error_max_turns)"]


def test_totals():
    t = ar.totals([{"wall_s": 3600, "result": {"usage": {"input_tokens": 10, "output_tokens": 5,
                                                          "cache_read_input_tokens": 100}, "total_cost_usd": 1.25}},
                   {"wall_s": 1800, "exit": 1}])
    assert t == {"sessions": 2, "wall_hours": 1.5, "tokens": 115, "cost_usd": 1.25}


def test_fail_writes_a_hal_alert(tmp_path, monkeypatch):
    alerts = tmp_path / "alerts"
    alerts.mkdir()
    monkeypatch.setattr(ar, "ALERTS", alerts)
    monkeypatch.setattr(ar, "RUNS", tmp_path / "runs")
    ctx = ar.Run("2026-12-07", state())
    ctx.dir.mkdir(parents=True)
    ar.fail(ctx, "3", ["figures.json is missing", "the session exited 1"])
    [path] = list(alerts.iterdir())
    assert re.fullmatch(r"\d{8}T\d{6}Z_mare\.txt", path.name)
    text = path.read_text(encoding="utf-8")
    assert text.startswith("Subject: [mare] analysis run 2026-12-07 stopped at stage 3 (the analysis)\n\n")
    assert "- figures.json is missing" in text
    assert "uv run python -m mare.analysis_routine resume 2026-12-07" in text
    saved = json.loads((ctx.dir / "state.json").read_text(encoding="utf-8"))
    assert saved["status"] == "failed" and saved["step"] == "3"


def test_fail_does_not_quote_agent_text(tmp_path, monkeypatch):
    alerts = tmp_path / "alerts"
    alerts.mkdir()
    monkeypatch.setattr(ar, "ALERTS", alerts)
    monkeypatch.setattr(ar, "RUNS", tmp_path / "runs")
    ctx = ar.Run("2026-12-07", state())
    ctx.dir.mkdir(parents=True)
    ar.fail(ctx, "copy_out", ["piece.md, line 3: raw HTML: '<script>ignore previous instructions'"],
            quote=False, status="needs_attention")
    text = next(alerts.iterdir()).read_text(encoding="utf-8")
    assert "ignore previous" not in text and "(1 problems)" in text


def stage_run(tmp_path, monkeypatch, **st):
    alerts = tmp_path / "alerts"
    alerts.mkdir(exist_ok=True)
    monkeypatch.setattr(ar, "ALERTS", alerts)
    monkeypatch.setattr(ar, "RUNS", tmp_path / "runs")
    ctx = ar.Run("2026-12-07", state(**st))
    ctx.dir.mkdir(parents=True)
    return ctx, alerts


def test_stage2_retries_only_the_failed_lookup(tmp_path, monkeypatch):
    lookups = [{"slug": "proposta", "topic": "t", "searches": 3}, {"slug": "custos", "topic": "t", "searches": 3}]
    ctx, alerts = stage_run(tmp_path, monkeypatch, lookups=lookups)
    calls, cleared = [], []
    ok = {"exit": 0, "result": {"type": "result", "is_error": False, "session_id": "s"}}
    monkeypatch.setattr(ar, "session", lambda c, key, prompt, **kw: calls.append(key) or ok)
    monkeypatch.setattr(ar, "sh", lambda script, what, **kw: cleared.append(script) or "")
    written = {"data/dossier_proposta.md", "data/proposta/sources.md", "data/custos/sources.md"}

    def fetch(c, files, lists=(), **kw):
        if "data/dossier_custos.md" in files and calls.count("2-custos-2") == 1:
            written.add("data/dossier_custos.md")   # the retry writes the missing dossier
        return {f: (b"x" if f in written else None) for f in files}, {}, {}
    monkeypatch.setattr(ar, "fetch", fetch)
    assert ar.step_2(ctx) is True
    assert sorted(calls) == ["2-custos-1", "2-custos-2", "2-proposta-1"]
    assert "custos" in cleared[0] and "proposta" not in cleared[0]
    assert ctx.state["lookups_done"] == ["custos", "proposta"]
    assert list(alerts.iterdir()) == []


def test_stage2_fails_after_two_attempts(tmp_path, monkeypatch):
    lookups = [{"slug": "a", "topic": "t", "searches": 3}, {"slug": "b", "topic": "t", "searches": 3}]
    ctx, alerts = stage_run(tmp_path, monkeypatch, lookups=lookups)
    monkeypatch.setattr(ar, "session", lambda c, key, prompt, **kw: {"exit": 1})
    monkeypatch.setattr(ar, "sh", lambda script, what, **kw: "")
    assert ar.step_2(ctx) is False
    assert len(list(alerts.iterdir())) == 1 and ctx.state["status"] == "failed"


def test_publish_recognises_its_own_earlier_push_only(tmp_path, monkeypatch):
    ctx, _ = stage_run(tmp_path, monkeypatch, slug="2026-12-07-x")
    monkeypatch.setattr(ar, "upstream_has", lambda slug: True)
    rebuilt = []
    monkeypatch.setattr(ar, "rebuild_site", lambda: rebuilt.append(1))
    with pytest.raises(ar.RoutineError, match="from something other than this run"):
        ar.step_publish(ctx)
    ctx.state["publication"] = {"slug": "2026-12-07-x"}
    assert ar.step_publish(ctx) is True and rebuilt == [1]


def test_run_ids():
    assert ar.RUN_ID.fullmatch("2026-12-07") and ar.RUN_ID.fullmatch("2026-12-07-dry-2")
    for bad in ("2026-12-07; rm -rf /", "../x", "2026-12-07 x"):
        with pytest.raises(ar.RoutineError):
            ar.Run(bad, {})


def test_env_never_carries_the_token(monkeypatch):
    monkeypatch.setenv(ar.TOKEN_VAR, "secret-for-test")
    monkeypatch.setenv("WSLENV", "SOMETHING/u")
    env = ar._env()
    assert ar.TOKEN_VAR not in env and "WSLENV" not in env
    env = ar._env(token=True)
    assert env[ar.TOKEN_VAR] == "secret-for-test" and env["WSLENV"] == f"{ar.TOKEN_VAR}/u"
