"""K8: the trial set on made-up songs only. The list's check (missing files, one song in two groups, rights), the two
projects of each recording, the gates without a rights row, an edit that reopens only what it changed, and the error
against the tapped marks (signed, median and p95 of the absolute error, "chưa đo" without any). The numbers say the
commands work; they say nothing about timing on a real song."""

from __future__ import annotations

import csv
import io
import json
import shutil
import subprocess
from pathlib import Path

import pytest
from conftest import has_ffmpeg, run_cli

pytestmark = pytest.mark.skipif(not has_ffmpeg(), reason="cần FFmpeg")


@pytest.fixture(scope="module")
def trial_src(tmp_path_factory) -> Path:
    from bokin_karaoke.testing.trial_set import make_set
    d = tmp_path_factory.mktemp("dot-do")
    make_set(d, seconds=32)
    return d


@pytest.fixture(scope="module")
def trial_work(trial_src, tmp_path_factory) -> Path:
    from bokin_karaoke.trials.setlist import make_projects
    w = tmp_path_factory.mktemp("lam") / "dot-1"
    make_projects(trial_src / "danh-sach.csv", w)
    return w


@pytest.fixture()
def work(trial_work, tmp_path) -> Path:
    """A copy of the made set for a test that changes it"""
    w = tmp_path / "lam"
    shutil.copytree(trial_work, w)
    return w


def rows_of(src: Path) -> list[dict]:
    text = (src / "danh-sach.csv").read_text(encoding="utf-8-sig")
    return list(csv.DictReader(io.StringIO(text)))


def write_list(src: Path, name: str, rows: list[dict]) -> Path:
    from bokin_karaoke.testing.trial_set import write_list as w
    f = src / name
    w(f, rows)
    return f


def read_csv(f: Path) -> list[dict]:
    return list(csv.DictReader(io.StringIO(f.read_text(encoding="utf-8-sig"))))


# --- the list -----------------------------------------------------------------------------------------------------------

def test_the_template_and_a_clean_set(trial_src, tmp_path):
    from bokin_karaoke.trials import setlist as S
    t = tmp_path / "mau.csv"
    t.write_bytes(S.template().encode("utf-8"))
    rows, notes = S.read_rows(t)
    assert [r["recording_id"] for r in rows] == ["R01"] and not notes
    res = S.check(trial_src / "danh-sach.csv")
    assert res["ok"], res["errors"]
    assert res["counts"]["pilot"]["songs"] == 3 and res["counts"]["holdout"]["songs"] == 5
    assert res["counts"]["holdout"]["voices"] == {"nam": 2, "nu": 2, "song-ca": 1}
    assert all(x["rights"].startswith("chỉ xem thử nội bộ") for x in res["rows"])  # no quyen.csv
    assert all(x["files"]["backing"]["sound_sha256"] for x in res["rows"])
    out = S.write_check(res, tmp_path / "kiem")
    assert (out / "kiem.md").read_text(encoding="utf-8").startswith("# Kiểm danh sách đợt đo")
    with pytest.raises(S.SetError, match="không ghi đè"):
        S.write_check(res, tmp_path / "kiem")
    # Excel with Vietnamese settings writes ";" between cells
    text = (trial_src / "danh-sach.csv").read_text(encoding="utf-8-sig")
    semi = trial_src / "cham-phay.csv"
    buf = io.StringIO()
    csv.writer(buf, delimiter=";", lineterminator="\n").writerows(csv.reader(io.StringIO(text)))
    semi.write_text(buf.getvalue(), encoding="utf-8-sig")
    assert S.check(semi)["ok"]


def test_missing_files_stop_the_import_and_nothing_is_made(trial_src, tmp_path):
    from bokin_karaoke.trials import setlist as S
    rows = rows_of(trial_src)
    rows[1]["backing"] = "nguon/R02/khong-co.wav"
    rows[4]["mix"] = ""
    rows[5]["lyrics"] = ""
    rows[6]["suno_words"] = "https://example.invalid/a.json?token=abc"
    f = write_list(trial_src, "thieu-tep.csv", rows)
    res = S.check(f)
    assert not res["ok"]
    errs = "\n".join(res["errors"])
    assert "dòng 3 (R02): không thấy tệp nhạc đệm (cột backing): nguon/R02/khong-co.wav" in errs
    assert "dòng 7 (R06): thiếu lời duyệt (cột lyrics)" in errs
    assert "dòng 8 (R07): suno_words: ghi đường dẫn tệp trên máy" in errs
    assert "token=abc" not in json.dumps(res, ensure_ascii=False)  # the address is not copied into the report
    assert any(w.startswith("dòng 6 (R05): không có bản có giọng") for w in res["warnings"])  # a warning only
    with pytest.raises(S.SetError, match="danh sách còn lỗi"):
        S.make_projects(f, tmp_path / "lam")
    assert not (tmp_path / "lam").exists()
    assert not list(tmp_path.glob(".tmp-*"))


def test_one_song_is_never_in_both_groups(trial_src, tmp_path):
    from bokin_karaoke.importers.create import create_project
    from bokin_karaoke.trials import setlist as S
    base = rows_of(trial_src)

    def errors(rows, **kw):
        res = S.check(write_list(trial_src, "trung.csv", rows), **kw)
        return "\n".join(res["errors"]), res

    rows = [dict(r) for r in base]
    rows[3]["song_id"] = "S01"  # another take of the pilot's first song, held out
    e, _ = errors(rows)
    assert "ca khúc S01 có ở cả nhóm bài thử và nhóm giữ riêng" in e
    rows = [dict(r) for r in base] + [{**base[3], "recording_id": "R09", "song_id": "S09", "backing": base[0]["backing"]}]
    e, _ = errors(rows)
    assert "cùng tệp ở hai nhóm" in e and "R01" in e and "R09" in e
    flac = trial_src / "nguon" / "R01" / "dem-ban-flac.flac"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(trial_src / "nguon" / "R01" / "dem.wav"), str(flac)], check=True)
    rows = [dict(r) for r in base] + [{**base[3], "recording_id": "R09", "song_id": "S09",
                                       "backing": "nguon/R01/dem-ban-flac.flac"}]
    e, _ = errors(rows)
    assert "cùng nội dung âm thanh ở hai nhóm" in e  # the same sound in another container
    shutil.copy(trial_src / "nguon" / "R01" / "loi.txt", trial_src / "nguon" / "R04" / "loi-khac-ten.txt")
    rows = [dict(r) for r in base]
    rows[3]["lyrics"] = "nguon/R04/loi-khac-ten.txt"
    e, _ = errors(rows)
    assert "dòng 2 (R01) và dòng 5 (R04): lời trùng 100%" in e and "ở hai nhóm" in e
    rows = [dict(r) for r in base]
    rows[4]["title"] = rows[0]["title"]
    _, res = errors(rows)
    assert res["ok"] and any("cùng tên bài ở hai nhóm" in w for w in res["warnings"])  # titles only warn
    # a song already timed by the machine and approved is not an independent gold
    d = trial_src / "nguon" / "R02"
    approved = tmp_path / "da-duyet"
    create_project(approved, title="Bài đã duyệt (giả)", backing=d / "dem.wav", lyrics=d / "loi.txt",
                   timing=d / "suno-words.json", split_voice=False)
    e, _ = errors([dict(r) for r in base], exclude=[approved])
    assert "dòng 3 (R02): trùng bài loại trừ 'Bài đã duyệt (giả)' (cùng tệp)" in e
    # the counts of the plan
    e, _ = errors([dict(r) for r in base if r["recording_id"] not in ("R03", "R08")])
    assert "nhóm bài thử (pilot) cần 3 bài, mới có 2" in e
    assert "nhóm bài giữ riêng (holdout) cần ít nhất 5 bài, mới có 4" in e


def test_the_two_projects_of_a_recording(trial_work, trial_src):
    from bokin_karaoke.core import model
    from bokin_karaoke.core.store import ProjectStore
    from bokin_karaoke.trials import setlist as S
    s = S.load_set(trial_work)
    assert len(s["rows"]) == 8 and {r["split"] for r in s["rows"]} == {"pilot", "holdout"}
    may = ProjectStore(trial_work / "R01-may")
    p = may.load()
    assert p["song"]["song_id"] == "S01" and p["song"]["recording_id"] == "R01"
    assert [i["kind"] for i in p["imports"]] == ["suno-words"]  # M1, kept in history/import.json.gz
    assert may.imported() is not None
    g = ProjectStore(trial_work / "R01-chuan").load()
    assert g["imports"] == [] and all(t.get("start_ms") is None for _, t in model.all_tokens(g))  # to tap by ear
    assert [t["id"] for _, t in model.all_tokens(g)] == [t["id"] for _, t in model.all_tokens(p)]
    assert g["assets"]["backing"]["sha256"] == p["assets"]["backing"]["sha256"]
    # the gold project took the machine project's clock checks (same files, same hashes): the tapper hears the voice
    from bokin_karaoke.render.package import preview_audio
    assert set(g["sync"]) == set(p["sync"]) == {"mix", "vocal_guide"} and g["sync"]["mix"] == p["sync"]["mix"]
    for role in ("mix", "vocal_guide"):
        assert preview_audio(g, trial_work / "R01-chuan", role).is_file()
    # the sources were only read: nothing new beside them (another test adds a FLAC copy on purpose)
    made = {x.name for x in (trial_src / "nguon" / "R01").iterdir()} - {"dem-ban-flac.flac"}
    assert made == {"bai-thu.json", "co-giong.wav", "dem.wav", "giong.wav", "loi.txt", "moc-chuan.json", "phach.json",
                    "suno-words.json"}


# --- rights and the line review -------------------------------------------------------------------------------------------

def _ledger(folder: Path, rows: list[dict]) -> Path:
    from bokin_karaoke.core.rights import FIELDS
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=list(FIELDS), lineterminator="\n")
    w.writeheader()
    for r in rows:
        w.writerow({k: r.get(k, "") for k in FIELDS})
    f = folder / "quyen.csv"
    f.write_text(buf.getvalue(), encoding="utf-8")
    return f


def test_without_rights_only_an_internal_preview(work, trial_src):
    from bokin_karaoke.core import gates as G
    from bokin_karaoke.core.store import ProjectStore
    from bokin_karaoke.trials import setlist as S
    folder = work / "R01-may"
    ev = G.evaluate(folder, ProjectStore(folder).load())
    assert ev["gates"]["xem_thu"]["ok"], ev["gates"]["xem_thu"]
    assert "chỉ xem thử nội bộ" in ev["gates"]["xem_thu"]["notes"][0]
    assert "chưa có hồ sơ quyền của bài (quyen.csv)" in ev["gates"]["giao"]["blockers"]
    # a row that allows only the internal preview: still preview only
    row = {"song_id": "S01", "asset_role": "work", "internal_preview": "yes", "status": "approved", "proof_ref": "Q1"}
    led = _ledger(work, [row])
    ev = G.evaluate(folder, ProjectStore(folder).load())
    assert ev["gates"]["xem_thu"]["ok"] and not ev["gates"]["giao"]["ok"]
    assert any(b.startswith("làm video karaoke (nhạc và lời): dòng Q1 không cho") for b in ev["gates"]["giao"]["blockers"])
    res = S.check(trial_src / "danh-sach.csv", ledger=led)
    r1 = next(x for x in res["rows"] if x["recording_id"] == "R01")
    assert r1["rights"].startswith("chỉ xem thử nội bộ (làm video karaoke (nhạc và lời): dòng Q1 không cho")
    assert next(x for x in res["rows"] if x["recording_id"] == "R02")["rights"].startswith("chỉ xem thử nội bộ (chưa có dòng")
    # a row that refuses even the internal preview: the list does not pass, the preview gate is closed
    led = _ledger(work, [{**row, "internal_preview": "no"}])
    res = S.check(trial_src / "danh-sach.csv", ledger=led)
    assert not res["ok"] and any("R01): bảng quyền không cho xem thử nội bộ" in e for e in res["errors"])
    ev = G.evaluate(folder, ProjectStore(folder).load())
    assert not ev["gates"]["xem_thu"]["ok"]


def test_an_edit_to_one_line_reopens_that_line_only(work):
    from bokin_karaoke.core import gates as G
    from bokin_karaoke.core.review import queue
    from bokin_karaoke.core.store import ProjectStore
    from bokin_karaoke.core.validate import check, listening_status
    folder = work / "R01-may"
    st = ProjectStore(folder)
    p = st.load()
    p, _ = st.edit(p["revision"], [{"op": "listen", "ok": True, "by": "Người nghe (giả)"}])
    assert listening_status(p)["state"] == "approved"
    gold_rev = ProjectStore(work / "R01-chuan").load()["revision"]
    p, _ = st.edit(p["revision"], [{"op": "nudge_line", "line_id": "L02", "delta_ms": 20}])
    ls = listening_status(p)
    assert ls["state"] == "stale" and ls["scope"] == "lines" and ls["lines"] == ["L02"]
    states = {x["line_id"]: x["state"] for x in queue(p, check(p, official=True))}
    assert len(states) >= 3 and states.pop("L02") == "stale" and set(states.values()) == {"ok"}
    ev = G.evaluate(folder, p)
    assert any("cần nghe lại 1 câu (L02)" in b for b in ev["gates"]["giao"]["blockers"])
    # an edit that reaches into the line before reopens both: the scope is what changed, not what was clicked
    order = [t for line in p["lines"] for t in line["tokens"]]
    l2_end = [t for t in order if t["id"].startswith("L02")][-1]["end_ms"]
    l3 = next(t for t in order if t["id"].startswith("L03"))
    gap = l3["start_ms"] - l2_end
    assert 0 < gap + 30 <= 1000
    p, _ = st.edit(p["revision"], [{"op": "nudge_line", "line_id": "L03", "delta_ms": -(gap + 30)}])
    assert listening_status(p)["lines"] == ["L02", "L03"]
    # heard again: the song is approved again without hearing the other lines
    for lid in listening_status(p)["lines"]:
        p, _ = st.edit(p["revision"], [{"op": "review_line", "line_id": lid, "verdict": "ok", "by": "Người nghe (giả)"}])
    assert listening_status(p)["state"] == "approved"
    assert ProjectStore(work / "R01-chuan").load()["revision"] == gold_rev  # the gold project is not touched


# --- the error against the tapped marks ------------------------------------------------------------------------------------

def test_the_statistics_keep_missing_marks_in_the_denominator():
    from bokin_karaoke.trials.accuracy import NOT_MEASURED, _f, stats
    s = stats([-30, 10, 20, None, 50, -100, 40, 0, 15, 25, 35])
    assert (s["clear"], s["matched"], s["missing"]) == (11, 10, 1)
    assert s["signed_p50"] == 17.5 and s["abs_p50"] == 27.5
    assert s["abs_p90"] == 50 and s["abs_p95"] == 100 and s["abs_max"] == 100  # nearest rank
    assert s["coverage"] == 10 / 11 and s["within_50"] == 9 / 11 and s["within_150"] == 10 / 11
    empty = stats([])
    assert all(empty[k] is None for k in ("coverage", "signed_p50", "abs_p50", "abs_p95", "within_150"))
    assert _f(empty["abs_p95"]) == NOT_MEASURED and _f(0) == "0"
    assert stats([None, None])["coverage"] == 0 and stats([None, None])["abs_p50"] is None


def _expected(work: Path, rid: str) -> dict:
    """The errors of M1 at the starts, from the two projects directly"""
    import statistics

    from bokin_karaoke.aligners.bench import _p
    from bokin_karaoke.core import model
    from bokin_karaoke.core.store import ProjectStore
    m1 = {t["id"]: t for _, t in model.all_tokens(ProjectStore(work / f"{rid}-may").imported())}
    g = ProjectStore(work / f"{rid}-chuan").load()
    errs = [m1[t["id"]]["start_ms"] - t["start_ms"] for _, t in model.all_tokens(g)
            if t.get("locked") and m1[t["id"]].get("start_ms") is not None]
    a = sorted(abs(x) for x in errs)
    return {"signed": statistics.median(errs), "p50": statistics.median(a), "p95": _p(a, .95), "n": len(errs)}


def test_error_against_tapped_marks_and_chua_do_without_them(work, trial_src, tmp_path, monkeypatch):
    from bokin_karaoke.core.store import ProjectStore
    from bokin_karaoke.testing.trial_set import tap
    from bokin_karaoke.trials import accuracy as A
    from bokin_karaoke.trials import setlist as S
    counts = {rid: tap(work / f"{rid}-chuan", trial_src / "nguon" / rid / "moc-chuan.json", seed=i)
              for i, rid in enumerate(("R01", "R02", "R04"), 1)}
    assert all(c["clear"] and c["uncertain"] and c["unlabelled"] for c in counts.values())
    # a person corrects one line of R01 by ear: the corrected version is measured apart, M1 stays the imported marks
    st = ProjectStore(work / "R01-may")
    st.edit(st.load()["revision"], [{"op": "nudge_line", "line_id": "L02", "delta_ms": 20}])
    r = A.run(work, tmp_path / "do-1", methods=["M1", "ban-sua"])
    assert r["measured_songs"] == {"pilot": 2, "holdout": 0}
    assert r["skipped"]["R04"].startswith("chưa khóa cấu hình")
    rows = read_csv(tmp_path / "do-1" / "sai-so.csv")

    def row(rid, m, edge="đầu", kind="tất cả"):
        return next(x for x in rows if x["lan_hat"] == rid and x["cach"] == m and x["bien"] == edge and x["loai"] == kind)

    for rid in ("R01", "R02"):
        want, got = _expected(work, rid), row(rid, "M1")
        assert int(got["moc_ro"]) == counts[rid]["clear"] and int(got["co_du_doan"]) == want["n"]
        assert got["moc_chua_chac"] == str(counts[rid]["uncertain"])
        assert got["lech_co_dau_trung_vi_ms"] == A._f(float(want["signed"]))
        assert got["tuyet_doi_trung_vi_ms"] == A._f(float(want["p50"]))
        assert got["tuyet_doi_p95_ms"] == str(want["p95"])
        assert got["ket_qua"] == "đo được"
    assert 15 < float(row("R01", "M1")["lech_co_dau_trung_vi_ms"]) < 60  # the made-up Suno words are ~35 ms late
    # no tapped mark: "chưa đo", never a 0
    r3 = row("R03", "M1")
    assert r3["moc_ro"] == "0" and r3["lech_co_dau_trung_vi_ms"] == "chưa đo" and r3["tuyet_doi_p95_ms"] == "chưa đo"
    assert r3["ket_qua"].startswith("chưa đo: chưa có mốc rõ")
    r4 = row("R04", "M1")
    assert r4["ket_qua"] == "chưa đo: chưa khóa cấu hình (lệnh bo-thu khoa sau khi thử 3 bài)"
    assert r4["tuyet_doi_p95_ms"] == "chưa đo"
    # the corrected version is 20 ms later on L02 only
    marks = read_csv(tmp_path / "do-1" / "moc" / "R01.csv")
    for m in marks:
        if m["edge"] == "start" and m["m1_ms"]:
            assert int(m["final_ms"]) - int(m["m1_ms"]) == (20 if m["phrase_id"] == "L02" else 0)
    assert {m["quality"] for m in marks} == {"clear", "uncertain", "unlabelled"}
    assert all(m["gold_ms"] == "" for m in marks if m["quality"] == "unlabelled")
    # across songs each song counts once
    summ = read_csv(tmp_path / "do-1" / "tong-hop.csv")
    s = next(x for x in summ if x["tap"] == "pilot" and x["theo"] == "nhóm" and x["cach"] == "M1" and x["bien"] == "đầu")
    assert s["so_bai"] == "3" and s["bai_da_do"] == "2"
    assert float(s["tb_lech_co_dau_trung_vi_ms"]) == pytest.approx(
        (float(row("R01", "M1")["lech_co_dau_trung_vi_ms"]) + float(row("R02", "M1")["lech_co_dau_trung_vi_ms"])) / 2, abs=0.06)
    pairs = read_csv(tmp_path / "do-1" / "cap.csv")
    p1 = next(x for x in pairs if x["lan_hat"] == "R01" and x["bien"] == "đầu")
    assert int(p1["b_tot_hon"]) + int(p1["b_kem_hon"]) + int(p1["bang"]) == int(p1["moc_so_duoc"])
    people = read_csv(tmp_path / "do-1" / "nguoi.csv")
    assert {x["nguoi_nghe"] for x in people} == {"chờ người nghe duyệt"}  # listening is not graded here
    # the time plan beside what was done (no proposal taken yet: M1 everywhere)
    assert [(x["lan_hat"], x["nguoi_sua"], x["cach_giao"], x["cach_thuc_te"]) for x in people][:3] == [
        ("R01", "NV-A", "", "M1"), ("R02", "NV-B", "", "M1"), ("R03", "NV-A", "", "M1")]
    report = (tmp_path / "do-1" / "bao-cao.md").read_text(encoding="utf-8")
    assert "## Phần máy đo" in report and "## Phần cần người" in report
    with pytest.raises(S.SetError, match="không ghi đè"):
        A.run(work, tmp_path / "do-1")
    # lock after the pilot: the held-out songs are measured, with the locked methods only
    lock = S.lock_config(work, "Người khóa (giả)", methods=["M1"])
    assert [x["recording_id"] for x in lock["pilot"]] == ["R01", "R02", "R03"]
    with pytest.raises(S.SetError, match="đã khóa"):
        S.lock_config(work, "Người khóa (giả)", methods=["M1"])
    r = A.run(work, tmp_path / "do-2", methods=["M1", "duoi"])
    assert r["measured_songs"]["holdout"] == 1 and "R04" not in r["skipped"]
    rows = read_csv(tmp_path / "do-2" / "sai-so.csv")
    assert row("R04", "M1")["ket_qua"] == "đo được"
    assert row("R04", "duoi")["ket_qua"] == "chưa đo: không nằm trong cấu hình đã khóa"
    assert row("R01", "duoi", "đuôi")["ket_qua"] == "đo được"  # the pilot may still try other methods
    # the pipeline changed after the lock: the held-out numbers are not given
    real = S.config_digest()
    monkeypatch.setattr(S, "config_digest", lambda: {**real, "files": {**real["files"], "importers/timing.py": "0" * 64},
                                                    "sha256": "1" * 64})
    r = A.run(work, tmp_path / "do-3", methods=["M1"])
    assert r["measured_songs"]["holdout"] == 0 and "đã đổi sau khi khóa (importers/timing.py)" in r["skipped"]["R04"]
    log = [json.loads(x) for x in (work / "do.log.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [x["out"] for x in log] == ["do-1", "do-2", "do-3"]


def test_a_gold_project_with_machine_times_is_not_used(work, trial_src, tmp_path):
    from bokin_karaoke.core.store import ProjectStore
    from bokin_karaoke.importers.create import import_timing
    from bokin_karaoke.trials import accuracy as A
    st = ProjectStore(work / "R02-chuan")
    p = st.load()
    rev = p["revision"]
    import_timing(p, trial_src / "nguon" / "R02" / "suno-words.json")
    st.save(p, rev, timing=True, label="nhập mốc Suno vào dự án chuẩn (sai cách)")
    r = A.run(work, tmp_path / "do", methods=["M1"])
    assert "không phải chuẩn độc lập" in r["skipped"]["R02"]
    rows = read_csv(tmp_path / "do" / "sai-so.csv")
    assert all(x["ket_qua"].startswith("chưa đo: dự án mốc chuẩn đã nhập mốc Suno") for x in rows if x["lan_hat"] == "R02")


def test_the_command_line(trial_src, tmp_path):
    r = run_cli("bo-thu", "mau", tmp_path / "danh-sach.csv")
    assert json.loads(r.stdout)["columns"][0] == "recording_id"
    assert run_cli("bo-thu", "mau", tmp_path / "danh-sach.csv", check=False).returncode == 2  # not over it
    r = run_cli("bo-thu", "kiem", trial_src / "danh-sach.csv", "--ra", tmp_path / "kiem")
    assert json.loads(r.stdout)["ok"] and (tmp_path / "kiem" / "kiem.json").is_file()
    r = run_cli("bo-thu", "kiem", tmp_path / "danh-sach.csv", check=False)  # the template's example files are not there
    assert r.returncode == 2 and "không thấy tệp nhạc đệm" in r.stdout


# --- ready to start? (bo-thu san-sang: read only) -------------------------------------------------------------------------

def snapshot(*roots: Path) -> dict:
    """Every file and folder under the roots: kind, size, time, bytes' hash"""
    import hashlib
    out = {}
    for root in roots:
        for f in sorted(Path(root).rglob("*")):
            st = f.lstat()
            out[str(f)] = (f.is_dir(), st.st_size, st.st_mtime_ns,
                           None if f.is_dir() else hashlib.sha256(f.read_bytes()).hexdigest())
    return out


def ready_ro(source: Path, *watched: Path, **kw) -> dict:
    """The readiness answer, checking that nothing under the watched folders changed while it was made"""
    from bokin_karaoke.trials import readiness as RD
    before = snapshot(*watched)
    r = RD.ready(source, **kw)
    assert snapshot(*watched) == before, "bo-thu san-sang changed a file"
    return r


def list_elsewhere(src: Path, dest: Path, change=None) -> Path:
    """The made set's list in another folder (absolute paths to the same sources), changed by `change`"""
    rows = rows_of(src)
    for r in rows:
        for col in ("backing", "mix", "vocal", "lyrics", "suno_words", "sung_lyrics", "gold"):
            if r.get(col):
                r[col] = str((src / r[col]).resolve())
    if change:
        change({r["recording_id"]: r for r in rows})
    dest.mkdir(parents=True, exist_ok=True)
    return write_list(dest, "danh-sach.csv", rows)


def items_by(r: dict) -> dict:
    return {(i["ma"], i["muc"]): i for i in r["items"]}


def to_fix(r: dict) -> dict:
    out: dict[str, set] = {}
    for i in r["items"]:
        if i["trang_thai"] == "loi":
            out.setdefault(i["ma"], set()).add(i["muc"])
    return out


def test_ready_for_the_trial_machine_and_what_people_confirm(trial_src, tmp_path):
    from bokin_karaoke.testing.trial_set import answer_all, write_rights
    from bokin_karaoke.trials import readiness as RD
    d = tmp_path / "dot"
    lst = list_elsewhere(trial_src, d)
    r = ready_ro(lst, trial_src, d)
    assert r["stage"] == "truoc-khi-nhap" and not r["ready"]
    # no rights ledger: every song is stopped by the machine, with the line to add
    assert r["verdict"] == "CHƯA ĐỦ: 9 việc máy kiểm phải sửa, 0 mục người trả lời không, 29 mục chờ người xác nhận"
    by = items_by(r)
    assert by[("R03", "quyen")]["trang_thai"] == "loi" and "song_id = S03" in by[("R03", "quyen")]["cach_xu_ly"]
    assert by[("*", "bang_quyen")]["trang_thai"] == "loi"
    assert by[("*", "nhom")]["noi_dung"] == "3 bài thử, 5 bài giữ riêng"
    assert by[("R01", "moc_chuan")]["trang_thai"] == "dat" and "NV-C gõ bằng tai trong R01-chuan" in by[("R01", "moc_chuan")]["noi_dung"]
    assert by[("*", "ke_hoach_thoi_gian")]["noi_dung"] == "đối chứng M1: 2 bài, cách mới: 3 bài"
    assert by[("*", "ffmpeg")]["trang_thai"] == "dat" and by[("*", "o_dia")]["trang_thai"] == "dat"
    # what the machine cannot tell is a person's, and waits for them
    people = [i for i in r["items"] if i["ai"] == "nguoi"]
    assert {i["muc"] for i in people} == set(RD.HUMAN_SONG) | set(RD.HUMAN_SET) and len(people) == 8 * 3 + 5
    assert all(i["trang_thai"] == "cho" for i in people)
    assert all(i["ai"] == "may" for i in r["items"] if i["trang_thai"] == "loi")

    write_rights(d / "quyen.csv", [f"S{k:02d}" for k in range(1, 9)])
    r = ready_ro(lst, trial_src, d)
    assert r["verdict"] == "MÁY KIỂM ĐẠT, CHỜ NGƯỜI XÁC NHẬN 29 MỤC"
    assert "đủ cho đợt đo" in items_by(r)[("R01", "quyen")]["noi_dung"]
    # the people's file: made by the command, never over an old one, answered by the people
    conf = d / "xac-nhan.csv"
    run_cli("bo-thu", "xac-nhan", lst, conf)
    assert run_cli("bo-thu", "xac-nhan", lst, conf, check=False).returncode == 2
    assert len(read_csv(conf)) == 29 and all(not x["ket_qua"] for x in read_csv(conf))
    conf.write_bytes(answer_all(conf.read_text(encoding="utf-8")).encode("utf-8"))
    r = ready_ro(lst, trial_src, d)
    assert r["ready"] and r["verdict"] == "ĐỦ ĐIỀU KIỆN BẮT ĐẦU THỬ TRÊN MÁY NÀY"
    assert r["groups"] == {"pilot": {"ready": 3, "of": 3}, "holdout": {"ready": 5, "of": 5}}
    out = run_cli("bo-thu", "san-sang", lst, "--ra", tmp_path / "bao-cao")
    assert out.stdout.startswith("ĐỦ ĐIỀU KIỆN BẮT ĐẦU THỬ TRÊN MÁY NÀY")
    md = (tmp_path / "bao-cao" / "san-sang.md").read_text(encoding="utf-8")
    assert "## Máy kiểm" in md and "## Người xác nhận (máy không kiểm được)" in md
    assert {x["ai"] for x in read_csv(tmp_path / "bao-cao" / "san-sang.csv")} == {"máy", "người"}

    # a "no", an answer without a name, and answers given for files or people that changed since
    rows = read_csv(conf)
    for x in rows:
        if (x["ma"], x["muc"]) == ("R02", "chuan_doc_lap"):
            x.update(ket_qua="khong", ghi_chu="người gõ đã mở bản sửa")
        if (x["ma"], x["muc"]) == ("R05", "loi_khop"):
            x["nguoi"] = ""
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=list(rows[0]), lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    conf.write_text(buf.getvalue(), encoding="utf-8-sig")
    lst.unlink()
    lst = list_elsewhere(trial_src, d, lambda rs: rs["R06"].update(operator="NV-A"))
    r = ready_ro(lst, trial_src, d)
    by = items_by(r)
    assert r["verdict"].startswith("CHƯA ĐỦ: 0 việc máy kiểm phải sửa, 1 mục người trả lời không")
    assert by[("R02", "chuan_doc_lap")]["trang_thai"] == "khong" and "đã mở bản sửa" in by[("R02", "chuan_doc_lap")]["noi_dung"]
    assert by[("R05", "loi_khop")]["trang_thai"] == "cho" and "ghi tên người xác nhận" in by[("R05", "loi_khop")]["noi_dung"]
    assert all("đã đổi sau khi xác nhận" in by[("R06", m)]["noi_dung"] for m in RD.HUMAN_SONG)
    assert "đã đổi sau khi xác nhận" in by[("*", "phan_cong")]["noi_dung"]
    assert by[("R07", "loi_khop")]["trang_thai"] == "dat"
    assert {k for k, v in r["recordings"].items() if not v["ready"]} == {"R02", "R05", "R06"}
    out = run_cli("bo-thu", "san-sang", lst, check=False)
    assert out.returncode == 1 and "[R06] loi_khop, dem_cung_ban, chuan_doc_lap" in out.stdout


def test_ready_says_by_recording_what_is_missing_and_how(trial_src, tmp_path):
    import datetime as dt

    from bokin_karaoke.testing.trial_set import write_rights
    from bokin_karaoke.trials import readiness as RD
    d = tmp_path / "dot"

    def change(rs):
        rs["R02"]["backing"] = str(d / "nguon" / "khong-co.wav")
        rs["R03"]["gold_by"] = ""
        rs["R04"]["gold_by"] = rs["R04"]["operator"]
        rs["R05"]["time_arm"] = ""
        rs["R06"]["split"] = "pilot"
        rs["R07"]["song_id"] = "S01"
    lst = list_elsewhere(trial_src, d, change)
    soon = (dt.datetime.now(dt.UTC).date() + dt.timedelta(days=5)).isoformat()
    write_rights(d / "quyen.csv", ["S02", "S03", "S04", "S05"])
    rows = read_csv(d / "quyen.csv")
    rows.append(rows[0] | {"song_id": "S01", "proof_ref": "GIA-S01", "checked_by": "", "valid_until": soon})
    rows.append(rows[0] | {"song_id": "S06", "proof_ref": "GIA-S06", "status": "pending"})
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=list(rows[0]), lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    (d / "quyen.csv").write_text(buf.getvalue(), encoding="utf-8-sig")
    r = ready_ro(lst, trial_src, d)
    assert to_fix(r) == {"R01": {"both_groups"}, "R02": {"file_missing"}, "R03": {"moc_chuan"}, "R04": {"moc_chuan"},
                         "R05": {"cach_lam"}, "R06": {"quyen"}, "R07": {"both_groups"}, "R08": {"quyen"},
                         "*": {"pilot_count", "holdout_count"}}
    by = items_by(r)
    assert "chép tệp vào đúng chỗ" in by[("R02", "file_missing")]["cach_xu_ly"]
    assert "khong-co.wav" in by[("R02", "file_missing")]["noi_dung"]
    assert "chưa ghi người sẽ gõ" in by[("R03", "moc_chuan")]["noi_dung"]
    assert "cũng là người sửa mốc máy" in by[("R04", "moc_chuan")]["noi_dung"]
    assert "cột gold_by khác cột operator" in by[("R04", "moc_chuan")]["cach_xu_ly"]
    assert "M1 (đối chứng" in by[("R05", "cach_lam")]["cach_xu_ly"]
    assert "đang chờ" in by[("R06", "quyen")]["noi_dung"]
    assert "chưa có dòng nào của bài S08" in by[("R08", "quyen")]["noi_dung"]
    assert "song_id = S08" in by[("R08", "quyen")]["cach_xu_ly"]
    assert "đưa mọi lần hát của bài này về cùng một nhóm" in by[("R07", "both_groups")]["cach_xu_ly"]
    assert "cần ít nhất 5 bài, mới có 4" in by[("*", "holdout_count")]["noi_dung"]
    assert "có 4 bài (kế hoạch: 3)" in by[("*", "pilot_count")]["noi_dung"]  # a warning in kiem, a stop here
    assert by[("R01", "quyen")]["trang_thai"] == "dat"  # the song's row allows it, but:
    assert by[("R01", "quyen_han")]["trang_thai"] == "canh_bao" and soon in by[("R01", "quyen_han")]["noi_dung"]
    assert by[("R01", "quyen_nguoi_kiem")]["trang_thai"] == "canh_bao"
    assert not r["ready"] and r["groups"]["pilot"]["ready"] == 0

    # the time plan alone: the held-out songs all one way, a person doing only one way
    plan = [{"recording_id": f"R{k}", "split": "holdout", "operator": "NV-A" if k < 3 else "NV-B", "time_arm": arm,
             "order": str(k)} for k, arm in enumerate(("M1", "M1", "M1", "M1", "M1"))]
    items = []
    RD._plan_items(items, plan)
    assert [i["trang_thai"] for i in items if i["muc"] == "ke_hoach_thoi_gian"] == ["loi"]
    plan[0]["time_arm"] = plan[3]["time_arm"] = "moi"
    items = []
    RD._plan_items(items, plan)
    by = {i["muc"]: i for i in items if i["ma"] == "*"}
    assert by["ke_hoach_thoi_gian"]["trang_thai"] == "dat" and "nguoi_hai_cach" not in by
    plan[3]["time_arm"] = "M1"
    items = []
    RD._plan_items(items, plan)
    assert "NV-B" in {i["muc"]: i for i in items if i["ma"] == "*"}["nguoi_hai_cach"]["noi_dung"]


def test_ready_to_measure_the_working_folder(work, trial_src, tmp_path):
    import gzip

    from bokin_karaoke.core.store import ProjectStore
    from bokin_karaoke.testing.trial_set import answer_all, tap, write_rights
    from bokin_karaoke.trials import readiness as RD
    from bokin_karaoke.trials import setlist as S
    d = tmp_path / "giay"
    d.mkdir()
    write_rights(d / "quyen.csv", [f"S{k:02d}" for k in range(1, 9)])
    res = S.check(trial_src / "danh-sach.csv", ledger=d / "quyen.csv")
    (d / "xac-nhan.csv").write_bytes(answer_all(RD.confirm_template(res)).encode("utf-8"))
    kw = {"ledger": d / "quyen.csv", "confirm": d / "xac-nhan.csv"}
    r = ready_ro(work, trial_src, work, d, **kw)
    assert r["stage"] == "truoc-khi-do" and not r["ready"]
    assert to_fix(r) == {f"R0{k}": {"moc_chuan_go"} | ({"cau_hinh"} if k > 3 else set()) for k in range(1, 9)}
    assert items_by(r)[("R01", "moc_chuan_go")]["noi_dung"] == "R01-chuan: chưa gõ tiếng nào"

    for k in (1, 3):
        tap(work / f"R0{k}-chuan", trial_src / "nguon" / f"R0{k}" / "moc-chuan.json", seed=k)
    # R02: the gold taken from the machine's times instead of tapped by ear
    with gzip.open(work / "R02-may" / "history" / "import.json.gz", "rt", encoding="utf-8") as g:
        m1 = json.loads(g.read())
    st = ProjectStore(work / "R02-chuan")
    p = st.load()
    toks = [t for line in m1["lines"] for t in line["tokens"] if t.get("start_ms") is not None]
    st.edit(p["revision"], [{"op": "set_token", "id": t["id"], "start_ms": t["start_ms"], "end_ms": t["end_ms"],
                             "source": "manual"} for t in toks] + [{"op": "lock", "ids": [t["id"] for t in toks]}])
    # R05 is a control song (M1): a machine proposal was taken there all the same
    f = work / "R05-may" / "project.json"
    p = json.loads(f.read_text(encoding="utf-8"))
    p["proposals_applied"] = [{"model": "duoi", "at": "2026-12-23T00:00:00+00:00", "ids": []}]
    f.write_text(json.dumps(p, ensure_ascii=False), encoding="utf-8")
    # R04's separated voice changed after the import
    v = work / "R04-may" / "giong-tach.flac"
    v.write_bytes(v.read_bytes() + b"\0")
    r = ready_ro(work, trial_src, work, d, **kw)
    by = items_by(r)
    assert r["recordings"]["R01"]["ready"] and r["recordings"]["R03"]["ready"]
    assert by[("R01", "moc_chuan_go")]["trang_thai"] == "canh_bao"  # some syllables left unlocked: said only
    assert "có vẻ chép từ mốc máy" in by[("R02", "moc_chuan_go")]["noi_dung"]
    assert "không còn là đối chứng" in by[("R05", "cach_lam_thuc")]["noi_dung"]
    assert "giong-tach.flac" in by[("R04", "tep_du_an")]["noi_dung"]
    assert r["groups"]["pilot"] == {"ready": 2, "of": 3}

    S.lock_config(work, "NV-C (giả)", methods=["M1", "duoi"])
    r = ready_ro(work, trial_src, work, d, **kw)
    assert not any("cau_hinh" in v for v in to_fix(r).values())
    assert items_by(r)[("*", "cau_hinh")]["trang_thai"] == "dat"
    with pytest.raises(RD.ReadyError, match="không phải thư mục đợt đo"):
        RD.ready(tmp_path)
    with pytest.raises(RD.ReadyError, match="không thấy tệp xác nhận"):
        RD.ready(work, confirm=d / "khong-co.csv", check_machine=False)
