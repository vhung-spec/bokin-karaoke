"""What a media file is: ffprobe (run as an argument list, never through a shell), SHA-256, WAV sample hash, decoding."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import struct
import subprocess
from functools import lru_cache
from pathlib import Path

CHUNK = 4 * 2**20
AUDIO_EXT = {".wav", ".flac", ".mp3", ".m4a", ".aac", ".ogg", ".opus", ".aif", ".aiff"}
VIDEO_EXT = {".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v"}
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}
TEXT_EXT = {".txt"}
TIMING_EXT = {".json", ".lrc", ".ass"}


class MediaError(RuntimeError):
    pass


def tool(name: str) -> str:
    env = os.environ.get(f"BOKIN_{name.upper()}")
    if env and Path(env).is_file():
        return env
    found = shutil.which(name)
    if not found:
        raise MediaError(f"không thấy {name} trên máy (cần FFmpeg có libass, libx264, AAC và ffprobe)")
    return found


def run(cmd: list[str], **kw) -> subprocess.CompletedProcess:
    kw.setdefault("capture_output", True)
    kw.setdefault("check", False)
    creation = 0x08000000 if os.name == "nt" else 0  # CREATE_NO_WINDOW
    return subprocess.run(cmd, creationflags=creation, **kw)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while b := f.read(CHUNK):
            h.update(b)
    return h.hexdigest()


_hash_cache: dict[tuple[str, int, int], str] = {}


def sha256_cached(path: Path) -> str:
    st = Path(path).stat()
    key = (str(Path(path).resolve()), st.st_size, st.st_mtime_ns)
    if key not in _hash_cache:
        _hash_cache[key] = sha256_file(path)
    return _hash_cache[key]


def wav_pcm_sha256(path: Path) -> dict | None:
    """A WAV's format and the SHA-256 of its sample bytes (as the BOKIN release store writes it); None if not a WAV"""
    with open(path, "rb") as f:
        head = f.read(12)
        if len(head) < 12 or head[:4] != b"RIFF" or head[8:12] != b"WAVE":
            return None
        fmt = None
        while True:
            ch = f.read(8)
            if len(ch) < 8:
                return None
            cid, size = ch[:4], struct.unpack("<I", ch[4:])[0]
            if cid == b"fmt ":
                body = f.read(size)
                tag, channels, rate = struct.unpack("<HHI", body[:8])
                bits = struct.unpack("<H", body[14:16])[0]
                if tag == 0xFFFE and len(body) >= 26:
                    tag = struct.unpack("<H", body[24:26])[0]
                fmt = {"format": {1: "pcm", 3: "float"}.get(tag, f"tag-{tag}"), "rate": rate, "channels": channels, "bits": bits}
                if size % 2:
                    f.read(1)
            elif cid == b"data":
                if fmt is None:
                    return None
                h, left = hashlib.sha256(), size
                while left > 0:
                    b = f.read(min(CHUNK, left))
                    if not b:
                        break
                    h.update(b)
                    left -= len(b)
                frame = fmt["channels"] * fmt["bits"] // 8
                return {**fmt, "frames": (size - left) // frame if frame else 0, "sha256": h.hexdigest(), "complete": left == 0}
            else:
                f.seek(size + (size % 2), 1)


def kind_of(path: Path) -> str:
    ext = Path(path).suffix.lower()
    if ext in AUDIO_EXT:
        return "audio"
    if ext in VIDEO_EXT:
        return "video"
    if ext in IMAGE_EXT:
        return "image"
    if ext in TEXT_EXT:
        return "text"
    if ext in TIMING_EXT:
        return "data"
    return "other"


def probe(path: Path) -> dict:
    """Duration (ms), where the first stream starts (ms), and each stream's format"""
    path = Path(path)
    if not path.is_file():
        raise MediaError(f"không thấy tệp {path}")
    r = run([tool("ffprobe"), "-v", "error", "-of", "json", "-show_streams", "-show_format", str(path)], text=True,
            encoding="utf-8", errors="replace")
    if r.returncode != 0:
        raise MediaError(f"ffprobe không đọc được {path.name}: {r.stderr.strip()[:300]}")
    info = json.loads(r.stdout or "{}")
    fmt = info.get("format", {})
    out = {"kind": kind_of(path), "format": fmt.get("format_name"), "streams": []}
    dur = fmt.get("duration")
    out["duration_ms"] = int(round(float(dur) * 1000)) if dur not in (None, "N/A") else None
    st = fmt.get("start_time")
    out["start_ms"] = round(float(st) * 1000, 3) if st not in (None, "N/A") else 0.0
    for s in info.get("streams", []):
        row = {"type": s.get("codec_type"), "codec": s.get("codec_name")}
        if s.get("codec_type") == "audio":
            row.update(rate=int(s.get("sample_rate", 0) or 0), channels=s.get("channels"),
                       bits=s.get("bits_per_raw_sample") or s.get("bits_per_sample"),
                       start_ms=round(float(s.get("start_time", 0) or 0) * 1000, 3))
            if s.get("duration") not in (None, "N/A"):
                row["duration_ms"] = int(round(float(s["duration"]) * 1000))
        elif s.get("codec_type") == "video":
            fr = s.get("avg_frame_rate") or s.get("r_frame_rate") or "0/1"
            num, den = (int(x) for x in fr.split("/")) if "/" in fr else (0, 1)
            row.update(width=s.get("width"), height=s.get("height"), fps=round(num / den, 3) if den else None,
                       pix_fmt=s.get("pix_fmt"), still=out["kind"] == "image",
                       start_ms=round(float(s.get("start_time", 0) or 0) * 1000, 3))
        out["streams"].append(row)
    out["has_audio"] = any(s["type"] == "audio" for s in out["streams"])
    out["has_video"] = any(s["type"] == "video" for s in out["streams"])
    if out["kind"] == "video" and not out["has_video"] and out["has_audio"]:
        out["kind"] = "audio"
    return out


def describe(path: Path, *, with_hash: bool = True) -> dict:
    """An asset record: path, size, SHA-256 (+ PCM SHA-256 for a WAV), probe"""
    path = Path(path)
    rec = {"path": str(path), "name": path.name, "bytes": path.stat().st_size, "kind": kind_of(path)}
    if with_hash:
        rec["sha256"] = sha256_cached(path)
    if rec["kind"] in ("audio", "video", "image"):
        pr = probe(path)
        rec["kind"] = pr["kind"]
        rec["duration_ms"] = pr["duration_ms"]
        rec["start_ms"] = pr["start_ms"]
        rec["streams"] = pr["streams"]
        if path.suffix.lower() == ".wav" and with_hash:
            pcm = wav_pcm_sha256(path)
            if pcm:
                rec["pcm"] = pcm
                if pcm["rate"]:
                    rec["duration_ms_exact"] = round(pcm["frames"] * 1000 / pcm["rate"], 3)
    return rec


def decode(path: Path, *, rate: int = 8000, start_ms: float | None = None, dur_ms: float | None = None,
           stream: str = "0:a:0", channels: int = 1):
    """Audio as float32 numpy (mono by default), decoded by ffmpeg from the file's own time zero"""
    import numpy as np
    cmd = [tool("ffmpeg"), "-nostdin", "-v", "error"]
    if start_ms:
        cmd += ["-ss", f"{start_ms / 1000:.3f}"]
    if dur_ms:
        cmd += ["-t", f"{dur_ms / 1000:.3f}"]
    cmd += ["-i", str(path), "-map", stream, "-ac", str(channels), "-ar", str(rate), "-f", "f32le", "-"]
    r = run(cmd)
    if r.returncode != 0:
        raise MediaError(f"không giải mã được {Path(path).name}: {r.stderr.decode(errors='replace')[:300]}")
    x = np.frombuffer(r.stdout, dtype=np.float32)
    return x.reshape(-1, channels) if channels > 1 else x


@lru_cache(maxsize=1)
def ffmpeg_info() -> dict:
    """The FFmpeg build here: version, filters and encoders this app needs, libass version if it says"""
    ff = tool("ffmpeg")
    ver = run([ff, "-version"], text=True).stdout.splitlines()
    filters = run([ff, "-hide_banner", "-filters"], text=True).stdout
    encoders = run([ff, "-hide_banner", "-encoders"], text=True).stdout
    conf = next((x for x in ver if x.startswith("configuration:")), "")
    return {
        "version": ver[0] if ver else None,
        "ass_filter": " ass " in filters,
        "libx264": " libx264 " in encoders,
        "aac": " aac " in encoders,
        "prores": " prores_ks " in encoders,
        "soxr": "--enable-libsoxr" in conf,
        "libass_enabled": "--enable-libass" in conf,
        "gpl": "--enable-gpl" in conf,
    }
