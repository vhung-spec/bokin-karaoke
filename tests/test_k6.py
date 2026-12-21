"""K6: reconciliation tables (doi-soat) in the review's exchange format. Made-up song only."""

from __future__ import annotations

import csv
import hashlib
import json
import re
import sys
from pathlib import Path

import pytest
from conftest import cli_json, run_cli
from test_k4 import fake_models, needs_ffmpeg, song_project  # noqa: F401  (fixtures)

from bokin_karaoke.aligners import run as arun
from bokin_karaoke.core import reconcile
from bokin_karaoke.core.store import ProjectStore
from bokin_karaoke.importers.timing import BOUNDARY_REASON

NUMS = ("a_ms", "b_ms", "gold_ms", "m1_raw_ms", "m1_ms", "m3_raw_ms", "m3_adj_ms", "m3_offer_ms", "hybrid_ms")


def _read(f: Path) -> list[dict]:
    with open(f, encoding="utf-8-sig", newline="") as g:
        return list(csv.DictReader(g))


def test_every_note_has_a_kind_and_a_line():
    assert reconcile.note_kind("review", "'x': máy đề xuất (M3 a; chỉ đuôi, đầu giữ mốc cũ): nghe kiểm") == (
        "review/machine-end", "listen")
    assert reconcile.note_kind("review", "'x': máy và mốc trước lệch +180 ms: nghe kiểm") == (
        "review/machine-disagrees", "listen")
    assert reconcile.note_kind("layout", "dòng dài: chữ thu còn 88%") == ("layout/shrunk-line", "view")
    assert reconcile.note_kind("something-new", "?") == ("something-new", "unknown")  # never made "info"
    assert [reconcile.phrase_of(w) for w in ("L03T07", "L12", "project", "backing")] == ["L03", "L12", "", ""]


@needs_ffmpeg
def test_reconcile_tables_of_a_project_and_its_proposal(song_project, short_song, fake_models, monkeypatch,  # noqa: F811
                                                        tmp_path):
    st = ProjectStore(song_project)
    p = st.load()
    for line in p["lines"]:
        for t in line["tokens"]:
            t["review_reasons"] = [r for r in t.get("review_reasons", []) if not r.startswith("mốc tạm")]
    unsure = [line["tokens"][1]["id"] for line in p["lines"][:8:2]]
    st.save(p, p["revision"], timing=True)
    # the import is what M1 is: mark the unsure boundaries there too (as the respelled import does)
    imp = st.imported()
    for line in imp["lines"]:
        for t in line["tokens"]:
            if t["id"] in unsure:
                t["review_reasons"] = [f"{BOUNDARY_REASON} nằm giữa một chữ Suno dài 600 ms: nghe kiểm"]
    import gzip
    with gzip.open(st.history / "import.json.gz", "wt", encoding="utf-8") as g:
        json.dump(imp, g, ensure_ascii=False)
    p = st.load()
    for line in p["lines"]:
        for t in line["tokens"]:
            if t["id"] in unsure:
                t["review_reasons"].append(f"{BOUNDARY_REASON} nằm giữa một chữ Suno dài 600 ms: nghe kiểm")
    st.save(p, p["revision"], timing=True)
    audio, _ = arun.voice_file(st.load(), song_project)
    monkeypatch.setenv("FAKE_AUDIO", str(audio))
    monkeypatch.setenv("FAKE_ANSWER", str(short_song / "moc-chuan.json"))
    monkeypatch.setenv("FAKE_SHIFT_MS", "80")
    monkeypatch.setattr(arun, "LAG_MIN_N", 8)
    info = arun.propose(song_project, "whisper-base", mode="missing", models_root=fake_models, python=sys.executable)
    assert info["ok"] and info["lag"]["applied"]
    arun.apply(song_project, Path(info["file"]))

    out = tmp_path / "doi-soat"
    s = cli_json("doi-soat", song_project, "--ra", out, "--de-xuat", info["file"])
    notes, marks = _read(out / "ghi-chu.csv"), _read(out / "moc.csv")
    # the notes are the checker's, one row each, at the same revision
    kiem = json.loads(run_cli("kiem", song_project, check=False).stdout)
    assert len(notes) == len(kiem["issues"]) == s["notes"]["n"]
    assert {r["revision"] for r in notes} == {str(st.load()["revision"])}
    assert len({r["note_id"] for r in notes}) == len(notes)
    assert all(r["action"] in ("listen", "read", "view", "technical", "info", "unknown") for r in notes)
    assert all(r["state"] == "open" and r["song_id"] == s["song_id"] for r in notes)
    # the marks: every token's start and end once, whole ms or empty, one backing hash
    toks = [t for line in st.load()["lines"] for t in line["tokens"]]
    assert list(marks[0])[:18] == list(reconcile.MARK_FIELDS)
    assert len(marks) == 2 * len(toks) and len({(r["token_id"], r["edge"]) for r in marks}) == len(marks)
    assert {r["asset_sha256"] for r in marks} == {st.load()["assets"]["backing"]["sha256"]}
    assert re.fullmatch("bai-[0-9a-f]{12}", s["song_id"])  # not the title, not a path
    assert all(not r[k] or r[k].isdigit() for r in marks for k in NUMS)
    by = {(r["token_id"], r["edge"]): r for r in marks}
    # the lag was measured on these starts, each mark once
    anchors = [r for r in marks if r["role"] == "anchor"]
    assert len(anchors) == info["lag"]["n"] and all(r["edge"] == "start" for r in anchors)
    # the unsure boundaries: start and the end before, in their own stratum
    assert sorted(r["token_id"] for r in marks if r["stratum"] == "merged" and r["edge"] == "start") == sorted(unsure)
    assert len([r for r in marks if r["stratum"] == "merged" and r["edge"] == "end"]) == len(unsure)
    for tid in unsure:
        r = by[(tid, "start")]
        pr = info["proposals"][tid]
        assert int(r["m3_offer_ms"]) == pr["start_ms"] == int(r["hybrid_ms"]) == int(r["final_ms"])
        assert int(r["m3_raw_ms"]) - int(r["m3_adj_ms"]) == info["lag"]["ms"]
        assert r["m1_raw_ms"] == r["m1_ms"]  # this import had no clock offset
    # a mark the machine did not touch: hybrid is M1
    kept = next(r for r in marks if r["role"] == "eval" and not r["m3_offer_ms"])
    assert kept["hybrid_ms"] == kept["m1_ms"] and kept["quality"] == "unlabelled" and not kept["gold_ms"]
    assert s["sha256"]["moc.csv"] == hashlib.sha256((out / "moc.csv").read_bytes()).hexdigest()
    # never over an older table
    r = run_cli("doi-soat", song_project, "--ra", out, check=False)
    assert r.returncode == 2 and "không ghi đè" in r.stderr
    # a proposal file from before traces: the model's own times are not made up
    old = json.loads(Path(info["file"]).read_text(encoding="utf-8"))
    old.pop("trace")
    old["lag"] = {k: old["lag"][k] for k in ("ms", "n", "applied")}
    f = tmp_path / "de-xuat-cu.json"
    f.write_text(json.dumps(old, ensure_ascii=False), encoding="utf-8")
    s2 = cli_json("doi-soat", song_project, "--ra", tmp_path / "doi-soat-2", "--de-xuat", f, "--ban", "1")
    assert s2["m3"].startswith("không khôi phục được") and s2["revision"] == 1
    m2 = _read(tmp_path / "doi-soat-2" / "moc.csv")
    assert not any(r["m3_raw_ms"] or r["m3_adj_ms"] for r in m2) and not any(r["role"] == "anchor" for r in m2)
    assert {(r["token_id"], r["edge"]): r["m3_offer_ms"] for r in m2} == {k: r["m3_offer_ms"] for k, r in by.items()}
    with pytest.raises(ValueError, match="không có bản 99"):
        reconcile.write(song_project, tmp_path / "x", revision=99)
