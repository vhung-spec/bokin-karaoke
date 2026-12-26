"""The lyrics alone on a transparent background: a QuickTime ProRes 4444 clip to lay over any picture in an editing program.

The clip holds exactly what karaoke.mp4 has over its background (the same lyrics.ass, the logo), the same length and frame
count, no sound. The alpha is straight (not premultiplied).

How the transparency is made: the text is drawn twice, over black and over white, and compared. Where the two pictures
agree the text is solid, where they differ the background shows: alpha = 255 - (white - black), colour = black / alpha.
FFmpeg's own ass=alpha=1 squares the alpha of half-transparent parts (soft shadows come out too weak). The text is drawn
on 4:4:4 YUV, as karaoke.mp4 draws on YUV: on an RGB picture a recent FFmpeg draws dimmed colours (white 235). The colour is
divided by a table (lut2), not by the unpremultiply filter, which does nothing in a recent FFmpeg on such a picture.
"""

from __future__ import annotations

import json
import shutil
import time
from pathlib import Path

from ..media.probe import ffmpeg_info, run, tool
from .video import FPS, H, RenderError, Result, W, run_ffmpeg

NAME = "chu_trong_suot.mov"
BYTES_PER_S = 9_000_000  # room asked for before starting (measured: 4.5 MB/s over a song, 8 where lyrics fill both rows)
_DIVIDE = r"if(y\,min(255\,round(x*255/y))\,0)"


def room_needed(duration_ms: int) -> int:
    return int(duration_ms / 1000 * BYTES_PER_S)


def check_room(folder: Path, duration_ms: int) -> None:
    free, need = shutil.disk_usage(folder).free, room_needed(duration_ms)
    if free < need:
        raise RenderError(f"ổ đĩa còn {free / 1e9:.1f} GB, bản chữ nền trong suốt cần khoảng {need / 1e9:.1f} GB: "
                          "dọn bớt hoặc chọn thư mục ra ở ổ khác")


def overlay_chain(logo: bool, logo_cfg: dict | None) -> str:
    """The filter graph: the same text (and logo) over black and over white, alpha and colour worked out from the two"""
    draw = ("ass=filename=lyrics.ass:fontsdir=fonts:shaping=complex,"
            "scale=in_color_matrix=bt709:in_range=tv:out_range=pc:flags=accurate_rnd+full_chroma_int,format=gbrp")
    g = []
    if logo:
        cfg = logo_cfg or {"x": 0.05, "y": 0.05, "height": 90}
        g.append(f"[0:v]scale=-2:{int(cfg.get('height', 90))},format=rgba,split[lg0][lg1]")
        at = f"x={int(W * cfg.get('x', 0.05))}:y={int(H * cfg.get('y', 0.05))}:format=auto"
    for i, bg in enumerate(("black", "white")):
        g.append(f"color=c={bg}:s={W}x{H}:r={FPS},format=yuv444p,setparams=range=tv:colorspace=bt709[bg{i}]")
        last = f"bg{i}"
        if logo:
            g.append(f"[{last}][lg{i}]overlay={at},format=yuv444p[bl{i}]")
            last = f"bl{i}"
        g.append(f"[{last}]{draw}[t{i}]")
    g += ["[t0]split[b0][b1]",
          "[t1][b0]blend=all_mode=subtract,negate,split[a0][a1]",
          f"[b1][a0]lut2=c0='{_DIVIDE}':c1='{_DIVIDE}':c2='{_DIVIDE}',format=gbrap[st]",
          "[a1]extractplanes=g[al]",
          ("[st][al]alphamerge,scale=out_color_matrix=bt709:out_range=tv,format=yuva444p10le,"
           "setparams=range=tv:color_primaries=bt709:color_trc=bt709:colorspace=bt709[v]")]
    return ";".join(g)


def render_overlay(duration_ms: int, out_file: Path, job_dir: Path, template: dict, *, logo: Path | None = None,
                   on_progress=None, should_stop=None) -> Result:
    """The clip, from the lyrics.ass and fonts/ that render_karaoke left in job_dir (so the text is the same to the byte)"""
    if not (job_dir / "lyrics.ass").is_file():
        raise RenderError("chưa có lyrics.ass: dựng karaoke.mp4 trước")
    if not ffmpeg_info()["prores"]:
        raise RenderError("FFmpeg ở máy này không có bộ mã hóa ProRes (prores_ks): cài bản FFmpeg đầy đủ")
    cmd = [tool("ffmpeg"), "-nostdin", "-hide_banner", "-v", "info", "-progress", "pipe:1", "-nostats", "-y"]
    if logo:
        cmd += ["-loop", "1", "-framerate", str(FPS), "-i", str(logo)]
    cmd += ["-filter_complex", overlay_chain(bool(logo), template.get("logo")), "-map", "[v]", "-an",
            "-t", f"{duration_ms / 1000:.3f}", "-r", str(FPS),
            "-c:v", "prores_ks", "-profile:v", "4444", "-qscale:v", "4", "-alpha_bits", "16", "-vendor", "apl0",
            "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", str(out_file)]
    t0 = time.time()
    log = run_ffmpeg(cmd, job_dir, duration_ms, on_progress, should_stop, job_dir / f"{out_file.stem}.ffmpeg.log")
    return Result(out_file, cmd, round(time.time() - t0, 2), log[-4000:])


def _frame(path: Path, n: int, pix_fmt: str):
    """Frame number n of a clip, as an array (height, width, channels)"""
    import numpy as np
    ch = 4 if pix_fmt == "rgba" else 3
    r = run([tool("ffmpeg"), "-nostdin", "-v", "error", "-ss", f"{max(0.0, (n - 0.4) / FPS):.4f}", "-i", str(path),
             "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", pix_fmt, "-"])
    if len(r.stdout) != W * H * ch:
        return None
    return np.frombuffer(r.stdout, np.uint8).reshape(H, W, ch)


def sample_times(p: dict) -> list[int]:
    """Moments in the middle of a syllable's sweep, from the start of the song to its end"""
    timed = [t for line in p["lines"] for t in line["tokens"] if t.get("start_ms") is not None and t.get("end_ms") is not None]
    toks = [t for t in timed if 160 <= t["end_ms"] - t["start_ms"] <= 700] or timed  # 160-700 ms: a frame early or late shows
    if not toks:
        return []
    at = sorted({round((len(toks) - 1) * f) for f in (0.1, 0.3, 0.5, 0.7, 0.9)})
    return [(toks[i]["start_ms"] + toks[i]["end_ms"]) // 2 for i in at]


def verify_overlay(path: Path, expected_ms: int, karaoke: Path, times_ms: list[int]) -> dict:
    """One ProRes 4444 stream with alpha, no sound, the length and frames of karaoke.mp4; a full decode; and at some moments
    of the song: mostly transparent, and its solid pixels the same as karaoke.mp4's, in the same frame and not two frames before or after."""
    import numpy as np
    out = {"file": path.name, "bytes": path.stat().st_size, "problems": []}
    r = run([tool("ffprobe"), "-v", "error", "-of", "json", "-count_packets", "-show_streams", str(path)], text=True,
            encoding="utf-8", errors="replace")
    st = json.loads(r.stdout or "{}").get("streams", []) if r.returncode == 0 else []
    if len(st) != 1 or st[0].get("codec_type") != "video":
        out["problems"].append(f"cần đúng 1 luồng hình, không tiếng; có {[s.get('codec_type') for s in st]}")
        out["ok"] = False
        return out
    v = st[0]
    frames = int(v.get("nb_read_packets") or 0)
    out["video"] = {"codec": v["codec_name"], "tag": v.get("codec_tag_string"), "size": f"{v['width']}x{v['height']}",
                    "pix_fmt": v["pix_fmt"], "fps": v["avg_frame_rate"], "frames": frames,
                    "start_s": float(v.get("start_time", 0)), "duration_s": float(v.get("duration", 0)), "alpha": "straight"}
    if (v["codec_name"], v.get("codec_tag_string"), v["width"], v["height"], v["avg_frame_rate"]) != \
            ("prores", "ap4h", W, H, f"{FPS}/1") or not v["pix_fmt"].startswith("yuva444p"):
        out["problems"].append(f"sai dạng hình {out['video']}")
    want = round(expected_ms / 1000 * FPS)
    if abs(frames - want) > 1:
        out["problems"].append(f"số khung {frames}, cần {want}")
    if abs(out["video"]["start_s"]) > 1 / FPS or abs(out["video"]["duration_s"] - expected_ms / 1000) > 1 / FPS + 0.001:
        out["problems"].append(f"bắt đầu {out['video']['start_s']} s, dài {out['video']['duration_s']} s, cần {expected_ms / 1000:.3f}")
    d = run([tool("ffmpeg"), "-nostdin", "-v", "error", "-xerror", "-i", str(path), "-map", "0", "-f", "null", "-"])
    out["full_decode"] = "ok" if d.returncode == 0 and not d.stderr.strip() else d.stderr.decode(errors="replace")[:500]
    if out["full_decode"] != "ok":
        out["problems"].append("giải mã toàn bộ lỗi")
    out["samples"] = []
    if not times_ms:
        out["problems"].append("bài chưa có tiếng nào đủ đầu và đuôi: không có chỗ để so chữ với karaoke.mp4")
    for ms in times_ms:
        n = min(want - 2, max(1, int(ms * FPS / 1000)))
        a = _frame(path, n, "rgba")
        if a is None:
            out["problems"].append(f"không đọc được khung {n}")
            continue
        clear = float((a[..., 3] == 0).mean())
        solid = a[..., 3] == 255
        for s in (1, 2, 3):  # away from edges: karaoke.mp4 keeps colour at half resolution
            solid = solid & np.roll(solid, s, 0) & np.roll(solid, -s, 0) & np.roll(solid, s, 1) & np.roll(solid, -s, 1)
        diff = {}
        if solid.sum() >= 500:
            rgb = a[..., :3][solid].astype(np.int16)
            for off in (-2, -1, 0, 1, 2):
                k = _frame(karaoke, n + off, "rgb24")
                if k is not None:
                    diff[off] = round(float(np.abs(k[solid].astype(np.int16) - rgb).mean()), 2)
        row = {"at_ms": ms, "frame": n, "clear": round(clear, 4), "solid_px": int(solid.sum()), "diff_by_frame": diff}
        out["samples"].append(row)
        if clear < 0.5:
            out["problems"].append(f"khung {n}: nền không trong ({100 * clear:.0f}% trong suốt)")
        if not diff:
            out["problems"].append(f"khung {n}: không thấy chữ")
        elif diff.get(0, 99) > 10:
            out["problems"].append(f"khung {n}: chữ không trùng karaoke.mp4 {diff}")
    # in time: all the moments together, since at one of them two frames may look the same (the sweep between two letters)
    seen = [s["diff_by_frame"] for s in out["samples"] if len(s["diff_by_frame"]) == 5]
    total = {off: round(sum(d[off] for d in seen), 2) for off in (-2, -1, 0, 1, 2)}
    if seen and min(total.values()) < 0.9 * total[0]:
        best = min(total, key=total.get)
        out["problems"].append(f"chữ không trùng giờ với karaoke.mp4: khớp nhất khi lệch {best} khung {total}")
    out["ok"] = not out["problems"]
    return out
