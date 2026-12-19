from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
STARTER = ROOT / "tests" / "fixtures" / "starter"
sys.path.insert(0, str(ROOT))


def run_cli(*args: str, check: bool = True) -> subprocess.CompletedProcess:
    r = subprocess.run([sys.executable, "-m", "bokin_karaoke", *map(str, args)], cwd=ROOT, capture_output=True, text=True,
                       encoding="utf-8")
    if check and r.returncode != 0:
        raise AssertionError(f"bokin_karaoke {' '.join(map(str, args))} -> {r.returncode}\n{r.stdout}\n{r.stderr}")
    return r


def cli_json(*args: str) -> dict:
    return json.loads(run_cli(*args).stdout)


@pytest.fixture(scope="session")
def short_song(tmp_path_factory) -> Path:
    """The made-up test song cut to 75 s (first verse), with its answer and Suno-like words"""
    from bokin_karaoke.testing.synth import make
    d = tmp_path_factory.mktemp("bai-thu-ngan")
    make(d, seconds=75)
    return d


@pytest.fixture(scope="session")
def long_song(tmp_path_factory) -> Path:
    """The whole test song (a little over 5 minutes)"""
    from bokin_karaoke.testing.synth import make
    d = tmp_path_factory.mktemp("bai-thu-dai")
    make(d)
    return d


@pytest.fixture()
def demo_project(tmp_path) -> Path:
    """The starter kit's Bến đò trăng as a project folder"""
    folder = tmp_path / "Bến đò trăng"
    run_cli("tu-du-an", folder, STARTER / "example" / "demo.json")
    return folder


def has_ffmpeg() -> bool:
    return bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))
