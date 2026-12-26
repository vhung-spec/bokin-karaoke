"""Ending a program started here, and removing what it was writing.

On Windows the ffmpeg found on PATH may be a small launcher (Chocolatey puts one there) that starts the real ffmpeg.exe:
ending only the launcher leaves the real one running, with its output open, and the folder cannot be removed.
"""

from __future__ import annotations

import contextlib
import os
import shutil
import subprocess
import time
from pathlib import Path

from .probe import run

WINDOWS = os.name == "nt"


def stop_process(proc: subprocess.Popen, *, at_once: bool = False, wait_s: float = 10) -> None:
    """End proc, on Windows with everything it started; back when it has ended. at_once: no time to finish what it is doing
    (Windows gives none anyway)."""
    if proc.poll() is None:
        if WINDOWS:
            try:
                run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], timeout=wait_s)
            except (OSError, subprocess.TimeoutExpired):
                proc.kill()
        elif at_once:
            proc.kill()
        else:
            proc.terminate()
        try:
            proc.wait(wait_s)
        except subprocess.TimeoutExpired:
            proc.kill()
    proc.wait()


def remove(path: Path, wait_s: float = 10) -> bool:
    """Remove a work folder or file. Windows refuses while a file is open, and a program just ended lets go of its files a
    moment later: tried again for wait_s. False if something is still there."""
    path = Path(path)
    end = time.monotonic() + (wait_s if WINDOWS else 0)
    while True:
        if path.is_dir():
            shutil.rmtree(path, ignore_errors=True)
        else:
            with contextlib.suppress(OSError):
                path.unlink(missing_ok=True)
        if not path.exists():
            return True
        if time.monotonic() >= end:
            return False
        time.sleep(0.2)
