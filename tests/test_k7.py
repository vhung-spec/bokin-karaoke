"""K7: beats found by the machine for the count-in dots, and the review work that is left to a person. Made-up songs only."""

from __future__ import annotations

import csv
import datetime as dt
import json

import numpy as np
import pytest
from conftest import cli_json, run_cli
from test_k4 import needs_ffmpeg, song_project  # noqa: F401  (fixtures)

from bokin_karaoke.core import gates as G
from bokin_karaoke.core import reconcile, review, timelog
from bokin_karaoke.core.edit import EditError, apply_ops
from bokin_karaoke.core.store import ProjectStore
from bokin_karaoke.core.validate import check, listening_status
from bokin_karaoke.media import beats
from bokin_karaoke.testing.synth import BEAT_MS, BPM


@needs_ffmpeg
def test_beats_of_the_made_up_bolero(short_song):
    r = beats.analyse_file(short_song / "dem.wav")
    assert abs(r["bpm"] - BPM) < 0.5, r["bpm"]  # not the double (shaker on eighths) nor the half
    grid = np.arange(0, 80000, BEAT_MS)
    err = np.array([np.min(np.abs(grid - b)) for b in r["beats_ms"]])
    assert len(r["beats_ms"]) >= 0.95 * (75000 / BEAT_MS) and np.median(err) <= 15 and np.mean(err <= 30) >= 0.95, err
    ok, why = beats.verdict(r)
    assert ok and "BPM" in why and r["even"] < 0.02


def test_no_beat_in_noise_or_silence():
    rng = np.random.default_rng(1)
    noise = (0.1 * rng.normal(size=beats.RATE * 30)).astype(np.float32)
    ok, why = beats.verdict(beats.analyse(noise))
    assert not ok and ("không rõ" in why or "không đều" in why), why
    ok, why = beats.verdict(beats.analyse(np.zeros(beats.RATE * 30, np.float32)))
    assert not ok


def test_a_stored_guess_keeps_only_what_made_it():
    p = {"beats_ms": [], "revision": 1}
    apply_ops(p, [{"op": "set_beats", "beats_ms": [1000, 2000], "source": {"kind": "auto", "bpm": 60.0, "x": [1],
                                                                           "method": "m"}}])
    assert p["beats_source"] == {"kind": "auto", "bpm": 60.0, "method": "m"}
    with pytest.raises(EditError):
        apply_ops(p, [{"op": "set_beats", "beats_ms": [1000], "source": {"bpm": 60}}])


@needs_ffmpeg
def test_machine_beats_give_count_ins_that_are_listened_to(song_project):  # noqa: F811
    before = json.loads(run_cli("kiem", song_project, check=False).stdout)
    assert any("chưa có chấm báo vào" in i for i in before["issues"])  # no beats came with this song
    r = cli_json("phach", song_project, "--ghi")
    assert r["dung_duoc"] and abs(r["bpm"] - BPM) < 0.5 and r["revision"] == 2
    p = ProjectStore(song_project).load()
    assert p["beats_source"]["kind"] == "auto" and p["beats_source"]["method"] == beats.METHOD
    after = json.loads(run_cli("kiem", song_project, check=False).stdout)
    assert not any("chưa có chấm báo vào" in i for i in after["issues"])
    guessed = [i for i in after["issues"] if "chấm báo vào theo phách máy dò" in i]
    assert guessed and len(guessed) == sum("chưa có chấm báo vào" in i for i in before["issues"])
    assert reconcile.note_kind("layout", guessed[0].split(": ", 1)[1]) == ("layout/countin-guessed", "listen")
    # a second run replaces the machine's own guess, never beats a person or a file gave
    assert cli_json("phach", song_project, "--ghi")["revision"] == 3
    st = ProjectStore(song_project)
    p = st.load()
    st.edit(p["revision"], [{"op": "set_beats", "beats_ms": [b + 5 for b in p["beats_ms"]], "source": "manual"}])
    r = run_cli("phach", song_project, "--ghi", check=False)
    assert r.returncode == 2 and "--thay" in r.stderr
    assert cli_json("phach", song_project, "--ghi", "--thay")["dung_duoc"]


# --- K7: listening review by line, the three gates, the rights ledger, time per stage -----------------------------------

LEDGER_HEADER = ("song_id,arrangement_id,output_kind,asset_role,asset_hash,proof_ref,owner,grantor,authority,evidence_hash,"
                 "basis,internal_preview,karaoke_video,display_lyrics,adapt,record,distribute_youtube,monetise,train_model,"
                 "platform,channel,territories,valid_from,valid_until,timezone,attribution,restrictions,ai_disclosure,"
                 "content_id_reference,status,checked_by,checked_on,next_review")
TIME_HEADER = ("song_id,asset_sha256,arrangement_id,operator_id,method,assignment_order,duration_s,setup_s,listen_s,"
               "adjust_s,verify_s,blocked_wait_s,background_compute_s,excluded_idle_s,changes_n,critical_misses_n,"
               "audit_sample_n,first_pass,windows_build,app_revision")


def _edit(folder, *ops, label=""):
    st = ProjectStore(folder)
    p, _ = st.edit(st.load()["revision"], list(ops), label=label)
    return p


def _unlock_all(folder):
    p = ProjectStore(folder).load()
    return _edit(folder, {"op": "lock", "ids": [t["id"] for x in p["lines"] for t in x["tokens"]], "locked": False})


def _approve(folder, by="Người nghe"):
    return _edit(folder, {"op": "listen", "ok": True, "by": by})


def test_an_edit_reopens_only_the_lines_it_changed(demo_project):
    p = _approve(demo_project)
    assert listening_status(p)["state"] == "approved" and set(p["listening"]["line_hashes"]) == {"L01", "L02", "L03", "L04"}
    p = _unlock_all(demo_project)
    assert listening_status(p)["state"] == "approved"  # unlocking moved nothing: the approval holds
    # a spelling fix in one line: only that line needs an ear again
    words = [t["text"] for t in p["lines"][1]["tokens"]]
    p = _edit(demo_project, {"op": "edit_line_text", "id": "L02", "text": " ".join(words[:-1] + [words[-1] + "a"])})
    ls = listening_status(p)
    assert ls["state"] == "stale" and ls["lines"] == ["L02"] and "các câu khác giữ duyệt" in ls["text"]
    q = {x["line_id"]: x for x in review.queue(p, check(p, official=True))}
    assert q["L02"]["state"] == "stale" and q["L01"]["state"] == "ok" and q["L01"]["via"] == "song"
    assert review.summary(list(q.values()))["left"] == 1
    # heard again on what it is now: the song is approved again, without hearing the rest
    p = _edit(demo_project, {"op": "review_line", "line_id": "L02", "verdict": "ok", "by": "B", "hash": q["L02"]["hash"]})
    ls = listening_status(p)
    assert ls["state"] == "approved" and "nghe lại 1 câu" in ls["text"]
    # a verdict on a line that changed since it was heard is refused
    with pytest.raises(EditError, match="đã đổi sau khi nghe"):
        _edit(demo_project, {"op": "review_line", "line_id": "L03", "verdict": "ok", "by": "B", "hash": "0" * 16})
    # moving the boundary between two lines reopens both
    a, b = p["lines"][2]["tokens"][-1], p["lines"][3]["tokens"][0]
    gap = b["start_ms"] - a["end_ms"]
    p = _edit(demo_project, {"op": "set_token", "id": a["id"], "end_ms": a["end_ms"] + gap // 2},
              {"op": "set_token", "id": b["id"], "start_ms": a["end_ms"] + gap // 2})
    assert listening_status(p)["lines"] == ["L03", "L04"]


def test_a_new_picture_keeps_the_approval_and_a_new_backing_reopens_the_song(demo_project, tmp_path):
    p = _approve(demo_project)
    st = ProjectStore(demo_project)
    p2 = dict(p)
    p2["assets"] = {**p["assets"], "background": {**p["assets"]["background"], "sha256": "b" * 64, "name": "khac.jpg"}}
    p = st.save(p2, p["revision"], timing=False, label="gán background")
    assert listening_status(p)["state"] == "approved"
    p2 = dict(p)
    p2["assets"] = {**p["assets"], "backing": {**p["assets"]["backing"], "sha256": "c" * 64}}
    p = st.save(p2, p["revision"], timing=False, label="gán backing")
    ls = listening_status(p)
    assert ls["state"] == "stale" and ls["scope"] == "song" and "nhạc đệm" in ls["text"]


def test_an_approval_from_before_k7_reopens_the_whole_song(demo_project):
    p = _approve(demo_project)
    st = ProjectStore(demo_project)
    old = dict(p)
    old["listening"] = {k: v for k, v in p["listening"].items() if k != "line_hashes"}  # as 0.5.x wrote it
    p = st.save(old, p["revision"], timing=False, label="bản cũ")
    assert listening_status(p)["state"] == "approved"
    q = review.queue(p, check(p, official=True))
    assert all(x["state"] == "ok" and x["via"] == "song" for x in q)  # an old approval that holds speaks for every line
    p = _unlock_all(demo_project)
    t = p["lines"][0]["tokens"][0]
    p = _edit(demo_project, {"op": "set_token", "id": t["id"], "start_ms": t["start_ms"] + 10})
    ls = listening_status(p)
    assert ls["state"] == "stale" and ls["scope"] == "song"
    assert all(x["state"] == "waiting" for x in review.queue(p, check(p, official=True)))


def test_the_four_choices_and_what_they_open(demo_project):
    p = _approve(demo_project)
    p = _edit(demo_project, {"op": "review_line", "line_id": "L03", "verdict": "early", "by": "A", "note": "chữ sớm 2 tiếng"})
    ev = G.evaluate(demo_project, p)
    assert any("sớm, muộn hoặc chưa rõ (L03)" in b for b in ev["gates"]["giao"]["blockers"])
    assert ev["review"]["open_verdicts"] == 1
    with pytest.raises(EditError, match="lựa chọn nghe"):
        _edit(demo_project, {"op": "review_line", "line_id": "L03", "verdict": "maybe", "by": "A"})
    with pytest.raises(EditError, match="tên người nghe"):
        _edit(demo_project, {"op": "review_line", "line_id": "L03", "verdict": "ok", "by": ""})
    # the words ran early: unlock, nudge the line 50 ms later, hear it, "Đúng"
    _unlock_all(demo_project)
    p = _edit(demo_project, {"op": "nudge_line", "line_id": "L03", "delta_ms": 50},
              {"op": "review_line", "line_id": "L03", "verdict": "ok", "by": "A"})
    assert G.evaluate(demo_project, p)["review"]["open_verdicts"] == 0
    assert listening_status(p)["state"] == "approved"  # the nudged line was heard again after the song approval


def test_nudging_a_line(demo_project):
    p = _unlock_all(demo_project)
    l2 = [dict(t) for t in p["lines"][1]["tokens"]]
    prev = dict(p["lines"][0]["tokens"][-1])
    # earlier by more than the gap to the line before: that syllable now ends where this line starts
    d = -(l2[0]["start_ms"] - prev["end_ms"]) - 20
    p = _edit(demo_project, {"op": "nudge_line", "line_id": "L02", "delta_ms": d})
    got = p["lines"][1]["tokens"]
    assert [t["start_ms"] for t in got] == [t["start_ms"] + d for t in l2]
    assert p["lines"][0]["tokens"][-1]["end_ms"] == got[0]["start_ms"] and got[0]["source"] == "manual"
    assert not [i for i in check(p) if i.level == "error"]
    with pytest.raises(EditError, match="tối đa 1000"):
        _edit(demo_project, {"op": "nudge_line", "line_id": "L02", "delta_ms": 5000})
    _edit(demo_project, {"op": "lock", "ids": [got[1]["id"]]})
    with pytest.raises(EditError, match="đã khóa"):
        _edit(demo_project, {"op": "nudge_line", "line_id": "L02", "delta_ms": 20})


def test_keep_the_old_version_of_a_line(demo_project):
    p = _unlock_all(demo_project)
    with pytest.raises(EditError, match="không có bản cũ"):
        _edit(demo_project, {"op": "restore_line", "line_id": "L02"})
    last1, l2 = p["lines"][0]["tokens"][-1], p["lines"][1]["tokens"]
    props = {last1["id"]: {"base_start": last1["start_ms"], "base_end": last1["end_ms"], "start_ms": last1["start_ms"],
                           "end_ms": last1["end_ms"] - 30, "reasons": ["máy đề xuất: nghe kiểm"]}}
    for t in l2:
        props[t["id"]] = {"base_start": t["start_ms"], "base_end": t["end_ms"], "start_ms": t["start_ms"] - 30,
                          "end_ms": t["end_ms"] - 30, "reasons": ["máy đề xuất: nghe kiểm"]}
    p = _edit(demo_project, {"op": "apply_proposal", "proposals": props, "model": "dragonswing-vi", "file": "x.json"})
    assert p["proposals_applied"][-1]["model"] == "dragonswing-vi" and p["proposals_applied"][-1]["applied"] == len(props)
    q = {x["line_id"]: x for x in review.queue(p, check(p, official=True))}
    assert q["L02"]["has_old"] and q["L01"]["has_old"]
    p = _edit(demo_project, {"op": "restore_line", "line_id": "L02"})
    assert [(t["start_ms"], t["end_ms"], t["source"]) for t in p["lines"][1]["tokens"]] == \
        [(t["start_ms"], t["end_ms"], t["source"]) for t in l2]
    assert all("before_ai" not in t and not t["review_reasons"] for t in p["lines"][1]["tokens"])
    assert p["lines"][0]["tokens"][-1]["end_ms"] == last1["end_ms"]  # the end the proposal had moved


def test_heard_lines_turn_their_warnings_into_information(demo_project):
    p = _unlock_all(demo_project)
    t = p["lines"][1]["tokens"][0]
    p = _edit(demo_project, {"op": "set_token", "id": t["id"], "end_ms": t["start_ms"] + 60})  # a short syllable
    short = [i for i in check(p) if i.code == "short"]
    assert short and short[0].level == "warning"
    p = _edit(demo_project, {"op": "review_line", "line_id": "L02", "verdict": "ok", "by": "A"})
    short = [i for i in check(p) if i.code == "short"]
    assert short[0].level == "info" and "đã nghe: Đúng" in short[0].message
    p = _edit(demo_project, {"op": "set_token", "id": t["id"], "end_ms": t["start_ms"] + 70})
    assert next(i for i in check(p) if i.code == "short").level == "warning"  # changed again: an ear again


def _ledger(folder, rows: list[dict]) -> None:
    head = LEDGER_HEADER.split(",")
    lines = [LEDGER_HEADER] + [",".join(r.get(k, "") for k in head) for r in rows]
    (folder / "quyen.csv").write_text("\ufeff" + "\n".join(lines) + "\n", encoding="utf-8")


def _rights(song, **over):
    base = {"song_id": song, "asset_role": "work", "proof_ref": "HD-01", "grantor": "Công ty A", "internal_preview": "yes",
            "karaoke_video": "yes", "display_lyrics": "yes", "record": "yes", "distribute_youtube": "yes",
            "monetise": "no", "platform": "youtube", "channel": "*", "territories": "VN", "valid_from": "2026-01-01",
            "valid_until": "2027-12-31", "timezone": "Asia/Ho_Chi_Minh", "ai_disclosure": "nhạc tạo bằng AI",
            "content_id_reference": "ineligible_karaoke", "status": "approved", "checked_by": "Người kiểm"}
    return {**base, **over}


NOW = dt.datetime(2026, 12, 21, 3, tzinfo=dt.UTC)


def test_three_gates_with_the_rights_ledger(demo_project):
    p = ProjectStore(demo_project).load()
    song = p["project_id"]
    ev = G.evaluate(demo_project, p, now=NOW)
    assert ev["gates"]["xem_thu"]["ok"] and "chỉ xem thử nội bộ" in ev["gates"]["xem_thu"]["notes"][0]
    assert not ev["gates"]["giao"]["ok"] and any("hồ sơ quyền" in b for b in ev["gates"]["giao"]["blockers"])
    _ledger(demo_project, [_rights(song), _rights(song, asset_role="backing", proof_ref="HD-02")])
    p = _approve(demo_project)
    ev = G.evaluate(demo_project, p, now=NOW)
    assert ev["gates"]["giao"]["ok"], ev["gates"]["giao"]
    assert not ev["gates"]["phat_hanh"]["ok"] and any("lãnh thổ" in b for b in ev["gates"]["phat_hanh"]["blockers"])
    p = _edit(demo_project, {"op": "set_meta", "release": {"platform": "youtube", "channel": "Kênh A", "territories": "VN"}})
    ev = G.evaluate(demo_project, p, now=NOW)
    assert ev["gates"]["phat_hanh"]["ok"], ev["gates"]["phat_hanh"]
    assert any("kiếm tiền: chưa" in n for n in ev["gates"]["phat_hanh"]["notes"])  # shown, not a blocker
    # a territory the row does not give, the Content ID reference, the AI disclosure, an expired row
    p = _edit(demo_project, {"op": "set_meta", "release": {"platform": "youtube", "territories": "VN;US"}})
    assert any("lãnh thổ VN" in b for b in G.evaluate(demo_project, p, now=NOW)["gates"]["phat_hanh"]["blockers"])
    p = _edit(demo_project, {"op": "set_meta", "release": {"platform": "youtube", "territories": "VN"}})
    _ledger(demo_project, [_rights(song, content_id_reference="", ai_disclosure=""),
                           _rights(song, asset_role="backing", proof_ref="HD-02")])
    bl = G.evaluate(demo_project, p, now=NOW)["gates"]["phat_hanh"]["blockers"]
    assert any("ineligible_karaoke" in b for b in bl)
    _ledger(demo_project, [_rights(song, valid_until="2026-12-20"), _rights(song, asset_role="backing", proof_ref="HD-02")])
    ev = G.evaluate(demo_project, p, now=NOW)
    assert not ev["gates"]["giao"]["ok"] and any("hết hạn ngày 2026-12-20" in b for b in ev["gates"]["giao"]["blockers"])
    assert not ev["gates"]["xem_thu"]["ok"]  # no right left even for an internal look
    _ledger(demo_project, [_rights(song, status="pending"), _rights(song, asset_role="backing", proof_ref="HD-02")])
    assert any("đang chờ" in b for b in G.evaluate(demo_project, p, now=NOW)["gates"]["xem_thu"]["blockers"])
    # the end of the day is the end of the day in Vietnam
    _ledger(demo_project, [_rights(song, valid_until="2026-12-21"), _rights(song, asset_role="backing", proof_ref="HD-02")])
    late = dt.datetime(2026, 12, 21, 17, 30, tzinfo=dt.UTC)  # 00:30 on the 22nd in Vietnam
    assert G.evaluate(demo_project, p, now=NOW)["gates"]["giao"]["ok"]
    assert not G.evaluate(demo_project, p, now=late)["gates"]["giao"]["ok"]


def test_a_model_under_review_holds_the_release_until_the_ledger_says(demo_project):
    p = ProjectStore(demo_project).load()
    song = p["project_id"]
    _ledger(demo_project, [_rights(song), _rights(song, asset_role="backing", proof_ref="HD-02")])
    _approve(demo_project)
    p = _edit(demo_project, {"op": "set_meta", "release": {"territories": "VN"}})
    assert G.evaluate(demo_project, p, now=NOW)["gates"]["phat_hanh"]["ok"]
    _unlock_all(demo_project)
    t = p["lines"][1]["tokens"][0]
    p = _edit(demo_project, {"op": "apply_proposal", "model": "dragonswing-vi", "proposals": {t["id"]: {
        "base_start": t["start_ms"], "base_end": t["end_ms"], "start_ms": t["start_ms"] - 20, "end_ms": t["end_ms"],
        "reasons": ["máy đề xuất (M3 dragonswing-vi; đã trừ độ trễ chung +50 ms đo trên 30 mốc giữ nguyên): nghe kiểm"]}}})
    bl = G.evaluate(demo_project, p, now=NOW)["gates"]["phat_hanh"]["blockers"]
    assert any("dragonswing-vi" in b and "commercial_review_pending" in b for b in bl)
    _ledger(demo_project, [_rights(song), _rights(song, asset_role="backing", proof_ref="HD-02"),
                           _rights(song, asset_role="model:dragonswing-vi", proof_ref="PL-03")])
    assert not any("dragonswing" in b for b in G.evaluate(demo_project, p, now=NOW)["gates"]["phat_hanh"]["blockers"])
    p = _edit(demo_project, {"op": "apply_proposal", "model": "duoi", "proposals": {}})  # nothing applied: no record
    assert [r["model"] for r in p["proposals_applied"]] == ["dragonswing-vi"]
    # accepted before K7 kept a log: the reason on the syllable names the method; nothing known there: "không rõ"
    old = dict(p, proposals_applied=[])
    assert G.models_used(old) == ["dragonswing-vi"]
    for line in old["lines"]:
        for k in line["tokens"]:
            k["review_reasons"] = [r.replace("dragonswing-vi", "mo-hinh-la") for r in k.get("review_reasons", [])]
    assert G.models_used(old) == ["không rõ"]


def test_command_line_page_and_batch_give_the_same_decision(demo_project, tmp_path):
    from fastapi.testclient import TestClient

    from bokin_karaoke.api.server import create_app
    p = ProjectStore(demo_project).load()
    song = p["project_id"]
    _ledger(demo_project, [_rights(song, valid_until="2099-12-31"),
                           _rights(song, asset_role="backing", proof_ref="HD-02", valid_until="2099-12-31")])
    out = cli_json("cong", demo_project, "--lanh-tho", "VN")
    names = G.GATES
    assert out[names["giao"]]["dat"] is False and any("người nghe" in b for b in out[names["giao"]]["chan"])
    assert run_cli("cong", demo_project, "--can", "giao", check=False).returncode == 1
    r = run_cli("xuat", demo_project, "--cong", "giao", check=False)
    assert r.returncode == 2 and "Đủ điều kiện giao" in r.stderr and "người nghe" in r.stderr
    app = create_app([demo_project.parent], "t" * 32, 8765)
    c = TestClient(app, base_url="http://127.0.0.1:8765")
    key = next(x["key"] for x in c.get("/api/projects", headers={"X-Bokin-Token": "t" * 32}).json()["projects"])
    view = c.get("/api/project", params={"key": key}, headers={"X-Bokin-Token": "t" * 32}).json()
    assert view["gates"]["gates"]["giao"]["blockers"] == out[names["giao"]]["chan"]
    assert view["review_summary"]["lines"] == 4
    lot = tmp_path / "lo"
    added = cli_json("lo", "them", lot, demo_project, "--cong", "giao")
    assert any("Đủ điều kiện giao" in w for w in added[0]["warnings"])
    # approved while it waits, then the right ends before it runs: the job stops at the gate, with the reason
    _approve(demo_project)
    assert run_cli("cong", demo_project, "--can", "giao", check=False).returncode == 0
    _ledger(demo_project, [_rights(song, valid_until="2026-01-31"),
                           _rights(song, asset_role="backing", proof_ref="HD-02", valid_until="2099-12-31")])
    run_cli("lo", "chay", lot, check=False)
    job = cli_json("lo", "xem", lot)["list"][0]
    assert job["error"] and "Đủ điều kiện giao" in job["error"] and "hết hạn ngày 2026-01-31" in job["error"]
    assert run_cli("cong", demo_project, "--can", "giao", check=False).returncode == 1


def test_time_per_stage_from_the_records(demo_project):
    hist = demo_project / "history"
    t0 = 1_800_000_000.0
    saves = [{"at": t0, "rev": 2, "label": "tạo", "timing": True},
             {"at": t0 + 100, "rev": 3, "label": "nhích", "timing": True, "ops": ["nudge_line"]},
             {"at": t0 + 400, "rev": 4, "label": "câu L02", "timing": False, "ops": ["review_line"]}]
    acts = [{"at": t0 + 10, "event": "open"}, {"at": t0 + 20, "event": "play"}, {"at": t0 + 80, "event": "pause"},
            {"at": t0 + 150, "event": "job_queued", "job": "j", "kind": "preview"},
            {"at": t0 + 151, "event": "job_start", "job": "j", "kind": "preview"},
            {"at": t0 + 171, "event": "job_end", "job": "j", "kind": "preview", "state": "done"},
            {"at": t0 + 172, "event": "watch"}, {"at": t0 + 187, "event": "watch_end"},
            {"at": t0 + 200, "event": "away"}, {"at": t0 + 380, "event": "here"}]
    (hist / "log.jsonl").write_text("".join(json.dumps(x) + "\n" for x in saves), encoding="utf-8")
    (hist / "activity.jsonl").write_text("".join(json.dumps(x) + "\n" for x in acts), encoding="utf-8")
    s = timelog.stages(demo_project)
    assert s["listen"] == 60 and s["compute"] == 20 and s["blocked"] == 21
    assert s["verify"] == 15 + 13 + 20  # the preview, after it until "away", and from "here" to the line's verdict
    assert s["idle"] == 180 and s["setup"] == 20 and s["adjust"] == 20 + 50 + 1
    assert sum(s[k] for k in ("setup", "listen", "adjust", "verify", "blocked", "idle")) == 400  # all of it, once
    out = demo_project.parent / "cong_doan.csv"
    r = cli_json("cong-doan", demo_project, "--ra", out, "--nguoi", "nv01", "--thu-tu", "3")
    row = r["rows"][0]
    assert row["operator_id"] == "nv01" and row["method"] == "M1" and row["assignment_order"] == "3"
    assert row["duration_s"] == round(s["setup"] + s["listen"] + s["adjust"] + s["verify"] + s["blocked"], 1)
    with open(out, encoding="utf-8-sig", newline="") as f:
        assert next(csv.reader(f)) == TIME_HEADER.split(",")
    assert run_cli("cong-doan", demo_project, "--ra", out, check=False).returncode == 2  # never overwritten
