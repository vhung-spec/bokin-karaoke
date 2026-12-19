"""K5: the batch queue on disk (one job at a time, a wrong job does not stop the others, a killed runner recovers,
only the failed job runs again) and packing after the licence check. Made-up songs only."""

from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import sys
import time
import zipfile
from pathlib import Path

import pytest

from conftest import ROOT, has_ffmpeg, run_cli

from bokin_karaoke import pack
from bokin_karaoke.importers.create import create_project
from bokin_karaoke.jobs.batch import Batch, BatchError, FileLock

needs_ffmpeg = pytest.mark.skipif(not has_ffmpeg(), reason="cần FFmpeg")


@pytest.fixture(scope="module")
def tiny_song(tmp_path_factory) -> Path:
    from bokin_karaoke.testing.synth import make
    d = tmp_path_factory.mktemp("bai-ngan-lo")
    make(d, seconds=46)
    return d


def _project(base: Path, song: Path, i: int) -> Path:
    d = base / f"bai-{i:02}"
    d.mkdir(parents=True)
    shutil.copyfile(song / "dem.wav", d / "nhac-dem.wav")
    create_project(d, title=f"Bài {i:02}", backing=d / "nhac-dem.wav", lyrics=song / "loi.txt",
                   timing=song / "suno-words.json", project_id=f"lo-{i:02}")
    return d


def test_queue_states_without_rendering(tmp_path, tiny_song):
    lo = tmp_path / "lo"
    with pytest.raises(BatchError, match="không có lô"):
        Batch(lo)
    b = Batch(lo, create=True)
    a = _project(tmp_path / "du-an", tiny_song, 1)
    first = b.add(a)
    assert first["id"] == 1 and not first["warnings"]
    assert b.add(a)["skipped"] == "đã có trong hàng đợi"  # the same song and options once
    assert b.add(a, with_guide=True)["id"] == 2
    with pytest.raises(BatchError, match="không đọc được dự án"):
        b.add(tmp_path / "khong-co")
    assert b.cancel([2])[0]["state"] == "đã hủy"
    assert b.retry() == []  # nothing failed
    assert b.retry([2]) == [2]
    with pytest.raises(BatchError, match="chỉ chạy lại việc lỗi"):
        b.retry([1])
    s = b.summary()
    assert s["counts"]["chờ"] == 2 and s["runner"] == "không chạy"
    # one runner per batch
    lock = FileLock(lo / "lo.lock")
    assert lock.try_acquire()
    try:
        with pytest.raises(BatchError, match="đang được một cửa sổ khác chạy"):
            b.run()
    finally:
        lock.release()
    # a batch made by a newer app is refused, not misread
    with b.db() as c:
        c.execute("UPDATE meta SET value='99' WHERE key='schema'")
    with pytest.raises(BatchError, match="bản app mới hơn"):
        Batch(lo)


@needs_ffmpeg
def test_a_wrong_job_does_not_stop_the_batch_and_only_it_runs_again(tmp_path, tiny_song):
    projects = [_project(tmp_path / "du-an", tiny_song, i) for i in range(1, 4)]
    bad = projects[1] / "nhac-dem.wav"
    keep = tmp_path / "dung.wav"
    shutil.move(bad, keep)
    subprocess.run(["ffmpeg", "-v", "error", "-i", str(keep), "-t", "40", "-c", "copy", str(bad)], check=True)
    lo = tmp_path / "lo"
    r = run_cli("lo", "them", lo, *projects)
    added = json.loads(r.stdout)
    assert not added[0]["warnings"] and any("mã băm" in w for w in added[1]["warnings"])  # told when added
    r = run_cli("lo", "chay", lo, check=False)
    assert r.returncode == 1  # not every job ended well
    got = json.loads(r.stdout)
    assert [x["state"] for x in got["ran"]] == ["xong", "lỗi", "xong"]
    assert "mã băm" in got["ran"][1]["error"]
    b = Batch(lo)
    j2 = b.job(2)
    assert Path(j2["log"]).is_file() and "mã băm" in Path(j2["log"]).read_text(encoding="utf-8")
    shutil.copyfile(keep, bad)  # fixed
    assert json.loads(run_cli("lo", "chay-lai", lo).stdout)["queued_again"] == [2]
    got = json.loads(run_cli("lo", "chay", lo).stdout)
    assert [x["id"] for x in got["ran"]] == [2] and got["counts"]["xong"] == 3
    jobs = {j["id"]: j for j in b.jobs()}
    assert [jobs[i]["attempts"] for i in (1, 2, 3)] == [1, 2, 1]
    for j in jobs.values():
        out = Path(j["output"])
        man = json.loads((out / "render_manifest.json").read_text(encoding="utf-8"))
        assert all(v["checks"]["ok"] for v in man["outputs"].values() if "checks" in v)
        assert len([x for x in out.parent.iterdir()]) == 1  # one export per song, nothing half done
    lines = [json.loads(x) for x in (lo / "lo.log").read_text(encoding="utf-8").splitlines()]
    assert [x["what"] for x in lines if x["job"] == 2] == ["thêm", "bắt đầu", "lỗi", "chạy lại", "bắt đầu", "xong"]
    shown = json.loads(run_cli("lo", "xem", lo).stdout)
    assert shown["counts"]["xong"] == 3 and shown["runner"] == "không chạy"


@needs_ffmpeg
@pytest.mark.skipif(os.name == "nt", reason="tắt cả nhóm tiến trình kiểu POSIX")
def test_a_killed_runner_recovers(tmp_path, tiny_song):
    projects = [_project(tmp_path / "du-an", tiny_song, i) for i in range(1, 3)]
    lo = tmp_path / "lo"
    b = Batch(lo, create=True)
    for d in projects:
        b.add(d)
    # 1) the runner alone is killed: the job's own process goes on, and the next runner waits for it, not redo it
    proc = subprocess.Popen([sys.executable, "-m", "bokin_karaoke", "lo", "chay", str(lo), "--toi-da", "1"], cwd=ROOT,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    t0 = time.time()
    while not (b.job(1)["state"] == "running" and b.job(1)["pid"]) and time.time() - t0 < 120:
        time.sleep(0.1)
    os.kill(proc.pid, signal.SIGKILL)
    proc.wait()
    r = b.run(max_jobs=0)  # recovery only
    assert r["ran"] == [] and b.job(1)["state"] == "done" and b.job(1)["attempts"] == 1
    # 2) the runner and the job's process are killed together: the job goes back to the queue, half-done output is removed
    proc = subprocess.Popen([sys.executable, "-m", "bokin_karaoke", "lo", "chay", str(lo)], cwd=ROOT,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    log2 = lo / "log" / "viec-2-lan-1.log"
    t0 = time.time()
    while time.time() - t0 < 120 and not (log2.is_file() and "2/5" in log2.read_text(encoding="utf-8")):
        time.sleep(0.1)
    time.sleep(1)
    os.killpg(proc.pid, signal.SIGKILL)
    proc.wait()
    assert b.job(2)["state"] == "running"
    assert list((projects[1] / "xuat").glob(".tmp-*-lo2"))
    r = b.run()
    assert [x["id"] for x in r["ran"]] == [2] and r["ran"][0]["state"] == "xong" and b.job(2)["attempts"] == 2
    assert not list((projects[1] / "xuat").glob(".tmp-*"))
    with b.db() as c:
        ev = [dict(x) for x in c.execute("SELECT * FROM events WHERE what='khôi phục'")]
    assert len(ev) == 1 and ev[0]["job"] == 2 and json.loads(ev[0]["detail"])["removed"]


def test_a_job_checks_it_renders_the_song_it_was_given(tmp_path, tiny_song):
    from bokin_karaoke.jobs.batch import run_job
    b = Batch(tmp_path / "lo", create=True)
    a = _project(tmp_path / "du-an", tiny_song, 1)
    b.add(a)
    b.add(_project(tmp_path / "du-an", tiny_song, 2))
    j = b._claim()
    assert j["state"] == "running" and j["attempts"] == 1
    assert run_job(b.folder, 1, attempt=7) == 3 and b.job(1)["state"] == "running"  # not this attempt: leaves
    # the folder now holds another song (moved, renamed): found by the project's own id, not rendered
    p = json.loads((a / "project.json").read_text(encoding="utf-8"))
    p["project_id"] = "bai-khac"
    (a / "project.json").write_text(json.dumps(p, ensure_ascii=False), encoding="utf-8")
    assert run_job(b.folder, 1, attempt=1) == 0
    assert b.job(1)["state"] == "failed" and "dự án khác" in b.job(1)["error"]
    j = b._claim()
    assert b.cancel([2])[0]["state"] == "đang dừng" and b.job(2)["cancel"] == 1


def test_licences_checked_before_packing(tmp_path, monkeypatch):
    rows = pack.check_licences()
    names = {r["thu_vien"].lower() for r in rows}
    assert {"numpy", "fastapi", "uvicorn", "pillow", "fonttools", "starlette", "pydantic"} <= names
    assert "pytest" not in names  # test tools are not shipped
    assert all(r["dat"] for r in rows), [r for r in rows if not r["dat"]]
    # a library under a licence not accepted stops the packing
    real = pack.licence_of
    monkeypatch.setattr(pack, "licence_of", lambda d: ("GPL-3.0-only", ["GPL-3.0-only"]) if d.metadata["Name"] == "h11"
                        else real(d))
    with pytest.raises(pack.PackError, match="h11"):
        pack.pack(tmp_path / "goi")
    assert not (tmp_path / "goi").exists()


def test_pack_never_ships_weights_or_keys(tmp_path):
    w = tmp_path / "model.safetensors"
    w.write_bytes(b"0" * 10)
    k = tmp_path / "ghi-chu.txt"
    k.write_text("token hf_" + "a" * 34, encoding="utf-8")
    ok = tmp_path / "ok.txt"
    ok.write_text("không có gì", encoding="utf-8")
    problems = pack.check_files([w, k, ok], tmp_path)
    assert any("trọng số" in p for p in problems) and any("khóa bí mật" in p for p in problems)
    assert len(problems) == 2


@pytest.mark.skipif(not (ROOT / ".git").exists(), reason="cần bản lấy bằng git")
def test_pack_makes_a_zip_and_never_overwrites(tmp_path):
    r = pack.pack(tmp_path / "goi", log=lambda s: None)
    z = Path(r["zip"])
    with zipfile.ZipFile(z) as f:
        names = f.namelist()
        top = names[0].split("/")[0]
        man = json.loads(f.read(f"{top}/goi.json"))
        assert f"{top}/GIAY-PHEP.md" in names and f"{top}/bokin_karaoke/cli.py" in names
        assert f"{top}/fonts/NOTICE_Noto.txt" in names
        lock = f.read(f"{top}/requirements-khoa.txt").decode("utf-8")
        assert all(f"{r['thu_vien']}=={r['phien_ban']}" in lock for r in man["licences"])
        assert not any(n.endswith("CLAUDE.md") or "/.venv" in n or n.endswith(".safetensors") for n in names)
    assert man["version"] and man["licences"] and len(man["files"]) == r["files"]
    assert not list((tmp_path / "goi").glob(".tmp-*"))
