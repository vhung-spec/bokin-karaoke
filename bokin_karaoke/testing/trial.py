"""K3 production trial: whole songs through the same steps a person takes, each step timed, every problem written down.

Songs (none of them is a real recording; see each `note`):
  A  test song 1 (5:12) from a BOKIN approved release made for the test: lyrics and word times found in the release,
     a channel template, the warning spots previewed with the voice, karaoke + sung guide exported.
  B  test song 2 (other words) whose backing got a 4 s longer interlude after the times were made: imported as they are,
     then put right with one anchor (as a person would after hearing it); the voiced mix is of the old cut, so the sung
     guide must be refused.
  C  the starter kit's "Bến đò trăng" (moon-v1), checked with the kit's own check_video.py.
  D  a release that has only the voiced master: must stop and say the backing is missing.

The "person" steps (split a long line, anchor a section) are done here from the known answer, and written in the report as
such: on a real song a person does them by ear in the editor. Machine results and what waits for a listener are kept
apart in the report.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import time
import traceback
from pathlib import Path

from ..core import model
from ..core.layout import load_template, template_dirs
from ..core.score import score
from ..core.store import ProjectStore
from ..core.validate import check, listening_status, status
from ..importers.bokin_release import read_release
from ..importers.create import create_project, project_from_json
from ..render.package import ExportError, export, preview, warning_spots
from . import synth


def _log(msg: str) -> None:
    print(msg, file=sys.stderr)

ROOT = Path(__file__).resolve().parents[2]
STARTER = ROOT / "tests" / "fixtures" / "starter"


class Song:
    def __init__(self, key: str, title: str, note: str):
        self.rec = {"key": key, "title": title, "note": note, "steps": [], "problems": [], "fixes": [], "outputs": {},
                    "machine": {}, "waiting_for_people": []}
        self.t0 = time.time()

    def step(self, name: str, fn, *, expect_fail: bool = False):
        t = time.time()
        row = {"step": name}
        try:
            out = fn()
            row.update(ok=not expect_fail, seconds=round(time.time() - t, 1))
            if expect_fail:
                row["note"] = "lẽ ra phải dừng mà không dừng"
                self.rec["problems"].append(f"{name}: lẽ ra phải dừng")
            self.rec["steps"].append(row)
            return out
        except Exception as e:  # noqa: BLE001
            msg = " ".join(str(e).strip().splitlines()[:3]) if str(e).strip() else type(e).__name__
            row.update(ok=expect_fail, seconds=round(time.time() - t, 1), error=msg)
            if expect_fail:
                row["note"] = "dừng đúng như mong đợi"
            else:
                self.rec["problems"].append(f"{name}: {msg}")
                row["trace"] = traceback.format_exc(limit=3)
            self.rec["steps"].append(row)
            return None

    def done(self) -> dict:
        self.rec["seconds_total"] = round(time.time() - self.t0, 1)
        self.rec["ok"] = not self.rec["problems"]
        return self.rec


def _issues_text(p: dict, folder: Path) -> tuple[list[str], list[str], dict]:
    tpl = load_template(p.get("template") or "moon-v1", template_dirs(folder))
    issues = check(p, official=True, template=tpl)
    errs = [f"{i.where}: {i.message}" for i in issues if i.level == "error"]
    warns = [f"{i.where}: {i.message}" for i in issues if i.level == "warning"]
    return errs, warns, status(p, issues)


def _split_long_lines(st: ProjectStore, song: Song) -> None:
    """What a person does for 'line too long': split at the longest breath in its middle part"""
    p = st.load()
    errs, _, _ = _issues_text(p, st.folder)
    ops = []
    for line in p["lines"]:
        if not any(e.startswith(line["id"] + ":") and "quá dài" in e for e in errs):
            continue
        toks = line["tokens"]
        n = len(toks)
        cands = range(max(1, n // 3), min(n - 1, 2 * n // 3) + 1)
        k = max(cands, key=lambda i: (toks[i]["start_ms"] or 0) - (toks[i - 1]["end_ms"] or 0))
        ops.append({"op": "split_line", "line_id": line["id"], "before": toks[k]["id"]})
    if ops:
        st.edit(p["revision"], ops, label="chia dòng dài")
        song.rec["fixes"].append(f"người sửa: chia {len(ops)} dòng dài ở chỗ lấy hơi ({', '.join(o['line_id'] for o in ops)})")


def _score(gold_file: Path, p: dict) -> dict:
    gold = json.loads(gold_file.read_text(encoding="utf-8"))
    r = score(gold, p)
    return {"onset_p50_ms": r["onset"]["p50_abs_ms"], "onset_p90_ms": r["onset"]["p90_abs_ms"],
            "onset_worst_ms": r["onset"]["worst_abs_ms"], "within_150ms": round(r["onset_within_150ms_all_gold"], 4),
            "held_end_median_ms": (r["held_offset"] or {}).get("median_signed_ms"), "coverage": r["coverage"]}


def song_a(out: Path, data: Path, channel: str) -> dict:
    s = Song("A", "Bài thử tổng hợp (5:12) từ bản duyệt", "bài tự làm có đáp án; giọng là âm tổng hợp, không phải người hát")
    src = data / "bai-1"
    meta = s.step("chuẩn bị bài thử (không tính vào sản xuất)", lambda: synth.make(src, seed=7, variant=1))
    rel = s.step("chuẩn bị bản duyệt thử (không tính)", lambda: synth.make_release(src, data / "ban-duyet"))
    info = s.step("đọc bản duyệt (kiểm bản kê, mã băm từng tệp)", lambda: read_release(rel, full_hash=True))
    if info:
        s.rec["machine"]["release"] = {"state": info["state"], "problems": info["problems"], "notes": info["notes"],
                                       "roles": sorted(k for k in info["roles"] if not k.endswith(("_choices", "_note")))}
    folder = out / "karaoke" / "bai-thu-tong-hop"
    made = s.step("tạo dự án từ bản duyệt (lời, mốc thực, phách, mẫu kênh)", lambda: create_project(
        folder, title=meta["title"], release=rel, template=channel, project_id=meta["project_id"], key_label="La thứ"))
    if not made:
        return s.done()
    p, rep = made
    s.rec["machine"]["create"] = {"warnings": rep["warnings"], "notes": rep["notes"],
                                  "timing": {k: rep["timing"][k] for k in ("tokens", "tokens_with_times")}
                                  if rep.get("timing") else None}
    st = ProjectStore(folder)
    errs, warns, _ = _issues_text(st.load(), folder)
    s.rec["machine"]["check_before_fix"] = {"errors": errs, "warnings": len(warns)}
    s.step("sửa lỗi chặn (người sửa trong màn biên tập)", lambda: _split_long_lines(st, s))
    errs, warns, stat = _issues_text(st.load(), folder)
    s.rec["machine"]["check_after_fix"] = {"errors": errs, "warnings": warns[:12], "warnings_n": len(warns)}
    tpl = load_template(channel, template_dirs(folder))
    spots = warning_spots(st.load(), tpl) or []
    for k, sp in enumerate(spots, 1):
        r = s.step(f"xem thử có giọng vùng cảnh báo {k}", lambda sp=sp: preview(folder, sp["from_ms"], sp["to_ms"], audio="mix"))
        if r:
            s.rec["outputs"][f"vung-canh-bao-{k}"] = {"file": r["file"], "from_ms": sp["from_ms"], "to_ms": sp["to_ms"],
                                                     "why": sp["reasons"]}
    r = s.step("xuất karaoke.mp4 + hat_mau.mp4 (bản chính thức)", lambda: export(folder, with_guide=True, log=_log))
    if r:
        m = r["manifest"]
        s.rec["outputs"]["export"] = r["folder"]
        s.rec["machine"]["export"] = {"seconds": m["seconds"], "peak_rss_mb": m["peak_rss_mb"],
                                      "status": m["status"], "files": sorted(m["outputs"])}
    s.rec["machine"]["score_vs_answer"] = s.step("so mốc với đáp án (chỉ có ở bài thử)",
                                                 lambda: _score(src / "moc-chuan.json", st.load()))
    s.rec["listening"] = listening_status(st.load())
    s.rec["waiting_for_people"] = ["nghe 3 vùng cảnh báo (bản có giọng) và ghi duyet-nghe",
                                   "xem 30–60 giây trên điện thoại và TV"]
    return s.done()


def song_b(out: Path, data: Path) -> dict:
    s = Song("B", "Bài thử tổng hợp 2: nhạc đệm chèn dạo 4 giây sau khi có mốc",
             "bài tự làm có đáp án; nhạc đệm dài hơn 4 s so với mốc và bản có giọng")
    src = data / "bai-2"
    meta = s.step("chuẩn bị bài thử (không tính)", lambda: synth.make(src, seed=11, variant=2))
    if not meta or not meta.get("splice_at_ms"):
        s.rec["problems"].append("bài thử không có chỗ chèn dạo")
        return s.done()
    folder = out / "karaoke" / "bai-thu-tong-hop-2"
    made = s.step("tạo dự án: nhạc đệm mới, mốc cũ, bản có giọng cũ", lambda: create_project(
        folder, title=meta["title"], backing=src / "dem-chen-dao.wav", lyrics=src / "loi.txt",
        timing=src / "suno-words.json", mix=src / "co-giong.wav", beats=None, template="tv-blue-v1",
        project_id=meta["project_id"]))
    if not made:
        return s.done()
    p, rep = made
    s.rec["machine"]["create"] = {"warnings": rep["warnings"], "notes": rep["notes"]}
    st = ProjectStore(folder)
    gold = json.loads((src / "moc-chuan.json").read_text(encoding="utf-8"))
    # the gold answer is on the old cut: on the new backing everything after the splice is 4000 ms later
    for line in gold["lines"]:
        for t in line["tokens"]:
            if t["start_ms"] >= meta["splice_at_ms"]:
                t["start_ms"] += 4000
                t["end_ms"] += 4000
    gold["duration_ms"] = st.load()["duration_ms"]
    (src / "moc-chuan-ban-moi.json").write_text(json.dumps(gold, ensure_ascii=False), encoding="utf-8")
    s.rec["machine"]["score_before_anchor"] = s.step("so mốc với đáp án trước khi neo",
                                                     lambda: _score(src / "moc-chuan-ban-moi.json", st.load()))

    def anchor():
        p = st.load()
        first = next(t for line in p["lines"] for t in line["tokens"]
                     if t["start_ms"] is not None and t["start_ms"] >= meta["splice_at_ms"])
        heard = next(t for line in gold["lines"] for t in line["tokens"] if t["id"] == first["id"])
        st.edit(p["revision"], [{"op": "anchor_section", "id": first["id"], "start_ms": heard["start_ms"], "to_end": True}],
                label="neo tới hết bài")
        s.rec["fixes"].append(f"người sửa: nghe thấy câu sau đoạn dạo vào trễ, neo {first['id']} tại "
                              f"{heard['start_ms']} ms, dời tới hết bài ({heard['start_ms'] - first['start_ms']:+d} ms)")
    s.step("neo theo đoạn (người nghe rồi neo)", anchor)
    s.step("sửa lỗi chặn (người sửa trong màn biên tập)", lambda: _split_long_lines(st, s))
    s.rec["machine"]["score_after_anchor"] = s.step("so mốc với đáp án sau khi neo",
                                                    lambda: _score(src / "moc-chuan-ban-moi.json", st.load()))
    errs, warns, _ = _issues_text(st.load(), folder)
    s.rec["machine"]["check"] = {"errors": errs, "warnings": warns[:12], "warnings_n": len(warns)}
    r = s.step("xuất hat_mau.mp4 với bản có giọng cũ (phải từ chối)", lambda: export(folder, with_guide=True, log=_log),
               expect_fail=True)
    r = s.step("xuất karaoke.mp4 (bản chính thức)", lambda: export(folder, log=_log))
    if r:
        s.rec["outputs"]["export"] = r["folder"]
        s.rec["machine"]["export"] = {"seconds": r["manifest"]["seconds"], "status": r["manifest"]["status"]}
    s.rec["listening"] = listening_status(st.load())
    s.rec["waiting_for_people"] = ["nghe chỗ nối đoạn dạo chèn và câu đầu sau đó",
                                   "cần xuất lại bản có giọng theo nhạc đệm mới nếu muốn có hát mẫu"]
    return s.done()


def song_c(out: Path) -> dict:
    s = Song("C", "Bến đò trăng (bộ mẫu)", "bộ mẫu của chủ: giọng hướng dẫn tổng hợp, mốc có sẵn")
    folder = out / "karaoke" / "ben-do-trang"
    made = s.step("tạo dự án từ demo.json của bộ mẫu", lambda: project_from_json(folder, STARTER / "example" / "demo.json",
                                                                                title="Bến đò trăng"))
    if not made:
        return s.done()
    st = ProjectStore(folder)
    errs, warns, _ = _issues_text(st.load(), folder)
    s.rec["machine"]["check"] = {"errors": errs, "warnings": warns}
    r = s.step("xuất karaoke.mp4", lambda: export(folder, log=_log))
    if r:
        s.rec["outputs"]["export"] = r["folder"]

        def kit_check():
            cp = subprocess.run([sys.executable, str(STARTER / "check_video.py"), str(Path(r["folder"]) / "karaoke.mp4")],
                                capture_output=True, text=True, timeout=300)
            if cp.returncode != 0:
                raise RuntimeError("check_video.py: " + (cp.stdout + cp.stderr)[-300:])
            return json.loads(cp.stdout)["result"]
        s.rec["machine"]["check_video"] = s.step("chấm màu bằng check_video.py của bộ mẫu", kit_check)
    s.rec["listening"] = listening_status(st.load())
    s.rec["waiting_for_people"] = ["xem trên TV: màu, cỡ chữ, chấm báo vào"]
    return s.done()


def song_d(out: Path, data: Path) -> dict:
    s = Song("D", "Bản duyệt chỉ có bản có giọng (như bài thật hiện nay)", "phải dừng và nói rõ thiếu nhạc đệm")
    src = data / "bai-1"
    if not (src / "bai-thu.json").is_file():
        src = data / "bai-1-ngan"
        s.step("chuẩn bị bài thử ngắn (không tính)", lambda: synth.make(src, seconds=75))
    rel = s.step("chuẩn bị bản duyệt chỉ có bản có giọng (không tính)",
                 lambda: synth.make_release(src, data / "ban-duyet-thieu", master_only=True))
    info = s.step("đọc bản duyệt", lambda: read_release(rel))
    if info:
        s.rec["machine"]["release_notes"] = info["notes"]
    folder = out / "karaoke" / "thieu-nhac-dem"
    made = s.step("tạo dự án nháp từ bản duyệt", lambda: create_project(folder, title="Thiếu nhạc đệm", release=rel,
                                                                         lyrics=src / "loi.txt"))
    if made:
        s.rec["machine"]["create_warnings"] = made[1]["warnings"]
    s.step("xuất (phải dừng: chưa có nhạc đệm)", lambda: export(folder, log=_log), expect_fail=True)
    s.rec["waiting_for_people"] = ["xuất nhạc đệm không giọng từ dự án phối nhạc rồi gán vai Nhạc đệm"]
    return s.done()


def write_report(out: Path, rows: list[dict]) -> Path:
    (out / "bien-ban.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    md = ["# Biên bản dựng thử K3", "",
          "Không bài nào ở đây là bản thu thật: kết quả máy đo dưới đây chỉ nói đường dựng chạy đúng, không nói căn giọng "
          "thật tốt. Phần chờ người nghe ghi riêng.", ""]
    for r in rows:
        md += [f"## {r['key']}. {r['title']}", "", f"- Ghi chú: {r['note']}",
               f"- Kết quả: {'không có lỗi ngoài dự kiến' if r['ok'] else 'CÓ LỖI'} · tổng {r['seconds_total']} s", ""]
        md += ["| Bước | Kết quả | Giây |", "|---|---|---|"]
        for st in r["steps"]:
            res = "đạt" if st["ok"] else "LỖI"
            if st.get("error"):
                res += f": {st['error'][:140]}"
            if st.get("note"):
                res += f" ({st['note']})"
            md.append(f"| {st['step']} | {res.replace('|', '/')} | {st['seconds']} |")
        md.append("")
        if r["fixes"]:
            md += ["Việc người sửa (ở đây làm thay theo đáp án):", *[f"- {x}" for x in r["fixes"]], ""]
        if r["problems"]:
            md += ["Lỗi ngoài dự kiến:", *[f"- {x}" for x in r["problems"]], ""]
        md += ["Máy đo:", "", "```json", json.dumps(r["machine"], ensure_ascii=False, indent=1)[:4000], "```", ""]
        if r.get("listening"):
            md.append(f"Người nghe: {r['listening']['text']}")
        md += ["Chờ người:", *[f"- {x}" for x in r["waiting_for_people"]], ""]
        if r["outputs"]:
            md += ["Đầu ra:", *[f"- {k}: {v if isinstance(v, str) else v.get('file')}" for k, v in r["outputs"].items()], ""]
    f = out / "bien-ban.md"
    f.write_text("\n".join(md) + "\n", encoding="utf-8")
    return f


def run(out: Path, songs: str = "ABCD") -> dict:
    out = Path(out)
    if (out / "karaoke").exists():
        raise SystemExit(f"{out / 'karaoke'} đã có: chọn thư mục ra mới (không ghi đè)")
    data = out / "du-lieu-thu"
    data.mkdir(parents=True, exist_ok=True)
    rows = []
    channel = "kenh-thu"
    mau = out / "karaoke" / "mau"
    mau.mkdir(parents=True)
    (mau / f"{channel}.json").write_text(json.dumps({
        "id": channel, "base": "tv-blue-v1", "name": "Kênh thử (đổi màu, chữ thương hiệu)", "note": "mẫu kênh cho dựng thử",
        "brand": {"text": "KÊNH THỬ KARAOKE"}, "colors": {"sung": "#FFC83C", "unsung": "#FFFFFF"}}, ensure_ascii=False),
        encoding="utf-8")
    for k in songs:
        t = time.time()
        rec = {"A": lambda: song_a(out, data, channel), "B": lambda: song_b(out, data), "C": lambda: song_c(out),
               "D": lambda: song_d(out, data)}[k]()
        rows.append(rec)
        print(f"{k}: {'ok' if rec['ok'] else 'LỖI'} {time.time() - t:.0f} s", file=sys.stderr)
        write_report(out, rows)
    shutil.rmtree(data / "ban-duyet-thieu", ignore_errors=True)
    return {"report": str(out / "bien-ban.md"), "ok": all(r["ok"] for r in rows),
            "songs": {r["key"]: {"ok": r["ok"], "seconds": r["seconds_total"], "problems": r["problems"]} for r in rows}}
