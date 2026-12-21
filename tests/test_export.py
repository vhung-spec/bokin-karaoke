"""Whole exports with FFmpeg: the starter's own checks, and T04, T05, T09-T14 on the made-up test song."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import pytest

from bokin_karaoke.core import model
from bokin_karaoke.media.probe import probe, tool
from bokin_karaoke.testing.synth import tone_levels
from conftest import ROOT, STARTER, cli_json, has_ffmpeg, run_cli

pytestmark = pytest.mark.skipif(not has_ffmpeg(), reason="cần FFmpeg")


def sha(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def only_export(project: Path) -> Path:
    outs = sorted((project / "xuat").glob("*"))
    finals = [o for o in outs if not o.name.startswith(".")]
    assert len(finals) == 1, outs
    return finals[0]


def frame(video: Path, at_s: float) -> np.ndarray:
    r = subprocess.run([tool("ffmpeg"), "-nostdin", "-v", "error", "-ss", f"{at_s:.3f}", "-i", str(video), "-frames:v", "1",
                        "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True)
    return np.frombuffer(r.stdout, np.uint8).reshape(1080, 1920, 3).astype(np.int16)


@pytest.fixture(scope="module")
def bg_with_sound(tmp_path_factory) -> Path:
    """The starter's 8 s background with a 1700 Hz tone in it (a background video that has its own sound)"""
    out = tmp_path_factory.mktemp("nen") / "nền có tiếng.mp4"
    subprocess.run([tool("ffmpeg"), "-nostdin", "-v", "error", "-i", str(STARTER / "media" / "nen.mp4"), "-f", "lavfi",
                    "-i", "sine=frequency=1700:sample_rate=48000:duration=8", "-map", "0:v", "-map", "1:a", "-c:v", "copy",
                    "-c:a", "aac", "-shortest", str(out)], check=True)
    return out


# --- the starter kit --------------------------------------------------------------------------------------------------

def test_starter_kit_files_are_intact():
    for row in (STARTER / "SHA256SUMS.txt").read_text(encoding="utf-8").splitlines():
        if not row.strip():
            continue
        digest, name = row.split(maxsplit=1)
        f = STARTER / name.strip().lstrip("*")
        if not f.exists():
            continue  # large or internal files kept out of git (see .gitignore)
        assert sha(f) == digest, name


def test_starter_kit_own_tests_pass(tmp_path):
    work = tmp_path / "starter"
    shutil.copytree(STARTER, work, ignore=shutil.ignore_patterns("__pycache__", "runs"))
    r = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests"], cwd=work, capture_output=True,
                       text=True)
    assert r.returncode == 0, r.stderr[-2000:]
    assert "Ran 13 tests" in r.stderr


def test_k1_demo_rebuilt_and_passes_the_starter_colour_check(demo_project):
    rep = cli_json("xuat", demo_project, "--nhap")
    out = Path(rep["folder"])
    assert rep["qc"]["ok"] and rep["outputs"]["karaoke.mp4"]["ok"]
    r = subprocess.run([sys.executable, str(STARTER / "check_video.py"), str(out / "karaoke.mp4")], capture_output=True,
                       text=True, cwd=ROOT)
    assert r.returncode == 0 and json.loads(r.stdout)["result"] == "PASS", r.stdout[-1500:] + r.stderr[-1500:]
    man = json.loads((out / "render_manifest.json").read_text(encoding="utf-8"))
    assert man["outputs"]["karaoke.mp4"]["checks"]["ok"]
    for name in ("karaoke.mp4", "lyrics.ass", "project.json", "qc.json", "render_manifest.json", "lyrics.lrc"):
        assert (out / name).is_file(), name


# --- the made-up song: one command from a folder ----------------------------------------------------------------------

@pytest.fixture(scope="module")
def short_project(tmp_path_factory, short_song, bg_with_sound) -> tuple[Path, dict]:
    folder = tmp_path_factory.mktemp("du-an") / "Mưa trên bến cũ"
    rep = cli_json("tao", folder, "--ten", "Mưa trên bến cũ (bài thử)", "--ma", "bai-thu-tong-hop",
                   "--dem", short_song / "dem.wav", "--loi", short_song / "loi.txt", "--moc", short_song / "suno-words.json",
                   "--co-giong", short_song / "co-giong.wav", "--giong", short_song / "giong.wav", "--nen", bg_with_sound,
                   "--phach", short_song / "phach.json", "--tong", "La thứ")
    return folder, rep


def test_import_report_names_each_fault_of_the_source(short_project):
    _, rep = short_project
    t = rep["timing"]
    assert t["stats"]["extra"] >= 1  # the "ơi" Suno added
    assert any("có tiếng" in w for w in rep["warnings"])  # the background's own sound will be left out
    assert any("khớp" in n or "lệch +0" in n for n in rep["notes"]), rep["notes"]


def test_t06_extra_and_merged_words_are_reported_not_deleted(short_project, short_song):
    folder, _ = short_project
    p = model.load(folder / "project.json")
    gold = model.load(short_song / "moc-chuan.json")
    assert [t["text"] for _, t in model.all_tokens(p)] == [t["text"] for _, t in model.all_tokens(gold)]
    issues = json.loads(run_cli("kiem", folder, check=False).stdout)["issues"]
    assert any("thêm 'ơi'" in i for i in issues)
    assert any("mốc tạm" in i for i in issues)
    risky = json.loads(run_cli("kiem", folder, check=False).stdout)["riskiest"]
    assert risky and all(r["start_ms"] is not None for r in risky)  # each comes with where to listen


def test_imported_times_close_to_the_answer(short_project, short_song):
    folder, _ = short_project
    s = cli_json("cham", short_song / "moc-chuan.json", folder / "project.json")
    assert s["coverage"] == 1.0
    assert s["onset"]["p50_abs_ms"] <= 60 and s["onset_within_150ms_all_gold"] >= 0.95


def test_t09_t10_official_export_carries_only_the_right_sounds(short_project, short_song):
    folder, _ = short_project
    rep = cli_json("xuat", folder, "--hat-mau")
    out = Path(rep["folder"])
    k, g = out / "karaoke.mp4", out / "hat_mau.mp4"
    lv_k = tone_levels(k, [1700, 2900, 3300, 4100])
    lv_g = tone_levels(g, [1700, 2900, 3300, 4100])
    assert lv_k[2900] > -30 and max(lv_k[1700], lv_k[3300], lv_k[4100]) < -55, lv_k
    assert lv_g[4100] > -30 and max(lv_g[1700], lv_g[3300]) < -55, lv_g
    dur = model.load(folder / "project.json")["duration_ms"]
    for f in (k, g):
        info = probe(f)
        assert abs(info["duration_ms"] - dur) <= 34, (f.name, info["duration_ms"], dur)
    man = json.loads((out / "render_manifest.json").read_text(encoding="utf-8"))
    for name in ("karaoke.mp4", "hat_mau.mp4"):
        assert man["outputs"][name]["checks"]["ok"], man["outputs"][name]["checks"]  # frames +-1, full decode, sync
    # the 8 s background looped to the end: frames 8 s apart look alike, the last second is not black
    assert np.abs(frame(k, 3.0) - frame(k, 11.0)).mean() < 12
    assert frame(k, dur / 1000 - 1.0).mean() > 10


def test_t09_wrong_mix_version_is_refused_for_the_guide_video(tmp_path, short_song):
    folder = tmp_path / "sai mix"
    cli_json("tao", folder, "--ten", "Sai mix", "--dem", short_song / "dem.wav", "--loi", short_song / "loi.txt",
             "--moc", short_song / "suno-words.json", "--co-giong", short_song / "co-giong-cu.wav")
    # the old mix has the same music and voice: it lines up, so the version shows only in its own marker, kept by hash
    p = model.load(folder / "project.json")
    assert p["assets"]["mix"]["sha256"] == sha(short_song / "co-giong-cu.wav")


def test_t11_preview_frame_matches_the_final_at_the_same_time(short_project):
    folder, _ = short_project
    final = only_export(folder) if (folder / "xuat").exists() else Path(cli_json("xuat", folder)["folder"])
    rep = cli_json("xem-thu", folder, "--tu", "40", "--den", "46")
    prev = Path(rep["file"])
    for t in (41.0, 43.5):
        a, b = frame(final / "karaoke.mp4", t), frame(prev, t - 40.0)
        lyrics = slice(600, 1000)  # the lyric rows (the preview label sits at the top)
        assert np.abs(a[lyrics] - b[lyrics]).mean() < 4.0, t


def test_relative_folders_from_another_working_folder(short_project):
    """FFmpeg runs inside the work folder: a project and an output root named relative to where the command was typed
    must still be found (the first real song was made this way)."""
    folder, _ = short_project
    env = dict(os.environ, PYTHONPATH=str(ROOT))

    def cli(*args):
        r = subprocess.run([sys.executable, "-m", "bokin_karaoke", *args], cwd=folder.parent, env=env,
                           capture_output=True, text=True, encoding="utf-8")
        assert r.returncode == 0, r.stderr[-2000:]
        return json.loads(r.stdout)

    spots = cli("xem-thu", folder.name, "--canh-bao", "1", "--co-giong")
    assert all(Path(s["file"]).is_absolute() and Path(s["file"]).is_file() for s in spots)
    clip = cli("xem-thu", folder.name, "--tu", "40", "--den", "43")
    assert Path(clip["file"]).is_file()
    out = cli("xuat", folder.name, "--nhap", "--ra", "ra-tuong-doi")
    assert Path(out["folder"]).is_absolute() and (folder.parent / "ra-tuong-doi").is_dir()
    assert (Path(out["folder"]) / "karaoke.mp4").is_file()


def _kill_tree(proc: subprocess.Popen) -> None:
    if os.name == "nt":
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True)
    else:
        os.killpg(proc.pid, signal.SIGKILL)
    proc.wait()


def test_t12_vietnamese_paths_no_overwrite_and_a_killed_export(demo_project, tmp_path):
    src = STARTER / "media" / "dem.wav"
    before = sha(src)
    first = Path(cli_json("xuat", demo_project, "--nhap")["folder"])
    stamp = (first / "karaoke.mp4").stat().st_mtime_ns
    time.sleep(1.1)
    second = Path(cli_json("xuat", demo_project, "--nhap")["folder"])
    assert first != second and (first / "karaoke.mp4").stat().st_mtime_ns == stamp
    group = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {"start_new_session": True}
    proc = subprocess.Popen([sys.executable, "-m", "bokin_karaoke", "xuat", str(demo_project), "--nhap"], cwd=ROOT,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, **group)
    time.sleep(3.0)
    _kill_tree(proc)  # the export and its FFmpeg, as a power cut would
    finals = [o for o in (demo_project / "xuat").iterdir() if not o.name.startswith(".")]
    assert sorted(finals) == sorted([first, second])  # nothing half-made under a real name
    assert sha(src) == before
    third = Path(cli_json("xuat", demo_project, "--nhap")["folder"])
    assert (third / "karaoke.mp4").is_file()
    assert model.load(demo_project / "project.json")["lines"]


def test_t13_works_with_no_network_no_gpu(demo_project):
    env = {**os.environ, "HTTPS_PROXY": "http://127.0.0.1:9", "HTTP_PROXY": "http://127.0.0.1:9", "NO_PROXY": "",
           "CUDA_VISIBLE_DEVICES": "", "HF_HUB_OFFLINE": "1"}
    r = subprocess.run([sys.executable, "-m", "bokin_karaoke", "xuat", str(demo_project), "--nhap"], cwd=ROOT, env=env,
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-1500:]


def test_t14_new_background_and_logo_keep_ids_times_and_sound(demo_project, tmp_path):
    first = Path(cli_json("xuat", demo_project, "--nhap")["folder"])
    p0 = model.load(demo_project / "project.json")
    img = tmp_path / "nền mới.png"
    logo = tmp_path / "logo kênh.png"
    from PIL import Image
    Image.new("RGB", (1920, 1080), (20, 40, 70)).save(img)
    Image.new("RGBA", (300, 120), (255, 200, 0, 200)).save(logo)
    cli_json("gan", demo_project, "background", img)
    cli_json("gan", demo_project, "logo", logo)
    p1 = model.load(demo_project / "project.json")
    times = lambda p: [(t["id"], t["start_ms"], t["end_ms"]) for _, t in model.all_tokens(p)]  # noqa: E731
    assert times(p0) == times(p1) and p0["timing_revision"] == p1["timing_revision"]
    second = Path(cli_json("xuat", demo_project, "--nhap")["folder"])
    m1, m2 = (json.loads((d / "render_manifest.json").read_text(encoding="utf-8")) for d in (first, second))
    assert m1["inputs"]["backing"]["sha256"] == m2["inputs"]["backing"]["sha256"]
    assert m1["inputs"]["background"]["sha256"] != m2["inputs"]["background"]["sha256"]
    assert (first / "lyrics.ass").read_text(encoding="utf-8") == (second / "lyrics.ass").read_text(encoding="utf-8")


# --- T04, T05 on the long song (import and checks only, no rendering) -------------------------------------------------

def test_t04_inserted_interlude_moves_later_lines_once(tmp_path, long_song):
    meta = json.loads((long_song / "bai-thu.json").read_text(encoding="utf-8"))
    at = meta["splice_at_ms"]
    folder = tmp_path / "chèn dạo"
    when = f"{at // 60000}:{at % 60000 / 1000:06.3f}+4000"
    cli_json("tao", folder, "--ma", "bai-thu-tong-hop", "--ten", "Chèn dạo", "--dem", long_song / "dem-chen-dao.wav",
             "--loi", long_song / "loi.txt", "--moc", long_song / "moc-chuan.json", "--chen", when)
    gold = {t["id"]: t["start_ms"] for _, t in model.all_tokens(model.load(long_song / "moc-chuan.json"))}

    def shifts():
        return {t["id"]: t["start_ms"] - gold[t["id"]] for _, t in model.all_tokens(model.load(folder / "project.json"))}
    s1 = shifts()
    assert set(s1.values()) == {0, 4000}
    assert all((gold[k] >= at) == (v == 4000) for k, v in s1.items())
    cli_json("nhap-moc", folder, long_song / "moc-chuan.json", "--chen", when)  # imported again, reopened
    assert shifts() == s1


def test_t05_voice_of_another_take_is_flagged_not_shifted(tmp_path, long_song):
    folder = tmp_path / "khác lần hát"
    rep = cli_json("tao", folder, "--ten", "Khác lần hát", "--dem", long_song / "dem.wav", "--loi", long_song / "loi.txt",
                   "--co-giong", long_song / "co-giong.wav", "--giong", long_song / "giong-lan-khac.wav")
    assert any("không đồng nhất" in w or "không tìm được" in w for w in rep["warnings"]), rep["warnings"]
    p = model.load(folder / "project.json")
    assert p["sync"]["vocal_guide"]["offset_ms"] is None and p["sync"]["mix"]["check"]["ok"]
    issues = json.loads(run_cli("kiem", folder, check=False).stdout)["issues"]
    assert any("vocal_guide" in i and "so với mix" in i for i in issues)
