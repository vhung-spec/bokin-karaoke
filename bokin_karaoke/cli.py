"""BOKIN Karaoke Studio, command line.

  python -m bokin_karaoke kiem-may                       công cụ trên máy (FFmpeg, libass, phông, Python)
  python -m bokin_karaoke tao <thư mục dự án> --ten "..." --dem nhac-dem.wav --loi loi.txt [--moc moc.json|.lrc]
          [--giong giong.wav] [--co-giong ban-co-giong.wav] [--nen nen.mp4|anh.jpg] [--phach timeline.json]
          [--tong "La thứ"] [--lech-ms N | --neo nguon:dem ...] [--goi-y] [--ban-duyet <thư mục bản duyệt>]
  python -m bokin_karaoke tu-du-an <thư mục dự án> <project.json|demo.json>
  python -m bokin_karaoke nhap-moc <thư mục dự án> <tệp mốc> [--lech-ms N | --neo ... | --chen 1:34.5+4000] [--goi-y]
  python -m bokin_karaoke sua <thư mục dự án> '{"op": "split_line", ...}' | @ops.json
  python -m bokin_karaoke gan <thư mục dự án> background|logo|backing|mix|vocal_guide <tệp>
  python -m bokin_karaoke kiem <thư mục dự án> [--chinh-thuc]
  python -m bokin_karaoke xem-thu <thư mục dự án> --tu 0:30 [--den 0:45] [--mau tv-blue-v1]
  python -m bokin_karaoke xuat <thư mục dự án> [--hat-mau] [--mau ...] [--ra <thư mục>]
  python -m bokin_karaoke dong-bo <thư mục dự án> <vai A> <vai B> [--cach wave|onset]
  python -m bokin_karaoke ban-duyet <thư mục bản duyệt>
  python -m bokin_karaoke cham <chuẩn.json> <dự đoán.json>
  python -m bokin_karaoke bai-thu <thư mục> [--giay 75]  bài thử tổng hợp có đáp án (không phải bài thật)
  python -m bokin_karaoke mo [--cong 8765] [--khong-mo-trinh-duyet] [--goc <thư mục làm việc> ...]
  python -m bokin_karaoke lo them|chay|xem|chay-lai ...   hàng đợi dựng hàng loạt (K5)
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path


def _ms(s: str) -> int:
    """'1:23.4', '83.4', '83400ms' to ms"""
    s = s.strip()
    if s.endswith("ms"):
        return int(s[:-2])
    parts = s.split(":")
    sec = 0.0
    for x in parts:
        sec = sec * 60 + float(x)
    return int(round(sec * 1000))


def _anchors(items: list[str] | None):
    if not items:
        return None
    out = []
    for it in items:
        a, b = it.split("=") if "=" in it else it.split("->")
        out.append((_ms(a), _ms(b)))
    return out


def _changes(items: list[str] | None):
    """'1:34.545+4000' (4 s inserted at that time of the source), '2:10-2500' (2.5 s cut from there)"""
    if not items:
        return None
    out = []
    for it in items:
        m = re.fullmatch(r"\s*([0-9:.]+)\s*([+-])\s*(\d+)\s*", it)
        if not m:
            raise SystemExit(f"không hiểu đoạn chèn/cắt {it!r}: viết như 1:34.545+4000 hoặc 2:10-2500 (ms)")
        out.append((_ms(m.group(1)), int(m.group(3)) * (1 if m.group(2) == "+" else -1)))
    return out


def _print(obj) -> None:
    print(json.dumps(obj, ensure_ascii=False, indent=1))


def cmd_kiem_may(a) -> int:
    from .core.layout import FONTS, list_templates
    from .media.probe import ffmpeg_info, tool
    info = {"python": sys.version.split()[0], "executable": sys.executable}
    try:
        info["ffmpeg"] = ffmpeg_info()
        info["ffmpeg_path"] = tool("ffmpeg")
        info["ffprobe_path"] = tool("ffprobe")
    except Exception as e:  # noqa: BLE001
        info["ffmpeg_error"] = str(e)
    info["fonts"] = sorted(f.name for f in FONTS.glob("*.ttf"))
    info["templates"] = [t["id"] for t in list_templates()]
    for mod in ("numpy", "fastapi", "uvicorn", "fontTools"):
        try:
            m = __import__(mod)
            info[mod] = getattr(m, "__version__", "có")
        except ImportError:
            info[mod] = None
    _print(info)
    ok = info.get("ffmpeg", {}).get("ass_filter") and info.get("numpy")
    return 0 if ok else 1


def cmd_tao(a) -> int:
    from .importers.create import create_project
    p, rep = create_project(Path(a.folder), title=a.ten, backing=a.dem and Path(a.dem), lyrics=a.loi and Path(a.loi),
                            timing=a.moc and Path(a.moc), vocal=a.giong and Path(a.giong), mix=a.co_giong and Path(a.co_giong),
                            background=a.nen and Path(a.nen), logo=a.logo and Path(a.logo), beats=a.phach and Path(a.phach),
                            key_label=a.tong or "", template=a.mau, offset_ms=a.lech_ms, anchors=_anchors(a.neo),
                            trust="hint" if a.goi_y else "take", release=a.ban_duyet and Path(a.ban_duyet),
                            project_id=a.ma, changes=_changes(a.chen))
    _print({"project": str(Path(a.folder) / "project.json"), "revision": p["revision"], "duration_ms": p["duration_ms"],
            **rep})
    return 0


def cmd_tu_du_an(a) -> int:
    from .importers.create import project_from_json
    p, rep = project_from_json(Path(a.folder), Path(a.source), title=a.ten)
    _print({"project": str(Path(a.folder) / "project.json"), "lines": len(p["lines"]), **rep})
    return 0


def cmd_nhap_moc(a) -> int:
    from .core.store import ProjectStore
    from .importers.create import import_timing
    st = ProjectStore(Path(a.folder))
    p = st.load()
    rev = p["revision"]
    rep = import_timing(p, Path(a.file), offset_ms=a.lech_ms, anchors=_anchors(a.neo), trust="hint" if a.goi_y else "take",
                        changes=_changes(a.chen))
    st.save(p, rev, timing=True, label=f"nhập mốc {Path(a.file).name}")
    _print(rep)
    return 0


def cmd_kiem(a) -> int:
    import tempfile

    from .core import model
    from .core.layout import load_template
    from .render.package import qc_report
    folder = Path(a.folder)
    p = model.load(folder / "project.json")
    tpl = load_template(a.mau or p.get("template") or "moon-v1", [folder / "mau"])
    with tempfile.TemporaryDirectory() as td:
        qc = qc_report(p, tpl, Path(td), official=a.chinh_thuc)
    out = {k: qc[k] for k in ("ok", "errors", "warnings", "riskiest")}
    out["issues"] = [f"[{i['level']}] {i['where']}: {i['message']}" for i in qc["issues"] if i["level"] != "info" or a.het]
    _print(out)
    return 0 if qc["ok"] else 2


def cmd_xem_thu(a) -> int:
    from .render.package import preview
    start = _ms(a.tu)
    end = _ms(a.den) if a.den else start + 15000
    r = preview(Path(a.folder), start, end, template_name=a.mau)
    _print({k: r[k] for k in ("file", "revision", "timing_revision", "start_ms", "end_ms", "seconds")} |
           {"checks_ok": r["checks"]["ok"], "problems": r["checks"]["problems"]})
    return 0 if r["checks"]["ok"] else 2


def cmd_xuat(a) -> int:
    from .render.package import ExportError, export
    try:
        r = export(Path(a.folder), out_root=a.ra and Path(a.ra), with_guide=a.hat_mau, template_name=a.mau,
                   official=not a.nhap, log=lambda s: print(s, file=sys.stderr))
    except ExportError as e:
        print(str(e), file=sys.stderr)
        return 2
    m = r["manifest"]
    _print({"folder": r["folder"], "qc": r["qc"], "seconds": m["seconds"], "peak_rss_mb": m["peak_rss_mb"],
            "outputs": {k: {kk: vv for kk, vv in v.items() if kk in ("sha256", "bytes")} | (
                {"ok": v["checks"]["ok"], "audio_vs_source": v["checks"].get("audio_vs_source", {}).get("message")}
                if "checks" in v else {}) for k, v in m["outputs"].items()}})
    return 0


def cmd_dong_bo(a) -> int:
    from .core.store import ProjectStore
    from .importers.assets import verify
    from .media.sync import compare, summarize
    st = ProjectStore(Path(a.folder))
    p = st.load()
    fa, fb = verify(p, a.a, st.folder), verify(p, a.b, st.folder)
    if fa is None or fb is None:
        print("thiếu tệp của một trong hai vai", file=sys.stderr)
        return 2
    rows = compare(fa, fb, method=a.cach)
    s = summarize(rows, tolerance_ms=a.nguong)
    s.update({"ref": a.a, "other": a.b, "method": a.cach, "ref_sha256": p["assets"][a.a]["sha256"],
              "other_sha256": p["assets"][a.b]["sha256"]})
    if a.luu:
        rev = p["revision"]
        p.setdefault("sync", {})[a.b] = {"against": a.a, "offset_ms": -(s["offset_ms"] or 0) if s["ok"] else None,
                                         "check": s}
        st.save(p, rev, timing=False, label=f"kiểm đồng bộ {a.b}")
    _print(s)
    return 0 if s["ok"] else 2


def cmd_ban_duyet(a) -> int:
    from .importers.bokin_release import read_release
    info = read_release(Path(a.folder), full_hash=a.bam)
    _print(info)
    return 0 if not info["problems"] else 2


def cmd_gan(a) -> int:
    """Give a file a role in the project (a new background or logo on the same approved song): times, IDs and the
    backing are not touched; a changed sound clears its old sync check"""
    from .core.store import ProjectStore
    from .importers.assets import check_sync, register
    st = ProjectStore(Path(a.folder))
    p = st.load()
    rev = p["revision"]
    rec, warnings = register(p, a.vai, Path(a.tep), st.folder)
    sync = {}
    if a.vai in ("backing", "mix", "vocal_guide"):
        sync = {k: v["check"]["message"] for k, v in check_sync(p, st.folder).items()}
    p = st.save(p, rev, timing=False, label=f"gán {a.vai}: {Path(a.tep).name}")
    _print({"revision": p["revision"], "role": a.vai, "asset": rec, "warnings": warnings, "sync": sync})
    return 0


def cmd_sua(a) -> int:
    """Edits as JSON operations (the same the editor sends), all or nothing, one history step"""
    from .core.edit import EditError
    from .core.store import Conflict, ProjectStore
    st = ProjectStore(Path(a.folder))
    raw = Path(a.ops[1:]).read_text(encoding="utf-8-sig") if a.ops.startswith("@") else a.ops
    ops = json.loads(raw)
    ops = ops if isinstance(ops, list) else [ops]
    p = st.load()
    try:
        p2, notes = st.edit(p["revision"], ops, label=a.nhan or "sửa bằng lệnh")
    except (EditError, Conflict) as e:
        print(f"không sửa được: {e}", file=sys.stderr)
        return 2
    _print({"revision": p2["revision"], "timing_revision": p2["timing_revision"], "notes": notes})
    return 0


def cmd_bai_thu(a) -> int:
    from .testing.synth import make
    meta = make(Path(a.folder), seconds=a.giay, seed=a.hat_giong)
    _print({k: v for k, v in meta.items() if k != "take_shift_ms"})
    return 0


def cmd_cham(a) -> int:
    from .core.model import load
    from .core.score import score
    _print(score(*[json.loads(Path(f).read_text(encoding="utf-8-sig")) if a.tho else load(Path(f)) for f in (a.gold, a.pred)]))
    return 0


def cmd_mo(a) -> int:
    from .api.server import serve
    return serve(port=a.cong, open_browser=not a.khong_mo_trinh_duyet, roots=[Path(x) for x in a.goc or []])


def cmd_lo(a) -> int:
    from .jobs import batch
    return batch.cli(a)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="bokin_karaoke", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("kiem-may")
    s.set_defaults(fn=cmd_kiem_may)
    s = sub.add_parser("tao")
    s.add_argument("folder")
    s.add_argument("--ten", required=True)
    for k in ("dem", "loi", "moc", "giong", "co-giong", "nen", "logo", "phach", "tong", "ban-duyet"):
        s.add_argument(f"--{k}")
    s.add_argument("--mau", default="moon-v1")
    s.add_argument("--lech-ms", type=int, default=0, help="t_đệm = t_nguồn + lech_ms")
    s.add_argument("--neo", nargs="*", help="điểm neo nguồn=đệm, ví dụ 1:02.40=1:04.40")
    s.add_argument("--goi-y", action="store_true", help="mốc của lần hát khác: chỉ là gợi ý")
    s.add_argument("--chen", nargs="*", help="bản đệm đã chèn/cắt so với nguồn mốc: 1:34.545+4000 (chèn 4 s), 2:10-2500 (cắt)")
    s.add_argument("--ma", default=None, help="mã dự án (mặc định: từ tên bài và giờ tạo)")
    s.set_defaults(fn=cmd_tao)
    s = sub.add_parser("tu-du-an")
    s.add_argument("folder")
    s.add_argument("source")
    s.add_argument("--ten")
    s.set_defaults(fn=cmd_tu_du_an)
    s = sub.add_parser("nhap-moc")
    s.add_argument("folder")
    s.add_argument("file")
    s.add_argument("--lech-ms", type=int, default=0)
    s.add_argument("--neo", nargs="*")
    s.add_argument("--goi-y", action="store_true")
    s.add_argument("--chen", nargs="*", help="như ở lệnh tao")
    s.set_defaults(fn=cmd_nhap_moc)
    s = sub.add_parser("kiem")
    s.add_argument("folder")
    s.add_argument("--chinh-thuc", action="store_true")
    s.add_argument("--mau")
    s.add_argument("--het", action="store_true")
    s.set_defaults(fn=cmd_kiem)
    s = sub.add_parser("xem-thu")
    s.add_argument("folder")
    s.add_argument("--tu", required=True)
    s.add_argument("--den")
    s.add_argument("--mau")
    s.set_defaults(fn=cmd_xem_thu)
    s = sub.add_parser("xuat")
    s.add_argument("folder")
    s.add_argument("--hat-mau", action="store_true")
    s.add_argument("--mau")
    s.add_argument("--ra")
    s.add_argument("--nhap", action="store_true", help="bản nháp: không chặn vì cảnh báo của bản chính thức")
    s.set_defaults(fn=cmd_xuat)
    s = sub.add_parser("dong-bo")
    s.add_argument("folder")
    s.add_argument("a")
    s.add_argument("b")
    s.add_argument("--cach", default="wave", choices=("wave", "onset"))
    s.add_argument("--nguong", type=float, default=80.0)
    s.add_argument("--luu", action="store_true")
    s.set_defaults(fn=cmd_dong_bo)
    s = sub.add_parser("ban-duyet")
    s.add_argument("folder")
    s.add_argument("--bam", action="store_true", help="đọc lại mã băm từng tệp")
    s.set_defaults(fn=cmd_ban_duyet)
    s = sub.add_parser("gan", help="gán tệp cho một vai: backing, vocal_guide, mix, background, logo")
    s.add_argument("folder")
    s.add_argument("vai", choices=("backing", "vocal_guide", "mix", "background", "logo"))
    s.add_argument("tep")
    s.set_defaults(fn=cmd_gan)
    s = sub.add_parser("sua", help="áp thao tác sửa dạng JSON (như màn biên tập gửi)")
    s.add_argument("folder")
    s.add_argument("ops", help='JSON, hoặc @tệp.json; ví dụ \'{"op": "split_line", "line_id": "L15", "before": "L15T08"}\'')
    s.add_argument("--nhan", default=None, help="tên bước trong lịch sử")
    s.set_defaults(fn=cmd_sua)
    s = sub.add_parser("bai-thu", help="tạo bài thử tổng hợp có đáp án (không phải bài thật)")
    s.add_argument("folder")
    s.add_argument("--giay", type=int, default=None, help="chỉ giữ các câu trong chừng ấy giây đầu")
    s.add_argument("--hat-giong", type=int, default=7)
    s.set_defaults(fn=cmd_bai_thu)
    s = sub.add_parser("cham")
    s.add_argument("gold")
    s.add_argument("pred")
    s.add_argument("--tho", action="store_true", help="đọc JSON nguyên dạng, không chuyển phiên bản")
    s.set_defaults(fn=cmd_cham)
    s = sub.add_parser("mo")
    s.add_argument("--cong", type=int, default=8765)
    s.add_argument("--khong-mo-trinh-duyet", action="store_true")
    s.add_argument("--goc", nargs="*")
    s.set_defaults(fn=cmd_mo)
    s = sub.add_parser("lo")
    s.add_argument("lenh", choices=("them", "chay", "xem", "chay-lai", "huy"))
    s.add_argument("args", nargs="*")
    s.add_argument("--hang-doi", default=None)
    s.add_argument("--hat-mau", action="store_true")
    s.set_defaults(fn=cmd_lo)
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    return a.fn(a) or 0


if __name__ == "__main__":
    raise SystemExit(main())
