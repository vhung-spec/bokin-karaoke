"""The voice of a voiced mix that is exactly the backing plus the voice: mix minus backing, sample by sample.

Only when the two files really are that (same rate, channels, length, the same time zero, and the backing put in
unchanged): then wherever the band plays alone the difference is digital silence, and the backing is not left inside
the difference. Anything else (a mastered mix, a ducked band, another take, an offset) is refused with the reason and
nothing is written: this is subtraction, never a guess at a separation. The result is written as 24-bit FLAC, lossless
for 16- and 24-bit sources.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import numpy as np

from .probe import MediaError, probe, tool

WINDOW_S = 0.1
SILENT_DB = -80.0  # what "the difference is silence" means (16-bit rounding is about -98 dBFS)
BAND_DB = -50.0  # a window where the band plays
MIN_SILENT_SHARE = 0.05  # of the windows where the band plays: an intro, an interlude
MIN_SILENT_S = 3.0
MAX_LEAK = 0.05  # backing left in the difference (a ducked or changed band)
CHUNK_S = 10


def _audio(path: Path) -> dict:
    pr = probe(path)
    st = next((s for s in pr["streams"] if s["type"] == "audio"), None)
    if st is None:
        raise MediaError(f"{Path(path).name} không có tiếng")
    return st | {"duration_ms": st.get("duration_ms") or pr["duration_ms"]}


def _reader(path: Path, rate: int, ch: int) -> subprocess.Popen:
    return subprocess.Popen([tool("ffmpeg"), "-nostdin", "-v", "error", "-i", str(path), "-map", "0:a:0", "-ac", str(ch),
                             "-ar", str(rate), "-f", "f32le", "-"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)


def voice_from_mix(mix: Path, backing: Path, out: Path) -> dict:
    """Write out (FLAC) = mix - backing when the mix is the backing plus the voice. Returns {"ok", "why"|..., numbers}."""
    a, b = _audio(mix), _audio(backing)
    if (a["rate"], a["channels"]) != (b["rate"], b["channels"]):
        return {"ok": False, "why": f"khác tần số mẫu hoặc số kênh ({a['rate']}/{a['channels']} và "
                                    f"{b['rate']}/{b['channels']})"}
    if abs((a["duration_ms"] or 0) - (b["duration_ms"] or 0)) > 10:
        return {"ok": False, "why": f"dài khác nhau ({a['duration_ms']} và {b['duration_ms']} ms)"}
    rate, ch = int(a["rate"]), int(a["channels"])
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(f".tmp-{out.name}")
    ra, rb = _reader(mix, rate, ch), _reader(backing, rate, ch)
    wr = subprocess.Popen([tool("ffmpeg"), "-nostdin", "-v", "error", "-y", "-f", "s24le", "-ar", str(rate), "-ac", str(ch),
                           "-i", "-", "-c:a", "flac", "-f", "flac", str(tmp)], stdin=subprocess.PIPE,
                          stderr=subprocess.PIPE)
    win = max(1, round(rate * WINDOW_S))
    step = win * ch * 4
    per = max(1, int(CHUNK_S / WINDOW_S)) * step
    d_rms, b_rms = [], []
    db_sum = bb_sum = 0.0
    clipped = frames = 0
    ok = False
    try:
        while True:
            xa, xb = ra.stdout.read(per), rb.stdout.read(per)
            if not xa and not xb:
                break
            n = min(len(xa), len(xb)) // (ch * 4) * (ch * 4)
            ma = np.frombuffer(xa[:n], np.float32).astype(np.float64).reshape(-1, ch)
            mb = np.frombuffer(xb[:n], np.float32).astype(np.float64).reshape(-1, ch)
            d = ma - mb
            frames += len(d)
            q = np.rint(d * 8388608.0)
            clipped += int(np.count_nonzero(np.abs(q) > 8388607))
            q = np.clip(q, -8388608, 8388607).astype("<i4")
            wr.stdin.write(q.view(np.uint8).reshape(-1, 4)[:, :3].tobytes())
            k = len(d) // win
            if k:
                dw = d[: k * win].reshape(k, -1)
                bw = mb[: k * win].reshape(k, -1)
                dr = np.sqrt((dw ** 2).mean(axis=1))
                d_rms.append(dr)
                b_rms.append(np.sqrt((bw ** 2).mean(axis=1)))
                loud = dr > 10 ** (SILENT_DB / 20)  # where something is left: is it the backing?
                db_sum += float((dw[loud] * bw[loud]).sum())
                bb_sum += float((bw[loud] ** 2).sum())
            if len(xa) < per or len(xb) < per:
                if len(xa) != len(xb):
                    rest = (ra if len(xa) > len(xb) else rb).stdout.read()
                    frames_left = (len(xa) - n if len(xa) > len(xb) else len(xb) - n) + len(rest)
                    if frames_left > rate * ch * 4 * 0.01:
                        return {"ok": False, "why": "hai tệp giải mã ra dài khác nhau"}
                break
        wr.stdin.close()
        if wr.wait() != 0:
            raise MediaError("không ghi được giọng tách: " + wr.stderr.read().decode(errors="replace")[:300])
        dr, br = np.concatenate(d_rms or [np.zeros(0)]), np.concatenate(b_rms or [np.zeros(0)])
        band = br > 10 ** (BAND_DB / 20)
        silent = band & (dr < 10 ** (SILENT_DB / 20))
        share = float(silent.sum() / max(1, band.sum()))
        leak = db_sum / bb_sum if bb_sum else 0.0
        numbers = {"frames": frames, "rate": rate, "channels": ch, "band_windows": int(band.sum()),
                   "silent_windows": int(silent.sum()), "silent_share": round(share, 3), "backing_left": round(leak, 4),
                   "clipped_samples": clipped}
        if silent.sum() * WINDOW_S < MIN_SILENT_S or share < MIN_SILENT_SHARE:
            return {"ok": False, **numbers,
                    "why": f"bản có giọng không phải đúng nhạc đệm cộng giọng: chỗ chỉ có nhạc, hiệu số chỉ im "
                           f"{silent.sum() * WINDOW_S:.1f} s ({share:.0%}) (bản đã master, lệch mẫu, hay lần hát khác?)"}
        if abs(leak) > MAX_LEAK:
            return {"ok": False, **numbers,
                    "why": f"nhạc đệm còn trong hiệu số (hệ số {leak:+.3f}): nhạc trong bản có giọng đã bị nén/đổi"}
        if clipped:
            return {"ok": False, **numbers, "why": f"{clipped} mẫu vượt mức khi trừ"}
        os.replace(tmp, out)
        ok = True
        return {"ok": True, "file": str(out), **numbers}
    finally:
        for p in (ra, rb):
            if p.poll() is None:
                p.kill()
            p.wait()
        if wr.poll() is None:
            wr.kill()
            wr.wait()
        if not ok and tmp.exists():
            tmp.unlink()
