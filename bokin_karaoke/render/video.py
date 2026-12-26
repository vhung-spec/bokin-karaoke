"""MP4 rendering with FFmpeg and libass, and the checks of every file made.

FFmpeg runs in the job's own folder, where lyrics.ass and a fonts/ folder are copied: the filter graph names only those two
fixed ASCII names, so no user path (accents, spaces, quotes, drive letters) is ever put inside a filter string. Every other
path is one item of the argument list. The background never decides the length or the sound: the backing track does, and the
background's own audio is never mapped.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path

from ..core.ass import compile_ass, preview_label_event
from ..core.layout import FONTS, derive
from ..media.probe import MediaError, ffmpeg_info, probe, run, sha256_file, tool
from ..media.sync import compare, windows_for

W, H, FPS = 1920, 1080, 30


class RenderError(RuntimeError):
    pass


class Cancelled(RenderError):
    pass


@dataclass
class Inputs:
    backing: Path
    background: Path | None = None
    logo: Path | None = None
    mix: Path | None = None


@dataclass
class Result:
    path: Path
    command: list[str]
    seconds: float
    log: str
    checks: dict = field(default_factory=dict)
    fonts_used: list[str] = field(default_factory=list)
    missing_glyphs: list[str] = field(default_factory=list)


def copy_fonts(template: dict, dest: Path, fonts_dir: Path | None = None) -> dict[str, str]:
    """The template's font files into dest/fonts; returns their SHA-256"""
    src = Path(fonts_dir or FONTS)
    (dest / "fonts").mkdir(parents=True, exist_ok=True)
    out = {}
    for fname in sorted(set(template.get("fonts", {}).values()) | {template["song"]["font"]}):
        f = src / fname
        if not f.is_file():
            raise RenderError(f"thiếu phông {fname} trong {src}")
        shutil.copyfile(f, dest / "fonts" / fname)
        out[fname] = sha256_file(f)
    return out


def background_args(bg: Path | None, duration_ms: int) -> tuple[list[str], dict]:
    if bg is None:
        return ["-f", "lavfi", "-i", f"color=c=0x0d1622:s={W}x{H}:r={FPS}"], {"kind": "none"}
    info = probe(bg)
    if info["kind"] == "image":
        return ["-loop", "1", "-framerate", str(FPS), "-i", str(bg)], {"kind": "image", "probe": info}
    if not info["has_video"]:
        raise RenderError(f"{bg.name} không có hình")
    return ["-stream_loop", "-1", "-i", str(bg)], {"kind": "video", "probe": info}


def video_chain(fit: str, logo: bool, logo_cfg: dict | None, clip: tuple[int, int] | None) -> str:
    """The filter graph: background to 1920x1080 at 30 fps (its own aspect kept), logo, preview cut, lyrics, yuv420p"""
    if fit == "pad":
        geo = (f"scale={W}:{H}:force_original_aspect_ratio=decrease,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:color=0x0d1622")
    else:
        geo = f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H}"
    g = [f"[0:v]fps={FPS},{geo},setsar=1,format=yuv420p[bg]"]
    last = "bg"
    if logo:
        cfg = logo_cfg or {"x": 0.05, "y": 0.05, "height": 90}
        g.append(f"[2:v]scale=-2:{int(cfg.get('height', 90))},format=rgba[lg]")
        # back to yuv420p before the lyrics: the logo leaves an RGB picture, on which a recent FFmpeg draws them dimmed
        g.append(f"[bg][lg]overlay=x={int(W * cfg.get('x', 0.05))}:y={int(H * cfg.get('y', 0.05))}:format=auto,format=yuv420p[bl]")
        last = "bl"
    if clip:
        a, z = clip
        g.append(f"[{last}]trim=start={a / 1000:.3f}:end={z / 1000:.3f}[cut]")
        last = "cut"
    # ass reads each frame's own time: in a preview the frames keep the song's time until after the lyrics are drawn
    g.append(f"[{last}]ass=filename=lyrics.ass:fontsdir=fonts:shaping=complex,format=yuv420p"
             + (",setpts=PTS-STARTPTS" if clip else "") + "[v]")
    return ";".join(g)


def _progress(proc: subprocess.Popen, total_ms: int, on_progress, should_stop) -> None:
    for raw in proc.stdout:
        line = raw.decode(errors="replace").strip()
        if line.startswith("out_time_us=") or line.startswith("out_time_ms="):
            try:
                us = int(line.split("=", 1)[1])
            except ValueError:
                continue
            if on_progress and total_ms:
                on_progress(min(1.0, us / 1000 / total_ms))
        if should_stop and should_stop():
            proc.terminate()
            try:
                proc.wait(10)
            except subprocess.TimeoutExpired:
                proc.kill()
            raise Cancelled("đã hủy")


def run_ffmpeg(cmd: list[str], cwd: Path, total_ms: int, on_progress=None, should_stop=None, log_path: Path | None = None) -> str:
    import os
    import tempfile
    creation = 0x08000000 if os.name == "nt" else 0
    errf = tempfile.TemporaryFile()
    proc = subprocess.Popen(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=errf, stdin=subprocess.DEVNULL,
                            creationflags=creation)
    try:
        _progress(proc, total_ms, on_progress, should_stop)
        proc.wait()
    except BaseException:
        if proc.poll() is None:
            proc.kill()
        raise
    finally:
        errf.seek(0)
        log = errf.read().decode("utf-8", errors="replace")
        errf.close()
        if log_path:
            log_path.write_text(log, encoding="utf-8")
    if proc.returncode != 0:
        tail = "\n".join(x for x in log.splitlines() if x.strip())[-1200:]
        raise RenderError(f"FFmpeg dừng với mã {proc.returncode}:\n{tail}")
    return log


def glyph_report(log: str) -> tuple[list[str], list[str]]:
    """From libass's messages: the font files chosen, and glyphs it could not find"""
    used = sorted(set(re.findall(r"fontselect: \(([^)]*)\) -> ([^\s,]+)", log)), key=str)
    missing = sorted(set(re.findall(r"Glyph 0x([0-9A-Fa-f]+) not found", log)))
    return [f"{a} -> {b}" for a, b in used], [f"U+{m.upper().zfill(4)} {chr(int(m, 16))!r}" for m in missing]


def render_karaoke(p: dict, inputs: Inputs, out_file: Path, job_dir: Path, template: dict, *, fonts_dir: Path | None = None,
                   clip: tuple[int, int] | None = None, label: str | None = None, crf: int = 18, preset: str = "veryfast",
                   threads: int = 0, on_progress=None, should_stop=None, skip_untimed: bool = False) -> Result:
    """One MP4: background, lyrics, the backing's sound (only). clip=(start_ms, end_ms) renders that stretch with the same
    ASS, fonts and filters as the whole song (a preview)."""
    info = ffmpeg_info()
    if not (info["ass_filter"] and info["libx264"] and info["aac"]):
        raise RenderError(f"FFmpeg ở máy này thiếu ass/libx264/aac: {info}")
    duration = int(p["duration_ms"])
    job_dir.mkdir(parents=True, exist_ok=True)
    layout = derive(p, template, fonts_dir)
    extra = []
    if clip and label:
        extra.append(preview_label_event(label, clip[0], clip[1]))
    ass_text = compile_ass(p, template, layout=layout, fonts_dir=fonts_dir, extra_events=extra, skip_untimed=skip_untimed,
                           script_title=f"BOKIN karaoke · {p.get('title', '')}")
    (job_dir / "lyrics.ass").write_text(ass_text, encoding="utf-8")
    fonts = copy_fonts(template, job_dir, fonts_dir)
    bg_args, bg_info = background_args(inputs.background, duration)
    cmd = [tool("ffmpeg"), "-nostdin", "-hide_banner", "-v", "info", "-progress", "pipe:1", "-nostats", "-y"]
    cmd += bg_args
    a0 = 0
    if clip:
        a0, a1 = clip
        if not (0 <= a0 < a1 <= duration):
            raise RenderError(f"đoạn xem thử {a0}–{a1} ms ngoài bài")
        cmd += ["-ss", f"{a0 / 1000:.3f}", "-t", f"{(a1 - a0) / 1000:.3f}"]
    cmd += ["-i", str(inputs.backing)]
    if inputs.logo:
        cmd += ["-i", str(inputs.logo)]
    fit = p.get("settings", {}).get("background_fit", "crop")
    cmd += ["-filter_complex", video_chain(fit, bool(inputs.logo), template.get("logo"), clip)]
    cmd += ["-map", "[v]", "-map", "1:a:0"]
    total = (clip[1] - clip[0]) if clip else duration
    audio_filters = []
    bp = probe(inputs.backing)
    rate = next((s.get("rate") for s in bp["streams"] if s["type"] == "audio"), 48000)
    if rate != 48000:
        audio_filters.append("aresample=48000" + (":resampler=soxr" if info["soxr"] else ""))
    if audio_filters:
        cmd += ["-af", ",".join(audio_filters)]
    cmd += ["-t", f"{total / 1000:.3f}", "-r", str(FPS),
            "-c:v", "libx264", "-preset", preset, "-crf", str(crf), "-pix_fmt", "yuv420p", "-g", str(FPS * 2),
            "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-threads", str(threads),
            "-c:a", "aac", "-b:a", "256k", "-ar", "48000", "-ac", "2", "-movflags", "+faststart",
            "-metadata", f"comment=BOKIN karaoke rev {p.get('revision')} timing {p.get('timing_revision')}",
            str(out_file)]
    t0 = time.time()
    log = run_ffmpeg(cmd, job_dir, total, on_progress, should_stop, job_dir / f"{out_file.stem}.ffmpeg.log")
    used, missing = glyph_report(log)
    res = Result(out_file, cmd, round(time.time() - t0, 2), log[-4000:], fonts_used=used, missing_glyphs=missing)
    res.checks["background"] = {k: v for k, v in bg_info.items() if k != "probe"}
    res.checks["fonts_sha256"] = fonts
    res.checks["audio_start_in_source_ms"] = a0
    return res


def remux_with_audio(video_mp4: Path, audio: Path, out_file: Path, duration_ms: int, offset_ms: int = 0) -> list[str]:
    """The same pictures with another approved sound (the guide version): the video stream copied, the audio encoded.
    offset_ms: the audio file's clock to the backing's (t_backing = t_audio + offset)."""
    info = ffmpeg_info()
    rate = next((s.get("rate") for s in probe(audio)["streams"] if s["type"] == "audio"), 48000)
    af = []
    if offset_ms > 0:
        af.append(f"adelay={offset_ms}:all=1")
    elif offset_ms < 0:
        af.append(f"atrim=start={-offset_ms / 1000:.3f},asetpts=PTS-STARTPTS")
    if rate != 48000:
        af.append("aresample=48000" + (":resampler=soxr" if info["soxr"] else ""))
    af.append("apad")
    cmd = [tool("ffmpeg"), "-nostdin", "-hide_banner", "-v", "error", "-y", "-i", str(video_mp4), "-i", str(audio),
           "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-af", ",".join(af), "-c:a", "aac", "-b:a", "256k",
           "-ar", "48000", "-ac", "2", "-t", f"{duration_ms / 1000:.3f}", "-movflags", "+faststart", str(out_file)]
    r = run(cmd)
    if r.returncode != 0:
        raise RenderError("FFmpeg không ghép được bản có giọng: " + r.stderr.decode(errors="replace")[-800:])
    return cmd


def verify_mp4(path: Path, expected_ms: int, *, audio_ref: Path | None = None, ref_start_ms: int = 0,
               others: dict[str, Path] | None = None, ref_offset_ms: int = 0) -> dict:
    """Streams, profile, start, length, a full decode, and where the sound sits against the WAV it came from (decoded AAC
    against the source at the start, middle and end; ffprobe alone proves nothing about sync)."""
    r = run([tool("ffprobe"), "-v", "error", "-of", "json", "-count_packets", "-show_streams", "-show_format", str(path)],
            text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        raise RenderError(f"ffprobe không đọc được {path.name}")
    info = json.loads(r.stdout)
    st = info["streams"]
    out = {"file": path.name, "bytes": path.stat().st_size, "problems": []}
    v = [s for s in st if s["codec_type"] == "video"]
    a = [s for s in st if s["codec_type"] == "audio"]
    if len(v) != 1 or len(a) != 1 or len(st) != 2:
        out["problems"].append(f"cần đúng 1 hình và 1 tiếng, có {len(v)} hình, {len(a)} tiếng, {len(st)} luồng")
    tol = 1 / FPS + 0.001
    if v:
        v = v[0]
        prof = (v["codec_name"], v["width"], v["height"], v["pix_fmt"], v["avg_frame_rate"])
        out["video"] = {"codec": prof[0], "size": f"{prof[1]}x{prof[2]}", "pix_fmt": prof[3], "fps": prof[4],
                        "frames": int(v.get("nb_read_packets") or v.get("nb_frames") or 0),
                        "start_s": float(v.get("start_time", 0)), "duration_s": float(v.get("duration", 0))}
        if prof != ("h264", W, H, "yuv420p", f"{FPS}/1"):
            out["problems"].append(f"sai dạng hình {prof}")
        want = round(expected_ms / 1000 * FPS)
        if abs(out["video"]["frames"] - want) > 1:
            out["problems"].append(f"số khung {out['video']['frames']}, cần {want}")
    if a:
        a = a[0]
        out["audio"] = {"codec": a["codec_name"], "profile": a.get("profile"), "rate": int(a["sample_rate"]),
                        "channels": a["channels"], "layout": a.get("channel_layout"),
                        "start_s": float(a.get("start_time", 0)), "duration_s": float(a.get("duration", 0))}
        if (a["codec_name"], int(a["sample_rate"]), a["channels"]) != ("aac", 48000, 2) or a.get("profile") not in ("LC", None):
            out["problems"].append(f"sai dạng tiếng {out['audio']}")
    for s in st:
        if abs(float(s.get("start_time", 0))) > tol:
            out["problems"].append(f"luồng {s['codec_type']} bắt đầu lệch {s.get('start_time')} s")
        if abs(float(s.get("duration", 0)) - expected_ms / 1000) > tol:
            out["problems"].append(f"luồng {s['codec_type']} dài {s.get('duration')} s, cần {expected_ms / 1000:.3f}")
    d = run([tool("ffmpeg"), "-nostdin", "-v", "error", "-xerror", "-i", str(path), "-map", "0", "-f", "null", "-"])
    out["full_decode"] = "ok" if d.returncode == 0 and not d.stderr.strip() else d.stderr.decode(errors="replace")[:500]
    if out["full_decode"] != "ok":
        out["problems"].append("giải mã toàn bộ lỗi")
    if audio_ref is not None:
        wins = [(max(0, w0 + ref_start_ms), d0) for w0, d0 in windows_for(expected_ms, min(10000, expected_ms), 3)]
        sync = _sync_against(audio_ref, path, wins, ref_start_ms, ref_offset_ms)
        out["audio_vs_source"] = sync
        if not sync["ok"]:
            out["problems"].append("tiếng trong MP4 không khớp tệp nguồn: " + sync["message"])
        for name, other in (others or {}).items():
            out[f"audio_vs_{name}"] = _sync_against(other, path, wins, ref_start_ms, 0, strict=False)
    out["ok"] = not out["problems"]
    return out


def _sync_against(src: Path, mp4: Path, wins: list[tuple[int, int]], ref_start_ms: int, offset_ms: int,
                  strict: bool = True) -> dict:
    """The MP4's sound (time 0 = ref_start_ms of the source) against the source file, window by window"""
    import numpy as np
    from ..media.probe import decode
    from ..media.sync import RATE, _xcorr_lag
    rows = []
    for at, dur in wins:
        s = decode(src, rate=RATE, start_ms=max(0, at - offset_ms), dur_ms=dur)
        m = decode(mp4, rate=RATE, start_ms=max(0, at - ref_start_ms - 200), dur_ms=dur + 400)
        if len(s) < RATE // 2 or len(m) < RATE // 2:
            continue
        lag, score = _xcorr_lag(s, m, int(0.4 * RATE))
        pre = min(200, at - ref_start_ms)
        rows.append({"at_ms": at, "lag_ms": round(lag / RATE * 1000 - pre, 3), "score": round(score, 4)})
    lags = [r["lag_ms"] for r in rows]
    ok = bool(rows) and all(abs(x) <= 5 for x in lags) and all(r["score"] >= 0.9 for r in rows)
    msg = (f"lệch {np.median(lags):+.2f} ms, tương quan thấp nhất {min(r['score'] for r in rows):.3f}" if rows
           else "không đo được")
    return {"ok": ok if strict else None, "windows": rows, "message": msg}


def measure_text(p: dict, template: dict, job_dir: Path, fonts_dir: Path | None = None) -> dict[str, dict]:
    """Each timed line drawn alone (same ASS styles, font, scale, place) on a transparent frame; the box of its pixels.
    Overflow out of the safe area and missing diacritics show here, not in a character count."""
    import numpy as np
    layout = derive(p, template, fonts_dir)
    timed = [line for line in p["lines"] if layout.lines[line["id"]].timed]
    if not timed:
        return {}
    job_dir.mkdir(parents=True, exist_ok=True)
    (job_dir / "measure.ass").write_text(compile_ass(p, template, layout=layout, fonts_dir=fonts_dir, measure_mode=True),
                                         encoding="utf-8")
    copy_fonts(template, job_dir, fonts_dir)
    n = len(p["lines"])
    # drawn on pure magenta (no template colour is near it): every pixel that is not magenta is text, outline or shadow
    cmd = [tool("ffmpeg"), "-nostdin", "-v", "error", "-f", "lavfi", "-i", f"color=c=0xFF00FF:s={W}x{H}:r=10:d={n / 10:.1f}",
           "-vf", "format=rgb24,ass=filename=measure.ass:fontsdir=fonts:shaping=complex", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    proc = subprocess.Popen(cmd, cwd=job_dir, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    size = W * H * 3
    out = {}
    safe = template["safe"]
    box = (W * safe["left"], H * safe["top"], W * (1 - safe["right"]), H * (1 - safe["bottom"]))
    for k, line in enumerate(p["lines"]):
        buf = proc.stdout.read(size)
        if len(buf) < size:
            break
        if not layout.lines[line["id"]].timed:
            continue
        a = np.frombuffer(buf, np.uint8).reshape(H, W, 3).astype(np.int16)
        far = np.abs(a[..., 0] - 255) + np.abs(a[..., 1]) + np.abs(a[..., 2] - 255)
        ys, xs = np.nonzero(far > 60)
        if len(xs) == 0:
            out[line["id"]] = {"empty": True, "inside_safe": False}
            continue
        x0, x1, y0, y1 = int(xs.min()), int(xs.max()), int(ys.min()), int(ys.max())
        inside = x0 >= box[0] - 0.5 and x1 <= box[2] + 0.5 and y0 >= box[1] - 0.5 and y1 <= box[3] + 0.5
        out[line["id"]] = {"x0": x0, "x1": x1, "y0": y0, "y1": y1, "width": x1 - x0 + 1, "height": y1 - y0 + 1,
                           "inside_safe": bool(inside), "safe_box": [round(b) for b in box]}
    proc.stdout.close()
    err = proc.stderr.read().decode(errors="replace")
    proc.wait()
    if proc.returncode not in (0, None) and not out:
        raise MediaError("đo chữ lỗi: " + err[-500:])
    return out


def loop_seam(bg: Path) -> dict | None:
    """A looped background video: how different its last frame is from its first (a visible jump at each loop)"""
    import numpy as np
    info = probe(bg)
    if info["kind"] != "video" or not info.get("duration_ms"):
        return None
    def frame(at_s: float, sseof: bool = False):
        cmd = [tool("ffmpeg"), "-nostdin", "-v", "error"]
        cmd += (["-sseof", "-0.2"] if sseof else ["-ss", f"{at_s:.3f}"])
        cmd += ["-i", str(bg), "-frames:v", "1", "-vf", "scale=160:90,format=gray", "-f", "rawvideo", "-"]
        r = run(cmd)
        return np.frombuffer(r.stdout[-160 * 90:], np.uint8).astype(np.float32) if len(r.stdout) >= 160 * 90 else None
    first, last = frame(0.0), frame(0, sseof=True)
    if first is None or last is None:
        return None
    diff = float(np.mean(np.abs(first - last)))
    return {"duration_ms": info["duration_ms"], "mean_abs_diff": round(diff, 2), "jump": diff > 20.0}
