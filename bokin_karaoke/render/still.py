"""A still of a template: two sample lines (original words), the first half sung, on a plain or chosen background. For
picking a channel's look without making a whole song."""

from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path

from ..core.ass import compile_ass
from ..core.model import lines_from_lyrics, new_project
from ..core.text import parse_lyrics
from ..media.probe import MediaError, tool
from .video import copy_fonts

SAMPLE = "[Phiên khúc]\nChiều nay mưa xuống bến xưa\nCon thuyền nhỏ đợi người đưa qua sông\n"


def sample_project(template_id: str, duet: bool = False) -> dict:
    p = new_project("Tên bài mẫu", key_label="La thứ", template=template_id)
    p["lines"], p["sections"] = lines_from_lyrics(parse_lyrics(SAMPLE))
    if duet:
        for line, role in zip(p["lines"], ("male", "female")):
            line["role"] = role
        p["lines"][0]["hide_ms"] = 9000  # kept on while the second line is sung
    t = 3600
    for line in p["lines"]:
        for tok in line["tokens"]:
            tok.update(start_ms=t, end_ms=t + 380, source="manual")
            t += 420
        t += 600
    p["duration_ms"] = 12000
    return p


def template_still(template: dict, out_png: Path, *, at_ms: int = 5300, background: Path | None = None,
                   fonts_dir: Path | None = None, duet: bool = False) -> Path:
    W, H = template["play_res"]
    p = sample_project(template["id"], duet)
    if duet:
        at_ms = 8300  # the first line sung, the second half way: both voices in one picture
    with tempfile.TemporaryDirectory(prefix="bokin-mau-") as td:
        d = Path(td)
        (d / "mau.ass").write_text(compile_ass(p, template, fonts_dir=fonts_dir), encoding="utf-8")
        copy_fonts(template, d, fonts_dir)
        if background:
            src = ["-loop", "1", "-i", str(Path(background).resolve())]
            fit = f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},"
        else:
            src = ["-f", "lavfi", "-i", f"color=c=0x1A2233:s={W}x{H}:r=30:d=12"]
            fit = ""
        cmd = [tool("ffmpeg"), "-nostdin", "-v", "error", "-y", *src, "-ss", f"{at_ms / 1000:.3f}",
               # on YUV, as the video: on an RGB picture a recent FFmpeg draws the text dimmed
               "-vf", (f"{fit}scale=out_color_matrix=bt709:out_range=tv,format=yuv444p,setparams=range=tv:colorspace=bt709,"
                       "ass=filename=mau.ass:fontsdir=fonts:shaping=complex,"
                       "scale=in_color_matrix=bt709:in_range=tv,format=rgb24"), "-frames:v", "1", "mau.png"]
        r = subprocess.run(cmd, cwd=d, capture_output=True, text=True)
        if r.returncode != 0 or not (d / "mau.png").is_file():
            raise MediaError("không vẽ được ảnh mẫu: " + r.stderr[-400:])
        out_png = Path(out_png)
        out_png.parent.mkdir(parents=True, exist_ok=True)
        out_png.write_bytes((d / "mau.png").read_bytes())
    return out_png
