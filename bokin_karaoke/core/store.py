"""A project folder on disk: project.json (the only copy of the times), its history, caches and outputs.

<folder>/project.json        working copy, written atomically (temporary file, fsync, replace), previous one as .bak
<folder>/history/rNNNNNN.json.gz   every saved revision (the last HISTORY_KEEP), for undo/redo across sessions
<folder>/history/stack.json  the undo and redo stacks (revisions)
<folder>/history/import.json.gz  the project as first made (the imported marks: method M1 of the benchmark), never pruned
<folder>/history/log.jsonl   one line per save (time, revision, label): a person's editing time for the benchmark
<folder>/cache/              peaks, light listening copies (derived, can be deleted)
<folder>/xem-thu/            previews
<folder>/xuat/               exports (one folder per export, never overwritten)

Saving needs the revision the change was made on: a stale one is a conflict (HTTP 409), never a silent overwrite.
"""

from __future__ import annotations

import copy
import gzip
import json
import threading
import time
from pathlib import Path

from . import model
from .edit import apply_ops

HISTORY_KEEP = 400
_locks: dict[str, threading.Lock] = {}
_locks_guard = threading.Lock()


class Conflict(Exception):
    def __init__(self, current: int):
        super().__init__(f"bản đã thay đổi (hiện là bản {current}): tải lại rồi sửa tiếp")
        self.current = current


def _lock_for(folder: Path) -> threading.Lock:
    key = str(Path(folder).resolve())
    with _locks_guard:
        return _locks.setdefault(key, threading.Lock())


class ProjectStore:
    def __init__(self, folder: Path):
        self.folder = Path(folder)
        self.file = self.folder / "project.json"
        self.lock = _lock_for(self.folder)

    # --- files ---
    @property
    def history(self) -> Path:
        return self.folder / "history"

    def exists(self) -> bool:
        return self.file.is_file()

    def load(self) -> dict:
        return model.load(self.file)

    def _snapshot(self, p: dict) -> None:
        self.history.mkdir(parents=True, exist_ok=True)
        f = self.history / f"r{p['revision']:06d}.json.gz"
        tmp = f.with_suffix(".tmp")
        with gzip.open(tmp, "wt", encoding="utf-8") as g:
            g.write(model.dumps(p))
        tmp.replace(f)
        snaps = sorted(self.history.glob("r*.json.gz"))
        for old in snaps[:-HISTORY_KEEP]:
            old.unlink(missing_ok=True)

    def _read_snapshot(self, rev: int) -> dict | None:
        f = self.history / f"r{rev:06d}.json.gz"
        if not f.is_file():
            return None
        with gzip.open(f, "rt", encoding="utf-8") as g:
            return model.migrate(json.loads(g.read()))

    def _stack(self) -> dict:
        f = self.history / "stack.json"
        if f.is_file():
            try:
                return json.loads(f.read_text(encoding="utf-8"))
            except ValueError:
                pass
        return {"undo": [], "redo": [], "labels": {}}

    def _write_stack(self, st: dict) -> None:
        self.history.mkdir(parents=True, exist_ok=True)
        st["undo"] = st["undo"][-HISTORY_KEEP:]
        st["redo"] = st["redo"][-HISTORY_KEEP:]
        keep = {str(r) for r in st["undo"] + st["redo"]}
        st["labels"] = {k: v for k, v in st.get("labels", {}).items() if k in keep}
        tmp = self.history / "stack.tmp"
        tmp.write_text(json.dumps(st), encoding="utf-8")
        tmp.replace(self.history / "stack.json")

    def _log(self, rev: int, label: str, timing: bool, ops: list[str] | None = None) -> None:
        rec = {"at": round(time.time(), 3), "rev": rev, "label": label, "timing": timing}
        if ops:
            rec["ops"] = ops
        try:
            with open(self.history / "log.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        except OSError:
            pass  # a log, never a reason to lose an edit

    def activity(self, event: str, **info) -> None:
        """What a person or a job did that is not a save (play, pause, a job starting and ending), for the time per
        stage (core.timelog). Never a reason to fail."""
        rec = {"at": round(time.time(), 3), "event": event, **{k: v for k, v in info.items() if v is not None}}
        try:
            self.history.mkdir(parents=True, exist_ok=True)
            with open(self.history / "activity.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        except OSError:
            pass

    def imported(self) -> dict | None:
        """The project as first made (its imported marks), or the oldest revision kept"""
        f = self.history / "import.json.gz"
        if f.is_file():
            with gzip.open(f, "rt", encoding="utf-8") as g:
                return model.migrate(json.loads(g.read()))
        snaps = sorted(self.history.glob("r*.json.gz"))
        return self._read_snapshot(int(snaps[0].name[1:7])) if snaps else None

    # --- saving ---
    def create(self, p: dict) -> dict:
        with self.lock:
            if self.exists():
                raise FileExistsError(f"đã có dự án ở {self.folder}")
            self.folder.mkdir(parents=True, exist_ok=True)
            p = model.migrate(p)
            p["revision"] = max(1, int(p.get("revision") or 0))
            model.save_atomic(self.file, p)
            self._snapshot(p)
            with gzip.open(self.history / "import.json.gz", "wt", encoding="utf-8") as g:
                g.write(model.dumps(p))
            self._write_stack({"undo": [], "redo": [], "labels": {}})
            self._log(p["revision"], "tạo", True)
            return p

    def save(self, p: dict, base_revision: int, *, timing: bool, label: str = "", ops: list[str] | None = None) -> dict:
        """p is the whole new state made from base_revision"""
        with self.lock:
            cur = self.load()
            if cur["revision"] != base_revision:
                raise Conflict(cur["revision"])
            p = copy.deepcopy(p)
            p["revision"] = cur["revision"]
            p["timing_revision"] = cur.get("timing_revision", 0)
            model.bump(p, timing)
            if not (self.history / f"r{cur['revision']:06d}.json.gz").is_file():
                self._snapshot(cur)
            model.save_atomic(self.file, p)
            self._snapshot(p)
            st = self._stack()
            st["undo"].append(cur["revision"])
            st["labels"][str(cur["revision"])] = label
            st["redo"] = []
            self._write_stack(st)
            self._log(p["revision"], label, timing, ops)
            return p

    def edit(self, base_revision: int, ops: list[dict], label: str = "") -> tuple[dict, list[str]]:
        """Apply edit operations atomically: all of them or none"""
        with self.lock:
            cur = self.load()
        if cur["revision"] != base_revision:
            raise Conflict(cur["revision"])
        work = copy.deepcopy(cur)
        timing, notes = apply_ops(work, ops)
        kinds = [str(o.get("op", "?")) for o in ops]
        return self.save(work, base_revision, timing=timing, label=label or ",".join(kinds), ops=kinds), notes

    def _jump(self, base_revision: int, frm: str, to: str) -> dict:
        with self.lock:
            cur = self.load()
            if cur["revision"] != base_revision:
                raise Conflict(cur["revision"])
            st = self._stack()
            if not st[frm]:
                raise LookupError("không còn gì để " + ("hoàn tác" if frm == "undo" else "làm lại"))
            rev = st[frm].pop()
            old = self._read_snapshot(rev)
            if old is None:
                self._write_stack(st)
                raise LookupError("bản lịch sử đã bị dọn")
            st[to].append(cur["revision"])
            new = copy.deepcopy(old)
            new["revision"] = cur["revision"]
            new["timing_revision"] = cur.get("timing_revision", 0)
            def timed(x):  # who sings a line is its colour, not its times (edit.op_set_role)
                return json.dumps([[{**line, "role": None} for line in x["lines"]], x.get("countins")], sort_keys=True)
            changed = timed(old) != timed(cur)
            model.bump(new, changed)
            new["restored_from_revision"] = rev
            model.save_atomic(self.file, new)
            self._snapshot(new)
            self._write_stack(st)
            self._log(new["revision"], frm, changed)
            return new

    def undo(self, base_revision: int) -> dict:
        return self._jump(base_revision, "undo", "redo")

    def redo(self, base_revision: int) -> dict:
        return self._jump(base_revision, "redo", "undo")

    def stack_info(self) -> dict:
        st = self._stack()
        return {"can_undo": bool(st["undo"]), "can_redo": bool(st["redo"]),
                "last": st.get("labels", {}).get(str(st["undo"][-1])) if st["undo"] else None}
