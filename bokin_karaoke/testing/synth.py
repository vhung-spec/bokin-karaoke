"""A made-up test song (original words, synthetic sound) with a known answer for every syllable.

Nothing here comes from a real recording: the backing is drums, bass and pads drawn from numbers, the "voice" is a
harmonic tone per syllable placed exactly at the answer's times. It exists to test the pipeline (import, layout, ASS,
video, sync checks) on a whole 5-7 minute song; it says nothing about how good alignment is on a real singer.

Files written (folder):
  dem.wav             backing, 48 kHz stereo 16-bit, marker tone 2900 Hz at 0.5-1.5 s
  giong.wav           the guide voice alone (same clock)
  co-giong.wav        backing + voice (the approved "heard" mix), marker 4100 Hz at 0.5-1.5 s
  co-giong-cu.wav     an older mix: same voice, marker 3300 Hz (the wrong version for T09)
  giong-lan-khac.wav  same length, another take: each line moved by up to +-180 ms (T05)
  dem-chen-dao.wav    the backing with 4 s more interlude after `splice_at_ms` (T04)
  loi.txt             lyrics (labels, a chorus repeated by [Lặp lại: Điệp khúc])
  moc-chuan.json      the answer, a project file (every syllable's start/end)
  suno-words.json     Suno-like word times made from the answer with typical faults (jitter, merged words, an
                      extra "ơi", a word missing, a word without its tone mark, held notes ended early)
  phach.json          beats, BOKIN timeline form ({"beats": [s]})
  bai-thu.json        what was made: tempo, sections, the splice point, the faults put in
"""
from __future__ import annotations

import json
import math
import wave
from pathlib import Path

import numpy as np

from ..core.model import SCHEMA, lines_from_lyrics, new_project
from ..core.text import parse_lyrics

RATE = 48000
BPM = 66.0
BEAT_MS = 60000.0 / BPM
BAR_MS = 4 * BEAT_MS

# Original words written for this test (not from any song)
LYRICS = """[Phiên khúc 1]
Chiều nay mưa xuống bến xưa
Con thuyền nhỏ đợi người đưa qua sông
Hàng cau đứng lặng bên đồng
Nghe trong gió thoảng tiếng lòng ai mong
Mẹ ngồi vá áo bên song
Ngọn đèn leo lét chờ con trở về
Có hôm gối mỏi chân quỵ bên đường
Bao năm xa cách lời thề còn đây

[Điệp khúc]
ƯỚC gì mưa tạnh chiều nay
Cho tôi về lại bờ đê ngày nào
Biển xa sóng vỗ dạt dào
Lòng người vẫn nhớ câu chào năm xưa

[Phiên khúc 2]
Mùa sang lá rụng sân chùa
Tiếng chuông khuya vọng qua mùa trăng thanh
Người đi xa ngái muôn trùng biển khơi vẫn mang theo bóng hình
Thuở nào hai đứa chung tình
Đêm nay ngồi đếm sao rơi một mình
Câu hò ru mãi lênh đênh
Thương ai thương cả gập ghềnh đường xa
Nguyện lòng giữ trọn câu ca

[Lặp lại: Điệp khúc]

[Lặp lại: Điệp khúc]
"""

# A second song, also written for this test: shorter, one chorus repeated once
LYRICS_2 = """[Phiên khúc 1]
Đêm về trên phố nhỏ
Gió lạnh qua hàng me
Người đi không hẹn trước
Để lại tiếng ve hè
Đèn khuya soi bóng đổ
Ai còn đứng đợi ai

[Điệp khúc]
Thôi người ơi đừng khóc
Mùa mưa rồi sẽ qua
Ngày mai trời lại nắng
Ta về chung mái nhà

[Phiên khúc 2]
Chiều nghiêng trên bến vắng
Con nước lặng lờ trôi
Lời ru xưa còn đó
Mà người đã xa xôi
Thuyền ai neo cuối bãi
Chờ trăng lên đầu non

[Lặp lại: Điệp khúc]
"""

VARIANTS = {1: ("Bài thử tổng hợp", "bai-thu-tong-hop", LYRICS), 2: ("Bài thử tổng hợp 2", "bai-thu-tong-hop-2", LYRICS_2)}

# A minor, a gentle line per verse (semitones from A3)
SCALE = [0, 2, 3, 5, 7, 8, 10, 12, 14, 15]


def _write_wav(path: Path, x: np.ndarray) -> None:
    """float stereo (n, 2) in -1..1 to 16-bit PCM"""
    y = np.clip(x, -1.0, 1.0)
    pcm = (y * 32767.0).round().astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(pcm.tobytes())


def _env(n: int, attack: int, release: int) -> np.ndarray:
    e = np.ones(n, np.float32)
    a = min(attack, n // 2)
    r = min(release, n - a)
    if a:
        e[:a] = np.linspace(0, 1, a, endpoint=False)
    if r:
        e[n - r:] = np.linspace(1, 0, r)
    return e


def _tone(f0: float, n: int, rng: np.random.Generator, vowel: int, vibrato: bool) -> np.ndarray:
    t = np.arange(n) / RATE
    vib = (0.012 * np.sin(2 * math.pi * 5.4 * t) * np.clip(t / 0.35, 0, 1)) if vibrato else 0.0
    phase = 2 * math.pi * np.cumsum(f0 * (1 + vib)) / RATE
    formants = [(800, 1200), (500, 900), (450, 1900), (300, 2300), (350, 700)][vowel % 5]
    y = np.zeros(n, np.float32)
    for h in range(1, 11):
        fh = f0 * h
        w = sum(math.exp(-((fh - f) / 180.0) ** 2) for f in formants) + 0.25 / h
        y += (w * np.sin(h * phase)).astype(np.float32)
    y /= np.max(np.abs(y)) + 1e-9
    burst = min(n, int(0.018 * RATE))
    y[:burst] += rng.normal(0, 0.35, burst).astype(np.float32) * np.linspace(1, 0, burst, dtype=np.float32)
    return y


def plan_times(lines: list[dict], seed: int = 7, intro_bars: int = 8) -> tuple[list[dict], dict]:
    """Every syllable's (start, end) in ms on the backing's clock, and where sections and gaps fall.
    Each line takes two bars. Some lines come in 200 ms before the bar, some rest 460 ms in the middle, the last
    syllable of a section holds 3.3 s."""
    rng = np.random.default_rng(seed)
    info = {"intro_bars": intro_bars, "sections": [], "early": [], "rests": [], "held_3300": []}
    bar = intro_bars
    prev_section = None
    out = []
    for i, line in enumerate(lines):
        sec = line.get("section_id")
        if sec != prev_section and prev_section is not None:
            bar += 4 if (len(info["sections"]) % 2) else 2  # an interlude between sections
        if sec != prev_section:
            info["sections"].append({"name": sec, "start_ms": round(bar * BAR_MS)})
        prev_section = sec
        start = bar * BAR_MS + BEAT_MS * 0.5
        early = i % 5 == 2
        if early:
            start -= 200
            info["early"].append(line["id"])
        n = len(line["tokens"])
        last_of_section = i + 1 == len(lines) or lines[i + 1].get("section_id") != sec
        held = 3300.0 if last_of_section else float(rng.choice([1500, 1800, 2200]))
        if last_of_section:
            info["held_3300"].append(line["tokens"][-1]["id"])
        rest_at = n // 2 if (i % 4 == 1 and n >= 6) else None
        if rest_at is not None:
            info["rests"].append(line["tokens"][rest_at]["id"])
        room = 2 * BAR_MS - BEAT_MS * 0.5 - 450 - held - (460 if rest_at is not None else 0)
        steps = rng.choice([0.5, 0.5, 0.75, 1.0], size=n - 1) * BEAT_MS
        steps *= min(1.0, room / max(1.0, steps.sum()))
        t = start
        toks = []
        for k, tok in enumerate(line["tokens"]):
            if k == rest_at:
                t += 460
            if k < n - 1:
                dur = steps[k]
                a, b = t, t + dur - rng.integers(30, 90)  # a short breath between syllables
                t += dur
            else:
                a, b = t, t + held
            toks.append({"id": tok["id"], "text": tok["text"], "start_ms": int(round(a)), "end_ms": int(round(b))})
        out.append({"id": line["id"], "tokens": toks})
        bar += 2
    info["end_bar"] = bar + 10
    return out, info


def _backing(total_ms: int, rng: np.random.Generator, chords_per_bar: list[int]) -> np.ndarray:
    n = int(total_ms * RATE / 1000)
    x = np.zeros((n, 2), np.float32)
    beat_n = BEAT_MS * RATE / 1000
    roots = {0: 45, 1: 50, 2: 52, 3: 48}  # A2, D3, E3, C3 (midi)
    bars = int(total_ms / BAR_MS) + 1
    kick = np.sin(2 * math.pi * np.cumsum(np.linspace(110, 45, int(0.18 * RATE))) / RATE) * _env(int(0.18 * RATE), 40, 6000)
    for b in range(bars):
        chord = chords_per_bar[b % len(chords_per_bar)]
        root = roots[chord]
        b0 = int(b * 4 * beat_n)
        # bolero feel: kick on 1, and of 2, 3; shaker on eighths
        for pos in (0.0, 1.5, 2.0):
            i0 = b0 + int(pos * beat_n)
            seg = kick[: max(0, min(len(kick), n - i0))]
            x[i0:i0 + len(seg)] += 0.45 * seg[:, None]
        for e in range(8):
            i0 = b0 + int(e * beat_n / 2)
            m = int(0.05 * RATE)
            if i0 + m <= n:
                s = rng.normal(0, 1, m).astype(np.float32)
                s = np.diff(np.concatenate([[0], s])).astype(np.float32) * _env(m, 20, m - 20)
                x[i0:i0 + m, 0] += 0.05 * s
                x[i0:i0 + m, 1] += 0.035 * s
        # bass: root on 1 and 3
        for pos in (0, 2):
            i0 = b0 + int(pos * beat_n)
            m = min(int(1.8 * beat_n), n - i0)
            if m <= 0:
                continue
            f = 440 * 2 ** ((root - 12 - 69) / 12)
            t = np.arange(m) / RATE
            s = (np.sin(2 * math.pi * f * t) + 0.3 * np.sin(4 * math.pi * f * t)) * _env(m, 200, 3000)
            x[i0:i0 + m] += 0.22 * s[:, None].astype(np.float32)
        # pad: the chord held through the bar, a little wider
        m = min(int(4 * beat_n), n - b0)
        if m > 0:
            t = np.arange(m) / RATE
            third = 3 if chord in (0, 1) else 4
            pad = np.zeros(m, np.float32)
            for semi in (0, third, 7, 12):
                f = 440 * 2 ** ((root + semi - 69) / 12)
                pad += np.sin(2 * math.pi * f * t + rng.uniform(0, 6)).astype(np.float32)
            pad *= _env(m, 2400, 4000) * 0.035
            x[b0:b0 + m, 0] += pad
            x[b0:b0 + m, 1] += np.roll(pad, 240)
    return x


def _marker(x: np.ndarray, freq: float, level: float = 0.02) -> None:
    """A faint steady tone at 0.5-1.5 s: which file a sound came from shows in its spectrum"""
    a, b = int(0.5 * RATE), int(1.5 * RATE)
    t = np.arange(b - a) / RATE
    x[a:b] += (level * np.sin(2 * math.pi * freq * t) * _env(b - a, 480, 480))[:, None].astype(np.float32)


def spoken_syllables(timed: list[dict]) -> dict[str, np.ndarray]:
    """Each syllable said by espeak-ng (Vietnamese voice; a test tool, not shipped), trimmed of silence, cut to its
    slot; the token's end becomes where the speech really stops. Speech, not singing: a test for aligners that need
    words to hear, still not evidence about a real singer."""
    import shutil
    import subprocess
    import tempfile
    exe = shutil.which("espeak-ng")
    if not exe:
        raise RuntimeError("cần espeak-ng (giọng vi) để làm bài thử có lời nói")
    cache: dict[str, np.ndarray] = {}
    out: dict[str, np.ndarray] = {}
    with tempfile.TemporaryDirectory() as d:
        for line in timed:
            for tok in line["tokens"]:
                text = tok["text"]
                if text not in cache:
                    f = Path(d) / "s.wav"
                    subprocess.run([exe, "-v", "vi", "-s", "150", "-w", str(f), text], check=True, capture_output=True)
                    with wave.open(str(f), "rb") as w:
                        sr = w.getframerate()
                        x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768
                    loud = np.flatnonzero(np.abs(x) > 0.02)
                    x = x[loud[0]: loud[-1] + 1] if len(loud) else x[:0]
                    t_new = np.arange(int(len(x) * RATE / sr)) * sr / RATE
                    cache[text] = np.interp(t_new, np.arange(len(x)), x).astype(np.float32)
                y = cache[text]
                slot = int((tok["end_ms"] - tok["start_ms"]) * RATE / 1000)
                y = y[:slot].copy()
                fade = min(len(y), int(0.01 * RATE))
                if fade:
                    y[-fade:] *= np.linspace(1, 0, fade, dtype=np.float32)
                tok["end_ms"] = tok["start_ms"] + max(40, int(len(y) * 1000 / RATE))
                out[tok["id"]] = y / max(1e-6, float(np.max(np.abs(y)))) * 0.6
    return out


def _voice(total_ms: int, timed: list[dict], rng: np.random.Generator, shift: dict[str, int] | None = None,
           spoken: dict[str, np.ndarray] | None = None) -> np.ndarray:
    n = int(total_ms * RATE / 1000)
    v = np.zeros(n, np.float32)
    for li, line in enumerate(timed):
        d = (shift or {}).get(line["id"], 0)
        base = 57 + (li % 3)  # A3..B3
        for k, tok in enumerate(line["tokens"]):
            a = int((tok["start_ms"] + d) * RATE / 1000)
            b = int((tok["end_ms"] + d) * RATE / 1000)
            if a < 0 or b <= a or b > n:
                continue
            if spoken is not None:
                y = spoken[tok["id"]][: n - a]
                v[a: a + len(y)] += y
                continue
            semi = SCALE[(k * 3 + li) % len(SCALE)]
            f0 = 440 * 2 ** ((base + semi - 69) / 12)
            s = _tone(f0, b - a, rng, k + li, (b - a) > 0.6 * RATE)
            v[a:b] += 0.30 * s * _env(b - a, int(0.025 * RATE), int(0.05 * RATE))
    return v


def _suno_words(timed: list[dict], lines: list[dict], rng: np.random.Generator) -> tuple[list[dict], list[str]]:
    """Suno-like words from the answer, with the faults its output really has"""
    faults = []
    out = []
    flat = [(li, k, tok) for li, line in enumerate(timed) for k, tok in enumerate(line["tokens"])]
    sec_of = {line["id"]: line.get("section_id") for line in lines}
    prev_sec = None
    skip = set()
    from ..core.text import bare
    # all inside the first verse, so a short cut of the song has every kind of fault
    merged_at = 12    # this token and the next become one word
    extra_after = 27  # an "ơi" that is not in the lyrics
    missing = next((i for i in range(34, len(flat))  # a word Suno left out (inside a line)
                    if 0 < flat[i][1] < len(timed[flat[i][0]]["tokens"]) - 1), None)
    no_mark = next((i for i in range(18, len(flat)) if bare(flat[i][2]["text"]) != flat[i][2]["text"].lower()
                    and i not in (merged_at, merged_at + 1, missing)), None)  # a word without its tone marks
    for i, (li, k, tok) in enumerate(flat):
        if i in skip:
            continue
        a = tok["start_ms"] + 35 + rng.normal(0, 22)
        b = tok["end_ms"] + rng.normal(0, 30)
        if tok["end_ms"] - tok["start_ms"] > 1400:
            b = tok["start_ms"] + (tok["end_ms"] - tok["start_ms"]) * rng.uniform(0.45, 0.7)
        word = tok["text"]
        if i == merged_at and k + 1 < len(timed[li]["tokens"]):
            nxt = timed[li]["tokens"][k + 1]
            word = f"{tok['text']} {nxt['text']}"
            b = nxt["end_ms"] + rng.normal(0, 30)
            skip.add(i + 1)
            faults.append(f"gộp '{word}' thành một chữ")
        if i == missing:
            faults.append(f"thiếu chữ '{tok['text']}' ({tok['id']})")
            continue
        if i == no_mark:
            word = bare(word)
            faults.append(f"chữ không dấu '{word}' thay cho '{tok['text']}'")
        prefix = ""
        sec = sec_of[timed[li]["id"]]
        if k == 0 and sec != prev_sec:
            prefix = "[Chorus]\n" if k == 0 and timed[li].get("chorus") else "[Verse]\n"
            prev_sec = sec
        last = k == len(timed[li]["tokens"]) - 1 or (i in (merged_at,) and k + 2 == len(timed[li]["tokens"]))
        out.append({"word": prefix + word + ("\n" if last else " "), "start_s": round(max(0.0, a) / 1000, 3),
                    "end_s": round(max(a + 40, b) / 1000, 3), "success": True, "p_align": 0.9})
        if i == extra_after:
            out.append({"word": "ơi ", "start_s": round((tok["end_ms"] + 60) / 1000, 3),
                        "end_s": round((tok["end_ms"] + 300) / 1000, 3), "success": True, "p_align": 0.5})
            faults.append(f"thêm chữ 'ơi' sau '{tok['text']}' ({tok['id']})")
    return out, faults


def make(folder: Path, seconds: int | None = None, seed: int = 7, variant: int = 1, spoken: bool = False,
         lyrics: str | None = None, title: str | None = None, intro_bars: int = 8, lean: bool = False) -> dict:
    """Write the test song. seconds: keep only the lines that end before this (a short version for quick tests).
    variant 2: another song (other words, shorter). spoken: the voice says each syllable (espeak-ng) instead of a
    tone, for trying aligners that listen for words. lyrics, title: other words (made up for a test). lean: only the
    backing, the voiced mix, the voice, the words and the answer (not the older mix, the other take, the longer backing)."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(seed)
    title0, project_id, song_lyrics = VARIANTS[variant]
    if lyrics is not None:
        song_lyrics, project_id = lyrics, f"{project_id}-{seed}"
    title = title or title0
    parsed = parse_lyrics(song_lyrics)
    p = new_project(title, project_id=project_id, key_label="La thứ")
    p["lyrics_raw"] = song_lyrics
    p["lines"], p["sections"] = lines_from_lyrics(parsed)
    chorus = {sec["id"] for sec in p["sections"] if "Điệp" in sec["label"]}
    timed, info = plan_times(p["lines"], seed, intro_bars)
    for t, line in zip(timed, p["lines"]):
        t["chorus"] = line.get("section_id") in chorus
    if seconds:
        keep = [t for t in timed if t["tokens"][-1]["end_ms"] + 2500 <= seconds * 1000]
        timed = keep
        p["lines"] = p["lines"][: len(keep)]
        total_ms = seconds * 1000
    else:
        total_ms = int(round(info["end_bar"] * BAR_MS))
    chords = [0, 0, 1, 1, 2, 2, 0, 0, 3, 3, 1, 2, 0, 0, 2, 0]
    backing = _backing(total_ms, rng, chords)
    said = spoken_syllables(timed) if spoken else None
    voice = _voice(total_ms, timed, np.random.default_rng(seed + 1), spoken=said)
    mix = backing + 0.9 * voice[:, None]
    old_mix = mix.copy()
    _marker(backing, 2900.0)
    _marker(mix, 2900.0)
    _marker(mix, 4100.0)
    _marker(old_mix, 2900.0)
    _marker(old_mix, 3300.0)
    peak = max(np.max(np.abs(mix)), np.max(np.abs(backing)), 1e-9)
    g = 0.89 / peak
    _write_wav(folder / "dem.wav", backing * g)
    _write_wav(folder / "co-giong.wav", mix * g)
    if not lean:
        _write_wav(folder / "co-giong-cu.wav", old_mix * g)
    _write_wav(folder / "giong.wav", np.repeat(voice[:, None] * 0.9 * g, 2, axis=1))
    # another take: the same words, each line a little early or late
    shift = {t["id"]: int(rng.integers(-180, 181)) for t in timed}
    if not lean:
        other = _voice(total_ms, timed, np.random.default_rng(seed + 2), shift, spoken=said)
        _write_wav(folder / "giong-lan-khac.wav", np.repeat(other[:, None] * 0.9 * g, 2, axis=1))
    # 4 s more interlude after the first section change that falls inside the song
    sec2 = next((s["start_ms"] for s in info["sections"][1:] if s["start_ms"] < total_ms - 6000), None)
    splice_at = None
    if sec2 and not lean:
        splice_at = int(round(sec2 - 2 * BAR_MS))  # inside the gap before section 2, on a bar line
        cut = int(splice_at * RATE / 1000)
        bar_n = int(round(BAR_MS * RATE / 1000))
        ins = backing[cut - bar_n: cut]  # the bar before, played again (a little over 3.6 s)...
        extra = int(4.0 * RATE) - len(ins)
        ins = np.concatenate([ins, backing[cut - extra: cut]]) if extra > 0 else ins[: int(4.0 * RATE)]
        _write_wav(folder / "dem-chen-dao.wav", np.concatenate([backing[:cut], ins, backing[cut:]]) * g)
    lyrics = song_lyrics
    if seconds:  # only the lines kept, under their section labels
        labels = {sec["id"]: sec["label"] for sec in p["sections"]}
        rows, cur = [], None
        for line in p["lines"]:
            if line.get("section_id") != cur:
                cur = line.get("section_id")
                rows += ([""] if rows else []) + [f"[{labels.get(cur, '')}]"]
            rows.append(" ".join(t["text"] for t in line["tokens"]))
        lyrics = "\n".join(rows) + "\n"
        p["lyrics_raw"] = lyrics
    (folder / "loi.txt").write_text(lyrics, encoding="utf-8")
    words, faults = _suno_words(timed, p["lines"], np.random.default_rng(seed + 3))
    (folder / "suno-words.json").write_text(json.dumps({"words": words}, ensure_ascii=False, indent=1), encoding="utf-8")
    beats = [round(i * BEAT_MS / 1000, 4) for i in range(int(total_ms / BEAT_MS))]
    (folder / "phach.json").write_text(json.dumps({"bpm": BPM, "beats": beats}), encoding="utf-8")
    by_id = {t["id"]: t for line in timed for t in line["tokens"]}
    for line in p["lines"]:
        for tok in line["tokens"]:
            ans = by_id[tok["id"]]
            tok.update(start_ms=ans["start_ms"], end_ms=ans["end_ms"], source="manual", locked=True)
    p["duration_ms"] = total_ms
    p["schema"] = SCHEMA
    (folder / "moc-chuan.json").write_text(json.dumps(p, ensure_ascii=False, indent=1), encoding="utf-8")
    meta = {"bpm": BPM, "beat_ms": BEAT_MS, "duration_ms": total_ms, "lines": len(p["lines"]),
            "tokens": sum(len(line["tokens"]) for line in p["lines"]), "sections": info["sections"],
            "early_lines": [x for x in info["early"] if x in {line["id"] for line in p["lines"]}],
            "rests_before": [x for x in info["rests"] if x in by_id], "held_3300": [x for x in info["held_3300"] if x in by_id],
            "splice_at_ms": splice_at, "splice_ms": 4000 if splice_at else 0, "suno_faults": faults,
            "markers_hz": {"dem.wav": 2900, "co-giong.wav": [2900, 4100], "co-giong-cu.wav": [2900, 3300]},
            "take_shift_ms": shift, "seed": seed, "title": title, "project_id": project_id, "variant": variant,
            "voice": "espeak-ng (nói)" if spoken else "âm tổng hợp"}
    (folder / "bai-thu.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    return meta


def tone_levels(path: Path, freqs: list[float], start_s: float = 0.6, end_s: float = 1.4) -> dict[float, float]:
    """dB of each frequency (vs. the strongest bin) in a stretch of a sound or video file, after decoding with FFmpeg:
    shows which marked source ended up in an encoded file"""
    from ..media.probe import decode
    x = decode(Path(path), rate=RATE, start_ms=start_s * 1000, dur_ms=(end_s - start_s) * 1000)
    spec = np.abs(np.fft.rfft(x * np.hanning(len(x))))
    hz = np.fft.rfftfreq(len(x), 1 / RATE)
    top = float(spec.max()) + 1e-12
    out = {}
    for f in freqs:
        band = (hz > f - 15) & (hz < f + 15)
        out[f] = round(20 * math.log10(float(spec[band].max()) / top + 1e-12), 1)
    return out


def make_release(song: Path, store: Path, *, master_only: bool = False, with_words: bool = True,
                 release_id: str = "R001") -> Path:
    """A BOKIN approved release (bản duyệt) made from a test song folder, in the form `bokin_release` reads:
    <store>/<project_id>/<release_id>/manifest.json, manifest.sha256, files/... master_only: only the voiced master
    (what the real test song has today), so the backing has to come from elsewhere."""
    import hashlib
    import shutil
    song = Path(song)
    meta = json.loads((song / "bai-thu.json").read_text(encoding="utf-8"))
    folder = Path(store) / meta.get("project_id", "bai-thu-tong-hop") / release_id
    files = folder / "files"
    stem = meta.get("project_id", "bai-thu-tong-hop")
    plan = [(f"masters/{stem} - CO-GIONG.wav", "co-giong.wav", "master", True)]
    if not master_only:
        plan += [(f"masters/{stem} - DEM.wav", "dem.wav", "master", False),
                 ("stems/giong-SUNO-AI.wav", "giong.wav", "stem", True),
                 ("analysis/timeline.json", "phach.json", "timeline", False),
                 ("lyrics/loi.txt", "loi.txt", "lyrics", False)]
        if with_words:
            plan.append(("analysis/suno-words.json", "suno-words.json", "timing", True))
    assets = []
    for rel, src, kind, ai in plan:
        dst = files / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(song / src, dst)
        h = hashlib.sha256(dst.read_bytes()).hexdigest()
        assets.append({"path": rel, "kind": kind, "bytes": dst.stat().st_size, "sha256": h, "ai_voice": ai,
                       "rights": "bài thử tự làm"})
    manifest = {"schema_version": 1, "project_id": stem, "release_id": release_id, "state": "approved",
                "title": meta.get("title", "Bài thử tổng hợp"), "created_at": "2026-12-19T00:00:00+0700",
                "approval": {"by": "người thử", "at": "2026-12-19T00:00:00+0700"},
                "duration_ms": meta["duration_ms"], "exceptions": [], "rights": {"note": "bài thử tự làm"},
                "assets": assets}
    body = json.dumps(manifest, ensure_ascii=False, indent=1).encode("utf-8")
    (folder / "manifest.json").write_bytes(body)
    (folder / "manifest.sha256").write_text(hashlib.sha256(body).hexdigest() + "  manifest.json\n")
    return folder
