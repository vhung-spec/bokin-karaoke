"""K3: production trial pieces: BOKIN release import (real times if found, read only), section anchors, warning spots
previewed with the voice, channel templates, overflow measured on drawn text, machine checks kept apart from a listener."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from bokin_karaoke.core import model
from bokin_karaoke.core.edit import EditError
from bokin_karaoke.core.layout import LayoutError, derive, load_template, template_dirs
from bokin_karaoke.core.store import ProjectStore
from bokin_karaoke.core.validate import listening_status
from bokin_karaoke.importers.bokin_release import read_release
from bokin_karaoke.importers.create import CreateError, create_project
from bokin_karaoke.testing.synth import make_release, tone_levels
from conftest import cli_json, has_ffmpeg, run_cli

needs_ffmpeg = pytest.mark.skipif(not has_ffmpeg(), reason="cần FFmpeg")


@pytest.fixture(scope="module")
def song130(tmp_path_factory) -> Path:
    """The test song cut to 130 s: first verse and the chorus (two sections)"""
    from bokin_karaoke.testing.synth import make
    d = tmp_path_factory.mktemp("bai-thu-130")
    make(d, seconds=130)
    return d


@pytest.fixture(scope="module")
def release(song130, tmp_path_factory) -> Path:
    return make_release(song130, tmp_path_factory.mktemp("kho-ban-duyet"))


@pytest.fixture()
def from_release(release, tmp_path) -> Path:
    folder = tmp_path / "karaoke" / "bai-thu"
    create_project(folder, title="Bài thử tổng hợp", release=release, project_id="bai-thu-tong-hop")
    return folder


# --- release ------------------------------------------------------------------------------------------------------------

def test_release_roles_and_real_times_found(release):
    info = read_release(release, full_hash=True)
    assert info["state"] == "approved" and not info["problems"]
    r = info["roles"]
    assert Path(r["backing"]).name.endswith("DEM.wav") and Path(r["mix"]).name.endswith("CO-GIONG.wav")
    assert Path(r["vocal_guide"]).name.startswith("giong") and Path(r["beats"]).name == "timeline.json"
    assert Path(r["lyrics"]).name == "loi.txt" and Path(r["timing"]).name == "suno-words.json"


def test_project_from_release_takes_lyrics_and_times_and_stays_outside(release, from_release):
    p = model.load(from_release / "project.json")
    assert p["song"]["release_id"] == "R001" and p["assets"]["backing"]["origin"] == "bokin-release"
    assert p["assets"]["backing"]["approved"] is True
    assert all(t["start_ms"] is not None for _, t in model.all_tokens(p))
    assert p["beats_ms"] and p["sync"]["mix"]["check"]["ok"]
    assert not list(release.rglob("project.json"))  # nothing written into the release
    with pytest.raises(CreateError, match="bản duyệt"):
        create_project(release / "files" / "karaoke", title="x", release=release)


def test_a_changed_release_file_or_manifest_is_reported(release, tmp_path):
    copy = tmp_path / "ban-sao"
    shutil.copytree(release, copy)
    f = next((copy / "files" / "analysis").glob("timeline.json"))
    f.write_text(f.read_text() + " ", encoding="utf-8")
    info = read_release(copy, full_hash=True)
    assert any("timeline.json" in x for x in info["problems"])
    (copy / "manifest.json").write_text((copy / "manifest.json").read_text(encoding="utf-8") + "\n", encoding="utf-8")
    assert any("manifest.sha256" in x for x in read_release(copy)["problems"])


def test_a_release_without_backing_says_so_and_cannot_export(short_song, tmp_path):
    rel = make_release(short_song, tmp_path / "kho", master_only=True)
    info = read_release(rel)
    assert "backing" not in info["roles"] and "không có nhạc đệm" in info["notes"][0]
    folder = tmp_path / "karaoke" / "thieu"
    _, rep = create_project(folder, title="Thiếu nhạc đệm", release=rel, lyrics=short_song / "loi.txt")
    assert any("chưa có nhạc đệm" in w for w in rep["warnings"])
    r = run_cli("xuat", folder, check=False)
    assert r.returncode == 2 and "nhạc đệm" in r.stderr


def test_editor_server_puts_a_release_project_in_karaoke(release, tmp_path):
    from fastapi.testclient import TestClient

    from bokin_karaoke.api.server import create_app
    root = tmp_path / "goc"
    shutil.copytree(release.parent.parent, root / "ban-duyet")
    c = TestClient(create_app([root], "ma-thu-0123456789", 8790), base_url="http://127.0.0.1:8790")
    h = {"X-Bokin-Token": "ma-thu-0123456789"}
    rel_key = "0/ban-duyet/bai-thu-tong-hop/R001"
    info = c.post("/api/release", headers=h, json={"dir": rel_key}).json()
    assert {"backing", "mix", "lyrics", "timing"} <= set(info["roles"])
    r = c.post("/api/create", headers=h, json={"dir": rel_key, "title": "Bài thử", "files": {"release": rel_key}})
    assert r.status_code == 200, r.text
    v = r.json()
    assert v["key"] == "0/karaoke/bai-thu" and "karaoke/" in v["report"]["notes"][0]
    assert v["status"]["listening"]["state"] == "waiting"
    assert not list((root / "ban-duyet").rglob("project.json"))


# --- section anchor -----------------------------------------------------------------------------------------------------

def _sections(p):
    out = {}
    for line in p["lines"]:
        out.setdefault(line["section_id"], []).extend(line["tokens"])
    return out


def test_anchor_moves_the_rest_of_the_section_only(from_release):
    st = ProjectStore(from_release)
    p0 = st.load()
    secs = list(_sections(p0).values())
    assert len(secs) >= 2
    first2 = secs[1][0]
    gap_after = None if len(secs) < 3 else secs[2][0]["start_ms"] - secs[1][-1]["end_ms"]
    d = 300 if gap_after is None else min(300, gap_after - 10)
    p1, notes = st.edit(p0["revision"], [{"op": "anchor_section", "id": first2["id"], "start_ms": first2["start_ms"] + d}],
                        label="neo")
    moved = {t["id"] for t in secs[1]}
    for (_, a), (_, b) in zip(model.all_tokens(p0), model.all_tokens(p1)):
        assert b["start_ms"] - a["start_ms"] == (d if a["id"] in moved else 0)
    assert p1["timing_revision"] == p0["timing_revision"] + 1
    p2 = st.undo(p1["revision"])
    assert [t["start_ms"] for _, t in model.all_tokens(p2)] == [t["start_ms"] for _, t in model.all_tokens(p0)]


def test_anchor_to_end_and_its_refusals(from_release):
    st = ProjectStore(from_release)
    p0 = st.load()
    toks = [t for _, t in model.all_tokens(p0)]
    mid = toks[len(toks) // 2]
    p1, _ = st.edit(p0["revision"], [{"op": "anchor_section", "id": mid["id"], "start_ms": mid["start_ms"] + 200,
                                      "to_end": True}], label="neo hết bài")
    after = [t for _, t in model.all_tokens(p1)]
    k = toks.index(mid)
    assert all(b["start_ms"] - a["start_ms"] == (200 if i >= k else 0) for i, (a, b) in enumerate(zip(toks, after)))
    with pytest.raises(EditError, match="chạm tiếng trước"):  # would run into the syllable before
        st.edit(p1["revision"], [{"op": "anchor_section", "id": mid["id"], "start_ms": toks[k - 1]["start_ms"]}], label="x")
    lock_me = after[k + 1]
    p2, _ = st.edit(p1["revision"], [{"op": "lock", "ids": [lock_me["id"]], "locked": True}], label="khóa")
    with pytest.raises(EditError, match="đã khóa"):
        st.edit(p2["revision"], [{"op": "anchor_section", "id": mid["id"], "start_ms": after[k]["start_ms"] - 50}], label="x")


def test_neo_doan_command(from_release):
    p = model.load(from_release / "project.json")
    t = p["lines"][2]["tokens"][0]
    out = cli_json("neo-doan", from_release, t["id"], f"{(t['start_ms'] + 40) / 1000:.3f}")
    assert out["timing_revision"] == p["timing_revision"] + 1
    assert model.load(from_release / "project.json")["lines"][2]["tokens"][0]["start_ms"] == t["start_ms"] + 40


# --- machine checks apart from the listener ----------------------------------------------------------------------------

def test_listening_status_waits_holds_and_goes_stale(from_release):
    st = ProjectStore(from_release)
    p = st.load()
    assert listening_status(p)["state"] == "waiting"
    with pytest.raises(EditError, match="tên"):
        st.edit(p["revision"], [{"op": "listen", "ok": True, "by": ""}], label="x")
    with pytest.raises(EditError):
        st.edit(p["revision"], [{"op": "listen", "ok": True, "by": "An", "note": "{\\fs99}"}], label="x")
    p, _ = st.edit(p["revision"], [{"op": "listen", "ok": True, "by": "An", "note": "nghe 3 vùng"}], label="nghe")
    assert p["timing_revision"] == p["listening"]["timing_revision"]  # a verdict is not a timing change
    s = listening_status(p)
    assert s["state"] == "approved" and "An" in s["text"]
    p, _ = st.edit(p["revision"], [{"op": "set_meta", "template": "tv-blue-v1"}], label="đổi mẫu")
    assert listening_status(p)["state"] == "approved"  # the look changed, not the timing
    t = p["lines"][0]["tokens"][0]
    p, _ = st.edit(p["revision"], [{"op": "set_token", "id": t["id"], "start_ms": t["start_ms"] - 20}], label="sửa")
    assert listening_status(p)["state"] == "stale"
    out = cli_json("duyet-nghe", from_release, "--nguoi", "Bình", "--chua-dat", "--ghi-chu", "0:41 vào sớm")
    assert out["listening"]["state"] == "rejected" and "0:41" in out["listening"]["text"]
    assert len(model.load(from_release / "project.json")["listening_log"]) == 2


@needs_ffmpeg
def test_export_records_both_statuses(from_release):
    run_cli("sua", from_release, json.dumps([{"op": "split_line", "line_id": "L06", "before": "L06T05"}]), check=False)
    r = run_cli("xuat", from_release, "--nhap")
    out = Path(json.loads(r.stdout)["folder"])
    m = json.loads((out / "render_manifest.json").read_text(encoding="utf-8"))
    qc = json.loads((out / "qc.json").read_text(encoding="utf-8"))
    assert m["status"]["listening"]["state"] == "waiting" and qc["status"]["technical"]["ok"] is True
    assert "đạt kiểm máy" in m["status"]["technical"]


# --- previews of the warning spots, with the voice ---------------------------------------------------------------------

@needs_ffmpeg
def test_warning_spots_previewed_with_the_voice(from_release):
    out = cli_json("xem-thu", from_release, "--canh-bao", "2", "--co-giong")
    assert 1 <= len(out) <= 2 and all(x["checks_ok"] for x in out)
    assert all(x["end_ms"] - x["start_ms"] <= 20000 and x["why"] for x in out)
    assert all("_co-giong_" in Path(x["file"]).name for x in out)
    voiced = cli_json("xem-thu", from_release, "--tu", "0:00", "--den", "0:08", "--co-giong")
    plain = cli_json("xem-thu", from_release, "--tu", "0:00", "--den", "0:08")
    v, b = tone_levels(Path(voiced["file"]), [2900, 4100]), tone_levels(Path(plain["file"]), [2900, 4100])
    assert v[4100] > -40 and b[4100] < -60  # the mix's marker is in the voiced preview only


def test_a_voice_off_the_backing_is_not_previewed(short_song, tmp_path):
    from bokin_karaoke.render.package import ExportError, preview_audio
    folder = tmp_path / "lech"
    p, _ = create_project(folder, title="Lệch", backing=short_song / "dem.wav", lyrics=short_song / "loi.txt",
                          mix=short_song / "co-giong.wav")
    p["sync"]["mix"]["offset_ms"] = 120
    with pytest.raises(ExportError, match="lệch"):
        preview_audio(p, folder, "mix")
    p["sync"]["mix"]["check"]["ok"] = False
    with pytest.raises(ExportError, match="không khớp nhạc đệm"):
        preview_audio(p, folder, "mix")
    with pytest.raises(ExportError, match="chưa có"):
        p["assets"].pop("vocal_guide", None)
        preview_audio(p, folder, "vocal_guide")


# --- channel templates and drawn text ------------------------------------------------------------------------------------

@needs_ffmpeg
def test_channel_template_command_colours_words_and_refusals(tmp_path, from_release):
    mau = from_release.parent / "mau"
    out = cli_json("mau-kenh", mau, "kenh-a", "--dua-tren", "tv-blue-v1", "--ten", "Kênh A", "--chu-thuong-hieu",
                   "KÊNH A KARAOKE", "--mau-da-hat", "#FF5A8C", "--mau-chua-hat", "#FFFFFF")
    assert Path(out["still"]).stat().st_size > 10000
    assert run_cli("mau-kenh", mau, "kenh-a", check=False).returncode == 2  # never overwritten
    bad = run_cli("mau-kenh", mau, "kenh-b", "--chu-thuong-hieu", "{\\fs200}X", check=False)
    assert bad.returncode == 2 and not (mau / "kenh-b.json").exists()
    (mau / "kenh-c.json").write_text(json.dumps({"id": "kenh-c", "base": "moon-v1", "styles": ["Style: x"]}), encoding="utf-8")
    with pytest.raises(LayoutError, match="không cho phép"):
        load_template("kenh-c", template_dirs(from_release))
    (mau / "kenh-c.json").unlink()
    tpl = load_template("kenh-a", template_dirs(from_release))  # found from the songs' parent folder
    song = next(s for s in tpl["styles"] if s.startswith("Style: Song,"))
    assert song.split(",")[3] == "&H008C5AFF" and song.split(",")[4] == "&H00FFFFFF"
    assert tpl["countin"]["on"] == "&H8C5AFF&" and tpl["based_on"] == "tv-blue-v1"
    st = ProjectStore(from_release)
    p = st.load()
    st.edit(p["revision"], [{"op": "set_meta", "template": "kenh-a"}], label="mẫu kênh")
    ass = cli_json("xem-thu", from_release, "--tu", "0:05", "--den", "0:12")
    assert "kenh-a" in Path(ass["file"]).name


@needs_ffmpeg
@pytest.mark.parametrize("tid", ["tv-blue-v1", "moon-v1"])
def test_long_lines_stay_inside_on_left_and_right_rows(tid, tmp_path):
    from bokin_karaoke.render.still import sample_project
    from bokin_karaoke.render.video import measure_text
    t = load_template(tid)
    p = sample_project(tid)
    lay = derive(p, t)
    drawn = measure_text(p, t, tmp_path / "do")
    assert all(d["inside_safe"] for d in drawn.values()), drawn
    assert all(not lp.errors for lp in lay.lines.values())


# --- the whole trial (the two short cases) -------------------------------------------------------------------------------

@needs_ffmpeg
def test_production_trial_short_cases(tmp_path):
    out = cli_json("dung-thu", tmp_path / "dung thu", "--bai", "CD")
    assert out["ok"], out
    rows = json.loads((tmp_path / "dung thu" / "bien-ban.json").read_text(encoding="utf-8"))
    c = next(r for r in rows if r["key"] == "C")
    assert c["machine"]["check_video"] == "PASS"
    d = next(r for r in rows if r["key"] == "D")
    assert any(s["step"].startswith("xuất") and s.get("note") == "dừng đúng như mong đợi" for s in d["steps"])
    md = (tmp_path / "dung thu" / "bien-ban.md").read_text(encoding="utf-8")
    assert "Chờ người" in md and "Không bài nào ở đây là bản thu thật" in md
