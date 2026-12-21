"""The voice as the voiced mix minus the backing, only when the mix is exactly the two added. Made-up song only."""

from __future__ import annotations

import json
import wave
from pathlib import Path

import numpy as np
import pytest
from conftest import cli_json, has_ffmpeg

from bokin_karaoke.importers.create import create_project
from bokin_karaoke.media.probe import decode
from bokin_karaoke.media.separate import voice_from_mix

pytestmark = pytest.mark.skipif(not has_ffmpeg(), reason="cần FFmpeg")


def _read(path: Path) -> tuple[np.ndarray, int]:
    with wave.open(str(path), "rb") as w:
        x = np.frombuffer(w.readframes(w.getnframes()), "<i2").reshape(-1, w.getnchannels())
        return x.astype(np.int32), w.getframerate()


def _write(path: Path, x: np.ndarray, rate: int) -> Path:
    with wave.open(str(path), "wb") as w:
        w.setnchannels(x.shape[1])
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(np.clip(x, -32768, 32767).astype("<i2").tobytes())
    return path


def test_the_voice_is_the_mix_minus_the_backing_to_the_sample(short_song, tmp_path):
    r = voice_from_mix(short_song / "co-giong.wav", short_song / "dem.wav", tmp_path / "giong.flac")
    assert r["ok"], r
    assert r["silent_share"] >= 0.05 and abs(r["backing_left"]) < 0.01 and r["clipped_samples"] == 0
    mix, rate = _read(short_song / "co-giong.wav")
    back, _ = _read(short_song / "dem.wav")
    got = decode(tmp_path / "giong.flac", rate=rate, channels=2).astype(np.float64)
    assert got.shape == mix.shape
    assert np.abs(got * 32768 - (mix - back)).max() < 1e-6  # lossless
    # the made-up voice itself, apart from the 16-bit rounding of each file (the mix carries a marker at 0.5-1.5 s)
    voice, _ = _read(short_song / "giong.wav")
    assert np.abs((mix - back)[2 * rate:] - voice[2 * rate:]).max() <= 2


@pytest.mark.parametrize("how", ["mastered", "shifted", "ducked", "re-encoded"])
def test_a_mix_that_is_not_backing_plus_voice_is_refused(short_song, tmp_path, how):
    mix, rate = _read(short_song / "co-giong.wav")
    back, _ = _read(short_song / "dem.wav")
    voice = mix - back
    if how == "mastered":
        bad = np.round(mix * 0.94)
    elif how == "shifted":
        bad = np.roll(mix, 3, axis=0)
    elif how == "ducked":
        loud = np.convolve(np.abs(voice[:, 0]).astype(float), np.ones(2205) / 2205, mode="same") > 30
        bad = np.round(back * np.where(loud, 0.6, 1.0)[:, None]) + voice
    else:  # a lossy copy: small errors everywhere
        bad = mix + np.random.default_rng(1).integers(-60, 61, mix.shape)
    f = _write(tmp_path / "co-giong-sai.wav", bad, rate)
    r = voice_from_mix(f, short_song / "dem.wav", tmp_path / "giong.flac")
    assert not r["ok"] and r["why"], r
    assert not (tmp_path / "giong.flac").exists() and not list(tmp_path.glob(".tmp-*"))


def test_a_new_project_gets_the_voice_unless_told_not_to(short_song, tmp_path):
    p, rep = create_project(tmp_path / "a", title="Bài thử", backing=short_song / "dem.wav",
                            mix=short_song / "co-giong.wav", lyrics=short_song / "loi.txt")
    v = p["assets"]["vocal_guide"]
    assert v["origin"] == "tach-giong" and v["rel"] == "giong-tach.flac" and v["split"]["ok"]
    assert v["split_from"] == {"mix": "co-giong.wav", "backing": "dem.wav"}
    assert any("giọng tách" in n for n in rep["notes"]), rep["notes"]
    assert (tmp_path / "a" / "giong-tach.flac").is_file()
    assert p.get("sync", {}).get("vocal_guide", {}).get("check", {}).get("ok") is not False
    # a voice given is kept; asked not to split, nothing is written
    p, _ = create_project(tmp_path / "b", title="Bài thử", backing=short_song / "dem.wav", mix=short_song / "co-giong.wav",
                          vocal=short_song / "giong.wav")
    assert p["assets"]["vocal_guide"]["name"] == "giong.wav" and not (tmp_path / "b" / "giong-tach.flac").exists()
    rep = cli_json("tao", tmp_path / "c", "--ten", "Bài thử", "--dem", short_song / "dem.wav", "--co-giong",
                   short_song / "co-giong.wav", "--khong-tach-giong")
    assert not (tmp_path / "c" / "giong-tach.flac").exists()
    p = json.loads((tmp_path / "c" / "project.json").read_text(encoding="utf-8"))
    assert "vocal_guide" not in p["assets"]
