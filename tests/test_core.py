"""Text, layout, ASS, editing, history: no FFmpeg needed (T01, T02, T03, T07, T08, T13 in part)."""
from __future__ import annotations

import copy
import json
import re
import unicodedata
from pathlib import Path

import pytest

from bokin_karaoke.core import model
from bokin_karaoke.core.ass import CompileError, compile_ass, tags
from bokin_karaoke.core.clock import ClockMap
from bokin_karaoke.core.edit import EditError, apply_ops
from bokin_karaoke.core.layout import FontMeasure, derive, load_template
from bokin_karaoke.core.seqalign import align, stats
from bokin_karaoke.core.store import Conflict, ProjectStore
from bokin_karaoke.core.text import TextError, nfc, parse_lyrics, safe_text, tokenize
from bokin_karaoke.core.validate import check, errors
from conftest import STARTER

DEMO = STARTER / "example" / "demo.json"


def demo() -> dict:
    return model.load(DEMO)


def timed_project(lines: list[list[tuple[str, int, int]]], duration: int = 60000) -> dict:
    """A project from [(text, start, end), ...] per line"""
    p = model.new_project("Thử", project_id="thu")
    p["duration_ms"] = duration
    raw = "\n".join(" ".join(t for t, _, _ in line) for line in lines)
    model.set_lyrics(p, raw)
    for line, spec in zip(p["lines"], lines):
        for tok, (_, a, b) in zip(line["tokens"], spec):
            tok["start_ms"], tok["end_ms"], tok["source"] = a, b, "manual"
    p["assets"]["backing"] = {"name": "dem.wav", "sha256": "0" * 64}
    return p


# --- the starter kit as an independent check -------------------------------------------------------------------------

def test_compiler_rebuilds_the_starter_ass_byte_for_byte():
    t = copy.deepcopy(load_template("moon-v1"))
    t["countin"]["glyph"] = "●"  # the starter's count-in is a character; ours draws circles (no font needed)
    out = compile_ass(demo(), t, script_title="BOKIN karaoke demo")
    assert out == (STARTER / "reference" / "lyrics.ass").read_text(encoding="utf-8")


def test_default_countin_needs_no_font():
    ass = compile_ass(demo(), "moon-v1")
    cues = [x for x in ass.splitlines() if ",Cue," in x]
    assert cues and all("●" not in x and r"{\p2}m " in x for x in cues)
    assert len(cues) == 2 * 3 * 3  # two count-ins, three ticks, three dots


def test_demo_layout_matches_the_starter_positions():
    lay = derive(demo(), load_template("moon-v1"))
    got = [(lp.slot, lp.x, lp.y, lp.show_ms, lp.hide_ms) for lp in lay.lines.values()]
    assert got[0] == (0, 803, 775, 1200, 8520)
    assert [g[:3] for g in got] == [(0, 803, 775), (1, 1117, 900), (0, 803, 775), (1, 1117, 900)]
    assert lay.interludes == [(14500, 17100)]


# --- T01: NFC and NFD ------------------------------------------------------------------------------------------------

def test_t01_nfc_and_nfd_give_the_same_lyrics_and_drawing():
    line = "Người về đâu giữa chiều quỵ ngã ƯỚC mơ"
    a = parse_lyrics(unicodedata.normalize("NFC", line))
    b = parse_lyrics(unicodedata.normalize("NFD", line))
    assert [x.tokens for x in a.lines] == [x.tokens for x in b.lines]
    assert all(unicodedata.is_normalized("NFC", t) for t in b.lines[0].tokens)
    fm = FontMeasure(Path(__file__).resolve().parents[1] / "fonts" / "NotoSans-Bold.ttf")
    assert fm.missing(nfc(line)) == []
    assert fm.width(unicodedata.normalize("NFD", line), 113) == fm.width(line, 113)


def test_t01_import_matches_nfd_source_words(tmp_path):
    p = timed_project([[("Người", 1000, 1500), ("thương", 1500, 2000)]])
    for t in p["lines"][0]["tokens"]:
        t["start_ms"] = t["end_ms"] = None
    words = [{"word": unicodedata.normalize("NFD", "Người "), "start_s": 1.0, "end_s": 1.5},
             {"word": unicodedata.normalize("NFD", "thương"), "start_s": 1.5, "end_s": 2.0}]
    f = tmp_path / "w.json"
    f.write_text(json.dumps({"words": words}, ensure_ascii=False), encoding="utf-8")
    from bokin_karaoke.importers.create import import_timing
    rep = import_timing(p, f)
    assert rep["stats"]["same"] == 2
    assert [t["text"] for t in p["lines"][0]["tokens"]] == ["Người", "thương"]


# --- T02: two identical choruses ----------------------------------------------------------------------------------------

def test_t02_repeated_chorus_has_its_own_ids_and_edits_stay_apart():
    raw = "[Điệp khúc]\nThương ai về bến\nChờ ai bên sông\n\n[Lặp lại: Điệp khúc]\n"
    p = model.new_project("Lặp", project_id="lap")
    p["duration_ms"] = 60000
    model.set_lyrics(p, raw)
    assert len(p["lines"]) == 4
    ids = [t["id"] for _, t in model.all_tokens(p)]
    assert len(ids) == len(set(ids))
    assert p["lines"][2]["repeat_of"] == p["lines"][0]["id"]
    t = 1000
    for line in p["lines"]:
        for tok in line["tokens"]:
            tok["start_ms"], tok["end_ms"] = t, t + 400
            t += 500
        t += 3000
    first = p["lines"][0]["tokens"][0]
    second = p["lines"][2]["tokens"][0]
    before = (first["start_ms"], first["end_ms"])
    apply_ops(p, [{"op": "set_token", "id": second["id"], "start_ms": second["start_ms"] + 120}])
    assert (first["start_ms"], first["end_ms"]) == before
    assert second["start_ms"] == before[0] + 120 + (second["start_ms"] - 120 - before[0])


def test_t02_import_fills_the_right_repeat():
    """Times for both choruses in order: each repetition gets its own times (ordered alignment, not text lookup)"""
    p = model.new_project("Lặp", project_id="lap")
    p["duration_ms"] = 60000
    model.set_lyrics(p, "[ĐK]\nChờ ai bên sông\n\n[Lặp lại: ĐK]\n")
    from bokin_karaoke.importers import timing as tm
    words = [tm.Word(w, 1000 + i * 500, 1400 + i * 500, i == 0) for i, w in enumerate("Chờ ai bên sông".split())]
    words += [tm.Word(w, 9000 + i * 500, 9400 + i * 500, i == 0) for i, w in enumerate("Chờ ai bên sông".split())]
    tm.apply(p, tm.plan(p, words, kind="suno-words"))
    assert [t["start_ms"] for t in p["lines"][0]["tokens"]] == [1000, 1500, 2000, 2500]
    assert [t["start_ms"] for t in p["lines"][1]["tokens"]] == [9000, 9500, 10000, 10500]


# --- T03: early entry, a rest, a 3.3 s hold ------------------------------------------------------------------------------

def test_t03_early_entry_rest_and_long_hold_in_ass():
    p = timed_project([[("Chờ", 1800, 2300), ("người", 2300, 2900), ("về", 3360, 6660)]])
    line = p["lines"][0]
    lay = derive(p, load_template("moon-v1"))
    lp = lay.lines[line["id"]]
    assert lp.show_ms <= 1800 - 1200  # read-ahead kept for an early entry
    body = tags(line, lp.show_ms)
    # the wait before the first syllable, then the 460 ms rest as \k on a hard space, then the 3.3 s hold swept by \kf
    ks = [(m.group(1), int(m.group(2))) for m in re.finditer(r"\\(kf|k)(\d+)", body)]
    assert ("kf", 50) in ks and ("kf", 60) in ks
    assert ("k", 46) in ks
    assert [k for k in ks if k[0] == "kf"][-1] == ("kf", 330)
    assert body.count(r"\h") >= 2


def test_t03_rounding_is_absolute_not_cumulative():
    p = timed_project([[("a", 1000, 1004), ("b", 1004, 1034), ("c", 1034, 1046)]])
    lay = derive(p, load_template("moon-v1"))
    with pytest.raises(CompileError):
        compile_ass(p, "moon-v1", layout=lay)  # 'a' would round to zero length: refused, not hidden


# --- T07: long lines, hard letters, ASS injection ---------------------------------------------------------------------

def test_t07_text_that_would_be_ass_commands_is_refused():
    for bad in ["{\\fs200}xin", "chào\\N", "a{b", "x\u200bz", "tab\there"]:
        with pytest.raises(TextError):
            safe_text(bad, "L01T01")
    p = timed_project([[("chào", 1000, 1500), ("em", 1500, 2000)]])
    p["lines"][0]["tokens"][0]["text"] = "{\\pos(0,0)}chào"
    assert any(i.code == "text" for i in errors(check(p, official=True)))
    with pytest.raises(CompileError):
        compile_ass(p, "moon-v1")


def test_t07_long_line_is_scaled_then_refused_with_a_split_hint():
    words = "Người đi muôn dặm biển khơi xa xôi vẫn mang theo bóng hình ƯỚC quỵ ngã".split()
    spec = [(w, 1000 + i * 400, 1380 + i * 400) for i, w in enumerate(words)]
    p = timed_project([spec])
    lay = derive(p, load_template("moon-v1"))
    lp = lay.lines[p["lines"][0]["id"]]
    assert lp.errors and "chia câu" in lp.errors[0]
    apply_ops(p, [{"op": "split_line", "line_id": p["lines"][0]["id"], "before": p["lines"][0]["tokens"][8]["id"]}])
    lay = derive(p, load_template("moon-v1"))
    assert not any(x.errors for x in lay.lines.values())
    assert len(p["lines"]) == 2 and [t["text"] for t in p["lines"][1]["tokens"]][-3:] == ["ƯỚC", "quỵ", "ngã"]


def test_tokenize_keeps_punctuation_on_the_syllable():
    assert tokenize("Em ơi, về đi… (nhé)") == ["Em", "ơi,", "về", "đi…", "(nhé)"]


# --- T08: a late model result after locking and editing --------------------------------------------------------------

def test_t08_late_proposal_never_overwrites_locked_or_newer_work():
    p = timed_project([[("Chờ", 1000, 1400), ("người", 1400, 1900), ("về", 1900, 2600)]])
    a, b, c = p["lines"][0]["tokens"]
    base = {t["id"]: {"base_start": t["start_ms"], "base_end": t["end_ms"], "text": t["text"]} for t in (a, b, c)}
    apply_ops(p, [{"op": "lock", "ids": [a["id"]]}])
    apply_ops(p, [{"op": "set_token", "id": b["id"], "start_ms": 1450}])
    apply_ops(p, [{"op": "edit_line_text", "id": p["lines"][0]["id"], "text": "Chờ người về nhé"}])
    props = {tid: {**v, "start_ms": v["base_start"] + 30, "end_ms": v["base_end"] + 30} for tid, v in base.items()}
    _, notes = apply_ops(p, [{"op": "apply_proposal", "proposals": props}])
    toks = {t["id"]: t for t in p["lines"][0]["tokens"]}
    assert toks[a["id"]]["start_ms"] == 1000 and toks[a["id"]]["locked"]
    assert toks[b["id"]]["start_ms"] == 1450
    assert toks[c["id"]]["start_ms"] == 1930 and toks[c["id"]]["source"] == "ai"
    assert any("đã khóa" in n for n in notes) and any("đã sửa" in n for n in notes)


def test_locked_syllable_cannot_be_moved_by_edit():
    p = timed_project([[("Chờ", 1000, 1400), ("người", 1400, 1900)]])
    a = p["lines"][0]["tokens"][0]
    apply_ops(p, [{"op": "lock", "ids": [a["id"]]}])
    with pytest.raises(EditError):
        apply_ops(p, [{"op": "set_token", "id": a["id"], "start_ms": 900}])


# --- history: save, undo, redo, conflict -----------------------------------------------------------------------------

def test_store_undo_redo_and_conflict(tmp_path):
    p = timed_project([[("Chờ", 1000, 1400), ("người", 1400, 1900)]])
    st = ProjectStore(tmp_path / "du an")
    p = st.create(p)
    rev = p["revision"]
    tid = p["lines"][0]["tokens"][0]["id"]
    p2, _ = st.edit(rev, [{"op": "set_token", "id": tid, "start_ms": 1100}])
    with pytest.raises(Conflict):
        st.edit(rev, [{"op": "set_token", "id": tid, "start_ms": 1200}])  # an old tab: refused, not overwritten
    p3 = st.undo(p2["revision"])
    assert model.token_index(p3)[tid][1]["start_ms"] == 1000
    p4 = st.redo(p3["revision"])
    assert model.token_index(p4)[tid][1]["start_ms"] == 1100
    again = ProjectStore(tmp_path / "du an").load()  # reopened: the same times
    assert model.token_index(again)[tid][1]["start_ms"] == 1100
    with pytest.raises(EditError):  # all or nothing
        st.edit(again["revision"], [{"op": "set_token", "id": tid, "start_ms": 1150}, {"op": "nope"}])
    assert model.token_index(st.load())[tid][1]["start_ms"] == 1100


# --- clocks, alignment -----------------------------------------------------------------------------------------------

def test_t04_clock_moves_only_what_follows_an_insert():
    cm = ClockMap.edits([(60000, 4000)])
    assert cm.map_point(59000) == 59000
    assert cm.map_point(61000) == 65000
    a, b, why = cm.map_span(59900, 60200)
    assert why and "cắt ghép" in why[0]
    cut = ClockMap.edits([(60000, -2000)])
    assert cut.map_point(61000) is None and cut.map_point(62500) == 60500
    assert ClockMap.from_dict(cm.as_dict()).map_point(70000) == 74000


def test_sequence_alignment_kinds():
    s = stats(align(["Người", "về", "bến", "cũ"], ["nguoi", "về", "cũ"]))
    assert s["diacritic"] == 1 and s["missing"] == 1 and s["same"] == 2
    s = stats(align(["Người", "về", "cũ"], ["Người", "về", "ơi", "cũ"]))
    assert s["extra"] == 1 and s["same"] == 3


def test_migrate_v1_demo():
    raw = json.loads(DEMO.read_text(encoding="utf-8"))
    assert raw.get("schema_version") == 1
    p = demo()
    assert p["schema_version"] == model.SCHEMA and p["migrated_from"] == 1
    assert [t["id"] for _, t in model.all_tokens(p)] == [t["id"] for line in raw["lines"] for t in line["tokens"]]
