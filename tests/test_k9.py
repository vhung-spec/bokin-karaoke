"""K9: for an editing program (lyrics.srt, chu_trong_suot.mov) and duets (who sings a line gives its colours)."""
from __future__ import annotations

import json
import subprocess
import sys
import threading
import time
from pathlib import Path

import numpy as np
import pytest
from conftest import ROOT, cli_json, has_ffmpeg, run_cli
from test_editor import _free_port, _node_env, _node_playwright

from bokin_karaoke.core import model
from bokin_karaoke.core.ass import compile_ass
from bokin_karaoke.core.layout import check_channel, load_template, ordinary_colours, pale, role_colours
from bokin_karaoke.core.review import line_state
from bokin_karaoke.core.store import ProjectStore
from bokin_karaoke.core.text import parse_lyrics, role_of
from bokin_karaoke.core.validate import check, listening_status
from bokin_karaoke.media import stop
from bokin_karaoke.media.probe import tool
from bokin_karaoke.render import overlay
from bokin_karaoke.render.package import ExportError, export, write_srt
from bokin_karaoke.render.video import Inputs, RenderError, copy_fonts, render_karaoke

W, H, FPS = 1920, 1080, 30
SECONDS = 32
DUET = """[Phiên khúc]
Nam: Sáng nay nắng ghé qua sân
Nữ: Hàng cau gọi gió về gần hiên xưa
Cùng hát: Mình cùng hát khúc đón đưa
"""


@pytest.fixture(scope="module")
def duet(tmp_path_factory) -> Path:
    """A made-up duet of three lines, about half a minute, with its true times and a dark picture behind"""
    from bokin_karaoke.testing.synth import make
    d = tmp_path_factory.mktemp("song-ca")
    make(d / "bai", lyrics=DUET, title="Nắng ghé sân nhà", intro_bars=2, seconds=SECONDS, lean=True)
    (d / "bai" / "loi.txt").write_text(DUET, encoding="utf-8")
    subprocess.run([tool("ffmpeg"), "-nostdin", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=1920x1080:r=1:d=1", "-frames:v",
                    "1", str(d / "nền.png")], check=True)
    rep = cli_json("tao", d / "Dự án song ca", "--ten", "Nắng ghé sân nhà", "--dem", d / "bai" / "dem.wav", "--loi",
                   d / "bai" / "loi.txt", "--moc", d / "bai" / "suno-words.json", "--nen", d / "nền.png")
    assert any("1 dòng nam, 1 dòng nữ, 1 dòng cùng hát" in n for n in rep["notes"]), rep["notes"]
    return d / "Dự án song ca"


def _frame(path: Path, n: int, pix: str) -> np.ndarray:
    a = overlay._frame(path, n, pix)
    assert a is not None, (path, n)
    return a


# --- subtitles --------------------------------------------------------------------------------------------------------

def _line(lid, *times):
    return {"id": lid, "tokens": [{"id": f"{lid}T{i}", "text": f"tiếng{i}", "start_ms": a, "end_ms": z}
                                  for i, (a, z) in enumerate(times)]}


def test_srt_times_order_and_no_overlap():
    p = {"lines": [_line("L01", (61_005, 61_400), (61_400, 63_000)), _line("L02", (62_500, 64_000)), _line("L03", (None, None)),
                   _line("L04", (3_600_250, None))]}
    assert write_srt(p) == ("1\n00:01:01,005 --> 00:01:02,500\ntiếng0 tiếng1\n\n2\n00:01:02,500 --> 00:01:04,000\ntiếng0\n\n"
                            "3\n01:00:00,250 --> 01:00:02,250\ntiếng0\n\n")
    assert write_srt({"lines": []}) == ""


# --- who sings --------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("label, role", [
    ("Nam", "male"), ("Giọng nữ", "female"), ("Điệp khúc - Nam", "male"), ("Verse 2: Female", "female"), ("Nam + Nữ", "both"),
    ("Song ca", "both"), ("Duet", "both"), ("Bè", "harmony"), ("Miền Nam", None), ("Việt Nam", None), ("Điệp khúc", None)])
def test_marks_in_the_lyrics_name_who_sings(label, role):
    assert role_of(label) == role


def test_a_mark_is_not_a_sung_word_and_holds_until_the_next():
    p = parse_lyrics("[Phiên khúc]\nNam: Một hai ba\nBốn năm\n(Nữ) Sáu bảy\n[Kết]\nNhớ nhé: người ơi\n[Lặp lại: Phiên khúc]\n")
    assert [(x.role, " ".join(x.tokens)) for x in p.lines] == [
        ("male", "Một hai ba"), ("male", "Bốn năm"), ("female", "Sáu bảy"), ("solo", "Nhớ nhé: người ơi"),
        ("male", "Một hai ba"), ("male", "Bốn năm"), ("female", "Sáu bảy")]
    assert not parse_lyrics("[Phiên khúc]\nMột hai ba\n").notes  # an ordinary song says nothing about voices


def test_a_song_for_one_voice_is_written_as_before(demo_project):
    """No role: the file has none of the duet's tags (test_core compares it with the starter kit's, byte for byte)"""
    p = model.load(demo_project / "project.json")
    for name in ("moon-v1", "tv-blue-v1"):
        t = load_template(name)
        plain = {k: v for k, v in t.items() if k != "duet"}
        text = compile_ass(p, t)
        assert text == compile_ass(p, plain) and r"\1c" not in text and r"\2c" not in text
    assert not [i for i in check(p) if i.code == "role"]


def test_each_voice_has_its_colours_and_its_dots(demo_project, tmp_path):
    p = model.load(demo_project / "project.json")
    t = load_template("tv-blue-v1")
    p["lines"][0]["role"], p["lines"][1]["role"], p["lines"][2]["role"] = "male", "female", "harmony"
    p["countins"] = [{"id": "C01", "line_id": p["lines"][1]["id"], "enabled": True, "entry_ms": p["lines"][1]["tokens"][0]["start_ms"],
                      "ticks_ms": [p["lines"][1]["tokens"][0]["start_ms"] - k for k in (1500, 1000, 500)]}]
    text = compile_ass(p, t)
    song = [x for x in text.splitlines() if x.startswith("Dialogue: 1,")]
    assert r"\1c&HFFB400&\2c&HFFEECD&" in song[0] and r"\1c&HA25FFF&" in song[1]
    assert r"\1c&H28C9FF&" in song[2]  # harmony: the colours of the lines sung together
    assert r"\1c" not in song[3]
    assert any(r"\c&HA25FFF&" in x and ",Cue," in x for x in text.splitlines())
    # a channel's own colours; the waiting text is a pale form of each
    (tmp_path / "kenh-a.json").write_text(json.dumps({"id": "kenh-a", "base": "tv-blue-v1", "colors": {"male": "#22CC66"}}),
                                          encoding="utf-8")
    c = load_template("kenh-a", [tmp_path])
    assert role_colours(c, "male") == {"sung": "#22CC66", "unsung": pale("#22CC66")} and role_colours(c, "female")["sung"] == "#FF5FA2"
    check_channel({"base": "moon-v1", "colors": {"both": "#FFFFFF"}})
    # two voices in nearly one colour: said
    (tmp_path / "kenh-b.json").write_text(json.dumps({"id": "kenh-b", "base": "tv-blue-v1",
                                                      "colors": {"male": "#FF6699", "female": "#FF5FA2"}}), encoding="utf-8")
    says = [i.message for i in check(p, template=load_template("kenh-b", [tmp_path])) if i.code == "role"]
    assert any("1 dòng nam, 1 dòng nữ, 1 dòng hát bè" in x for x in says) and any("gần giống" in x for x in says)


def test_setting_who_sings_keeps_every_approval(demo_project):
    st = ProjectStore(demo_project)
    p = st.load()
    lid = p["lines"][0]["id"]
    p, _ = st.edit(p["revision"], [{"op": "review_line", "line_id": lid, "verdict": "ok", "by": "Người nghe thử"}], label="câu")
    p, _ = st.edit(p["revision"], [{"op": "listen", "ok": True, "by": "Người nghe thử"}], label="duyệt")
    was = p["timing_revision"]
    r = cli_json("vai", demo_project, "--nam", f"{lid}-{p['lines'][2]['id']}", "--nu", p["lines"][3]["id"])
    p = st.load()
    assert [x["role"] for x in p["lines"][:4]] == ["male"] * 3 + ["female"] and r["timing_revision"] == was == p["timing_revision"]
    assert listening_status(p)["state"] == "approved" and line_state(p, p["lines"][0])["state"] == "ok"
    p = st.undo(p["revision"])  # taking it back costs no approval either
    assert p["lines"][0]["role"] == "solo" and p["timing_revision"] == was and listening_status(p)["state"] == "approved"
    for bad in (("--nam", "L01-L999"), ("--nam", lid, "--nu", lid), ("--nam", f"{p['lines'][2]['id']}-{lid}")):
        assert run_cli("vai", demo_project, *bad, check=False).returncode == 2
    assert st.load()["revision"] == p["revision"]


# --- the package ------------------------------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def out(duet) -> Path:
    """The duet exported through a batch, as staff do: karaoke.mp4 and the transparent lyrics"""
    if not has_ffmpeg():
        pytest.skip("cần FFmpeg")
    batch = duet.parent / "lô"
    a = cli_json("lo", "them", batch, duet, "--mov-trong-suot")
    assert cli_json("lo", "them", batch, duet, "--mov-trong-suot")[0]["skipped"] and not a[0]["warnings"], a
    run_cli("lo", "chay", batch)
    jobs = cli_json("lo", "xem", batch)["list"]
    assert [j["label"] for j in jobs] == ["xong"], jobs
    return Path(jobs[0]["output"])


def test_package_has_the_clip_and_the_subtitles(out):
    man = json.loads((out / "render_manifest.json").read_text(encoding="utf-8"))
    c = man["outputs"]["chu_trong_suot.mov"]["checks"]
    assert c["ok"] and c["video"]["codec"] == "prores" and c["video"]["pix_fmt"].startswith("yuva444p")
    assert c["video"]["frames"] == SECONDS * FPS and len(c["samples"]) == 5
    assert {"karaoke.mp4", "chu_trong_suot.mov", "lyrics.srt", "lyrics.lrc", "lyrics.ass"} <= set(man["outputs"])
    srt = (out / "lyrics.srt").read_bytes().decode("utf-8")
    assert srt.startswith("1\r\n00:00:") and "Sáng nay nắng ghé qua sân" in srt and srt.count("-->") == 3
    assert "Nam:" not in srt


def test_the_clip_laid_over_the_background_gives_the_karaoke_picture(out, duet):
    """What an editor does: background below, the clip above. The lower half of the picture (soft shadows too) is as bright
    as karaoke.mp4's. Brightness, not colour: the MP4 keeps colour at half resolution, so its edges differ in colour anyway."""
    p = model.load(duet / "project.json")
    mov, mp4, low = out / "chu_trong_suot.mov", out / "karaoke.mp4", slice(H // 2, None)

    def luma(rgb):
        return rgb.astype(float) @ (0.2126, 0.7152, 0.0722)
    assert _frame(mov, 40, "rgba")[low, :, 3].max() == 0  # no lyrics yet: this frame of karaoke.mp4 is the background
    bg = luma(_frame(mp4, 40, "rgb24")[low])
    for line in p["lines"]:
        t = line["tokens"][2]
        n = (t["start_ms"] + t["end_ms"]) * FPS // 2000
        m, k = _frame(mov, n, "rgba")[low], luma(_frame(mp4, n, "rgb24")[low])
        a = m[..., 3] / 255
        text, soft = a > 0, (a > 0.05) & (a < 0.6)
        d = luma(m[..., :3]) * a + bg * (1 - a) - k
        assert 0.02 < text.mean() < 0.3 and soft.sum() > 2000
        assert np.abs(d[text]).mean() < 3.5 and np.abs(d[soft]).mean() < 4 and abs(d[soft].mean()) < 1.5, (line["id"], d[soft].mean())
        # the measure sees the fault it is here for: half-transparent parts with their alpha squared
        d2 = luma(m[..., :3]) * a ** 2 + bg * (1 - a ** 2) - k
        assert np.abs(d2[soft]).mean() > 6, np.abs(d2[soft]).mean()


def _share(img: np.ndarray, rgb: str) -> int:
    """Pixels of this colour. Within 20: FFmpeg 6 draws text on video with the older (601) colour matrix, up to 17 off."""
    c = np.array([int(rgb[i:i + 2], 16) for i in (1, 3, 5)])
    return int((np.abs(img.astype(int) - c).max(-1) <= 20).sum())


def test_each_voice_is_drawn_in_its_colour(out, duet):
    p = model.load(duet / "project.json")
    t = load_template("moon-v1")
    male, female = role_colours(t, "male")["sung"], role_colours(t, "female")["sung"]
    def at_end(line):  # the whole line sung, no other line begun
        return _frame(out / "karaoke.mp4", (line["tokens"][-1]["end_ms"] - 60) * FPS // 1000, "rgb24")[H // 2:]
    one, two, both = (at_end(x) for x in p["lines"])
    assert _share(one, male) > 5000 and _share(one, female) < 200
    assert _share(two, female) > 5000
    assert _share(both, "#FFD957") > 5000  # together: the template's ordinary colour


def test_a_clip_that_is_not_the_karaoke_picture_is_refused(out, duet, tmp_path):
    """Lyrics 70 ms late in the clip: two frames of sweep, seen by the check"""
    p = model.load(duet / "project.json")
    for line in p["lines"]:
        for t in line["tokens"]:
            t["start_ms"] += 70
            t["end_ms"] += 70
    t = load_template("moon-v1")
    (tmp_path / "lyrics.ass").write_text(compile_ass(p, t), encoding="utf-8")
    copy_fonts(t, tmp_path)
    first = p["lines"][0]["tokens"][2]
    ms = (first["start_ms"] + first["end_ms"]) // 2
    overlay.render_overlay(ms + 1000, tmp_path / "x.mov", tmp_path, t)
    v = overlay.verify_overlay(tmp_path / "x.mov", ms + 1000, out / "karaoke.mp4", [ms])
    assert not v["ok"] and any("không trùng" in x for x in v["problems"]), v
    # nothing to compare is not a pass
    assert overlay.sample_times({"lines": [_line("L01", (0, 90))]}) == [45] and overlay.sample_times({"lines": []}) == []
    v = overlay.verify_overlay(tmp_path / "x.mov", ms + 1000, out / "karaoke.mp4", [])
    assert not v["ok"] and v["problems"] == ["bài chưa có tiếng nào đủ đầu và đuôi: không có chỗ để so chữ với karaoke.mp4"], v


def test_a_logo_leaves_the_lyric_colours_alone(duet, tmp_path):
    """On a recent FFmpeg the lyrics of a song with a logo came out dimmed (white 235): the logo had left an RGB picture"""
    p = model.load(duet / "project.json")
    p["lines"], p["countins"] = p["lines"][:1], []
    p["lines"][0]["role"] = "solo"
    toks = p["lines"][0]["tokens"]
    early = toks[0]["start_ms"] - 1500
    for t in toks:
        t["start_ms"], t["end_ms"] = t["start_ms"] - early, t["end_ms"] - early
    ms = p["duration_ms"] = 8000
    t = load_template("moon-v1")
    ff = [tool("ffmpeg"), "-nostdin", "-v", "error", "-y"]
    subprocess.run([*ff, "-i", str(duet.parent / "bai" / "dem.wav"), "-t", "8", str(tmp_path / "d.wav")], check=True)
    subprocess.run([*ff, "-f", "lavfi", "-i", "color=c=red@0.6:s=300x120,format=rgba", "-frames:v", "1", str(tmp_path / "l.png")],
                   check=True)
    waiting = {}
    for name, logo in (("co", tmp_path / "l.png"), ("khong", None)):
        job = tmp_path / name
        job.mkdir()
        render_karaoke(p, Inputs(tmp_path / "d.wav", None, logo), job / "karaoke.mp4", job, t, preset="ultrafast")
        waiting[name] = _share(_frame(job / "karaoke.mp4", 36, "rgb24")[H // 2:], ordinary_colours(t)["unsung"])
    assert waiting["khong"] > 5000 and waiting["co"] > 0.9 * waiting["khong"], waiting
    overlay.render_overlay(ms, tmp_path / "co" / overlay.NAME, tmp_path / "co", t, logo=tmp_path / "l.png")
    v = overlay.verify_overlay(tmp_path / "co" / overlay.NAME, ms, tmp_path / "co" / "karaoke.mp4", overlay.sample_times(p))
    assert v["ok"], v
    a = _frame(tmp_path / "co" / overlay.NAME, 5, "rgba")  # before any lyrics: the logo is there, half transparent
    lit = a[60:130, 110:300]
    assert 140 <= np.median(lit[..., 3]) <= 166 and np.median(lit[..., 0]) > 240 and np.median(lit[..., 1]) < 40, np.median(lit, (0, 1))


def _ffmpeg_pids() -> set[str]:
    if not stop.WINDOWS:
        return set()
    r = subprocess.run(["tasklist", "/FI", "IMAGENAME eq ffmpeg.exe", "/FO", "CSV", "/NH"], capture_output=True, text=True,
                       check=True)
    return {x.split('","')[1] for x in r.stdout.splitlines() if x.lower().startswith('"ffmpeg')}


def test_stopped_or_no_room_leaves_nothing(duet, tmp_path, monkeypatch):
    seen, before = [], _ffmpeg_pids()
    with pytest.raises(RenderError, match="hủy"):
        export(duet, out_root=tmp_path, with_overlay=True, log=seen.append, preset="ultrafast",
               should_stop=lambda: any("4c/5" in s for s in seen))
    assert any("4c/5" in s for s in seen) and not list(tmp_path.iterdir())
    assert not _ffmpeg_pids() - before  # the real FFmpeg too, not only the launcher found on PATH
    monkeypatch.setattr(overlay, "BYTES_PER_S", 10**15)
    seen.clear()
    with pytest.raises(RenderError, match="ổ đĩa còn"):
        export(duet, out_root=tmp_path, with_overlay=True, log=seen.append)
    assert not any("3/5" in s for s in seen) and not list(tmp_path.iterdir())  # said before the long render
    monkeypatch.setattr("bokin_karaoke.render.package.ffmpeg_info", lambda: {"prores": False})
    with pytest.raises(ExportError, match="ProRes"):
        export(duet, out_root=tmp_path, with_overlay=True, log=seen.append)


LAUNCHER = """import subprocess, sys
subprocess.run([sys.executable, "-c", "import sys, time; f = open(sys.argv[1], 'w'); print('go', flush=True); time.sleep(60)", sys.argv[1]])
"""


@pytest.mark.skipif(not stop.WINDOWS, reason="chương trình mồi kiểu Windows")
def test_stopping_a_launcher_stops_the_program_it_started(tmp_path):
    """FFmpeg from Chocolatey is a launcher: ending only it left the real one writing, and its folder could not be removed"""
    work = tmp_path / "việc"
    work.mkdir()
    proc = subprocess.Popen([sys.executable, "-c", LAUNCHER, str(work / "đang ghi.mov")], stdout=subprocess.PIPE)
    assert proc.stdout.readline().strip() == b"go"
    stop.stop_process(proc)
    proc.stdout.close()
    assert proc.returncode is not None and stop.remove(work) and not work.exists()


def test_stopping_on_windows_ends_the_whole_tree(tmp_path, monkeypatch):
    """The Windows way, seen from any machine: taskkill with the tree, and proc itself if taskkill is not there"""
    asked = []

    def taskkill(cmd, **kw):
        asked.append(cmd)
        if len(asked) == 2:
            raise FileNotFoundError(cmd[0])
        proc.kill()
    monkeypatch.setattr(stop, "WINDOWS", True)
    monkeypatch.setattr(stop, "run", taskkill)
    for _ in range(2):
        proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        stop.stop_process(proc)
        assert proc.returncode is not None
    assert asked[0] == ["taskkill", "/F", "/T", "/PID", asked[0][-1]] and len(asked) == 2
    stop.stop_process(proc)  # already ended: nothing asked
    assert len(asked) == 2
    # a folder let go of a moment later is removed; one still held is said, not raised
    d = tmp_path / "tạm"
    d.mkdir()
    real, calls = stop.shutil.rmtree, []

    def held(path, **kw):
        calls.append(path)
        if len(calls) > 2:
            real(path, **kw)
    monkeypatch.setattr(stop.shutil, "rmtree", held)
    assert stop.remove(d) and len(calls) == 3
    d.mkdir()
    monkeypatch.setattr(stop.shutil, "rmtree", lambda path, **kw: None)
    assert not stop.remove(d, wait_s=0.3) and d.exists()


def test_channel_template_with_duet_colours(tmp_path):
    r = cli_json("mau-kenh", tmp_path / "mau", "kenh-song-ca", "--mau-nam", "#3399FF", "--mau-nu", "#FF66AA")
    a = np.frombuffer(subprocess.run([tool("ffmpeg"), "-nostdin", "-v", "error", "-i", r["still"], "-f", "rawvideo", "-pix_fmt",
                                      "rgb24", "-"], capture_output=True, check=True).stdout, np.uint8).reshape(H, W, 3)
    assert _share(a, "#3399FF") > 5000 and _share(a, "#FF66AA") > 3000
    assert run_cli("mau-kenh", tmp_path / "mau", "kenh-sai", "--mau-nam", "xanh", check=False).returncode == 2


# --- the page ---------------------------------------------------------------------------------------------------------

@pytest.mark.skipif(not _node_playwright(), reason="cần Node và Playwright")
def test_page_sets_who_sings_and_exports_the_clip(duet, tmp_path):
    import shutil

    import uvicorn

    from bokin_karaoke.api.server import create_app
    work = tmp_path / "làm việc"
    shutil.copytree(duet, work / "song ca", ignore=shutil.ignore_patterns("xuat"))
    shutil.copy(duet.parent / "nền.png", work / "nền.png")
    p = model.load(work / "song ca" / "project.json")
    port, token = _free_port(), "ma-thu-k9"
    server = uvicorn.Server(uvicorn.Config(create_app([work], token, port), host="127.0.0.1", port=port, log_level="warning"))
    threading.Thread(target=server.run, daemon=True).start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    try:
        r = subprocess.run(["node", str(ROOT / "tests" / "e2e_duet.js"), f"http://127.0.0.1:{port}/#t={token}", "0/song ca",
                            str(tmp_path / "trang.png")], capture_output=True, text=True, encoding="utf-8", env=_node_env(), timeout=600,
                           check=False)
    finally:
        server.should_exit = True
    got = json.loads(r.stdout.strip().splitlines()[-1])
    assert not got["errors"], got
    assert got["start"] == ["NAM", "NỮ", "CÙNG"] and got["afterBadge"] == "female female both"
    assert got["afterUndo"] == "male female both" and got["pressed"] == "Cùng hát"
    assert got["afterSection"] == "both both both" and got["afterLine"] == "both both female"
    assert got["timing"] == [p["timing_revision"]] * 2
    assert got["badgeColour"] == ["rgb(255, 217, 87)"] * 2 + ["rgb(255, 119, 176)"]
    assert "chu_trong_suot.mov" in got["result"] and "lyrics.srt" in got["result"], got["result"]
