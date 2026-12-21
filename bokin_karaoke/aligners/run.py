"""Automatic alignment of a project, as proposals for a person to hear and accept.

Order of trust (plan): real marks of the same take first, then the approved lyrics, then a model only on what is missing or
warned. The model runs in its own process (worker.py) with a thread limit and a memory ceiling; when it fails, is killed
for memory or is not installed, nothing changes and the project keeps its marks for editing by hand. Locked tokens are
never sent; a proposal is applied only to tokens whose times have not changed since it was made (apply_proposal).

Methods:
  duoi           ends from the guide voice's energy (no model, in this process)
  <model name>   a model from registry.KNOWN that was added with `mo-hinh them` (M2 whisper-*, M3 dragonswing-vi)
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
import wave
from pathlib import Path

import numpy as np

from ..core import model as pm
from ..importers.timing import TEMP_REASON
from ..core.store import ProjectStore
from ..core.validate import check
from ..media.probe import decode, sha256_cached
from . import refine, registry, windows
from .worker import RATE

DISAGREE_MS = 150
MIN_MS = 40  # shorter is not a sung syllable (and would round to nothing in ASS centiseconds)
LAG_MIN_N = 20  # starts the song already trusts needed to measure how late the model puts starts
LAG_MIN_MS = 20  # one model frame: a smaller lag is not measured
LIMIT_MB = 5000  # the karaoke processes together stay under 5 GB on a 7.8 GB WSL machine (plan)
REPO = Path(__file__).resolve().parents[2]


class AlignError(Exception):
    pass


def voice_file(p: dict, folder: Path) -> tuple[Path, str]:
    """The guide voice (or the voiced mix) as 16 kHz mono WAV on the backing's clock, cached by its hash"""
    from ..render.package import ExportError, preview_audio
    reasons = []
    for role in ("vocal_guide", "mix"):
        try:
            src = preview_audio(p, folder, role)
        except ExportError as e:
            reasons.append(str(e))
            continue
        out = folder / "cache" / "can" / f"{role}-{sha256_cached(src)[:16]}-16k.wav"
        if not out.is_file():
            out.parent.mkdir(parents=True, exist_ok=True)
            x = decode(src, rate=RATE)
            tmp = out.with_suffix(".tmp")
            with wave.open(str(tmp), "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(RATE)
                w.writeframes((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())
            os.replace(tmp, out)
        return out, role
    raise AlignError("chưa có giọng khớp nhạc đệm để căn tự động: " + "; ".join(reasons))


def ai_python() -> str:
    """The Python that has the model libraries: BOKIN_AI_PYTHON, else a .venv-ai next to the app, else this one"""
    if os.environ.get("BOKIN_AI_PYTHON"):
        return os.environ["BOKIN_AI_PYTHON"]
    for c in (REPO / ".venv-ai" / "bin" / "python", REPO / ".venv-ai" / "Scripts" / "python.exe"):
        if c.is_file():
            return str(c)
    return sys.executable


def _proc_kb(pid: int, key: str) -> int | None:
    try:
        for line in Path(f"/proc/{pid}/status").read_text().splitlines():
            if line.startswith(key + ":"):
                return int(line.split()[1])
    except (OSError, ValueError):
        return None
    return None


def _win_kb(proc: subprocess.Popen) -> int | None:
    """Windows: the RAM in use (working set, as VmRSS on Linux) of the child and every process it started, in kB. The
    python.exe of a venv is a launcher that runs the real interpreter as its own child: the model's memory is there, not
    in the process Popen holds (killing the launcher ends it: the launcher keeps it in a kill-on-close job)."""
    try:
        import ctypes
        from ctypes import wintypes

        class PMC(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                        ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                        ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]

        class PE(ctypes.Structure):  # PROCESSENTRY32W
            _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD),
                        ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wintypes.DWORD),
                        ("cntThreads", wintypes.DWORD), ("th32ParentProcessID", wintypes.DWORD),
                        ("pcPriClassBase", ctypes.c_long), ("dwFlags", wintypes.DWORD),
                        ("szExeFile", ctypes.c_wchar * 260)]

        k32 = ctypes.WinDLL("kernel32", use_last_error=True)  # its own copy: argtypes set here stay here
        k32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
        k32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
        k32.Process32FirstW.argtypes = k32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PE)]
        k32.OpenProcess.restype = wintypes.HANDLE
        k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        k32.CloseHandle.argtypes = [wintypes.HANDLE]
        k32.K32GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(PMC), wintypes.DWORD]
        k32.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(ctypes.c_ulonglong)] * 4

        def started(h) -> int:
            t = [ctypes.c_ulonglong() for _ in range(4)]
            return t[0].value if k32.GetProcessTimes(h, *[ctypes.byref(x) for x in t]) else 0

        def kb_and_start(h) -> tuple[int, int]:
            c = PMC()
            c.cb = ctypes.sizeof(PMC)
            kb = c.WorkingSetSize // 1024 if k32.K32GetProcessMemoryInfo(h, ctypes.byref(c), c.cb) else 0
            return kb, started(h)

        root_kb, root_start = kb_and_start(int(proc._handle))
        snap = k32.CreateToolhelp32Snapshot(0x2, 0)  # TH32CS_SNAPPROCESS
        if not snap or snap == wintypes.HANDLE(-1).value:
            return root_kb or None
        kids: dict[int, list[int]] = {}
        try:
            e = PE()
            e.dwSize = ctypes.sizeof(PE)
            ok = k32.Process32FirstW(snap, ctypes.byref(e))
            while ok:
                kids.setdefault(e.th32ParentProcessID, []).append(e.th32ProcessID)
                ok = k32.Process32NextW(snap, ctypes.byref(e))
        finally:
            k32.CloseHandle(snap)
        total, todo, seen = root_kb, list(kids.get(proc.pid, [])), {proc.pid}
        while todo:
            pid = todo.pop()
            if pid in seen:
                continue
            seen.add(pid)
            h = k32.OpenProcess(0x1000 | 0x0010, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION | PROCESS_VM_READ
            if not h:
                continue
            try:
                kb, start = kb_and_start(h)
            finally:
                k32.CloseHandle(h)
            if start and root_start and start < root_start:
                continue  # an older process that has a reused PID as its parent: not ours
            total += kb
            todo.extend(kids.get(pid, []))
        return total or None
    except Exception:  # noqa: BLE001 - no reading: no ceiling, never a crash
        return None


def _rss_kb(proc: subprocess.Popen) -> int | None:
    return _win_kb(proc) if sys.platform == "win32" else _proc_kb(proc.pid, "VmRSS")


def run_worker(job: dict, *, python: str | None = None, threads: int = 2, limit_mb: int = LIMIT_MB,
               timeout_s: int = 3600, should_stop=None) -> dict:
    """Run one job in its own process; watch its memory (Linux/WSL: /proc, Windows: its working set) and kill it above
    limit_mb"""
    with tempfile.TemporaryDirectory(prefix="bokin-can-") as d:
        jf, rf = Path(d) / "job.json", Path(d) / "result.json"
        jf.write_text(json.dumps({**job, "threads": threads}, ensure_ascii=False), encoding="utf-8")
        env = dict(os.environ)
        env.update({k: str(threads) for k in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS",
                                              "NUMEXPR_NUM_THREADS")})
        env.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", HF_DATASETS_OFFLINE="1", PYTHONIOENCODING="utf-8")
        env["PYTHONPATH"] = str(REPO) + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
        t0 = time.monotonic()
        logf = open(Path(d) / "log.txt", "wb")  # a file, not a pipe: a chatty model cannot block on a full pipe
        proc = subprocess.Popen([python or ai_python(), "-m", "bokin_karaoke.aligners.worker", str(jf), str(rf)],
                                env=env, cwd=d, stdout=logf, stderr=subprocess.STDOUT)
        peak_kb, swap_kb, why = 0, 0, None
        while proc.poll() is None:
            rss = _rss_kb(proc)
            if rss:
                peak_kb = max(peak_kb, rss)
                swap_kb = max(swap_kb, _proc_kb(proc.pid, "VmSwap") or 0)
                if rss > limit_mb * 1024:
                    why = f"vượt giới hạn RAM {limit_mb} MB: đã dừng mô hình, dự án giữ mốc nhập để chỉnh tay"
            if time.monotonic() - t0 > timeout_s:
                why = f"quá {timeout_s} s: đã dừng mô hình"
            if should_stop and should_stop():
                why = "đã hủy"
            if why:
                proc.kill()
                break
            time.sleep(0.2)
        proc.wait()
        logf.close()
        out = (Path(d) / "log.txt").read_bytes().decode("utf-8", errors="replace")
        if why:
            res = {"ok": False, "error": why}
        elif rf.is_file():
            res = json.loads(rf.read_text(encoding="utf-8"))
        else:
            res = {"ok": False, "error": f"tiến trình mô hình dừng (mã {proc.returncode}): {out[-400:]}"}
        res["wall_seconds"] = round(time.monotonic() - t0, 2)
        res["peak_rss_mb_seen"] = round(peak_kb / 1024, 1) if peak_kb else None
        res["swap_mb_seen"] = round(swap_kb / 1024, 1)
        res["log"] = out[-2000:]
        return res


def _issue_ids(p: dict) -> set[str]:
    return {i.where for i in check(p) if i.level in ("error", "warning")}


def propose(folder: Path, method: str, *, mode: str = "warned", models_root: Path | None = None, threads: int = 2,
            limit_mb: int = LIMIT_MB, python: str | None = None, timeout_s: int = 3600, should_stop=None,
            base: dict | None = None) -> dict:
    """Make (not apply) proposals for the project's unlocked tokens; written to <folder>/de-xuat/. base: another
    state of the same project to start from (the benchmark starts every method from the imported marks)."""
    folder = Path(folder).resolve()  # the worker runs in another folder
    p = base if base is not None else ProjectStore(folder).load()
    issues = _issue_ids(p) if mode == "warned" else None
    ids = windows.wanted(p, mode, issues)
    ends = windows.end_only(p, mode, issues)
    t0 = time.monotonic()
    info: dict = {"method": method, "mode": mode, "revision": p["revision"], "timing_revision": p.get("timing_revision"),
                  "asked": len(ids or ()), "base": "given" if base is not None else "current"}
    audio, role = voice_file(p, folder)
    info["voice"] = role
    order = [t for line in p["lines"] for t in line["tokens"]]
    raw_props: dict[str, dict] = {}
    missing: dict[str, str] = {}
    trace: dict[str, dict] = {}
    if method == "duoi":
        with wave.open(str(audio), "rb") as w:
            x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768
        env = refine.envelope_db(x, RATE)
        got = refine.end_proposals(env, [{"id": t["id"], "start_ms": t.get("start_ms"), "end_ms": t.get("end_ms")}
                                         for t in order], p["duration_ms"])
        raw_props = {k: v for k, v in got.items() if k in ids}
        info.update(model={"name": "duoi", "method": "M1+", "licence": "không dùng mô hình"}, ok=True,
                    seconds=round(time.monotonic() - t0, 2), peak_rss_mb=None)
    else:
        if method not in registry.KNOWN:
            raise AlignError(f"không có cách căn {method!r} (có: duoi, {', '.join(registry.KNOWN)})")
        folder_m = registry.models_dir(models_root) / method
        wins, missing = windows.plan(p, ids)
        if not wins:
            raise AlignError("không có câu nào gửi được cho mô hình (thiếu mốc câu hoặc mọi tiếng đã khóa)")
        res = run_worker({"method": registry.KNOWN[method]["method"], "model_dir": str(folder_m), "audio": str(audio),
                          "windows": wins}, python=python, threads=threads, limit_mb=limit_mb, timeout_s=timeout_s,
                         should_stop=should_stop)
        info.update({k: res.get(k) for k in ("ok", "error", "model", "seconds", "wall_seconds", "peak_rss_mb",
                                              "peak_rss_mb_seen", "swap_mb_seen")})
        info["windows"] = len(wins)
        info["raw"] = res.get("raw")
        if res.get("ok"):
            results = res.get("windows") or {}
            trace = _trace_model(wins, results, "raw")
            info["lag"] = _remove_lag(p, wins, results, ids)
            _trace_model(wins, results, "adj", trace)
            raw_props, miss2 = windows.place(wins, results)
            missing.update(miss2)
            for tid, pr in raw_props.items():
                if tid in trace:
                    trace[tid]["placed"] = [pr["start_ms"], pr.get("end_ms")]
    idx = pm.token_index(p)
    label = (info.get("model") or {}).get("method") or method
    proposals = {}
    for tid, pr in raw_props.items():
        if tid not in idx or idx[tid][1].get("locked"):
            continue
        t = idx[tid][1]
        s, e = pr["start_ms"], pr.get("end_ms")
        how = []  # said inside the one reason: each reason is one item to listen to
        if (info.get("lag") or {}).get("applied"):
            how.append(f"đã trừ độ trễ chung {info['lag']['ms']:+d} ms đo trên {info['lag']['n']} mốc giữ nguyên")
        guessed = False
        if tid in ends and t.get("start_ms") is not None:
            s = t["start_ms"]
            how.append("chỉ đuôi, đầu giữ mốc cũ")
            if e is None:  # no quiet after it: the boundary is where the next syllable starts (set below)
                e, guessed = s + MIN_MS, True
        reasons = (list(pr.get("reasons", [])) or [f"máy đề xuất ({'; '.join([f'{label} {method}', *how])}): nghe kiểm"]
                   ) + list(pr.get("notes", []))
        if e is None:
            if t.get("end_ms") is not None and t["end_ms"] > s + 40:
                e = t["end_ms"]
                reasons.append("đuôi giữ mốc cũ (mô hình không đo được đuôi)")
            else:
                missing[tid] = "đuôi chưa rõ"
                continue
        if e - s < MIN_MS:
            missing[tid] = f"mô hình cho tiếng dài {e - s} ms: bỏ"
            continue
        if t.get("start_ms") is not None and abs(s - t["start_ms"]) > DISAGREE_MS:
            reasons.append(f"máy và mốc trước lệch {s - t['start_ms']:+d} ms: nghe kiểm")
        proposals[tid] = {"start_ms": int(s), "end_ms": int(e), "base_start": t.get("start_ms"),
                          "base_end": t.get("end_ms"), "text": t["text"], "confidence": pr.get("confidence"),
                          "reasons": reasons}
        if guessed:
            proposals[tid]["guessed_end"] = True
    _shared_ends(order, ends, proposals, missing)
    _keep_order(p, proposals, missing)
    info.update(proposals=proposals, missing=missing, proposed=len(proposals))
    if trace:
        for tid, tr in trace.items():
            t = idx.get(tid, (None, {}))[1]
            pr = proposals.get(tid)
            tr.update(base=[t.get("start_ms"), t.get("end_ms")], end_only=tid in ends,
                      offer=[pr["start_ms"], pr["end_ms"]] if pr else None, dropped=missing.get(tid))
        info["trace"] = trace
    out = folder / "de-xuat"
    out.mkdir(exist_ok=True)
    f = out / f"{method}_r{p['revision']}_{time.strftime('%Y%m%d-%H%M%S')}.json"
    n = 1
    while f.exists():
        n += 1
        f = out / f"{method}_r{p['revision']}_{time.strftime('%Y%m%d-%H%M%S')}-{n}.json"
    f.write_text(json.dumps(info, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    info["file"] = str(f)
    return info


def _trace_model(wins: list[dict], results: dict, stage: str, trace: dict | None = None) -> dict:
    """What the model said about each token it was sent, on the backing clock (rounded as windows.place rounds), at one
    stage: 'raw' as the worker gave it, 'adj' after the common lag. Kept in the proposal file so a person can follow each
    boundary from the imported mark to the offer."""
    trace = {} if trace is None else trace
    for w in wins:
        got = {r.get("id"): r for r in results.get(w["key"], [])}
        for t in w["tokens"]:
            if not t["main"]:
                continue
            r = got.get(t["id"]) or {}
            s = None if r.get("start_s") is None else w["audio_from_ms"] + int(round(r["start_s"] * 1000))
            e = None if r.get("end_s") is None else w["audio_from_ms"] + int(round(r["end_s"] * 1000))
            trace.setdefault(t["id"], {"window": w["key"]})[stage] = [s, e]
    return trace


def _remove_lag(p: dict, wins: list[dict], results: dict, sent: set[str] | None) -> dict:
    """A model may put every start late by about the same amount (CTC fires a frame or more after a syllable begins),
    and the song's marks may run on a clock of their own (Suno's, moved by the offset the owner chose). Proposals have
    to fit the marks that stay: the lag is measured on the tokens in the windows that are not sent (they keep their
    times), timed and not marked 'mốc tạm'. When enough of them agree, it is taken off every start the model gave, and
    off ends that were only "just before the next start". Nothing stays when the whole song is sent: no lag then.
    Changes results in place."""
    idx = pm.token_index(p)
    anchors, by_id = [], {}
    for w in wins:
        for r in results.get(w["key"], []):
            t = idx.get(r.get("id"), (None, None))[1]
            if (t is None or (sent is None or t["id"] in sent) or r.get("start_s") is None or t.get("start_ms") is None
                    or any(x.startswith(TEMP_REASON) for x in t.get("review_reasons", []))):
                continue
            d = w["audio_from_ms"] + r["start_s"] * 1000 - t["start_ms"]
            anchors.append([t["id"], w["key"], round(d, 1)])
            by_id.setdefault(t["id"], []).append(d)
    # A syllable heard as context by two windows is one mark, not two: one value per mark (the middle of its rows).
    diffs = [float(np.median(v)) for v in by_id.values()]
    out = {"ms": round(float(np.median(diffs))) if diffs else 0, "n": len(diffs), "rows": len(anchors),
           "applied": False, "anchors": anchors}
    if len(diffs) < LAG_MIN_N or abs(out["ms"]) < LAG_MIN_MS:
        return out
    lag = out["ms"] / 1000
    for w in wins:
        rows = results.get(w["key"], [])
        starts = [r.get("start_s") for r in rows]
        for i, r in enumerate(rows):
            if r.get("start_s") is None:
                continue
            nxt = next((s for s in starts[i + 1:] if s is not None), None)
            if r.get("end_s") is not None and nxt is not None and abs(r["end_s"] - (nxt - 0.04)) < 0.0015:
                r["end_s"] -= lag  # it was the next start, not a measured end
            r["start_s"] -= lag
    out["applied"] = True
    return out


def _shared_ends(order: list[dict], ends: set[str], proposals: dict, missing: dict) -> None:
    """A syllable sent only for its end shares that end with the start of the next one (the unsure boundary), across
    a line break too: the end is not after the next start, and with no end measured it is that start."""
    for k, t in enumerate(order[:-1]):
        pr, nxt = proposals.get(t["id"]), proposals.get(order[k + 1]["id"])
        if t["id"] not in ends or pr is None:
            continue
        guessed = pr.pop("guessed_end", False)
        if nxt is None:
            if guessed:
                missing[t["id"]] = "máy không đo được đuôi, tiếng sau không có đề xuất: giữ mốc cũ"
                del proposals[t["id"]]
            continue
        if guessed or pr["end_ms"] > nxt["start_ms"]:
            if nxt["start_ms"] - pr["start_ms"] < MIN_MS:
                missing[t["id"]] = f"tiếng sau bắt đầu {nxt['start_ms'] - pr['start_ms']} ms sau đầu tiếng này: bỏ"
                del proposals[t["id"]]
                continue
            pr["end_ms"] = nxt["start_ms"]
            pr["reasons"].append("đuôi là đầu tiếng sau (máy không đo được đuôi)" if guessed else "đuôi cắt tại tiếng sau")


def _keep_order(p: dict, proposals: dict, missing: dict) -> None:
    """Within a line a syllable may not start before the one before it ends (the karaoke file refuses it). Checked
    on the project as it will be after applying: an end proposed by the machine gives way to the next start when
    enough of the syllable is left; a start is never moved, an overlapping proposal is dropped with the reason."""
    def times(t):
        pr = proposals.get(t["id"])
        return (pr["start_ms"], pr["end_ms"]) if pr else (t.get("start_ms"), t.get("end_ms"))

    for _ in range(10 * (len(proposals) + 2)):
        changed = False
        for line in p["lines"]:
            prev = None  # (id, start, end) of the last timed syllable as it will be
            for t in line["tokens"]:
                s, e = times(t)
                if s is None or e is None:
                    continue
                if prev is not None and s < prev[2]:
                    before, pr = proposals.get(prev[0]), proposals.get(t["id"])
                    if before is not None and s - before["start_ms"] >= MIN_MS:
                        before["end_ms"] = s
                        note = "đuôi cắt tại tiếng sau (mô hình cho chồng)"
                        if note not in before["reasons"]:
                            before["reasons"].append(note)
                    elif pr is not None:
                        missing[t["id"]] = f"mô hình cho tiếng bắt đầu trước khi tiếng trước kết thúc ({s - prev[2]:+d} ms): bỏ"
                        del proposals[t["id"]]
                    elif before is not None:
                        missing[prev[0]] = "đuôi chồng tiếng sau: bỏ"
                        del proposals[prev[0]]
                    else:
                        prev = (t["id"], s, e)  # both as they were: not the machine's doing
                        continue
                    changed = True
                    break
                prev = (t["id"], s, e)
        if not changed:
            return
    raise AlignError("không xếp được thứ tự các đề xuất")


def apply(folder: Path, proposal_file: Path) -> tuple[dict, list[str]]:
    """Apply a proposal file to the project: only unlocked tokens whose times are those it was made from"""
    st = ProjectStore(folder)
    p = st.load()
    prop = json.loads(Path(proposal_file).read_text(encoding="utf-8"))
    if not prop.get("proposals"):
        return p, ["không có đề xuất nào"]
    return st.edit(p["revision"], [{"op": "apply_proposal", "proposals": prop["proposals"], "model": prop.get("method"),
                                    "file": Path(proposal_file).name}],
                   label=f"nhận đề xuất {prop.get('method')}")
