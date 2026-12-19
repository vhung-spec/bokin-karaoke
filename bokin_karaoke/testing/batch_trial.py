"""K5 trial: a batch of 10 made-up songs with one job wrong on purpose, a runner killed half way, the wrong job
fixed and run again. Writes bien-ban-lo.md / .json. Made-up songs only: proves the queue, not the timing."""

from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

from ..importers.create import create_project
from ..jobs.batch import Batch
from . import synth

BROKEN = 7  # the job wrong on purpose: its backing track is replaced after the project was made
KILLED = 3  # the job running when the runner (and the job's process) is killed


def _kill_tree(proc: subprocess.Popen) -> None:
    if os.name == "nt":
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True)
    else:
        os.killpg(proc.pid, signal.SIGKILL)
    proc.wait()


def run(out: Path, *, seconds: int = 46, n: int = 10, kill: bool = True, log=print) -> dict:
    out = Path(out)
    if out.exists() and any(out.iterdir()):
        raise SystemExit(f"{out} đã có dữ liệu: chọn thư mục trống (không ghi đè)")
    t_all = time.time()
    src = out / "nguon"
    synth.make(src, seconds=seconds)
    projects = []
    for i in range(1, n + 1):
        d = out / "du-an" / f"bai-{i:02}"
        d.mkdir(parents=True)
        shutil.copyfile(src / "dem.wav", d / "nhac-dem.wav")
        create_project(d, title=f"Bài thử lô {i:02}", backing=d / "nhac-dem.wav", lyrics=src / "loi.txt",
                       timing=src / "suno-words.json", project_id=f"lo-thu-{i:02}")
        projects.append(d)
    # wrong on purpose: someone replaced the backing of song 7 with another file (2 s shorter, other hash)
    bad = projects[BROKEN - 1] / "nhac-dem.wav"
    keep = out / "nhac-dem-bai-07-dung.wav"
    shutil.move(bad, keep)
    subprocess.run(["ffmpeg", "-v", "error", "-i", str(keep), "-t", str(seconds - 2), "-c", "copy", str(bad)], check=True)

    lo = out / "lo"
    b = Batch(lo, create=True)
    added = [b.add(d) for d in projects]
    steps = [{"buoc": "thêm 10 việc", "canh_bao": {a["id"]: a["warnings"] for a in added if a.get("warnings")}}]
    log(f"đã thêm {len(added)} việc; cảnh báo ở việc {sorted(steps[0]['canh_bao'])}")

    if kill:  # a runner killed in the middle of a job (power cut, window closed)
        cmd = [sys.executable, "-m", "bokin_karaoke", "lo", "chay", str(lo)]
        kw = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {"start_new_session": True}
        proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **kw)
        t0 = time.time()
        while time.time() - t0 < 600:
            j = b.job(KILLED)
            if j["state"] == "running" and j["pid"] and (lo / "log" / f"viec-{KILLED}-lan-1.log").is_file() and \
                    "2/5" in (lo / "log" / f"viec-{KILLED}-lan-1.log").read_text(encoding="utf-8"):
                time.sleep(2)
                break
            time.sleep(0.2)
        _kill_tree(proc)
        states = {j["id"]: j["label"] for j in b.jobs()}
        steps.append({"buoc": f"tắt hẳn tiến trình chạy lô và tiến trình dựng khi việc {KILLED} đang dựng",
                      "trang_thai": states,
                      "thu_muc_tam_con_lai": sorted(x.name for x in (projects[KILLED - 1] / "xuat").glob(".tmp-*"))})
        log(f"đã tắt giữa chừng: {states}")

    t1 = time.time()
    r = b.run(log=log)
    after = {j["id"]: {"state": j["label"], "attempts": j["attempts"], "error": j["error"]} for j in b.jobs()}
    steps.append({"buoc": "chạy lại lô (khôi phục)", "giay": round(time.time() - t1, 1), "ket_qua": after,
                  "khoi_phuc": [json.loads(e["detail"] or "{}") | {"job": e["job"]} for e in _events(b, "khôi phục")]})
    done_first = sorted(i for i, v in after.items() if v["state"] == "xong")
    failed_first = sorted(i for i, v in after.items() if v["state"] == "lỗi")
    log(f"xong {done_first}, lỗi {failed_first}")

    # fix the wrong job and run only that one again
    shutil.copyfile(keep, bad)
    again = b.retry()
    t2 = time.time()
    r2 = b.run(log=log)
    final = b.jobs()
    steps.append({"buoc": "sửa việc lỗi (đặt lại đúng nhạc đệm), chạy lại đúng việc lỗi", "chay_lai": again,
                  "giay": round(time.time() - t2, 1), "da_chay": [x["id"] for x in r2["ran"]]})

    checks = []
    for j in final:
        o = Path(j["output"]) if j["output"] else None
        man = json.loads((o / "render_manifest.json").read_text(encoding="utf-8")) if o and o.is_dir() else {}
        ok = bool(man) and all(v.get("checks", {}).get("ok", True) for v in man.get("outputs", {}).values())
        checks.append({"id": j["id"], "title": j["title"], "state": j["label"], "attempts": j["attempts"],
                       "seconds": j["seconds"], "mp4_ok": ok, "output": o.name if o else None})
    leftovers = sorted(str(x.relative_to(out)) for d in projects for x in (d / "xuat").glob(".tmp-*")) \
        if all((d / "xuat").is_dir() for d in projects) else []
    outputs = sum(1 for d in projects if (d / "xuat").is_dir() for x in (d / "xuat").iterdir() if not x.name.startswith("."))
    summary = {
        "viec": n, "xong_luot_dau": len(done_first), "loi_luot_dau": failed_first,
        "loi_viec_sai": next((v["error"] for i, v in after.items() if i == BROKEN), None),
        "sau_khi_sua": {j["id"]: j["label"] for j in final},
        "mp4_dat": sum(c["mp4_ok"] for c in checks), "thu_muc_xuat": outputs, "thu_muc_tam_con_lai": leftovers,
        "lan_chay_moi_viec": {c["id"]: c["attempts"] for c in checks},
        "giay_moi_viec": [c["seconds"] for c in checks], "tong_giay": round(time.time() - t_all, 1)}
    ok = (len(done_first) == n - 1 and failed_first == [BROKEN] and all(c["state"] == "xong" and c["mp4_ok"] for c in checks)
          and outputs == n and not leftovers and again == [BROKEN] and [x["id"] for x in r2["ran"]] == [BROKEN])
    summary["dat"] = ok
    report = {"tom_tat": summary, "cac_buoc": steps, "viec": checks}
    (out / "bien-ban-lo.json").write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (out / "bien-ban-lo.md").write_text(_md(report), encoding="utf-8")
    return report


def _events(b: Batch, what: str) -> list[dict]:
    with b.db() as c:
        return [dict(r) for r in c.execute("SELECT * FROM events WHERE what=? ORDER BY id", (what,))]


def _md(r: dict) -> str:
    s = r["tom_tat"]
    lines = ["# Biên bản dựng thử lô (K5)", "",
             "Bài thử tổng hợp (lời tự viết, giọng tổng hợp): chỉ thử hàng đợi, không phải bằng chứng căn giọng.", "",
             f"- Kết quả máy kiểm: **{'đạt' if s['dat'] else 'chưa đạt'}**",
             f"- {s['viec']} việc; lượt đầu xong {s['xong_luot_dau']}, lỗi {s['loi_luot_dau']} (việc {BROKEN} sai có chủ ý)",
             f"- Lỗi của việc sai: {s['loi_viec_sai']}",
             f"- Sau khi sửa và chạy lại đúng việc lỗi: {sum(v == 'xong' for v in s['sau_khi_sua'].values())}/{s['viec']} xong",
             f"- MP4 qua kiểm tra: {s['mp4_dat']}/{s['viec']}; thư mục xuất: {s['thu_muc_xuat']}; thư mục tạm còn lại: "
             f"{len(s['thu_muc_tam_con_lai'])}",
             f"- Số lần chạy mỗi việc: {s['lan_chay_moi_viec']}",
             f"- Tổng thời gian: {s['tong_giay']} s", "", "## Các bước", ""]
    for st in r["cac_buoc"]:
        lines.append(f"### {st['buoc']}")
        lines.append("")
        lines.append("```json")
        lines.append(json.dumps({k: v for k, v in st.items() if k != "buoc"}, ensure_ascii=False, indent=1))
        lines.append("```")
        lines.append("")
    lines += ["## Từng việc", "", "| Việc | Bài | Trạng thái | Lần chạy | Giây | MP4 |", "|---|---|---|---|---|---|"]
    for c in r["viec"]:
        lines.append(f"| {c['id']} | {c['title']} | {c['state']} | {c['attempts']} | {c['seconds']} | "
                     f"{'đạt' if c['mp4_ok'] else 'không'} |")
    return "\n".join(lines) + "\n"
