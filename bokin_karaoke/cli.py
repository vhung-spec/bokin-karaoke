"""BOKIN Karaoke Studio, command line.

  python -m bokin_karaoke kiem-may                       công cụ trên máy (FFmpeg, libass, phông, Python)
  python -m bokin_karaoke tao <thư mục dự án> --ten "..." --dem nhac-dem.wav --loi loi.txt [--moc moc.json|.lrc]
          [--giong giong.wav] [--co-giong ban-co-giong.wav] [--nen nen.mp4|anh.jpg] [--phach timeline.json]
          [--tong "La thứ"] [--lech-ms N | --neo nguon:dem ...] [--goi-y] [--ban-duyet <thư mục bản duyệt>]
          [--loi-suno loi-doi-chu.txt]   mốc Suno theo lời đã đổi chữ (Lời Đồng Âm), ghép về tiếng của --loi
          [--khong-tach-giong]   (mặc định: có --co-giong mà chưa có --giong thì giọng = bản có giọng trừ nhạc đệm,
                                  chỉ khi hai tệp khớp từng mẫu)
  python -m bokin_karaoke tu-du-an <thư mục dự án> <project.json|demo.json>
  python -m bokin_karaoke nhap-moc <thư mục dự án> <tệp mốc> [--lech-ms N | --neo ... | --chen 1:34.5+4000] [--goi-y]
          [--loi-suno loi-doi-chu.txt]
  python -m bokin_karaoke sua <thư mục dự án> '{"op": "split_line", ...}' | @ops.json
  python -m bokin_karaoke gan <thư mục dự án> background|logo|backing|mix|vocal_guide <tệp>
  python -m bokin_karaoke kiem <thư mục dự án> [--chinh-thuc]
  python -m bokin_karaoke xem-thu <thư mục dự án> --tu 0:30 [--den 0:45] [--mau tv-blue-v1] [--co-giong]
  python -m bokin_karaoke xem-thu <thư mục dự án> --canh-bao [3] [--co-giong]   các vùng đáng nghe nhất
  python -m bokin_karaoke neo-doan <thư mục dự án> L17T01 1:38.545 [--het-bai]  neo tiếng, phần sau của đoạn dời theo
  python -m bokin_karaoke duyet-nghe <thư mục dự án> --nguoi "Tên" [--chua-dat] [--ghi-chu "..."]
  python -m bokin_karaoke xuat <thư mục dự án> [--hat-mau] [--mov-trong-suot] [--mau ...] [--ra <thư mục>]
          --mov-trong-suot: thêm chu_trong_suot.mov (chữ và logo, nền trong suốt) để ghép trong Premiere, DaVinci
  python -m bokin_karaoke vai <thư mục dự án> [--nam L01-L04,L09] [--nu L05-L08] [--cung L10-L12] [--don-ca ...]
          ai hát dòng nào (màu chữ theo giọng); không ghi gì thêm: liệt kê các dòng và vai
  python -m bokin_karaoke dong-bo <thư mục dự án> <vai A> <vai B> [--cach wave|onset]
  python -m bokin_karaoke ban-duyet <thư mục bản duyệt>
  python -m bokin_karaoke mau-kenh <thư mục mẫu> <id> --dua-tren tv-blue-v1 [--ten ...] [--chu-thuong-hieu ...] ...
  python -m bokin_karaoke dung-thu <thư mục ra> [--bai ...]                dựng thử trọn bài, ghi biên bản lỗi và thời gian
  python -m bokin_karaoke cham <chuẩn.json> <dự đoán.json>
  python -m bokin_karaoke bai-thu <thư mục> [--giay 75]  bài thử tổng hợp có đáp án (không phải bài thật)
  python -m bokin_karaoke mo [--cong 8765] [--khong-mo-trinh-duyet] [--goc <thư mục làm việc> ...]
  K4, căn tự động (chỉ đề xuất, người nghe rồi nhận):
  python -m bokin_karaoke mo-hinh [them <tên> <thư mục tệp> --nguoi-kiem "Tên"]   mô hình đã kiểm giấy phép, mã băm
  python -m bokin_karaoke can-tu-dong <thư mục dự án> --cach duoi|whisper-base|dragonswing-vi [--pham-vi canh-bao]
          [--ap-dung]
  python -m bokin_karaoke nhan-de-xuat <thư mục dự án> <de-xuat/....json>
  python -m bokin_karaoke tham-do <thư mục dự án>          chọn 4 đoạn 15-25 s để người nghe đặt mốc chuẩn
  python -m bokin_karaoke chot-chuan <thư mục dự án> --nguoi "Tên" [--tham-do]   khóa bản chuẩn (chỉ tiếng đã khóa)
  python -m bokin_karaoke do-can <thư mục dự án> [--cach M1,duoi,whisper-base] [--du-doan M0=<dự án bấm tay>]
  python -m bokin_karaoke so-sanh <thư mục dự án> [--cach M1,duoi]   đoạn so sánh cho người nghe
  K5, dựng hàng loạt (hàng đợi trên đĩa, từng việc một, khôi phục sau khi tắt giữa chừng):
  python -m bokin_karaoke lo them <thư mục lô> <dự án> [<dự án> ...] [--hat-mau] [--mov-trong-suot] [--mau ...] [--ra ...]
  python -m bokin_karaoke lo chay <thư mục lô>          chạy hết hàng chờ; việc lỗi không chặn việc khác
  python -m bokin_karaoke lo xem <thư mục lô>
  python -m bokin_karaoke lo chay-lai <thư mục lô> [số việc ...]   mặc định: mọi việc lỗi
  python -m bokin_karaoke lo huy <thư mục lô> <số việc> ...
  python -m bokin_karaoke lo-thu <thư mục ra>          dựng thử lô (10 bài tổng hợp, một việc sai có chủ ý)
  python -m bokin_karaoke dong-goi <thư mục ra>        kiểm giấy phép rồi đóng gói app (zip)
  K6, K7:
  python -m bokin_karaoke doi-soat <thư mục dự án> --ra <thư mục mới> [--ban N] [--de-xuat <tệp>]   bảng đối soát CSV
  python -m bokin_karaoke phach <thư mục dự án> [--ghi] [--bpm-goi-y 70]   dò phách nhạc đệm cho chấm báo vào (nghe kiểm)
  python -m bokin_karaoke hang-nghe <thư mục dự án> [--het]   các câu cần nghe, theo thứ tự bài, kèm trạng thái
  python -m bokin_karaoke cau <thư mục dự án> <L03> [dung|som|muon|chua-ro] --nguoi "Tên" [--nhich +20] [--giu-ban-cu]
  python -m bokin_karaoke cong <thư mục dự án> [--can giao] [--nen-tang youtube --kenh "..." --lanh-tho VN]
          ba cổng: Xuất xem thử / Đủ điều kiện giao / Được phép phát hành (bảng quyền quyen.csv)
  python -m bokin_karaoke cong-doan <thư mục dự án> [...] --ra cong_doan.csv [--nguoi ma] [--cach M1] [--thu-tu 1]
  xuat ... --cong xem-thu|giao|phat-hanh, lo them ... --cong ...: chỉ dựng khi qua cổng (lô xét lại lúc chạy)
  K8, đợt đo (3 bài thử, ít nhất 5 bài giữ riêng, không bài nào ở cả hai nhóm):
  python -m bokin_karaoke bo-thu mau <danh-sach.csv mới>          mẫu danh sách bài
  python -m bokin_karaoke bo-thu kiem <danh-sach.csv> [--ra <thư mục mới>] [--loai-tru <dự án> ...]   kiểm tệp, trùng, quyền
  python -m bokin_karaoke bo-thu xac-nhan <danh-sach.csv> <xac-nhan.csv mới>   mẫu các mục người phải xác nhận
  python -m bokin_karaoke bo-thu san-sang <danh-sach.csv | thư mục làm việc> [--ra <thư mục mới>]   đủ điều kiện chưa,
                                                                  từng mã bài, máy kiểm / người xác nhận (chỉ đọc)
  python -m bokin_karaoke bo-thu nhap <danh-sach.csv> <thư mục làm việc mới>   mỗi lần hát: <mã>-may (M1), <mã>-chuan (gõ tay)
  python -m bokin_karaoke bo-thu khoa <thư mục làm việc> --nguoi "Tên" [--cach M1,duoi]   khóa cấu hình sau 3 bài thử
  python -m bokin_karaoke bo-thu do <thư mục làm việc> --ra <thư mục mới> [--cach M1,duoi,ban-sua]   sai số so với mốc gõ tay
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


def _log(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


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


def _import_errors() -> tuple:
    from .importers.create import CreateError
    from .importers.respelled import RespellError
    from .importers.timing import ImportError_
    return CreateError, RespellError, ImportError_


def cmd_tao(a) -> int:
    from .importers.create import create_project
    try:
        p, rep = create_project(
            Path(a.folder), title=a.ten, backing=a.dem and Path(a.dem), lyrics=a.loi and Path(a.loi),
            timing=a.moc and Path(a.moc), vocal=a.giong and Path(a.giong), mix=a.co_giong and Path(a.co_giong),
            background=a.nen and Path(a.nen), logo=a.logo and Path(a.logo), beats=a.phach and Path(a.phach),
            key_label=a.tong or "", template=a.mau, offset_ms=a.lech_ms, anchors=_anchors(a.neo),
            trust="hint" if a.goi_y else "take", release=a.ban_duyet and Path(a.ban_duyet), project_id=a.ma,
            changes=_changes(a.chen), sung_lyrics=a.loi_suno and Path(a.loi_suno), split_voice=not a.khong_tach_giong)
    except _import_errors() as e:
        print(str(e), file=sys.stderr)
        return 2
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
    try:
        rep = import_timing(p, Path(a.file), offset_ms=a.lech_ms, anchors=_anchors(a.neo),
                            trust="hint" if a.goi_y else "take", changes=_changes(a.chen),
                            sung_lyrics=a.loi_suno and Path(a.loi_suno))
    except _import_errors() as e:
        print(str(e), file=sys.stderr)
        return 2
    st.save(p, rev, timing=True, label=f"nhập mốc {Path(a.file).name}")
    _print(rep)
    return 0


def cmd_kiem(a) -> int:
    import tempfile

    from .core import model
    from .core.layout import load_template, template_dirs
    from .render.package import qc_report
    folder = Path(a.folder)
    p = model.load(folder / "project.json")
    tpl = load_template(a.mau or p.get("template") or "moon-v1", template_dirs(folder))
    with tempfile.TemporaryDirectory() as td:
        qc = qc_report(p, tpl, Path(td), official=a.chinh_thuc)
    out = {k: qc[k] for k in ("ok", "errors", "warnings", "status", "riskiest")}
    out["issues"] = [f"[{i['level']}] {i['where']}: {i['message']}" for i in qc["issues"] if i["level"] != "info" or a.het]
    _print(out)
    return 0 if qc["ok"] else 2


def cmd_xem_thu(a) -> int:
    from .core import model
    from .core.layout import load_template, template_dirs
    from .render.package import ExportError, preview, warning_spots
    folder = Path(a.folder)
    audio = "mix" if a.co_giong else "backing"
    if a.canh_bao:
        p = model.load(folder / "project.json")
        tpl = load_template(a.mau or p.get("template") or "moon-v1", template_dirs(folder))
        windows = [(s["from_ms"], s["to_ms"], s["reasons"]) for s in warning_spots(p, tpl, k=a.canh_bao)]
        if not windows:
            _print({"spots": [], "note": "không còn vùng cảnh báo nào"})
            return 0
    else:
        if not a.tu:
            print("cần --tu hoặc --canh-bao", file=sys.stderr)
            return 2
        start = _ms(a.tu)
        windows = [(start, _ms(a.den) if a.den else start + 15000, [])]
    out, ok = [], True
    for start, end, why in windows:
        try:
            r = preview(folder, start, end, template_name=a.mau, audio=audio)
        except ExportError as e:
            print(str(e), file=sys.stderr)
            return 2
        ok = ok and r["checks"]["ok"]
        out.append({k: r[k] for k in ("file", "revision", "timing_revision", "start_ms", "end_ms", "seconds")} |
                   {"checks_ok": r["checks"]["ok"], "problems": r["checks"]["problems"]} | ({"why": why} if why else {}))
    _print(out[0] if len(out) == 1 and not a.canh_bao else out)
    return 0 if ok else 2


def cmd_duyet_nghe(a) -> int:
    """A listener's verdict, kept apart from the machine checks"""
    from .core.edit import EditError
    from .core.store import Conflict, ProjectStore
    from .core.validate import listening_status
    st = ProjectStore(Path(a.folder))
    p = st.load()
    try:
        p2, notes = st.edit(p["revision"], [{"op": "listen", "ok": not a.chua_dat, "by": a.nguoi, "note": a.ghi_chu or ""}],
                            label="nghe duyệt")
    except (EditError, Conflict) as e:
        print(f"không ghi được: {e}", file=sys.stderr)
        return 2
    _print({"revision": p2["revision"], "listening": listening_status(p2), "notes": notes})
    return 0


def cmd_neo_doan(a) -> int:
    """Section anchor: a syllable starts at a time and the rest of its section moves with it"""
    from .core.edit import EditError
    from .core.store import Conflict, ProjectStore
    st = ProjectStore(Path(a.folder))
    p = st.load()
    try:
        p2, notes = st.edit(p["revision"], [{"op": "anchor_section", "id": a.tieng, "start_ms": _ms(a.luc),
                                              "to_end": a.het_bai}],
                            label=f"neo đoạn tại {a.tieng}")
    except (EditError, Conflict) as e:
        print(f"không neo được: {e}", file=sys.stderr)
        return 2
    _print({"revision": p2["revision"], "timing_revision": p2["timing_revision"], "notes": notes})
    return 0


def cmd_xuat(a) -> int:
    from .render.package import ExportError, export
    from .render.video import RenderError
    try:
        r = export(Path(a.folder), out_root=a.ra and Path(a.ra), with_guide=a.hat_mau, template_name=a.mau,
                   official=not a.nhap, log=lambda s: print(s, file=sys.stderr),
                   gate=GATE_ARG[a.cong] if a.cong else None, with_overlay=a.mov_trong_suot)
    except (ExportError, RenderError) as e:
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


def _line_ids(p: dict, spec: str) -> list[str]:
    """"L01-L04,L09" to line IDs, in the song's order"""
    order = [line["id"] for line in p["lines"]]
    out = []
    for part in (x.strip() for x in spec.split(",")):
        a, _, b = part.partition("-")
        a, b = a.strip(), b.strip() or a.strip()
        bad = next((x for x in (a, b) if x not in order), None)
        if bad is not None:
            raise ValueError(f"không có dòng {bad!r} (có {order[0]} tới {order[-1]})")
        if order.index(b) < order.index(a):
            raise ValueError(f"{part}: dòng đầu đứng sau dòng cuối")
        out += order[order.index(a):order.index(b) + 1]
    return out


def cmd_vai(a) -> int:
    """Who sings which lines (their colours): set by ranges, one history step; with nothing to set, the list"""
    from .core.edit import EditError
    from .core.store import Conflict, ProjectStore
    from .core.text import ROLES
    st = ProjectStore(Path(a.folder))
    p = st.load()
    try:
        ops = [{"op": "set_role", "ids": _line_ids(p, spec), "role": role}
               for role, spec in (("male", a.nam), ("female", a.nu), ("both", a.cung), ("solo", a.don_ca)) if spec]
        given = [i for op in ops for i in op["ids"]]
        twice = next((i for i in given if given.count(i) > 1), None)
        if twice:
            raise ValueError(f"dòng {twice} được đặt hai vai")
        notes = []
        if ops:
            p, notes = st.edit(p["revision"], ops, label="đặt vai hát")
    except (EditError, Conflict, ValueError) as e:
        print(f"không đặt được vai: {e}", file=sys.stderr)
        return 2
    _print({"revision": p["revision"], "timing_revision": p["timing_revision"], "notes": notes,
            "lines": [f"{line['id']} [{ROLES[line.get('role', 'solo')]}] {' '.join(t['text'] for t in line['tokens'])}"
                      for line in p["lines"]]})
    return 0


def cmd_bai_thu(a) -> int:
    from .testing.synth import make
    meta = make(Path(a.folder), seconds=a.giay, seed=a.hat_giong, variant=a.bai, spoken=a.noi)
    _print({k: v for k, v in meta.items() if k != "take_shift_ms"})
    return 0


def cmd_cham(a) -> int:
    from .core.model import load
    from .core.score import score
    _print(score(*[json.loads(Path(f).read_text(encoding="utf-8-sig")) if a.tho else load(Path(f)) for f in (a.gold, a.pred)]))
    return 0


def cmd_mau_kenh(a) -> int:
    """A channel's template: a base template with its own colours and words, in <folder>/<id>.json (never overwritten),
    and a still to look at"""
    from .core.layout import LayoutError, check_channel, load_template
    from .render.still import template_still
    d = Path(a.folder)
    t = {"id": a.id, "base": a.dua_tren, "name": a.ten or a.id, "note": a.ghi_chu or "Mẫu kênh"}
    if a.chu_thuong_hieu is not None:
        t["brand"] = {"text": a.chu_thuong_hieu}
    if a.chu_nhac_dao is not None:
        t["interlude"] = {"text": a.chu_nhac_dao}
    colors = {k: v for k, v in (("sung", a.mau_da_hat), ("unsung", a.mau_chua_hat), ("outline", a.mau_vien),
                                ("cue", a.mau_cham), ("male", a.mau_nam), ("female", a.mau_nu), ("both", a.mau_cung)) if v}
    if colors:
        t["colors"] = colors
    try:
        check_channel(t)
    except LayoutError as e:
        print(str(e), file=sys.stderr)
        return 2
    f = d / f"{a.id}.json"
    if f.exists():
        print(f"đã có {f}: không ghi đè (đổi id hoặc sửa tệp đó)", file=sys.stderr)
        return 2
    d.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(t, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    try:
        tpl = load_template(a.id, [d])
    except LayoutError as e:
        f.unlink()
        print(str(e), file=sys.stderr)
        return 2
    png = template_still(tpl, d / f"xem-mau-{a.id}.png", background=Path(a.nen) if a.nen else None,
                         duet=bool({"male", "female", "both"} & set(colors)))
    _print({"template": str(f), "still": str(png), "based_on": a.dua_tren})
    return 0


def cmd_xem_mau(a) -> int:
    """A still of any template (to compare two looks)"""
    from .core.layout import load_template
    from .render.still import template_still
    dirs = [Path(a.thu_muc)] if a.thu_muc else []
    tpl = load_template(a.id, dirs)
    png = template_still(tpl, Path(a.ra), background=Path(a.nen) if a.nen else None, duet=a.song_ca)
    _print({"still": str(png)})
    return 0


def cmd_dung_thu(a) -> int:
    from .testing.trial import run
    r = run(Path(a.folder), a.bai.upper())
    _print(r)
    return 0 if r["ok"] else 2


def cmd_mo(a) -> int:
    from .api.server import serve
    return serve(port=a.cong, open_browser=not a.khong_mo_trinh_duyet, roots=[Path(x) for x in a.goc or []])


def cmd_mo_hinh(a) -> int:
    from .aligners import registry
    try:
        if a.lenh == "them":
            if len(a.args) != 2:
                print("cần: mo-hinh them <tên> <thư mục chứa tệp mô hình> --nguoi-kiem \"Tên\"", file=sys.stderr)
                return 2
            _print(registry.add(a.args[0], Path(a.args[1]), checked_by=a.nguoi_kiem or "", revision=a.phien_ban or "",
                                root=Path(a.thu_muc) if a.thu_muc else None, note=a.ghi_chu or ""))
        else:
            _print({"thu_muc": str(registry.models_dir(a.thu_muc)), "mo_hinh": registry.listing(a.thu_muc),
                    "khong_dung": registry.FORBIDDEN})
    except registry.ModelError as e:
        print(str(e), file=sys.stderr)
        return 2
    return 0


def cmd_can_tu_dong(a) -> int:
    from .aligners import run as arun
    mode = {"canh-bao": "warned", "thieu": "missing", "tat-ca": "all"}[a.pham_vi]
    try:
        info = arun.propose(Path(a.folder), a.cach, mode=mode, models_root=Path(a.mo_hinh) if a.mo_hinh else None,
                            threads=a.luong, limit_mb=a.ram_toi_da, python=a.python)
    except arun.AlignError as e:
        print(str(e), file=sys.stderr)
        return 2
    out = {k: v for k, v in info.items() if k not in ("proposals", "raw")}
    out["missing"] = dict(list((info.get("missing") or {}).items())[:20])
    if info.get("error"):
        out["ghi_chu"] = "mô hình không chạy được: dự án giữ nguyên mốc, chỉnh tay như thường"
        _print(out)
        return 3
    if a.ap_dung and info.get("proposals"):
        _, notes = arun.apply(Path(a.folder), Path(info["file"]))
        out["ap_dung"] = notes
    _print(out)
    return 0


def cmd_nhan_de_xuat(a) -> int:
    from .aligners import run as arun
    _, notes = arun.apply(Path(a.folder), Path(a.file))
    _print(notes)
    return 0


def cmd_phach(a) -> int:
    """The backing's beats found by the machine, for the count-in dots; --ghi keeps them (a guess to listen to)."""
    from .core.edit import EditError
    from .core.store import Conflict, ProjectStore
    from .importers.assets import AssetError, verify
    from .media import beats
    st = ProjectStore(Path(a.folder))
    p = st.load()
    try:
        f = verify(p, "backing", Path(a.folder))
    except AssetError as e:
        print(str(e), file=sys.stderr)
        return 2
    if f is None:
        print("chưa có nhạc đệm", file=sys.stderr)
        return 2
    r = beats.analyse_file(f, prior_bpm=a.bpm_goi_y)
    ok, why = beats.verdict(r)
    out = {k: v for k, v in r.items() if k != "beats_ms"} | {"beats": len(r["beats_ms"]), "dung_duoc": ok, "ly_do": why,
                                                             "first_ms": r["beats_ms"][:4]}
    src = p.get("beats_source")
    had = bool(p.get("beats_ms")) and not (isinstance(src, dict) and src.get("kind") == "auto")
    if a.ghi:
        if had and not a.thay:
            print("dự án đã có phách (không phải phách máy dò): thêm --thay để thay", file=sys.stderr)
            return 2
        if not ok and not a.van_ghi:
            print(f"phách máy dò chưa dùng được: {why} (thêm --van-ghi để vẫn ghi)", file=sys.stderr)
            _print(out)
            return 2
        made = ("method", "bpm", "clarity", "repeat", "on_beat", "even", "prior_bpm")
        op = {"op": "set_beats", "beats_ms": r["beats_ms"],
              "source": {"kind": "auto", **{k: r[k] for k in made if r.get(k) is not None}}}
        try:
            p2, _ = st.edit(p["revision"], [op], label=f"phách máy dò {r['bpm']:g} BPM")
        except (EditError, Conflict) as e:
            print(f"không ghi được: {e}", file=sys.stderr)
            return 2
        out["revision"] = p2["revision"]
    _print(out)
    return 0 if ok else 1


GATE_ARG = {"xem-thu": "xem_thu", "giao": "giao", "phat-hanh": "phat_hanh"}
VERDICT_ARG = {"dung": "ok", "som": "early", "muon": "late", "chua-ro": "unclear"}


def cmd_hang_nghe(a) -> int:
    """The lines to listen to, in song order, with what to hear there and how far the review is"""
    from .core import model
    from .core.layout import load_template, template_dirs
    from .core.review import VERDICTS, queue, summary
    from .core.validate import check, listening_status
    folder = Path(a.folder)
    p = model.load(folder / "project.json")
    tpl = load_template(p.get("template") or "moon-v1", template_dirs(folder))
    q = queue(p, check(p, official=True, template=tpl))
    names = {"waiting": "chờ nghe", "stale": "đã đổi, nghe lại", **VERDICTS}
    rows = [{"cau": x["line_id"], "tu": x["from_ms"], "den": x["to_ms"],
             "trang_thai": names.get(x["state"], x["state"]) + (" (duyệt cả bài)" if x.get("via") == "song" else ""),
             "nguoi": x.get("by"), "can_nghe": [f"{r['where']}: {r['message']}" for r in x["reasons"]][:6],
             "co_ban_cu": x["has_old"]}
            for x in q if a.het or x["reasons"] or x["state"] in ("stale", "early", "late", "unclear")]
    _print({"tom_tat": summary(q), "nguoi_nghe": listening_status(p)["text"], "cau": rows})
    return 0


def cmd_cau(a) -> int:
    """One line: "Giữ bản cũ", a nudge, and a listener's verdict, in that order, as one save"""
    from .core.edit import EditError
    from .core.store import Conflict, ProjectStore
    st = ProjectStore(Path(a.folder))
    p = st.load()
    ops = []
    if a.giu_ban_cu:
        ops.append({"op": "restore_line", "line_id": a.line})
    if a.nhich:
        ops.append({"op": "nudge_line", "line_id": a.line, "delta_ms": a.nhich})
    if a.ket_qua:
        if not a.nguoi:
            print("cần --nguoi (tên người nghe)", file=sys.stderr)
            return 2
        ops.append({"op": "review_line", "line_id": a.line, "verdict": VERDICT_ARG[a.ket_qua], "by": a.nguoi,
                    "note": a.ghi_chu or ""})
    if not ops:
        print("cần kết quả nghe (dung, som, muon, chua-ro), --nhich hoặc --giu-ban-cu", file=sys.stderr)
        return 2
    try:
        p2, notes = st.edit(p["revision"], ops, label=f"câu {a.line}: " + ", ".join(o["op"] for o in ops))
    except (EditError, Conflict) as e:
        print(str(e), file=sys.stderr)
        return 2
    from .core.validate import listening_status
    _print({"revision": p2["revision"], "notes": notes, "nguoi_nghe": listening_status(p2)["text"]})
    return 0


def cmd_cong(a) -> int:
    from .core.edit import EditError
    from .core.gates import GATES, evaluate
    from .core.layout import load_template, template_dirs
    from .core.store import Conflict, ProjectStore
    st = ProjectStore(Path(a.folder))
    p = st.load()
    if a.nen_tang or a.kenh or a.lanh_tho:
        rel = dict(p.get("release") or {})
        for k, v in (("platform", a.nen_tang), ("channel", a.kenh), ("territories", a.lanh_tho)):
            if v:
                rel[k] = v
        try:
            p, _ = st.edit(p["revision"], [{"op": "set_meta", "release": rel}], label="nơi phát hành")
        except (EditError, Conflict) as e:
            print(str(e), file=sys.stderr)
            return 2
    tpl = load_template(p.get("template") or "moon-v1", template_dirs(st.folder))
    ev = evaluate(st.folder, p, template=tpl)
    _print({GATES[k]: {"dat": v["ok"], "chan": v["blockers"], "ghi_chu": v["notes"]} for k, v in ev["gates"].items()}
           | {"nguoi_nghe": ev["listening"]["text"], "bang_quyen": ev["ledger"], "ma_bai": ev["song_id"],
              "noi_phat_hanh": ev["target"], "mo_hinh": ev["models"], "luc": ev["at"]})
    if a.can:
        return 0 if ev["gates"][GATE_ARG[a.can]]["ok"] else 1
    return 0


def cmd_cong_doan(a) -> int:
    from .core import model
    from .core.timelog import row, to_csv
    from .render.package import code_version
    out = Path(a.ra)
    if out.exists():
        print(f"đã có {out}: không ghi đè", file=sys.stderr)
        return 2
    v = code_version()
    rev = f"{v['app']}+{(v.get('commit') or '')[:10]}{'-sua' if v.get('dirty') else ''}"
    rows = []
    for i, x in enumerate(a.folders):
        folder = Path(x)
        p = model.load(folder / "project.json")
        order = a.thu_tu if a.thu_tu is not None else ""
        rows.append(row(folder, p, operator=a.nguoi, method=a.cach, order=str(order if len(a.folders) == 1 else i + 1),
                        app_revision=rev))
    tmp = out.with_name(out.name + ".tmp")
    tmp.write_bytes(to_csv(rows).encode("utf-8"))
    tmp.replace(out)
    _print({"file": str(out), "rows": rows})
    return 0


def cmd_doi_soat(a) -> int:
    from .core.reconcile import write
    try:
        out = write(Path(a.folder), Path(a.ra), revision=a.ban, proposal=Path(a.de_xuat) if a.de_xuat else None,
                    song_id=a.ma_bai, split=a.tap, gold=Path(a.chuan) if a.chuan else None, template=a.mau)
    except (ValueError, FileExistsError, FileNotFoundError) as e:
        print(str(e), file=sys.stderr)
        return 2
    _print(out)
    return 0


def cmd_tham_do(a) -> int:
    from .aligners.bench import BenchError, probe_segments
    from .core.store import ProjectStore
    folder = Path(a.folder)
    f = folder / "tham-do.json"
    if f.exists() and not a.lam_lai:
        print(f"đã có {f.name} (--lam-lai để chọn lại)", file=sys.stderr)
        return 2
    p = ProjectStore(folder).load()
    try:
        segs = probe_segments(p)
    except BenchError as e:
        print(str(e), file=sys.stderr)
        return 2
    f.write_text(json.dumps({"revision": p["revision"], "segments": segs}, ensure_ascii=False, indent=1) + "\n",
                 encoding="utf-8")
    _print([{k: v for k, v in s.items() if k != "ids"} | {"tieng": len(s["ids"])} for s in segs])
    return 0


def cmd_chot_chuan(a) -> int:
    from .aligners.bench import BenchError, freeze_gold
    try:
        g = freeze_gold(Path(a.folder), a.nguoi, checked_by=a.nguoi_kiem or "", probe=a.tham_do, note=a.ghi_chu or "")
    except BenchError as e:
        print(str(e), file=sys.stderr)
        return 2
    _print({"file": g["file"], "tieng_chuan": len(g["tokens"]), "tieng_khong_ro": len(g["unclear_ids"]),
            "pham_vi": g["scope"], "sua": g["edit"]})
    return 0


def cmd_do_can(a) -> int:
    from .aligners import bench
    extra = {}
    for x in a.du_doan or []:
        if "=" not in x:
            print(f"--du-doan cần dạng TÊN=đường-dẫn: {x}", file=sys.stderr)
            return 2
        k, v = x.split("=", 1)
        extra[k] = Path(v)
    try:
        r = bench.run(Path(a.folder), gold=Path(a.chuan) if a.chuan else None, methods=[m for m in a.cach.split(",") if m],
                      extra=extra, out_dir=Path(a.ra) if a.ra else None, song=a.bai,
                      models_root=Path(a.mo_hinh) if a.mo_hinh else None, threads=a.luong, limit_mb=a.ram_toi_da,
                      python=a.python, log=_log)
    except bench.BenchError as e:
        print(str(e), file=sys.stderr)
        return 2
    _print(r)
    return 0


def cmd_so_sanh(a) -> int:
    """The same stretches, once per method, with the voice: for a listener to compare (labelled by method)"""
    from .aligners import bench
    from .aligners import run as arun
    from .core.store import ProjectStore
    from .render.package import preview, warning_spots
    from .core.layout import load_template, template_dirs
    folder = Path(a.folder)
    st = ProjectStore(folder)
    cur = st.load()
    imp = st.imported()
    f = folder / "tham-do.json"
    if f.is_file():
        segs = json.loads(f.read_text(encoding="utf-8"))["segments"]
    else:
        tpl = load_template(cur.get("template") or "moon-v1", template_dirs(folder))
        segs = [{"kind": "cảnh báo", "from_ms": s["from_ms"], "to_ms": s["to_ms"]} for s in warning_spots(cur, tpl)]
    states = {}
    for m in [x for x in a.cach.split(",") if x]:
        if m == "M1":
            states[m] = imp
        elif m == "hien-tai":
            states[m] = cur
        else:
            try:
                prop = arun.propose(folder, m, mode="all", base=imp, models_root=Path(a.mo_hinh) if a.mo_hinh else None)
            except arun.AlignError as e:
                print(f"{m}: {e}", file=sys.stderr)
                continue
            if prop.get("error"):
                print(f"{m}: {prop['error']}", file=sys.stderr)
                continue
            import copy
            q = copy.deepcopy(imp)
            pred = bench.with_proposals(imp, prop)
            for line in q["lines"]:
                for t in line["tokens"]:
                    t["start_ms"], t["end_ms"] = pred[t["id"]]["start_ms"], pred[t["id"]]["end_ms"]
            states[m] = q
    out = []
    for s in segs[: a.so_doan]:
        for m, q in states.items():
            try:
                r = preview(folder, s["from_ms"], s["to_ms"], audio="mix" if not a.nhac_dem else "backing",
                            project=q, tag=m, out_dir=folder / "so-sanh")
                out.append({"doan": s["kind"], "cach": m, "file": r["file"]})
                _log(f"{s['kind']} {m}: {r['name']}")
            except Exception as e:  # noqa: BLE001 - one bad clip does not stop the others
                out.append({"doan": s["kind"], "cach": m, "loi": f"{type(e).__name__}: {e}"[:300]})
                _log(f"{s['kind']} {m}: lỗi {e}")
    _print(out)
    return 0


def cmd_lo(a) -> int:
    from .jobs import batch
    return batch.cli(a)


def cmd_dong_goi(a) -> int:
    from . import pack
    try:
        r = pack.pack(Path(a.folder), log=_log)
    except pack.PackError as e:
        print(str(e), file=sys.stderr)
        return 2
    _print(r)
    return 0


def cmd_lo_thu(a) -> int:
    from .testing import batch_trial
    r = batch_trial.run(Path(a.folder), seconds=a.giay, kill=not a.khong_tat, log=_log)
    _print(r["tom_tat"])
    return 0 if r["tom_tat"]["dat"] else 1


def cmd_bo_thu(a) -> int:
    from .trials import accuracy, readiness, setlist
    args = a.args
    need = {"mau": 1, "kiem": 1, "nhap": 2, "khoa": 1, "do": 1, "san-sang": 1, "xac-nhan": 2}[a.lenh]
    if len(args) != need:
        print(f"bo-thu {a.lenh} cần {need} đường dẫn", file=sys.stderr)
        return 2
    excl = [Path(x) for x in a.loai_tru or []]
    ledger = Path(a.quyen) if a.quyen else None
    try:
        if a.lenh == "mau":
            f = Path(args[0])
            if f.exists():
                print(f"đã có {f}: không ghi đè", file=sys.stderr)
                return 2
            f.write_bytes(setlist.template().encode("utf-8"))
            _print({"file": str(f), "columns": list(setlist.COLUMNS)})
            return 0
        if a.lenh == "kiem":
            res = setlist.check(Path(args[0]), ledger=ledger, exclude=excl)
            if a.ra:
                setlist.write_check(res, Path(a.ra))
            _print({k: res[k] for k in ("ok", "errors", "warnings", "counts")} | ({"folder": a.ra} if a.ra else {}))
            return 0 if res["ok"] else 2
        if a.lenh == "nhap":
            _print(setlist.make_projects(Path(args[0]), Path(args[1]), ledger=ledger, exclude=excl,
                                         template_name=a.mau or "moon-v1", log=_log))
            return 0
        if a.lenh == "san-sang":
            r = readiness.ready(Path(args[0]), ledger=ledger, exclude=excl, confirm=a.xac_nhan and Path(a.xac_nhan))
            if a.ra:
                readiness.write(r, Path(a.ra))
            print(readiness.summary_text(r) + (f"\nBáo cáo: {a.ra}" if a.ra else ""))
            return 0 if r["ready"] else 1
        if a.lenh == "xac-nhan":
            f = Path(args[1])
            if f.exists():
                print(f"đã có {f}: không ghi đè (sửa tệp đó, hoặc chọn tên khác)", file=sys.stderr)
                return 2
            res = setlist.check(Path(args[0]), ledger=ledger, exclude=excl)
            f.write_bytes(readiness.confirm_template(res).encode("utf-8"))
            _print({"file": str(f), "items": sum(1 for _ in readiness.confirm_template(res).splitlines()) - 1})
            return 0
        if a.lenh == "khoa":
            r = setlist.lock_config(Path(args[0]), a.nguoi or "", methods=(a.cach or "M1").split(","), note=a.ghi_chu or "")
            _print({k: r[k] for k in ("file", "by", "at", "methods", "pilot")} | {"config": r["config"]["sha256"]})
            return 0
        if not a.ra:
            print("bo-thu do cần --ra <thư mục mới>", file=sys.stderr)
            return 2
        r = accuracy.run(Path(args[0]), Path(a.ra), methods=(a.cach or "M1").split(","), log=_log)
        _print({k: r[k] for k in ("folder", "methods", "measured_songs", "songs", "skipped")} | {"config": r["config"]["text"]})
        return 0
    except (setlist.SetError, accuracy.AccuracyError, readiness.ReadyError, OSError) as e:
        print(str(e), file=sys.stderr)
        return 2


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
    s.add_argument("--khong-tach-giong", action="store_true",
                   help="không tự tách giọng (bản có giọng trừ nhạc đệm) khi chưa có --giong")
    s.add_argument("--loi-suno", help="lời đã đổi chữ đưa cho Suno hát (Lời Đồng Âm): mốc Suno theo lời này được ghép về từng tiếng của lời duyệt")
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
    s.add_argument("--loi-suno", help="như ở lệnh tao")
    s.set_defaults(fn=cmd_nhap_moc)
    s = sub.add_parser("kiem")
    s.add_argument("folder")
    s.add_argument("--chinh-thuc", action="store_true")
    s.add_argument("--mau")
    s.add_argument("--het", action="store_true")
    s.set_defaults(fn=cmd_kiem)
    s = sub.add_parser("xem-thu")
    s.add_argument("folder")
    s.add_argument("--tu")
    s.add_argument("--den")
    s.add_argument("--mau")
    s.add_argument("--co-giong", action="store_true", help="tiếng là bản có giọng (cho người nghe duyệt)")
    s.add_argument("--canh-bao", type=int, nargs="?", const=3, default=0, help="xem thử N vùng cảnh báo nặng nhất (mặc định 3)")
    s.set_defaults(fn=cmd_xem_thu)
    s = sub.add_parser("duyet-nghe", help="ghi ý kiến người nghe (tách khỏi kiểm máy)")
    s.add_argument("folder")
    s.add_argument("--nguoi", required=True)
    s.add_argument("--chua-dat", action="store_true")
    s.add_argument("--ghi-chu")
    s.set_defaults(fn=cmd_duyet_nghe)
    s = sub.add_parser("neo-doan", help="neo một tiếng tại một giờ; phần còn lại của đoạn dời theo")
    s.add_argument("folder")
    s.add_argument("tieng", help="ID tiếng, ví dụ L17T01")
    s.add_argument("luc", help="giờ mới, ví dụ 1:38.545")
    s.add_argument("--het-bai", action="store_true", help="dời cả phần sau tới hết bài (không chỉ hết đoạn)")
    s.set_defaults(fn=cmd_neo_doan)
    s = sub.add_parser("xuat")
    s.add_argument("folder")
    s.add_argument("--hat-mau", action="store_true")
    s.add_argument("--mov-trong-suot", action="store_true",
                   help="thêm chu_trong_suot.mov: chữ và logo trên nền trong suốt (ProRes 4444, không tiếng) cho phần mềm dựng phim")
    s.add_argument("--mau")
    s.add_argument("--ra")
    s.add_argument("--nhap", action="store_true", help="bản nháp: không chặn vì cảnh báo của bản chính thức")
    s.add_argument("--cong", choices=tuple(GATE_ARG), help="chỉ dựng khi qua cổng này (Xuất xem thử, Đủ điều kiện "
                   "giao, Được phép phát hành)")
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
    s.add_argument("--bai", type=int, default=1, choices=(1, 2), help="1: bài 5 phút, 2: bài ngắn hơn, lời khác")
    s.add_argument("--noi", action="store_true", help="giọng nói từng tiếng bằng espeak-ng thay cho âm tổng hợp")
    s.set_defaults(fn=cmd_bai_thu)
    s = sub.add_parser("cham")
    s.add_argument("gold")
    s.add_argument("pred")
    s.add_argument("--tho", action="store_true", help="đọc JSON nguyên dạng, không chuyển phiên bản")
    s.set_defaults(fn=cmd_cham)
    s = sub.add_parser("vai", help="song ca: dòng nào nam, nữ, cùng hát (màu chữ); không đổi mốc, không mất lời duyệt nghe")
    s.add_argument("folder")
    s.add_argument("--nam", help="các dòng, ví dụ L01-L04,L09")
    s.add_argument("--nu")
    s.add_argument("--cung", help="cùng hát")
    s.add_argument("--don-ca", help="bỏ vai (màu thường)")
    s.set_defaults(fn=cmd_vai)
    s = sub.add_parser("mau-kenh", help="tạo mẫu kênh từ một mẫu gốc (màu, chữ thương hiệu) và ảnh xem mẫu")
    s.add_argument("folder", help="thư mục mau/ (của dự án hoặc thư mục chứa các dự án của kênh)")
    s.add_argument("id")
    s.add_argument("--dua-tren", default="moon-v1")
    s.add_argument("--ten")
    s.add_argument("--ghi-chu")
    s.add_argument("--chu-thuong-hieu", help="chữ góc trên, chỉ chữ thường")
    s.add_argument("--chu-nhac-dao", help="chữ hiện lúc nhạc dạo")
    s.add_argument("--mau-da-hat", help="#RRGGBB")
    s.add_argument("--mau-chua-hat", help="#RRGGBB")
    s.add_argument("--mau-vien", help="#RRGGBB")
    s.add_argument("--mau-cham", help="#RRGGBB chấm báo vào")
    s.add_argument("--mau-nam", help="#RRGGBB song ca: dòng nam đã hát (chữ chờ là màu nhạt của nó)")
    s.add_argument("--mau-nu", help="#RRGGBB song ca: dòng nữ đã hát")
    s.add_argument("--mau-cung", help="#RRGGBB song ca: dòng cùng hát đã hát")
    s.add_argument("--nen", help="ảnh nền cho ảnh xem mẫu")
    s.set_defaults(fn=cmd_mau_kenh)
    s = sub.add_parser("xem-mau", help="ảnh xem một mẫu")
    s.add_argument("--song-ca", action="store_true", help="hai dòng mẫu là nam và nữ")
    s.add_argument("id")
    s.add_argument("ra")
    s.add_argument("--thu-muc")
    s.add_argument("--nen")
    s.set_defaults(fn=cmd_xem_mau)
    s = sub.add_parser("dung-thu", help="K3: dựng thử trọn bài (bài thử, bộ mẫu), ghi biên bản lỗi và thời gian")
    s.add_argument("folder")
    s.add_argument("--bai", default="ABCD")
    s.set_defaults(fn=cmd_dung_thu)
    s = sub.add_parser("mo")
    s.add_argument("--cong", type=int, default=8765)
    s.add_argument("--khong-mo-trinh-duyet", action="store_true")
    s.add_argument("--goc", nargs="*")
    s.set_defaults(fn=cmd_mo)
    s = sub.add_parser("mo-hinh", help="K4: mô hình căn đã kiểm giấy phép (danh sách, thêm)")
    s.add_argument("lenh", nargs="?", default="xem", choices=("xem", "them"))
    s.add_argument("args", nargs="*")
    s.add_argument("--nguoi-kiem", help="người đã kiểm giấy phép và nguồn")
    s.add_argument("--phien-ban", help="bản (revision) của mô hình")
    s.add_argument("--ghi-chu")
    s.add_argument("--thu-muc", help="thư mục mô hình (mặc định BOKIN_MODELS hoặc ~/.bokin-karaoke/models)")
    s.set_defaults(fn=cmd_mo_hinh)
    for name, fn in (("can-tu-dong", cmd_can_tu_dong), ("do-can", cmd_do_can)):
        s = sub.add_parser(name)
        s.add_argument("folder")
        if name == "can-tu-dong":
            s.add_argument("--cach", required=True, help="duoi, hoặc tên mô hình (mo-hinh)")
            s.add_argument("--pham-vi", default="canh-bao", choices=("canh-bao", "thieu", "tat-ca"))
            s.add_argument("--ap-dung", action="store_true", help="nhận ngay các đề xuất (tiếng chưa khóa, chưa sửa)")
        else:
            s.add_argument("--cach", default="M1,duoi", help="các cách đo, cách nhau dấu phẩy: M1, duoi, tên mô hình")
            s.add_argument("--chuan", help="tệp chuẩn (mặc định: bản mới nhất trong chuan/)")
            s.add_argument("--du-doan", nargs="*", help="TÊN=dự án hoặc tệp (ví dụ M0=<dự án bấm tay>)")
            s.add_argument("--ra", help="thư mục ghi benchmark.csv (mặc định do-can/ của dự án)")
            s.add_argument("--bai", help="tên bài trong bảng")
        s.add_argument("--mo-hinh", help="thư mục mô hình")
        s.add_argument("--luong", type=int, default=2, help="số luồng CPU cho mô hình")
        s.add_argument("--ram-toi-da", type=int, default=5000, help="MB; vượt thì dừng mô hình")
        s.add_argument("--python", help="Python có thư viện mô hình (mặc định BOKIN_AI_PYTHON, .venv-ai)")
        s.set_defaults(fn=fn)
    s = sub.add_parser("nhan-de-xuat")
    s.add_argument("folder")
    s.add_argument("file")
    s.set_defaults(fn=cmd_nhan_de_xuat)
    s = sub.add_parser("phach", help="dò phách của nhạc đệm (cho chấm báo vào); --ghi để giữ, vẫn phải nghe kiểm")
    s.add_argument("folder")
    s.add_argument("--bpm-goi-y", type=float, default=70.0, help="nhịp quanh đó được ưu tiên (bolero chậm: 70)")
    s.add_argument("--ghi", action="store_true", help="ghi phách vào dự án (chấm báo vào tự đặt theo phách này)")
    s.add_argument("--thay", action="store_true", help="thay phách đã có (từ tệp phách hoặc đặt tay)")
    s.add_argument("--van-ghi", action="store_true", help="ghi cả khi máy thấy nhịp không rõ")
    s.set_defaults(fn=cmd_phach)
    s = sub.add_parser("doi-soat", help="bảng ghi chú và bảng mốc từng bước (M1, máy, lai) của một bản, dạng CSV đối soát")
    s.add_argument("folder")
    s.add_argument("--ra", required=True, help="thư mục mới để ghi (ngoài git: có dữ liệu bài thật)")
    s.add_argument("--ban", type=int, help="bản (revision) cần đối soát; mặc định bản hiện tại")
    s.add_argument("--de-xuat", help="tệp đề xuất của máy (de-xuat/...json)")
    s.add_argument("--ma-bai", help="mã bài ẩn danh (mặc định từ mã băm nhạc đệm)")
    s.add_argument("--tap", default="pilot", choices=["pilot", "holdout"])
    s.add_argument("--chuan", help="tệp chuẩn đã chốt (chot-chuan): mốc người làm gold")
    s.add_argument("--mau")
    s.set_defaults(fn=cmd_doi_soat)
    s = sub.add_parser("tham-do")
    s.add_argument("folder")
    s.add_argument("--lam-lai", action="store_true")
    s.set_defaults(fn=cmd_tham_do)
    s = sub.add_parser("chot-chuan")
    s.add_argument("folder")
    s.add_argument("--nguoi", required=True)
    s.add_argument("--nguoi-kiem")
    s.add_argument("--tham-do", action="store_true", help="chỉ các đoạn thăm dò")
    s.add_argument("--ghi-chu")
    s.set_defaults(fn=cmd_chot_chuan)
    s = sub.add_parser("so-sanh")
    s.add_argument("folder")
    s.add_argument("--cach", default="M1,hien-tai", help="M1, hien-tai, duoi, tên mô hình")
    s.add_argument("--so-doan", type=int, default=4)
    s.add_argument("--nhac-dem", action="store_true", help="tiếng là nhạc đệm (mặc định: bản có giọng)")
    s.add_argument("--mo-hinh")
    s.set_defaults(fn=cmd_so_sanh)
    s = sub.add_parser("lo", help="hàng đợi dựng hàng loạt: them <lô> <dự án>..., chay <lô>, xem <lô>, chay-lai <lô> [số việc], huy <lô> <số việc>")
    s.add_argument("lenh", choices=("them", "chay", "xem", "chay-lai", "huy"))
    s.add_argument("args", nargs="*", help="thư mục lô, rồi thư mục dự án (them) hoặc số việc (chay-lai, huy)")
    s.add_argument("--hat-mau", action="store_true", help="them: xuất cả hat_mau.mp4")
    s.add_argument("--mov-trong-suot", action="store_true", help="them: xuất cả chu_trong_suot.mov (chữ nền trong suốt)")
    s.add_argument("--mau", default=None, help="them: mẫu (mặc định: mẫu của dự án)")
    s.add_argument("--ra", default=None, help="them: thư mục đầu ra (mặc định: xuat/ của dự án)")
    s.add_argument("--cong", choices=tuple(GATE_ARG), default=None,
                   help="them: chỉ dựng khi qua cổng này (xét lại lúc việc chạy)")
    s.add_argument("--toi-da", type=int, default=None, help="chay: số việc tối đa lượt này")
    s.add_argument("--gio-toi-da", type=float, default=4.0, help="chay: giờ tối đa mỗi việc")
    s.set_defaults(fn=cmd_lo)
    s = sub.add_parser("lo-thu", help="dựng thử lô 10 bài tổng hợp, một việc sai có chủ ý, tắt giữa chừng")
    s.add_argument("folder")
    s.add_argument("--giay", type=int, default=46)
    s.add_argument("--khong-tat", action="store_true", help="không thử tắt giữa chừng")
    s.set_defaults(fn=cmd_lo_thu)
    s = sub.add_parser("hang-nghe", help="các câu cần nghe theo thứ tự bài, kèm trạng thái duyệt từng câu")
    s.add_argument("folder")
    s.add_argument("--het", action="store_true", help="cả câu không có mục cần nghe")
    s.set_defaults(fn=cmd_hang_nghe)
    s = sub.add_parser("cau", help="một câu: giữ bản cũ, nhích, ghi kết quả nghe (Đúng / sớm / muộn / chưa rõ)")
    s.add_argument("folder")
    s.add_argument("line", help="ID câu, ví dụ L03")
    s.add_argument("ket_qua", nargs="?", choices=tuple(VERDICT_ARG), help="dung, som (chữ chạy sớm), muon, chua-ro")
    s.add_argument("--nguoi")
    s.add_argument("--ghi-chu")
    s.add_argument("--nhich", type=int, help="nhích cả câu (ms): + muộn hơn khi chữ chạy sớm, - sớm hơn khi chữ chạy muộn")
    s.add_argument("--giu-ban-cu", action="store_true", help="về mốc trước đề xuất của máy")
    s.set_defaults(fn=cmd_cau)
    s = sub.add_parser("cong", help="ba cổng: Xuất xem thử / Đủ điều kiện giao / Được phép phát hành")
    s.add_argument("folder")
    s.add_argument("--can", choices=tuple(GATE_ARG), help="mã thoát 1 khi chưa qua cổng này")
    s.add_argument("--nen-tang", help="ghi nơi phát hành của bài: nền tảng (youtube)")
    s.add_argument("--kenh", help="ghi nơi phát hành: kênh")
    s.add_argument("--lanh-tho", help="ghi nơi phát hành: lãnh thổ, ví dụ VN hoặc VN;US")
    s.set_defaults(fn=cmd_cong)
    s = sub.add_parser("cong-doan", help="thời gian người làm từng công đoạn (cong_doan.csv)")
    s.add_argument("folders", nargs="+")
    s.add_argument("--ra", required=True, help="tệp CSV mới (không ghi đè)")
    s.add_argument("--nguoi", help="mã người làm (mặc định: tên người nghe đã ghi)")
    s.add_argument("--cach", help="cách làm (mặc định theo đề xuất đã nhận: M1, M1+duoi, lai:...)")
    s.add_argument("--thu-tu", type=int, help="thứ tự giao bài")
    s.set_defaults(fn=cmd_cong_doan)
    s = sub.add_parser("bo-thu", help="đợt đo K8: mau, kiem, san-sang, xac-nhan, nhap, khoa, do")
    s.add_argument("lenh", choices=("mau", "kiem", "san-sang", "xac-nhan", "nhap", "khoa", "do"))
    s.add_argument("args", nargs="*", help="danh-sach.csv (mau, kiem, san-sang, xac-nhan, nhap), rồi thư mục làm việc "
                   "(nhap, khoa, do, san-sang), hoặc tệp xac-nhan.csv mới (xac-nhan)")
    s.add_argument("--ra", help="kiem, san-sang, do: thư mục mới cho báo cáo")
    s.add_argument("--quyen", help="kiem, san-sang, nhap: bảng quyền (mặc định: quyen.csv cạnh danh sách)")
    s.add_argument("--loai-tru", action="append", help="kiem, san-sang, nhap: dự án không được có trong đợt (bài đã duyệt)")
    s.add_argument("--xac-nhan", help="san-sang: tệp xác nhận của người (mặc định: xac-nhan.csv cạnh danh sách hoặc "
                   "trong thư mục làm việc)")
    s.add_argument("--mau", help="nhap: mẫu video (mặc định moon-v1)")
    s.add_argument("--nguoi", help="khoa: người khóa cấu hình")
    s.add_argument("--cach", help="khoa, do: các cách đo, cách nhau bằng dấu phẩy (M1, duoi; do thêm ban-sua)")
    s.add_argument("--ghi-chu", help="khoa: ghi chú")
    s.set_defaults(fn=cmd_bo_thu)
    s = sub.add_parser("dong-goi", help="kiểm giấy phép rồi đóng gói app thành tệp zip")
    s.add_argument("folder")
    s.set_defaults(fn=cmd_dong_goi)
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    return a.fn(a) or 0


if __name__ == "__main__":
    raise SystemExit(main())
