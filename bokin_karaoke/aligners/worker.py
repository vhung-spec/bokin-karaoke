"""The heavy part, in a process of its own: load one model, align each window, write the result, exit (the memory goes
back before any video is made). Run by run.py as

    python -m bokin_karaoke.aligners.worker job.json result.json

with the thread limits in its environment. Imports only the standard library, numpy and the model's own libraries; a
missing library, a model that fails its hash check, or too little memory ends in a result with an error, and the project
keeps its imported marks for editing by hand.
"""

from __future__ import annotations

import json
import os
import sys
import time
import wave
from pathlib import Path

import numpy as np

RATE = 16000


def peak_rss_mb() -> float | None:
    try:
        if sys.platform == "win32":
            import ctypes
            from ctypes import wintypes

            class PMC(ctypes.Structure):
                _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                            ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                            ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]
            c = PMC()
            c.cb = ctypes.sizeof(PMC)
            k32 = ctypes.windll.kernel32
            k32.GetCurrentProcess.restype = wintypes.HANDLE  # a 64-bit pseudo-handle, not a C int
            k32.K32GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(PMC), wintypes.DWORD]
            if k32.K32GetProcessMemoryInfo(k32.GetCurrentProcess(), ctypes.byref(c), c.cb):
                return round(c.PeakWorkingSetSize / 2 ** 20, 1)
            return None
        import resource
        kb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return round(kb / 1024 / (1024 if sys.platform == "darwin" else 1), 1)
    except Exception:
        return None


def read_wav(path: str) -> np.ndarray:
    with wave.open(path, "rb") as w:
        if w.getnchannels() != 1 or w.getsampwidth() != 2 or w.getframerate() != RATE:
            raise ValueError("cần WAV 16 kHz mono 16-bit")
        return np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768


def _map_words(tokens: list[dict], words: list[dict]) -> dict[str, dict]:
    """A model's words (in its own spelling and grouping) back onto the window's tokens, in order"""
    from ..core.seqalign import align
    out: dict[str, dict] = {}
    pairs = align([t["text"] for t in tokens], [w["word"] for w in words])
    for pr in pairs:
        if pr.ours is None:
            continue
        t = tokens[pr.ours]
        if pr.theirs is None:
            out[t["id"]] = {"id": t["id"], "start_s": None, "reason": "mô hình gộp hoặc bỏ tiếng này"}
        elif pr.kind == "other":
            out[t["id"]] = {"id": t["id"], "start_s": None, "reason": f"mô hình nghe ra '{words[pr.theirs]['word']}'"}
        else:
            w = words[pr.theirs]
            out[t["id"]] = {"id": t["id"], "start_s": w["start"], "end_s": w["end"], "confidence": w.get("p")}
    return out


def run_whisper(job: dict, audio: np.ndarray, man: dict, folder: Path) -> tuple[dict, dict]:
    import stable_whisper  # stable-ts (MIT), on top of openai-whisper (MIT)
    pt = next(iter(man["files"]))
    model = stable_whisper.load_model(str(folder / pt), device="cpu")  # a file path: never downloads
    config = {"language": "vi", "suppress_silence": True}
    results, raw = {}, {"config": config}
    for w in job["windows"]:
        a, b = int(w["audio_from_ms"] * RATE / 1000), int(w["audio_to_ms"] * RATE / 1000)
        seg = np.ascontiguousarray(audio[a:b])
        text = " ".join(t["text"] for t in w["tokens"])
        r = model.align(seg, text, **config)
        words = [{"word": x.word.strip(), "start": float(x.start), "end": float(x.end),
                  "p": round(float(getattr(x, "probability", 0) or 0), 3)}
                 for s in r.segments for x in s.words if x.word.strip()]
        raw[w["key"]] = words
        results[w["key"]] = list(_map_words(w["tokens"], words).values())
    return results, raw


def wav2vec2_emitter(folder: Path, threads: int):
    import torch
    from transformers import Wav2Vec2ForCTC, Wav2Vec2Processor
    torch.set_num_threads(max(1, threads))
    proc = Wav2Vec2Processor.from_pretrained(str(folder), local_files_only=True)
    model = Wav2Vec2ForCTC.from_pretrained(str(folder), local_files_only=True).eval()
    tok = proc.tokenizer
    vocab = {k: v for k, v in tok.get_vocab().items()}
    blank = tok.pad_token_id
    delim = getattr(tok, "word_delimiter_token", "|")

    def emit(seg: np.ndarray) -> np.ndarray:
        with torch.inference_mode():
            x = proc(seg, sampling_rate=RATE, return_tensors="pt").input_values
            logits = model(x).logits[0]
            return torch.log_softmax(logits.double(), dim=-1).numpy()

    return emit, vocab, blank, delim


def ctc_windows(job: dict, audio: np.ndarray, emit, vocab: dict, blank: int, delim: str | None) -> tuple[dict, dict]:
    """CTC starts for each window's tokens; ends from the voice's energy (a CTC peak is shorter than a sung note)"""
    from . import ctc, refine
    results, raw = {}, {"config": {"ends": "năng lượng giọng sau đỉnh CTC"}}
    for w in job["windows"]:
        a, b = int(w["audio_from_ms"] * RATE / 1000), int(w["audio_to_ms"] * RATE / 1000)
        seg = np.ascontiguousarray(audio[a:b])
        toks = w["tokens"]
        logp = emit(seg)
        ids, ranges, unknown = ctc.targets([t["text"] for t in toks], vocab, delim)
        spans = ctc.force_align(logp, ids, blank)
        frame_ms = len(seg) / RATE * 1000 / max(1, logp.shape[0])
        raw[w["key"]] = {"frames": int(logp.shape[0]), "frame_ms": round(frame_ms, 3), "unknown": sorted(set(unknown))}
        if spans is None:
            results[w["key"]] = [{"id": t["id"], "start_s": None, "reason": "lời dài hơn đoạn âm thanh: không căn được"}
                                 for t in toks]
            continue
        syl = ctc.syllable_spans(spans, ranges, logp, ids)
        env = refine.envelope_db(seg, RATE)
        floor = refine.floor_db(env)
        starts = [None if s is None else int(round(s["first_frame"] * frame_ms)) for s in syl]
        out = []
        for i, (t, s) in enumerate(zip(toks, syl)):
            if s is None:
                out.append({"id": t["id"], "start_s": None, "reason": "không có chữ nào mô hình biết"})
                continue
            st = starts[i]
            peak_end = int(round(s["last_frame"] * frame_ms))
            nxt = next((x for x in starts[i + 1:] if x is not None), None)
            limit = (nxt - 40) if nxt is not None else int(len(seg) / RATE * 1000)
            e = refine.find_end(env, st, max(peak_end, st + 60), max(limit, st + 80), floor=floor)
            if e is None and nxt is not None and nxt - peak_end <= 600:
                e = nxt - 40  # sung straight on into the next syllable
            out.append({"id": t["id"], "start_s": st / 1000, "end_s": None if e is None else min(e, limit) / 1000,
                        "confidence": s["confidence"]})
        results[w["key"]] = out
    return results, raw


def main(argv: list[str]) -> int:
    job_file, out_file = argv[0], argv[1]
    t0 = time.monotonic()
    res: dict = {"ok": False, "error": None, "windows": {}, "raw": {}}
    try:
        job = json.loads(Path(job_file).read_text(encoding="utf-8"))
        res["method"] = job.get("method")
        from .registry import verify
        folder = Path(job["model_dir"])
        man = verify(folder)
        res["model"] = {k: man.get(k) for k in ("name", "method", "engine", "licence", "revision", "files", "checked_by")}
        audio = read_wav(job["audio"])
        threads = int(job.get("threads") or 2)
        if man["engine"] == "stable-ts":
            res["windows"], res["raw"] = run_whisper(job, audio, man, folder)
        elif man["engine"] == "wav2vec2-ctc":
            emit, vocab, blank, delim = wav2vec2_emitter(folder, threads)
            res["windows"], res["raw"] = ctc_windows(job, audio, emit, vocab, blank, delim)
        else:
            raise ValueError(f"không biết cách chạy {man['engine']!r}")
        res["ok"] = True
    except MemoryError:
        res["error"] = "thiếu RAM khi chạy mô hình: dùng mốc nhập và chỉnh tay (hoặc mô hình nhỏ hơn, ít luồng hơn)"
    except ImportError as e:
        res["error"] = f"chưa cài thư viện {getattr(e, 'name', None) or e} cho mô hình này"
    except Exception as e:  # the app goes on with the imported marks
        res["error"] = f"{type(e).__name__}: {e}"[:500]
    res["seconds"] = round(time.monotonic() - t0, 2)
    res["peak_rss_mb"] = peak_rss_mb()
    tmp = Path(out_file + ".tmp")
    tmp.write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, out_file)
    return 0 if res["ok"] else 3


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
