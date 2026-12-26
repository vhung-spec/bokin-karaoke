"""An export: one new folder per job, made beside its place as .tmp-..., renamed only when every file was checked.

<out>/<song>_<arrangement>_<key>_t<timing revision>_<job>/
    karaoke.mp4         background + lyrics + the approved backing only
    hat_mau.mp4         the same pictures with the approved voiced mix (only if asked and there is one)
    chu_trong_suot.mov  the lyrics and logo alone, transparent (ProRes 4444, no sound), for an editing program (if asked)
    lyrics.ass          the exact subtitles burnt in
    lyrics.lrc          by line, a lesser copy (no syllable lengths, no rests)
    lyrics.srt          by line, subtitles (first syllable's start to last syllable's end)
    project.json        the snapshot the export was made from
    qc.json             data checks, drawn-text checks, the riskiest stretches
    render_manifest.json  inputs and their SHA-256, fonts, tools, commands, outputs and their checks, timings, peak memory
    log/                FFmpeg logs

An existing folder is never written into. A failed or cancelled job leaves no folder with that name (its .tmp folder is
removed).
"""

from __future__ import annotations

import copy
import itertools
import json
import os
import platform
import shutil
import subprocess
import sys
import time
from pathlib import Path

from .. import __version__
from ..core import model
from ..core.ass import clock
from ..core.layout import FONTS, derive, load_template, template_dirs
from ..core.validate import check, errors, riskiest, status
from ..importers.assets import AssetError, verify
from ..media.probe import ffmpeg_info, sha256_file
from ..media.stop import remove
from . import overlay
from .video import Inputs, RenderError, loop_seam, measure_text, remux_with_audio, render_karaoke, verify_mp4


class ExportError(RuntimeError):
    def __init__(self, message: str, qc: dict | None = None):
        super().__init__(message)
        self.qc = qc


def code_version() -> dict:
    root = Path(__file__).resolve().parents[2]
    def git(*a):
        try:
            return subprocess.run(["git", *a], cwd=root, capture_output=True, text=True, timeout=10).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            return ""
    return {"app": __version__, "commit": git("rev-parse", "HEAD") or None,
            "dirty": bool(git("status", "--porcelain", "--untracked-files=no")), "python": sys.version.split()[0],
            "platform": platform.platform()}


def peak_rss_mb() -> float | None:
    try:
        import resource
        r = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
        s = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        div = 1024 * 1024 if sys.platform == "darwin" else 1024
        return round(max(r, s) / div, 1)
    except (ImportError, OSError):
        try:
            import psutil  # type: ignore
            return round(psutil.Process().memory_info().peak_wset / 2**20, 1)
        except Exception:  # noqa: BLE001
            return None


def folder_name(p: dict, job_id: str) -> str:
    song = p.get("song", {})
    parts = [song.get("song_id") or p.get("project_id"), song.get("arrangement_id") or "ban",
             p.get("key_label") or "tong", f"t{p.get('timing_revision', 0)}", job_id]
    return "_".join(model.slug(str(x))[:48] for x in parts if x)


def write_lrc(p: dict) -> str:
    rows = [f"[ti:{p.get('title', '')}]", "[re:BOKIN Karaoke Studio]"]
    for line in p["lines"]:
        t0 = line["tokens"][0].get("start_ms")
        if t0 is None:
            continue
        c = clock(t0)  # H:MM:SS.cc
        h, m, s = c.split(":")
        rows.append(f"[{int(h) * 60 + int(m):02d}:{s}]" + " ".join(t["text"] for t in line["tokens"]))
    return "\n".join(rows) + "\n"


def write_srt(p: dict) -> str:
    """One subtitle per line, in the order they are sung, from its first syllable to the end of its last; two never overlap
    (a line that another comes in on ends there). Lines with no time are left out."""
    def at(ms: int) -> str:
        s, ms = divmod(ms, 1000)
        return f"{s // 3600:02d}:{s // 60 % 60:02d}:{s % 60:02d},{ms:03d}"
    cues = []
    for line in p["lines"]:
        a = [t["start_ms"] for t in line["tokens"] if t.get("start_ms") is not None]
        z = [t["end_ms"] for t in line["tokens"] if t.get("end_ms") is not None]
        if a:
            cues.append([min(a), max(z, default=min(a) + 2000), " ".join(t["text"] for t in line["tokens"])])
    cues.sort(key=lambda c: c[0])
    for c, nxt in itertools.pairwise(cues):
        c[1] = min(c[1], nxt[0])
    cues = [c for c in cues if c[1] > c[0]]
    return "".join(f"{i}\n{at(a)} --> {at(z)}\n{text}\n\n" for i, (a, z, text) in enumerate(cues, 1))


def qc_report(p: dict, template: dict, job_dir: Path, *, official: bool, fonts_dir: Path | None = None) -> dict:
    layout = derive(p, template, fonts_dir)
    issues = check(p, official=official, template=template, layout=layout)
    drawn = {}
    try:
        drawn = measure_text(p, template, job_dir / "measure", fonts_dir)
    except Exception as e:  # noqa: BLE001
        issues.append(_issue("warning", "measure", "project", f"chưa đo được chữ đã vẽ: {e}"))
    for lid, d in drawn.items():
        if d.get("empty"):
            issues.append(_issue("error", "drawn", lid, "dòng không vẽ ra điểm ảnh nào (phông?)"))
        elif not d["inside_safe"]:
            lp = layout.lines[lid]
            issues.append(_issue("error", "drawn", lid,
                                 f"chữ vẽ ra ({d['x0']}–{d['x1']}, {d['y0']}–{d['y1']}) ra ngoài vùng an toàn {d['safe_box']}",
                                 lp.show_ms))
    shutil.rmtree(job_dir / "measure", ignore_errors=True)
    errs = errors(issues)
    return {"official": official, "ok": not errs, "errors": len(errs), "status": status(p, issues),
            "warnings": sum(1 for i in issues if i.level == "warning"),
            "riskiest": riskiest(issues), "issues": [i.as_dict() for i in issues], "drawn": drawn,
            "layout": layout.as_dict()}


def _issue(level, code, where, msg, at=None):
    from ..core.validate import Issue
    return Issue(level, code, where, msg, at)


def export(project_dir: Path, *, out_root: Path | None = None, job_id: str | None = None, with_guide: bool = False,
           template_name: str | None = None, official: bool = True, fonts_dir: Path | None = None, crf: int = 18,
           preset: str = "veryfast", on_progress=None, should_stop=None, log=print, gate: str | None = None,
           with_overlay: bool = False) -> dict:
    """with_overlay: also chu_trong_suot.mov (render.overlay). gate: the gate this output must pass (core.gates: xem_thu, giao, phat_hanh), checked when the job starts (a right
    that ran out while the job waited in a batch stops it). None: no gate asked; the gates are still written to the
    manifest."""
    from ..core.gates import GATES, evaluate
    t_all = time.time()
    project_dir = Path(project_dir).resolve()  # FFmpeg runs inside the work folder: relative paths would miss
    p = model.load(project_dir / "project.json")
    job_id = job_id or time.strftime("%Y%m%d-%H%M%S")
    template = load_template(template_name or p.get("template") or "moon-v1", template_dirs(project_dir))
    if gate is not None and gate not in GATES:
        raise ExportError(f"cổng không rõ {gate!r} (có: {', '.join(GATES)})")
    gates = evaluate(project_dir, p, template=template)
    if gate is not None and not gates["gates"][gate]["ok"]:
        why = "\n".join(f"- {b}" for b in gates["gates"][gate]["blockers"][:8])
        raise ExportError(f"chưa qua cổng \"{GATES[gate]}\":\n{why}")
    out_root = Path(out_root or project_dir / "xuat").resolve()
    final = out_root / folder_name(p, job_id)
    if final.exists():
        raise ExportError(f"đã có {final}: không ghi đè đầu ra")
    out_root.mkdir(parents=True, exist_ok=True)
    tmp = out_root / f".tmp-{final.name}"
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir()
    (tmp / "log").mkdir()
    stage = {"t": time.time()}
    timings = {}

    def done(name):
        timings[name] = round(time.time() - stage["t"], 2)
        stage["t"] = time.time()

    def prog(base, share):
        return (lambda f: on_progress(base + share * f)) if on_progress else None

    try:
        log("1/5 kiểm dữ liệu và chữ vẽ ra…")
        qc = qc_report(p, template, tmp, official=official, fonts_dir=fonts_dir)
        done("qc")
        if not qc["ok"]:
            (tmp / "qc.json").write_text(json.dumps(qc, ensure_ascii=False, indent=1), encoding="utf-8")
            shutil.copyfile(tmp / "qc.json", project_dir / "qc-loi-gan-nhat.json")
            first = [i for i in qc["issues"] if i["level"] == "error"][:8]
            raise ExportError("chưa xuất được, còn lỗi:\n" + "\n".join(f"- {i['where']}: {i['message']}" for i in first), qc)
        log("2/5 kiểm tệp nguồn (mã băm)…")
        try:
            backing = verify(p, "backing", project_dir)
            bg = verify(p, "background", project_dir)
            logo = verify(p, "logo", project_dir)
            mix = verify(p, "mix", project_dir) if with_guide else None
        except AssetError as e:
            raise ExportError(str(e)) from None
        if backing is None:
            raise ExportError("chưa chọn nhạc đệm xuất")
        if with_guide and mix is None:
            raise ExportError("chưa có bản có giọng đã duyệt để làm hat_mau.mp4")
        a = p["assets"]["backing"]
        if a.get("duration_ms") and abs(int(round(a.get("duration_ms_exact") or a["duration_ms"])) - p["duration_ms"]) > 1:
            raise ExportError(f"thời lượng dự án {p['duration_ms']} ms khác nhạc đệm {a['duration_ms']} ms")
        if a.get("approved") is False:
            qc["issues"].append(_issue("warning", "asset", "backing", "nhạc đệm chưa được đánh dấu là bản đã duyệt").as_dict())
        if with_overlay:
            if not ffmpeg_info()["prores"]:
                raise ExportError("FFmpeg ở máy này không có bộ mã hóa ProRes: không làm được bản chữ nền trong suốt")
            overlay.check_room(tmp, p["duration_ms"])
        off = 0
        if with_guide:  # before the long render: a voice of another cut or take is refused at once
            sync = (p.get("sync") or {}).get("mix")
            c = (sync or {}).get("check") or {}
            same = sync and c.get("other_sha256") == p["assets"]["mix"].get("sha256") and \
                c.get("ref_sha256") == p["assets"]["backing"].get("sha256")
            if not same:
                from ..importers.assets import check_sync
                sync = check_sync(p, project_dir, roles=("mix",)).get("mix")
                c = sync["check"] if sync else {}
            if not sync or not c.get("ok"):
                raise ExportError("bản có giọng chưa khớp nhạc đệm (khác phiên bản hoặc khác gốc thời gian): "
                                  + (c.get("message") or "chưa kiểm được") + "; không dựng bản hát mẫu")
            off = int(sync.get("offset_ms") or 0)
        seam = loop_seam(bg) if bg is not None else None
        if seam and seam["jump"] and seam["duration_ms"] < p["duration_ms"]:
            qc["issues"].append(_issue("warning", "background", "background",
                                       f"video nền lặp có điểm nối giật (khác {seam['mean_abs_diff']}): xem chỗ nối").as_dict())
        done("assets")
        log("3/5 dựng karaoke.mp4…")
        snap = copy.deepcopy(p)
        (tmp / "project.json").write_text(model.dumps(snap), encoding="utf-8")
        res = render_karaoke(snap, Inputs(backing, bg, logo), tmp / "karaoke.mp4", tmp, template, fonts_dir=fonts_dir,
                             crf=crf, preset=preset, on_progress=prog(0.05, 0.45 if with_overlay else 0.75),
                             should_stop=should_stop)
        done("render_karaoke")
        if res.missing_glyphs:
            raise ExportError("libass báo thiếu chữ trong phông: " + ", ".join(res.missing_glyphs))
        log("4/5 kiểm karaoke.mp4 (luồng, khung hình, giải mã toàn bộ, đồng bộ tiếng với WAV)…")
        others = {}
        if p["assets"].get("mix"):
            try:
                m2 = verify(p, "mix", project_dir)
                if m2 is not None and sha256_file(m2) != p["assets"]["backing"].get("sha256"):
                    others["mix"] = m2
            except AssetError:
                pass
        v1 = verify_mp4(tmp / "karaoke.mp4", p["duration_ms"], audio_ref=backing, others=others)
        done("verify_karaoke")
        if not v1["ok"]:
            raise ExportError("karaoke.mp4 không đạt kiểm tra: " + "; ".join(v1["problems"]))
        outputs = {"karaoke.mp4": {"checks": v1}}
        commands = {"karaoke.mp4": res.command}
        if with_guide and mix is not None:
            log("4b/5 dựng hat_mau.mp4 (cùng hình, tiếng là bản có giọng đã duyệt)…")
            cmd = remux_with_audio(tmp / "karaoke.mp4", mix, tmp / "hat_mau.mp4", p["duration_ms"], off)
            v2 = verify_mp4(tmp / "hat_mau.mp4", p["duration_ms"], audio_ref=mix, ref_offset_ms=off,
                            others={"backing": backing})
            done("hat_mau")
            if not v2["ok"]:
                raise ExportError("hat_mau.mp4 không đạt kiểm tra: " + "; ".join(v2["problems"]))
            outputs["hat_mau.mp4"] = {"checks": v2, "notice": "Bản HÁT MẪU: tiếng là bản có giọng đã duyệt"}
            commands["hat_mau.mp4"] = cmd
        if with_overlay:
            log("4c/5 dựng chu_trong_suot.mov (chữ và logo, nền trong suốt, không tiếng)…")
            mov = overlay.render_overlay(p["duration_ms"], tmp / overlay.NAME, tmp, template, logo=logo,
                                         on_progress=prog(0.55, 0.4), should_stop=should_stop)
            done("render_overlay")
            v3 = overlay.verify_overlay(tmp / overlay.NAME, p["duration_ms"], tmp / "karaoke.mp4", overlay.sample_times(snap))
            done("verify_overlay")
            if not v3["ok"]:
                raise ExportError(f"{overlay.NAME} không đạt kiểm tra: " + "; ".join(v3["problems"]))
            outputs[overlay.NAME] = {"checks": v3, "notice": "Chữ và logo trên nền trong suốt (alpha thẳng), không có tiếng"}
            commands[overlay.NAME] = mov.command
        log("5/5 ghi báo cáo…")
        (tmp / "lyrics.lrc").write_text(write_lrc(snap), encoding="utf-8")
        (tmp / "lyrics.srt").write_bytes(write_srt(snap).replace("\n", "\r\n").encode("utf-8"))
        (tmp / "qc.json").write_text(json.dumps(qc, ensure_ascii=False, indent=1), encoding="utf-8")
        for f in tmp.glob("*.ffmpeg.log"):
            f.replace(tmp / "log" / f.name)
        shutil.rmtree(tmp / "fonts", ignore_errors=True)
        inputs = {}
        for role in ("backing", "background", "logo", *(["mix"] if with_guide else [])):
            rec = p["assets"].get(role)
            if rec:
                inputs[role] = {k: rec.get(k) for k in ("name", "sha256", "bytes", "duration_ms", "kind", "origin", "pcm")
                                if rec.get(k) is not None}
        for name in list(outputs):
            outputs[name]["sha256"] = sha256_file(tmp / name)
            outputs[name]["bytes"] = (tmp / name).stat().st_size
        for name in ("lyrics.ass", "lyrics.lrc", "lyrics.srt", "project.json", "qc.json"):
            outputs[name] = {"sha256": sha256_file(tmp / name)}
        manifest = {
            "schema": 1, "kind": "bokin-karaoke-export", "job_id": job_id, "folder": final.name,
            "made_at": model.now_iso(), "official": official,
            "status": {"technical": qc["status"]["technical"]["text"], "listening": qc["status"]["listening"]},
            "gate_asked": gate, "gates": {k: {"ok": v["ok"], "blockers": v["blockers"], "notes": v["notes"]}
                                          for k, v in gates["gates"].items()},
            "gates_at": gates["at"], "rights_ledger": Path(gates["ledger"]).name if gates["ledger"] else None,
            "models": gates["models"],
            "project": {"project_id": p["project_id"], "revision": p["revision"], "timing_revision": p.get("timing_revision"),
                        "title": p.get("title"), "key_label": p.get("key_label"), "song": p.get("song"),
                        "duration_ms": p["duration_ms"]},
            "template": {"id": template["id"], "name": template.get("name")},
            "inputs": inputs, "fonts_sha256": res.checks.get("fonts_sha256"), "fonts_used": res.fonts_used,
            "background": res.checks.get("background"), "background_loop_seam": seam,
            "tools": {"ffmpeg": ffmpeg_info(), "code": code_version()},
            "commands": commands, "outputs": outputs, "seconds": {**timings, "total": round(time.time() - t_all, 2)},
            "peak_rss_mb": peak_rss_mb(),
            "note": "Mã băm MP4 có thể khác giữa các máy (bản FFmpeg/libass khác); so nội dung bằng các kiểm tra trong outputs.",
        }
        (tmp / "render_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
        if final.exists():
            raise ExportError(f"đã có {final}: không ghi đè đầu ra")
        os.replace(tmp, final)
        log(f"xong: {final}")
        if on_progress:
            on_progress(1.0)
        return {"folder": str(final), "manifest": manifest, "qc": {k: qc[k] for k in ("ok", "errors", "warnings", "riskiest")}}
    except BaseException:
        if not remove(tmp):
            log(f"chưa xóa được thư mục tạm {tmp}: còn chương trình đang mở tệp trong đó, xóa tay sau")
        raise


AUDIO_NAMES = {"backing": "", "mix": "CÓ GIỌNG", "vocal_guide": "GIỌNG"}


def preview_audio(p: dict, project_dir: Path, audio: str) -> Path:
    """The sound of a preview: the backing (as the export), or for a listener the voiced mix or the guide voice, only when
    it was checked to be on the backing's clock (a voice that is off would make right times sound wrong)."""
    if audio == "backing":
        f = verify(p, "backing", project_dir)
        if f is None:
            raise ExportError("chưa chọn nhạc đệm xuất")
        return f
    if audio not in AUDIO_NAMES:
        raise ExportError(f"nguồn tiếng không rõ {audio!r}")
    f = verify(p, audio, project_dir)
    if f is None:
        raise ExportError(f"dự án chưa có {'bản có giọng' if audio == 'mix' else 'giọng'}")
    role, total = audio, 0
    while role != "backing":  # the chain of checks back to the backing (the guide voice is checked against the mix)
        sync = (p.get("sync") or {}).get(role) or {}
        c = sync.get("check") or {}
        rec = p["assets"].get(role) or {}
        name = {"mix": "bản có giọng", "vocal_guide": "giọng"}.get(role, role)
        if not c or sync.get("against") not in ("backing", "mix") or sync.get("against") == role:
            raise ExportError(f"{name} chưa được kiểm khớp nhạc đệm: kiểm đồng bộ trước")
        if c.get("other_sha256") != rec.get("sha256"):
            raise ExportError(f"{name} đã đổi tệp sau lần kiểm đồng bộ: kiểm lại")
        if not c.get("ok"):
            raise ExportError(f"{name} không khớp nhạc đệm này ({c.get('message')}): xem thử bằng nhạc đệm, "
                              "hoặc xuất lại bản có giọng theo đúng nhạc đệm")
        total += int(sync.get("offset_ms") or 0)
        role = sync["against"]
    if abs(total) > 2:
        raise ExportError(f"tiếng có giọng lệch nhạc đệm {total} ms: chưa xem thử có giọng được")
    return f


def warning_spots(p: dict, template: dict, k: int = 3) -> list[dict]:
    """The k stretches most worth a listener's ear (official checks), each as a 12-20 s preview window"""
    lay = derive(p, template)
    spots = []
    for g in riskiest(check(p, official=True, template=template, layout=lay), k=k):
        a = max(0, g["start_ms"] - 3000)
        b = min(p["duration_ms"], max(g["end_ms"] + 4000, a + 12000), a + 20000)
        spots.append({**g, "from_ms": a, "to_ms": b})
    return spots


def preview(project_dir: Path, start_ms: int, end_ms: int, *, job_id: str | None = None, template_name: str | None = None,
            fonts_dir: Path | None = None, on_progress=None, should_stop=None, out_dir: Path | None = None,
            audio: str = "backing", project: dict | None = None, tag: str = "") -> dict:
    """A 10-20 s clip with the same ASS compiler, fonts and filters as the final file (lines not timed yet are left out),
    labelled with the revision it shows. audio "mix" (or "vocal_guide"): the same picture with the voice, for a listener.
    project/tag: another state of the same project (an aligner's result for a comparison clip), named and labelled."""
    project_dir = Path(project_dir).resolve()
    p = project if project is not None else model.load(project_dir / "project.json")
    template = load_template(template_name or p.get("template") or "moon-v1", template_dirs(project_dir))
    start_ms = max(0, int(start_ms))
    end_ms = min(int(end_ms), p["duration_ms"])
    if end_ms - start_ms < 1000:
        raise ExportError("đoạn xem thử quá ngắn")
    job_id = job_id or time.strftime("%Y%m%d-%H%M%S")
    out_dir = Path(out_dir or project_dir / "xem-thu").resolve()
    work = out_dir / f".tmp-{job_id}"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    try:
        try:
            backing = preview_audio(p, project_dir, audio)
            bg = verify(p, "background", project_dir)
            logo = verify(p, "logo", project_dir)
        except AssetError as e:
            raise ExportError(str(e)) from None
        kind = {"backing": "", "mix": "_co-giong", "vocal_guide": "_giong"}[audio]
        safe_tag = "".join(c if c.isalnum() or c in "-+" else "-" for c in tag)[:24]
        name = f"xem-thu_r{p['revision']}_{start_ms // 1000:04d}-{end_ms // 1000:04d}_{template['id']}{kind}" \
               f"{'_' + safe_tag if safe_tag else ''}_{job_id}.mp4"
        label = f"XEM THỬ{' ' + AUDIO_NAMES[audio] if AUDIO_NAMES[audio] else ''} · bản {p['revision']} · " \
                f"căn {p.get('timing_revision')} · {template['id']}{' · ' + safe_tag if safe_tag else ''}"
        res = render_karaoke(p, Inputs(backing, bg, logo), work / name, work, template, fonts_dir=fonts_dir,
                             clip=(start_ms, end_ms), label=label, crf=20, on_progress=on_progress, should_stop=should_stop,
                             skip_untimed=True)
        checks = verify_mp4(work / name, end_ms - start_ms, audio_ref=backing, ref_start_ms=start_ms)
        os.replace(work / name, out_dir / name)
        return {"file": str(out_dir / name), "name": name, "revision": p["revision"], "audio": audio,
                "timing_revision": p.get("timing_revision"), "start_ms": start_ms, "end_ms": end_ms, "checks": checks,
                "seconds": res.seconds, "missing_glyphs": res.missing_glyphs}
    finally:
        remove(work)
