"""K2: the editor's local server and page (T06 listening spots, T08, T11 in part, T13)."""
from __future__ import annotations

import json
import shutil
import socket
import subprocess
import threading
import time
from pathlib import Path

import pytest

from bokin_karaoke.api.server import create_app
from conftest import ROOT, STARTER, has_ffmpeg

TOKEN = "phien-thu-0123456789"
PORT = 8790


@pytest.fixture()
def work(tmp_path) -> Path:
    d = tmp_path / "Thư mục làm việc"
    (d / "nhac").mkdir(parents=True)
    for f in ("media/dem.wav", "media/nen.mp4", "example/loi.txt", "example/demo.json"):
        shutil.copy(STARTER / f, d / "nhac")
    return d


@pytest.fixture()
def client(work):
    from fastapi.testclient import TestClient
    app = create_app([work], TOKEN, PORT)
    return TestClient(app, base_url=f"http://127.0.0.1:{PORT}")


H = {"X-Bokin-Token": TOKEN}


def made(client) -> dict:
    r = client.post("/api/create", headers=H, json={
        "dir": "0/", "folder": "Bến đò trăng", "title": "Bến đò trăng",
        "files": {"backing": "0/nhac/dem.wav", "lyrics": "0/nhac/loi.txt", "timing": "0/nhac/demo.json",
                  "background": "0/nhac/nen.mp4"}})
    assert r.status_code == 200, r.text
    return r.json()


# --- the guard ----------------------------------------------------------------------------------------------------

def test_page_needs_no_secret_and_api_needs_the_code(client):
    r = client.get("/")
    assert r.status_code == 200 and TOKEN not in r.text
    assert "frame-ancestors 'none'" in r.headers["content-security-policy"]
    assert client.get("/api/state").status_code == 401
    assert client.get("/api/state", headers={"X-Bokin-Token": "sai"}).status_code == 401
    assert client.get("/api/state", headers=H).status_code == 200


def test_other_sites_and_hosts_are_refused(client, work):
    from fastapi.testclient import TestClient
    assert client.get("/api/state", headers={**H, "Origin": "http://evil.example"}).status_code == 403
    rebinding = TestClient(client.app, base_url="http://evil.example:8790")
    assert rebinding.get("/api/state", headers=H).status_code == 403
    # a change needs the code in a header and JSON: no cross-site form can do it
    assert client.post(f"/api/create?t={TOKEN}", json={}).status_code == 401
    assert client.post("/api/create", headers=H, content=b"dir=0/", ).status_code == 415


def test_only_inside_the_work_folders(client):
    assert client.get("/api/folder", params={"key": "0/../.."}, headers=H).status_code == 403
    assert client.get("/api/folder", params={"key": "3/"}, headers=H).status_code == 400
    assert client.get("/api/folder", params={"key": "0/nhac"}, headers=H).status_code == 200
    made(client)
    assert client.get("/files/xuat/..~project.json", params={"key": "0/ben-do-trang", "t": TOKEN}).status_code == 404


# --- a song from files, edits, history ------------------------------------------------------------------------------

def test_create_edit_conflict_undo_redo(client):
    v = made(client)
    key, rev = v["key"], v["project"]["revision"]
    assert v["errors"] == 0 and v["project"]["lines"][0]["tokens"][0]["start_ms"] == 3000
    tid = v["project"]["lines"][0]["tokens"][0]["id"]
    r = client.post("/api/edit", headers=H, json={"key": key, "base_revision": rev,
                                                  "ops": [{"op": "set_token", "id": tid, "start_ms": 2950}]})
    assert r.status_code == 200 and r.json()["project"]["revision"] == rev + 1
    stale = client.post("/api/edit", headers=H, json={"key": key, "base_revision": rev,
                                                      "ops": [{"op": "set_token", "id": tid, "start_ms": 2900}]})
    assert stale.status_code == 409 and stale.json()["current"] == rev + 1
    bad = client.post("/api/edit", headers=H, json={"key": key, "base_revision": rev + 1,
                                                    "ops": [{"op": "set_token", "id": tid, "start_ms": 999999}]})
    assert bad.status_code == 422
    u = client.post("/api/undo", headers=H, json={"key": key, "base_revision": rev + 1}).json()
    assert u["project"]["lines"][0]["tokens"][0]["start_ms"] == 3000
    rd = client.post("/api/redo", headers=H, json={"key": key, "base_revision": u["project"]["revision"]}).json()
    assert rd["project"]["lines"][0]["tokens"][0]["start_ms"] == 2950
    assert client.get("/api/projects", headers=H).json()["projects"][0]["timed"] == 24


def test_t06_issues_carry_where_to_listen(client):
    v = made(client)
    key = v["key"]
    tid = v["project"]["lines"][1]["tokens"][2]["id"]
    v = client.post("/api/edit", headers=H, json={"key": key, "base_revision": v["project"]["revision"],
                                                  "ops": [{"op": "set_token", "id": tid, "end_ms": None}]}).json()
    errs = [i for i in v["issues"] if i["level"] == "error"]
    assert errs and errs[0]["where"] == tid
    assert v["riskiest"] and v["riskiest"][0]["start_ms"] is not None


def test_media_is_served_in_ranges_and_peaks_are_cached(client, work):
    v = made(client)
    r = client.get("/media/backing", params={"key": v["key"], "t": TOKEN}, headers={"Range": "bytes=0-99"})
    assert r.status_code == 206 and len(r.content) == 100
    pk = client.get("/api/peaks", params={"key": v["key"], "role": "backing"}, headers=H).json()
    assert pk["per_second"] == 100 and 3150 <= len(pk["peaks"]) <= 3250 and max(pk["peaks"]) == 255
    assert list((work / "ben-do-trang" / ".cache").glob("peaks-backing-*.json"))


@pytest.mark.skipif(not has_ffmpeg(), reason="cần FFmpeg")
def test_preview_job_from_the_page(client):
    v = made(client)
    j = client.post("/api/preview", headers=H, json={"key": v["key"], "start_ms": 4000, "end_ms": 9000}).json()["job"]
    for _ in range(240):
        st = client.get(f"/api/jobs/{j}", headers=H).json()
        if st["state"] in ("done", "failed"):
            break
        time.sleep(0.25)
    assert st["state"] == "done", st
    assert st["result"]["checks_ok"]
    r = client.get(st["result"]["url"], params={"key": v["key"], "t": TOKEN})
    assert r.status_code == 200 and r.content[4:8] == b"ftyp"


def test_failed_export_reports_the_blocking_issues(client):
    v = made(client)
    tid = v["project"]["lines"][0]["tokens"][0]["id"]
    client.post("/api/edit", headers=H, json={"key": v["key"], "base_revision": v["project"]["revision"],
                                              "ops": [{"op": "set_token", "id": tid, "start_ms": None, "end_ms": None}]})
    j = client.post("/api/export", headers=H, json={"key": v["key"]}).json()["job"]
    for _ in range(200):
        st = client.get(f"/api/jobs/{j}", headers=H).json()
        if st["state"] in ("done", "failed"):
            break
        time.sleep(0.1)
    assert st["state"] == "failed" and "chưa có" in st["error"]


# --- the page in a real browser ---------------------------------------------------------------------------------------

def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _node_playwright() -> bool:
    if not shutil.which("node"):
        return False
    r = subprocess.run(["node", "-e", "require('playwright')"], capture_output=True, env=_node_env())
    return r.returncode == 0


def _node_env():
    import os
    env = dict(os.environ)
    npm = shutil.which("npm")  # npm.cmd on Windows: run by its full name
    root = subprocess.run([npm, "root", "-g"], capture_output=True, text=True).stdout.strip() if npm else ""
    if root:
        env["NODE_PATH"] = root + (os.pathsep + env["NODE_PATH"] if env.get("NODE_PATH") else "")
    return env


@pytest.mark.skipif(not _node_playwright(), reason="cần Node và Playwright")
def test_editor_page_tap_drag_undo_reload(work, tmp_path):
    import uvicorn
    (work / "nhac" / "loi.txt").write_text("[Phiên khúc]\nTrăng vừa lên <i>bên</i> bến cũ\nCon đò khẽ chạm vào đêm\n",
                                         encoding="utf-8")
    (work / "nhac" / "demo.json").unlink()
    port = _free_port()
    server = uvicorn.Server(uvicorn.Config(create_app([work], TOKEN, port), host="127.0.0.1", port=port,
                                           log_level="warning"))
    th = threading.Thread(target=server.run, daemon=True)
    th.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    try:
        r = subprocess.run(["node", str(ROOT / "tests" / "e2e_editor.js"), f"http://127.0.0.1:{port}/#t={TOKEN}",
                           "0/nhac/bai-bam-tay"], capture_output=True, text=True, timeout=180,
                           env={**_node_env(), "SHOT": str(tmp_path / "loi.png")})
    finally:
        server.should_exit = True
        th.join(timeout=10)
    out = json.loads(r.stdout.strip().splitlines()[-1])
    assert out["errors"] == [], json.dumps(out, ensure_ascii=False)
    assert out["chosen"] == "backing,lyrics", out["chosen"]
    assert out["hashGone"]
    assert out["literalHtml"] == 1 and out["injected"] == 0  # lyrics shown as text, never as HTML
    assert out["tappedStarts"] == out["chips"] and out["increasing"] and out["tapSource"] == "tap"
    assert out["dragDelta"] == -100  # 12 px at 120 px/s
    assert out["afterNudge"] == -80 and out["afterUndo"] == -90
    assert out["touching"] and out["secondMoved"] == -10 and out["stillTouching"]
    assert out["locked"] is True and out["sameAfterReload"]
    assert "lỗi chặn" in out["techText"] or "đạt kiểm máy" in out["techText"]
    assert "Người nghe thử" in out["listenText"] and "đã nghe duyệt" in out["listenText"]
    assert out["anchorDeltas"] == [0] * 8 + [100] * (out["chips"] - 8)  # the rest of the section moved together
    assert "cần nghe lại 1 câu" in out["staleText"] and "các câu khác giữ duyệt" in out["staleText"]
    assert out["rvLine"] == out["changedLine"] == "L02" and out["rvSummary"].startswith("Còn 1/")
    assert out["nudgeDeltas"] == {"L01": [0] * 6, "L02": [20] * 6}  # the whole line, nothing else
    assert "đã nghe duyệt" in out["reheardText"] and "nghe lại 1 câu" in out["reheardText"]
    assert out["rvStates"] == {"L01": "ok", "L02": "ok"} and out["rvAfter"]["left"] == 0  # L01: the song's approval
    assert len(out["gates"]) == 3 and "Xuất xem thử" in out["gates"][0]
