"""K4: automatic alignment as proposals, and the benchmark (benchmark.csv) against a gold made by ear.

Models (M2 Whisper, M3 CTC) cannot be fetched on this machine: their plumbing is tested with a stand-in `stable_whisper`
module that answers perfectly, and the CTC path search with made-up frame probabilities. None of this says how good a
model is on a real singer.
"""
from __future__ import annotations

import csv
import json
import math
import os
import shutil
import stat
import sys
import textwrap
from pathlib import Path

import numpy as np
import pytest

from bokin_karaoke.aligners import bench, ctc, refine, registry, windows
from bokin_karaoke.aligners import run as arun
from bokin_karaoke.core.store import ProjectStore
from bokin_karaoke.importers.create import create_project
from conftest import has_ffmpeg

needs_ffmpeg = pytest.mark.skipif(not has_ffmpeg(), reason="cần FFmpeg")


# --- CTC path search ---------------------------------------------------------------------------------------------------

def _emissions(labels: list[int], vocab_n: int, sure: float = 0.9) -> np.ndarray:
    lp = np.full((len(labels), vocab_n), math.log((1 - sure) / (vocab_n - 1)))
    for t, k in enumerate(labels):
        lp[t, k] = math.log(sure)
    return lp


def test_ctc_finds_the_frames_of_each_syllable():
    vocab = {"<pad>": 0, "a": 1, "b": 2, "|": 3, "n": 4}
    ids, ranges, unknown = ctc.targets(["ba", "an", "aa"], vocab)
    assert ids == [2, 1, 3, 1, 4, 3, 1, 1] and ranges == [(0, 2), (3, 5), (6, 8)] and not unknown
    # frames: blank blank b b a blank | a n n blank | a blank a blank
    frames = [0, 0, 2, 2, 1, 0, 3, 1, 4, 4, 0, 3, 1, 0, 1, 0]
    lp = _emissions(frames, 5)
    spans = ctc.force_align(lp, ids, blank=0)
    assert spans == [(2, 4), (4, 5), (6, 7), (7, 8), (8, 10), (11, 12), (12, 13), (14, 15)]
    syl = ctc.syllable_spans(spans, ranges, lp, ids)
    assert [(s["first_frame"], s["last_frame"]) for s in syl] == [(2, 5), (7, 10), (12, 15)]
    assert all(0.85 < s["confidence"] <= 0.9 for s in syl)
    # "aa" needs a blank between the two a's: 2 frames are too few for "a a"
    assert ctc.force_align(_emissions([1, 1], 5), [1, 1], blank=0) is None


def test_ctc_letters_the_model_does_not_know_are_reported():
    vocab = {"<pad>": 0, "o": 1, "|": 2, "c": 3, "n": 4}
    ids, ranges, unknown = ctc.targets(["còn", "xyz"], vocab)  # ò falls back to o; x y z unknown: no target
    assert ids == [3, 1, 4] and ranges[1] == (3, 3) and set(unknown) == {"ò", "x", "y", "z"}


# --- windows -------------------------------------------------------------------------------------------------------------

def _project(lines: list[list[tuple[str, int | None, int | None]]], duration=60000) -> dict:
    p = {"project_id": "x", "duration_ms": duration, "lines": []}
    for i, toks in enumerate(lines, 1):
        p["lines"].append({"id": f"L{i:02d}", "tokens": [
            {"id": f"L{i:02d}T{k:02d}", "text": text, "start_ms": a, "end_ms": b, "locked": False}
            for k, (text, a, b) in enumerate(toks, 1)]})
    return p


def test_windows_stay_in_known_bounds_and_add_the_start_once():
    p = _project([
        [("một", 1000, 1400), ("hai", 1500, 2000)],
        [("ba", None, None), ("bốn", None, None)],  # no times: lies between the lines around it
        [("năm", 9000, 9500), ("sáu", 9600, 10200)],
        [("bảy", 40000, 40500)],
    ])
    wins, missing = windows.plan(p)
    assert not missing
    assert all(w["audio_to_ms"] - w["audio_from_ms"] <= windows.MAX_MS for w in wins)
    first = wins[0]
    assert first["lines"] == ["L01", "L02", "L03"] and first["audio_from_ms"] == 0
    # results in seconds from the window's start -> backing ms, once; a time far outside the line is dropped
    res = {first["key"]: [{"id": "L01T01", "start_s": 1.0, "end_s": 1.4}, {"id": "L01T02", "start_s": 1.52, "end_s": 2.0},
                          {"id": "L02T01", "start_s": 4.0, "end_s": 4.3}, {"id": "L02T02", "start_s": 3.9, "end_s": 4.5},
                          {"id": "L03T01", "start_s": 9.0, "end_s": 9.5}, {"id": "L03T02", "start_s": 30.0, "end_s": 31}]}
    props, miss = windows.place(wins, res)
    assert props["L01T02"]["start_ms"] == 1520 and props["L02T01"]["start_ms"] == 4000
    assert "đảo thứ tự" in miss["L02T02"] and "ngoài câu" in miss["L03T02"]
    # only the wanted tokens are sent; locked ones never
    p["lines"][0]["tokens"][0]["locked"] = True
    assert "L01T01" not in windows.wanted(p, "all")
    assert windows.wanted(p, "missing") == {"L02T01", "L02T02"}


def test_an_unsure_boundary_sends_the_syllable_before_it_too():
    from bokin_karaoke.importers.timing import BOUNDARY_REASON, TEMP_REASON
    p = _project([[("một", 1000, 1400), ("hai", 1400, 2000)], [("ba", 2600, 3000), ("bốn", 3000, 3500)]])
    toks = {t["id"]: t for line in p["lines"] for t in line["tokens"]}
    for t in toks.values():
        t["review_reasons"] = []
    toks["L01T02"]["review_reasons"] = [f"{BOUNDARY_REASON} nằm giữa một chữ Suno dài 700 ms: nghe kiểm"]
    toks["L02T01"]["review_reasons"] = [f"{BOUNDARY_REASON} nằm giữa một chữ Suno dài 900 ms: nghe kiểm"]
    toks["L02T02"]["review_reasons"] = [f"{TEMP_REASON}: chia đều"]  # unsure itself, not at its start
    # the end of the token before is the same boundary, across a line break too; a plain "mốc tạm" brings only itself
    assert windows.wanted(p, "missing") == {"L01T01", "L01T02", "L02T01", "L02T02"}
    toks["L02T02"]["review_reasons"] = []
    assert windows.wanted(p, "missing") == {"L01T01", "L01T02", "L02T01"}
    assert windows.end_only(p, "missing") == {"L01T01"}  # L01T02 is unsure at its own start: both ends move
    toks["L01T01"]["locked"] = True  # a locked syllable is never sent
    assert windows.wanted(p, "missing") == {"L01T02", "L02T01"}
    assert windows.end_only(p, "missing") == set() and windows.end_only(p, "all") == set()


def test_a_line_with_no_known_place_is_not_guessed():
    p = _project([[("một", None, None)], [("hai", None, None)]], duration=120000)
    wins, missing = windows.plan(p)
    assert not wins and "đánh dấu đầu và cuối câu" in missing["L01T01"]


# --- ends from the voice's energy ----------------------------------------------------------------------------------------

def test_held_note_end_found_from_the_voice():
    rate = 16000
    x = np.zeros(6 * rate, np.float32)
    t = np.arange(int(2.5 * rate)) / rate
    x[rate: rate + len(t)] = 0.3 * np.sin(2 * np.pi * 220 * t)  # a note 1.0-3.5 s
    x[int(3.6 * rate): int(4.0 * rate)] = 0.3 * np.sin(2 * np.pi * 330 * np.arange(int(0.4 * rate)) / rate)
    x += np.random.default_rng(1).normal(0, 1e-4, len(x)).astype(np.float32)
    env = refine.envelope_db(x, rate)
    toks = [{"id": "A", "start_ms": 1000, "end_ms": 2000}, {"id": "B", "start_ms": 3600, "end_ms": 4000}]
    got = refine.end_proposals(env, toks, 6000)
    assert abs(got["A"]["end_ms"] - 3500) <= 30 and "B" not in got
    # sung straight into the next syllable: no end to find, nothing proposed
    toks = [{"id": "A", "start_ms": 1000, "end_ms": 2000}, {"id": "B", "start_ms": 2100, "end_ms": 3500}]
    assert "A" not in refine.end_proposals(env, toks, 6000)


# --- measuring -------------------------------------------------------------------------------------------------------------

def test_measure_counts_every_gold_token_and_names_the_faults():
    gold = {"duration_ms": 60000, "tokens": [
        {"id": "a", "text": "một", "start_ms": 1000, "end_ms": 1500},
        {"id": "b", "text": "hai", "start_ms": 2000, "end_ms": 4000},  # held 2 s
        {"id": "c", "text": "ba", "start_ms": 5000, "end_ms": 5400},
        {"id": "d", "text": "bốn", "start_ms": 6000, "end_ms": 6400}]}
    pred = {"a": {"text": "một", "start_ms": 1030, "end_ms": 1500},
            "b": {"text": "hai", "start_ms": 2010, "end_ms": 3100},  # held note ended early
            "c": {"text": "ba", "start_ms": 9800, "end_ms": 10000}}  # jumped; d missing
    m = bench.measure(gold, pred)
    assert m["gold_n"] == 4 and m["matched"] == 3 and m["coverage"] == 0.75
    assert m["classes"]["thiếu mốc"] == ["d"] and m["classes"]["nhảy chỗ >3 s"] == ["c"]
    assert m["classes"]["đuôi ngân sớm >250 ms"] == ["b"] and m["structural"] == 1
    assert m["verdict"].startswith("chưa đạt") and "bao phủ" in m["verdict"] and m["to_fix_per_100"] == 75.0


# --- gold, benchmark, proposals on the test song -----------------------------------------------------------------------------

@pytest.fixture()
def song_project(short_song, tmp_path) -> Path:
    folder = tmp_path / "du-an"
    create_project(folder, title="Bài thử", backing=short_song / "dem.wav", lyrics=short_song / "loi.txt",
                   timing=short_song / "suno-words.json", vocal=short_song / "giong.wav", mix=short_song / "co-giong.wav",
                   project_id="bai-thu-tong-hop")
    return folder


@needs_ffmpeg
def test_gold_is_only_what_a_person_locked_and_cannot_be_changed(song_project):
    with pytest.raises(bench.BenchError, match="chưa có tiếng nào"):
        bench.freeze_gold(song_project, "Người nghe")
    st = ProjectStore(song_project)
    p = st.load()
    st.edit(p["revision"], [{"op": "lock", "ids": [t["id"] for t in p["lines"][0]["tokens"]]}])
    g = bench.freeze_gold(song_project, "Người nghe", checked_by="Người kiểm")
    assert len(g["tokens"]) == len(p["lines"][0]["tokens"]) and len(g["unclear_ids"]) > 0
    assert g["edit"]["saves"] >= 1
    f = Path(g["file"])
    assert not (f.stat().st_mode & stat.S_IWUSR)
    assert bench.load_gold(song_project)["sha256"] == g["sha256"]
    d = json.loads(f.read_text(encoding="utf-8"))
    d["tokens"][0]["start_ms"] += 100
    os.chmod(f, 0o644)
    f.write_text(json.dumps(d), encoding="utf-8")
    with pytest.raises(bench.BenchError, match="đã bị sửa"):
        bench.load_gold(f)


@needs_ffmpeg
def test_benchmark_rows_and_voice_ends_on_the_test_song(song_project, short_song, tmp_path):
    out = tmp_path / "do"
    r = bench.run(song_project, gold=short_song / "moc-chuan.json", methods=["M1", "duoi", "whisper-base"], out_dir=out,
                  models_root=tmp_path / "khong-co-mo-hinh")
    by = {m["method"]: m for m in r["methods"]}
    assert "error" in by["whisper-base"]  # not installed here: a row says so, the others go on
    rows = list(csv.DictReader(open(out / "benchmark.csv", encoding="utf-8-sig")))
    m1 = next(x for x in rows if x["cach"] == "M1")
    duoi = next(x for x in rows if x["cach"] == "duoi")
    assert int(m1["ngan_n"]) > 0 and int(m1["ngan_duoi_p50_ms"]) > 400  # imported ends cut held notes short
    assert int(duoi["ngan_duoi_p50_ms"]) < 60 and int(duoi["duoi_p90_ms"]) < int(m1["duoi_p90_ms"])
    assert m1["dau_p50_ms"] == duoi["dau_p50_ms"]  # starts untouched
    assert next(x for x in rows if x["cach"] == "whisper-base")["ket_qua_may_do"] == "không chạy được"
    errs = list(csv.DictReader(open(out / "benchmark-loi.csv", encoding="utf-8-sig")))
    assert any(e["cach"] == "M1" and e["loai_loi"] == "đuôi ngân sớm >250 ms" for e in errs)
    # rows are added, never rewritten
    bench.run(song_project, gold=short_song / "moc-chuan.json", methods=["M1"], out_dir=out)
    assert len(list(csv.DictReader(open(out / "benchmark.csv", encoding="utf-8-sig")))) == len(rows) + 1


@needs_ffmpeg
def test_proposals_skip_locked_and_edited_tokens_and_undo(song_project):
    st = ProjectStore(song_project)
    p = st.load()
    held = [t for line in p["lines"] for t in line["tokens"] if t["id"] == line["tokens"][-1]["id"]]
    st.edit(p["revision"], [{"op": "lock", "ids": [held[0]["id"]]}])
    info = arun.propose(song_project, "duoi", mode="all")
    assert held[0]["id"] not in info["proposals"] and info["proposed"] > 0
    first = next(iter(info["proposals"]))
    p = st.load()
    t = next(t for line in p["lines"] for t in line["tokens"] if t["id"] == first)
    st.edit(p["revision"], [{"op": "set_token", "id": first, "end_ms": t["end_ms"] + 20}])  # edited meanwhile
    p, notes = arun.apply(song_project, Path(info["file"]))
    assert any(f"{first}: đã sửa sau khi gửi căn" in n for n in notes)
    changed = [t for line in p["lines"] for t in line["tokens"] if t.get("source") == "ai"]
    assert changed and all(any("nghe kiểm" in r for r in t["review_reasons"]) for t in changed)
    back = st.undo(p["revision"])
    assert not [t for line in back["lines"] for t in line["tokens"] if t.get("source") == "ai"]


def test_proposals_never_overlap_inside_a_line():
    def tok(i, s, e):
        return {"id": f"T{i}", "text": "la", "start_ms": s, "end_ms": e}

    def prop(s, e):
        return {"start_ms": s, "end_ms": e, "reasons": ["máy đề xuất"]}

    p = {"lines": [{"id": "L1", "tokens": [tok(1, 1000, 1300), tok(2, 1300, 1600), tok(3, 1600, 2000)]},
                   {"id": "L2", "tokens": [tok(4, 1900, 2300)]}]}  # another line may overlap: not checked
    proposals = {"T1": prop(1000, 1450), "T2": prop(1400, 1700), "T3": prop(1610, 1800)}
    missing = {}
    arun._keep_order(p, proposals, missing)
    assert proposals["T1"]["end_ms"] == 1400 and "đuôi cắt tại tiếng sau" in proposals["T1"]["reasons"][-1]
    assert proposals["T2"]["end_ms"] == 1610 and proposals["T3"] == prop(1610, 1800)
    assert not missing
    # a start before an unproposed neighbour's end: the start is never moved, the proposal goes
    proposals = {"T2": prop(1250, 1600)}
    arun._keep_order(p, proposals, missing)
    assert not proposals and "bắt đầu trước khi tiếng trước kết thúc (-50 ms)" in missing["T2"]
    # an end over an unproposed next start that cannot give way (too little left) goes too
    missing = {}
    proposals = {"T2": prop(1500, 1700)}
    arun._keep_order(p, proposals, missing)
    assert proposals["T2"]["end_ms"] == 1600 and not missing
    proposals = {"T2": prop(1590, 1700)}
    arun._keep_order(p, proposals, missing)
    assert not proposals and missing["T2"] == "đuôi chồng tiếng sau: bỏ"


@needs_ffmpeg
def test_probe_segments(long_song, tmp_path):
    folder = tmp_path / "dai"
    create_project(folder, title="Bài thử", backing=long_song / "dem.wav", lyrics=long_song / "loi.txt",
                   timing=long_song / "suno-words.json", project_id="bai-thu-tong-hop")
    segs = bench.probe_segments(ProjectStore(folder).load())
    kinds = [s["kind"] for s in segs]
    assert len(segs) == 4 and set(kinds) == {"vào đầu", "vào lại sau nhạc dạo", "ngân hoặc lấy hơi", "đoạn cuối"}
    assert all(15000 <= s["to_ms"] - s["from_ms"] <= 25000 and s["ids"] for s in segs)
    assert all(a["to_ms"] <= b["from_ms"] for a, b in zip(segs, segs[1:]))


# --- models: licence, hash, own process, memory ceiling ----------------------------------------------------------------------

FAKE = textwrap.dedent('''
    """Stand-in for stable-ts in tests: answers perfectly from the song's answer file (never a real model)"""
    import json, os, time, wave
    import numpy as np

    class _W:
        def __init__(self, word, start, end):
            self.word, self.start, self.end, self.probability = word, start, end, 0.9

    class _Seg:
        def __init__(self, words):
            self.words = words

    class _Res:
        def __init__(self, words):
            self.segments = [_Seg(words)]

    class _Model:
        def __init__(self):
            with wave.open(os.environ["FAKE_AUDIO"], "rb") as w:
                self.full = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768
            p = json.load(open(os.environ["FAKE_ANSWER"], encoding="utf-8"))
            self.answer = [t for line in p["lines"] for t in line["tokens"]]

        def align(self, seg, text, language=None, **kw):
            k = int(np.flatnonzero(np.abs(seg) > 1e-3)[0])
            cands = np.flatnonzero(self.full == seg[k])
            off = next(int(c) - k for c in cands if np.array_equal(self.full[c - k: c - k + len(seg)], seg))
            a, b = off / 16000 * 1000, (off + len(seg)) / 16000 * 1000
            got = [t for t in self.answer if a <= t["start_ms"] and t["end_ms"] <= b]
            d = float(os.environ.get("FAKE_SHIFT_MS") or 0)  # a model early (< 0) or late (> 0) on every time
            return _Res([_W(" " + t["text"], (t["start_ms"] + d - a) / 1000, (t["end_ms"] + d - a) / 1000)
                         for t in got])

    def load_model(path, device=None, **kw):
        assert os.path.isfile(path), path
        if os.environ.get("FAKE_HOG"):
            hog = np.ones(80_000_000)  # about 640 MB
            time.sleep(5)
        return _Model()
''')


@pytest.fixture()
def fake_models(tmp_path, monkeypatch) -> Path:
    mods = tmp_path / "mods" / "stable_whisper"
    mods.mkdir(parents=True)
    (mods / "__init__.py").write_text(FAKE, encoding="utf-8")
    monkeypatch.setenv("PYTHONPATH", str(mods.parent))
    src = tmp_path / "tai-ve"
    src.mkdir()
    (src / "base.pt").write_bytes(b"not really weights")
    root = tmp_path / "models"
    registry.add("whisper-base", src, checked_by="Người kiểm giấy phép", revision="thu", root=root)
    return root


def test_only_checked_models_and_never_non_commercial_ones(tmp_path):
    src = tmp_path / "w"
    src.mkdir()
    (src / "config.json").write_text('{"_name_or_path": "nguyenvulebinh/wav2vec2-base-vi-vlsp2020"}')
    for f in ("vocab.json", "preprocessor_config.json", "pytorch_model.bin"):
        (src / f).write_text("{}")
    with pytest.raises(registry.ModelError, match="CC BY-NC"):
        registry.add("dragonswing-vi", src, checked_by="A", root=tmp_path / "m")
    with pytest.raises(registry.ModelError, match="chưa có trong danh sách"):
        registry.add("whisperx-vi", src, checked_by="A", root=tmp_path / "m")
    with pytest.raises(registry.ModelError, match="người đã kiểm"):
        registry.add("whisper-base", src, checked_by=" ", root=tmp_path / "m")


@needs_ffmpeg
def test_whisper_path_in_its_own_process(song_project, short_song, fake_models, monkeypatch):
    p = ProjectStore(song_project).load()
    audio, role = arun.voice_file(p, song_project)
    assert role == "vocal_guide"
    monkeypatch.setenv("FAKE_AUDIO", str(audio))
    monkeypatch.setenv("FAKE_ANSWER", str(short_song / "moc-chuan.json"))
    # folders named relative to where the command runs (the worker runs elsewhere)
    monkeypatch.chdir(song_project.parent)
    info = arun.propose(Path(song_project.name), "whisper-base", mode="all",
                        models_root=Path(os.path.relpath(fake_models, song_project.parent)), python=sys.executable)
    assert info["ok"], info.get("error")
    assert info["model"]["checked_by"] == "Người kiểm giấy phép" and info["peak_rss_mb"]
    answer = {t["id"]: t for line in json.load(open(short_song / "moc-chuan.json", encoding="utf-8"))["lines"]
              for t in line["tokens"]}
    props = info["proposals"]
    assert len(props) >= 0.9 * len(answer), info["missing"]
    assert all(abs(v["start_ms"] - answer[k]["start_ms"]) <= 1 for k, v in props.items())
    assert any("lệch" in r for v in props.values() for r in v["reasons"])  # disagreements with Suno flagged
    # benchmarked twice: what the model gave alone, and with M1 filling its gaps
    out = song_project / "do-thu"
    bench.run(song_project, gold=short_song / "moc-chuan.json", methods=["whisper-base"], out_dir=out,
              models_root=fake_models, python=sys.executable)
    rows = {r["cach"]: r for r in csv.DictReader(open(out / "benchmark.csv", encoding="utf-8-sig"))
            if r["doan"] == "cả phạm vi chuẩn"}
    assert set(rows) == {"whisper-base", "whisper-base+M1"}
    assert float(rows["whisper-base"]["bao_phu_pct"]) == round(100 * len(props) / len(answer), 1)
    assert float(rows["whisper-base+M1"]["bao_phu_pct"]) == 100.0


@needs_ffmpeg
def test_an_unsure_boundary_moves_only_the_end_of_the_syllable_before(song_project, short_song, fake_models,
                                                                       monkeypatch):
    from bokin_karaoke.importers.timing import BOUNDARY_REASON
    st = ProjectStore(song_project)
    p = st.load()
    a, b = p["lines"][1]["tokens"][1:3]
    for line in p["lines"]:  # only this boundary is unsure
        for t in line["tokens"]:
            t["review_reasons"] = [r for r in t.get("review_reasons", []) if not r.startswith("mốc tạm")]
    a["start_ms"] += 30  # a start the model would put elsewhere
    b["review_reasons"].append(f"{BOUNDARY_REASON} nằm giữa một chữ Suno dài 600 ms: nghe kiểm")
    st.save(p, p["revision"], timing=True)
    audio, _ = arun.voice_file(st.load(), song_project)
    monkeypatch.setenv("FAKE_AUDIO", str(audio))
    monkeypatch.setenv("FAKE_ANSWER", str(short_song / "moc-chuan.json"))
    info = arun.propose(song_project, "whisper-base", mode="missing", models_root=fake_models, python=sys.executable)
    assert info["ok"], info.get("error")
    gold = json.loads((short_song / "moc-chuan.json").read_text(encoding="utf-8"))
    answer = {t["id"]: t for line in gold["lines"] for t in line["tokens"]}
    props = info["proposals"]
    assert set(props) == {a["id"], b["id"]}
    assert props[a["id"]]["start_ms"] == a["start_ms"]  # its start was not in doubt
    assert "chỉ đuôi, đầu giữ mốc cũ" in props[a["id"]]["reasons"][0] and len(props[a["id"]]["reasons"]) <= 2
    assert abs(props[a["id"]]["end_ms"] - min(answer[a["id"]]["end_ms"], props[b["id"]]["start_ms"])) <= 1
    assert abs(props[b["id"]]["start_ms"] - answer[b["id"]]["start_ms"]) <= 1
    # accepted: the tentative reason goes with the tentative times; one item to listen to per machine time
    p, _ = arun.apply(song_project, Path(info["file"]))
    got = {t["id"]: t for line in p["lines"] for t in line["tokens"]}
    assert not [r for r in got[b["id"]]["review_reasons"] if r.startswith("mốc tạm")]
    assert [r for r in got[a["id"]]["review_reasons"] if r.startswith("máy đề xuất")] == props[a["id"]]["reasons"][:1]


@needs_ffmpeg
def test_a_shifted_model_reopened_and_run_again_moves_nothing_twice(song_project, short_song, fake_models,
                                                                    monkeypatch):
    from bokin_karaoke.importers.timing import BOUNDARY_REASON
    st = ProjectStore(song_project)
    p = st.load()
    toks = [t for line in p["lines"] for t in line["tokens"]]
    for t in toks:
        t["review_reasons"] = [r for r in t.get("review_reasons", []) if not r.startswith("mốc tạm")]
    unsure = [line["tokens"][1] for line in p["lines"][:8:2]]
    monkeypatch.setattr(arun, "LAG_MIN_N", 8)  # a short song: fewer kept marks than a real one
    for t in unsure:
        t["review_reasons"].append(f"{BOUNDARY_REASON} nằm giữa một chữ Suno dài 600 ms: nghe kiểm")
    st.save(p, p["revision"], timing=True)
    audio, _ = arun.voice_file(st.load(), song_project)
    monkeypatch.setenv("FAKE_AUDIO", str(audio))
    monkeypatch.setenv("FAKE_ANSWER", str(short_song / "moc-chuan.json"))
    runs = {}
    for ms in (-80, 80):
        monkeypatch.setenv("FAKE_SHIFT_MS", str(ms))
        runs[ms] = arun.propose(song_project, "whisper-base", mode="missing", models_root=fake_models,
                                python=sys.executable)
        assert runs[ms]["ok"] and runs[ms]["lag"]["applied"], runs[ms].get("lag")
        assert abs(runs[ms]["lag"]["ms"] - ms) <= 50  # the song's marks are not the answer: only near the shift
        assert runs[ms]["lag"]["n"] == len({a[0] for a in runs[ms]["lag"]["anchors"]})
    # early or late, the model lands on the same place on the song's clock: the lag is measured on the same marks
    assert runs[80]["lag"]["ms"] - runs[-80]["lag"]["ms"] == 160
    for t in unsure:
        assert abs(runs[80]["proposals"][t["id"]]["start_ms"] - runs[-80]["proposals"][t["id"]]["start_ms"]) <= 1
    # the same run again on a reopened project gives the same proposal
    again = arun.propose(song_project, "whisper-base", mode="missing", models_root=fake_models, python=sys.executable)
    assert again["proposals"] == runs[80]["proposals"] and again["lag"]["ms"] == runs[80]["lag"]["ms"]
    p, _ = arun.apply(song_project, Path(again["file"]))
    got = {t["id"]: t for line in ProjectStore(song_project).load()["lines"] for t in line["tokens"]}
    for tid, pr in again["proposals"].items():
        assert (got[tid]["start_ms"], got[tid]["end_ms"]) == (pr["start_ms"], pr["end_ms"])
    # nothing unsure is left: run again, nothing is sent and nothing moves
    with pytest.raises(arun.AlignError, match="không có câu nào"):
        arun.propose(song_project, "whisper-base", mode="missing", models_root=fake_models, python=sys.executable)
    assert {t["id"]: (t["start_ms"], t["end_ms"]) for line in ProjectStore(song_project).load()["lines"]
            for t in line["tokens"]} == {k: (t["start_ms"], t["end_ms"]) for k, t in got.items()}


def test_a_model_late_on_every_start_is_brought_onto_the_song_clock():
    from bokin_karaoke.importers.timing import TEMP_REASON
    n = 24
    p = _project([[(f"t{k}", 1000 + 500 * k, 1450 + 500 * k) for k in range(n)]])
    toks = p["lines"][0]["tokens"]
    for t in toks:
        t["review_reasons"] = []
    toks[5]["review_reasons"] = [f"{TEMP_REASON}: chia đều"]  # not trusted: not measured
    toks[5]["start_ms"] += 300
    win = {"key": "W001", "audio_from_ms": 0}

    def late(ms):
        rows = [{"id": t["id"], "start_s": (1000 + 500 * k + ms) / 1000, "end_s": (1000 + 500 * k + ms + 300) / 1000}
                for k, t in enumerate(toks)]
        rows[3]["end_s"] = rows[4]["start_s"] - 0.04  # sung straight on: the end is "just before the next start"
        return rows
    res = {"W001": late(60)}
    lag = arun._remove_lag(p, [win], res, {toks[-1]["id"]})
    assert {k: lag[k] for k in ("ms", "n", "rows", "applied")} == {"ms": 60, "n": n - 2, "rows": n - 2, "applied": True}
    assert [a[0] for a in lag["anchors"]] == [t["id"] for k, t in enumerate(toks[:-1]) if k != 5]
    got = res["W001"]
    assert abs(got[0]["start_s"] - 1.0) < 1e-9 and abs(got[0]["end_s"] - 1.36) < 1e-9  # a measured end stays
    assert abs(got[3]["end_s"] - (got[4]["start_s"] - 0.04)) < 1e-9  # a tied end moves with the start
    # too few trusted starts, or a lag under one frame: nothing changes
    res = {"W001": late(15)}
    assert arun._remove_lag(p, [win], res, set())["applied"] is False and abs(res["W001"][0]["start_s"] - 1.015) < 1e-9
    for t in toks[:-arun.LAG_MIN_N + 2]:
        t["review_reasons"] = [f"{TEMP_REASON}: chia đều"]
    res = {"W001": late(60)}
    assert arun._remove_lag(p, [win], res, set())["applied"] is False
    for t in toks:
        t["review_reasons"] = []
    assert arun._remove_lag(p, [win], {"W001": late(60)}, None)["n"] == 0  # the whole song sent: nothing stays


@pytest.mark.parametrize("ms", [-80, 0, 80])
def test_a_model_early_or_late_is_brought_onto_the_song_clock_both_ways(ms):
    n = 24
    p = _project([[(f"t{k}", 1000 + 500 * k, 1450 + 500 * k) for k in range(n)]])
    for t in p["lines"][0]["tokens"]:
        t["review_reasons"] = []
    res = {"W001": [{"id": t["id"], "start_s": (t["start_ms"] + ms) / 1000, "end_s": (t["start_ms"] + ms + 300) / 1000}
                    for t in p["lines"][0]["tokens"]]}
    lag = arun._remove_lag(p, [{"key": "W001", "audio_from_ms": 0}], res, set())
    assert lag["ms"] == ms and lag["applied"] is (ms != 0)
    assert all(abs(r["start_s"] * 1000 - t["start_ms"]) < 1e-6 for r, t in zip(res["W001"], p["lines"][0]["tokens"]))
    assert arun._remove_lag(p, [{"key": "W001", "audio_from_ms": 0}], res, set())["applied"] is False  # never twice


def test_a_syllable_heard_by_two_windows_is_one_mark_for_the_lag():
    # 20 kept marks, half 40 ms late and half 80 ms late: the lag is 60. Eight of the 40 ms ones are also heard as
    # context by the next window; counted twice they would pull the lag to 40.
    n = 20
    p = _project([[(f"t{k}", 1000 + 500 * k, 1450 + 500 * k) for k in range(n)]])
    toks = p["lines"][0]["tokens"]
    for t in toks:
        t["review_reasons"] = []
    late = [40 if k < 10 else 80 for k in range(n)]
    w1 = {"key": "W001", "audio_from_ms": 0}
    w2 = {"key": "W002", "audio_from_ms": 2000}
    res = {"W001": [{"id": t["id"], "start_s": (t["start_ms"] + late[k]) / 1000, "end_s": None}
                    for k, t in enumerate(toks)],
           "W002": [{"id": t["id"], "start_s": (t["start_ms"] + late[k] - 2000) / 1000, "end_s": None}
                    for k, t in enumerate(toks[2:10], 2)]}
    lag = arun._remove_lag(p, [w1, w2], res, set())
    assert (lag["ms"], lag["n"], lag["rows"]) == (60, 20, 28)
    assert sorted({a[0] for a in lag["anchors"] if a[1] == "W002"}) == [t["id"] for t in toks[2:10]]


def test_the_end_of_the_syllable_before_is_the_next_start_across_lines():
    order = [{"id": "L01T01"}, {"id": "L01T02"}, {"id": "L02T01"}, {"id": "L02T02"}, {"id": "L03T01"}]

    def prop(s, e, *more):
        return {"start_ms": s, "end_ms": e, "reasons": ["máy đề xuất", *more]}
    proposals = {"L01T02": {**prop(1000, 1040), "guessed_end": True},  # held into the next line, no quiet after it
                 "L02T01": prop(5950, 6400),
                 "L02T02": prop(6400, 7300),  # ends after the next line starts
                 "L03T01": prop(7200, 7600)}
    missing: dict = {}
    arun._shared_ends(order, {"L01T02", "L02T02"}, proposals, missing)
    assert proposals["L01T02"]["end_ms"] == 5950 and "guessed_end" not in proposals["L01T02"]
    assert proposals["L02T02"]["end_ms"] == 7200 and not missing
    # nothing to share the boundary with: the old end stays
    proposals = {"L01T02": {**prop(1000, 1040), "guessed_end": True}}
    arun._shared_ends(order, {"L01T02"}, proposals, missing)
    assert not proposals and "giữ mốc cũ" in missing["L01T02"]


@needs_ffmpeg
def test_a_model_that_fails_leaves_the_project_as_it_was(song_project, short_song, fake_models, tmp_path, monkeypatch):
    before = (song_project / "project.json").read_bytes()
    # too much memory: stopped by the ceiling
    monkeypatch.setenv("FAKE_HOG", "1")
    monkeypatch.setenv("FAKE_AUDIO", "x")
    monkeypatch.setenv("FAKE_ANSWER", "x")
    info = arun.propose(song_project, "whisper-base", mode="all", models_root=fake_models, python=sys.executable,
                        limit_mb=300)
    assert not info["ok"] and "vượt giới hạn RAM" in info["error"] and not info["proposals"]
    # the library is not installed
    monkeypatch.delenv("FAKE_HOG")
    monkeypatch.setenv("PYTHONPATH", "")
    info = arun.propose(song_project, "whisper-base", mode="all", models_root=fake_models, python=sys.executable)
    assert "chưa cài thư viện" in info["error"]
    # a model file changed after it was checked
    (fake_models / "whisper-base" / "base.pt").write_bytes(b"other bytes")
    info = arun.propose(song_project, "whisper-base", mode="all", models_root=fake_models, python=sys.executable)
    assert "khác mã băm" in info["error"]
    assert (song_project / "project.json").read_bytes() == before


@needs_ffmpeg
def test_align_from_the_editor(song_project, tmp_path):
    from fastapi.testclient import TestClient

    from bokin_karaoke.api.server import create_app
    root = song_project.parent
    c = TestClient(create_app([root], "ma-thu-0123456789", 8791), base_url="http://127.0.0.1:8791")
    h = {"X-Bokin-Token": "ma-thu-0123456789"}
    st = c.get("/api/state", headers=h).json()
    assert st["aligners"][0]["id"] == "duoi"
    key = f"0/{song_project.name}"
    assert c.post("/api/align", headers=h, json={"key": key, "method": "whisper-small"}).status_code == 400
    j = c.post("/api/align", headers=h, json={"key": key, "method": "duoi", "mode": "all"}).json()["job"]
    import time
    for _ in range(100):
        v = c.get(f"/api/jobs/{j}", headers=h).json()
        if v["state"] in ("done", "failed"):
            break
        time.sleep(0.1)
    assert v["state"] == "done" and v["result"]["proposed"] > 0, v
    p = ProjectStore(song_project).load()
    assert any(t.get("source") == "ai" for line in p["lines"] for t in line["tokens"])
