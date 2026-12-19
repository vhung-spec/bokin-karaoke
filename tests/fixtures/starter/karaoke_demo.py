"""Offline render fixture for the BOKIN handoff. Scope: one solo, 2 slots, local files.
Usage: python karaoke_demo.py [example/demo.json] [--ass-only]
No model, network request or import from the music app.
"""
from __future__ import annotations
import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import unicodedata
import wave

ROOT = Path(__file__).resolve().parent


def require(ok, message):
    if not ok:
        raise ValueError(message)


def cs(ms):
    """Round absolute time once. Subtract only after rounding."""
    return (ms + 5) // 10


def clock(ms):
    minutes, n = divmod(cs(ms), 6000)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02}:{n//100:02}.{n%100:02}"


def safe(s):
    require(isinstance(s, str) and s.strip(), "Văn bản rỗng")
    s = unicodedata.normalize("NFC", s)
    require(not any(a in "{}\\" or unicodedata.category(a) in ("Cc", "Cf") for a in s),
            "Ký tự điều khiển hoặc lệnh ASS trong dữ liệu")
    return s


def validate(p):
    require(p["schema_version"] == 1 and p["timebase"] == "backing_ms", "Sai phiên bản hoặc gốc thời gian")
    require(p["template"] == "moon-v1", "Mẫu ngoài phạm vi demo")
    require(p["lines"] and type(p["duration_ms"]) is int and 0 < p["duration_ms"] < 36_000_000, "Thời lượng hoặc lời sai")
    safe(p["title"])
    safe(p["key_label"])
    ids = set()
    hide = [0, 0]
    ends = 0
    entries = set()
    def uid(v):
        x = safe(v["id"])
        require(x not in ids, "ID trùng " + x)
        ids.add(x)
    def ms(n):
        require(type(n) is int and 0 <= n <= p["duration_ms"], "Mốc ngoài bài hoặc không phải số nguyên ms")
    for line in p["lines"]:
        uid(line)
        slot = line["slot"]
        require(line["role"] == "solo" and type(slot) is int and slot in (0, 1), "Phạm vi demo chỉ gồm đơn ca, hàng 0/1")
        first, last = line["show_ms"], line["hide_ms"]
        ms(first)
        ms(last)
        require(line["tokens"] and hide[slot] <= first < last, "Trùng hàng hoặc dòng trống " + line["id"])
        hide[slot] = last
        entries.add((slot, line["tokens"][0]["start_ms"]))
        for t in line["tokens"]:
            uid(t)
            safe(t["text"])
            a, b = t["start_ms"], t["end_ms"]
            ms(a)
            ms(b)
            require(first <= a < b <= last and a >= ends and cs(b) > cs(a), "Mốc sai hoặc trùng " + t["id"])
            require(type(t["locked"]) is bool and t["source"] in {"manual","import","ai"}, "Thiếu nguồn hoặc trạng thái khóa")
            ends = b
    previous = 0
    for cue in p.get("countins", []):
        uid(cue)
        ticks, entry = cue["ticks_ms"], cue["entry_ms"]
        require(len(ticks) == 3 and (cue["slot"], entry) in entries, "Đếm vào sai tiếng")
        for at in ticks + [entry]:
            ms(at)
        require(ticks[0] >= previous and all(cs(a) < cs(b) for a, b in zip(ticks, ticks[1:]+[entry])), "Sai thứ tự đếm")
        previous = entry


def tags(line):
    # A nonbreaking space carries each rest. A space at the end balances
    # the initial space so the visible line remains optically centered.
    last = cs(line["show_ms"])
    out = []
    for tok in line["tokens"]:
        start, end = cs(tok["start_ms"]), cs(tok["end_ms"])
        out.append(r"{\k%d}\h{\kf%d}%s" % (start-last, end-start, safe(tok["text"])))
        last = end
    return "".join(out) + r"{\k0}\h"


HEADER = """[Script Info]
Title: BOKIN karaoke demo
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080
ScaledBorderAndShadow: yes
YCbCr Matrix: TV.709
WrapStyle: 2

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Song,Noto Sans,113,&H0057D9FF,&H00FDFBFF,&H001E110C,&H970D0805,-1,0,0,0,100,100,0,0,1,5,3,5,0,0,0,1
Style: Cue,Noto Sans,50,&H007ADFFF,&H00FFFFFF,&H0022140B,&H9613100B,-1,0,0,0,100,100,1,0,1,2,1,5,0,0,0,1
Style: Title,Noto Serif,138,&H00E5F5FF,&H00FFFFFF,&H63372817,&H7029211A,0,-1,0,0,100,100,0,0,1,1.5,4,5,0,0,0,1
Style: Label,Noto Sans,37,&H00C8EDFF,&H00FFFFFF,&H62312114,&H9320140A,-1,0,0,0,100,100,5,0,1,1.2,1.2,5,0,0,0,1
Style: Brand,Noto Sans,34,&H19E3F6FF,&H00FFFFFF,&H89332316,&H9920140A,-1,0,0,0,100,100,5,0,1,1,1,5,0,0,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def compile_ass(p):
    validate(p)
    rows = [HEADER]
    def event(start, end, style, x, y, text, extra="", layer=0):
        if cs(end) <= cs(start):
            return
        rows.append(f"Dialogue: {layer},{clock(start)},{clock(end)},{style},,0,0,0,,"
                    + r"{\pos(%d,%d)%s}" % (x,y,extra)+text+"\n")
    n = p["duration_ms"]
    event(0, n, "Brand", 106, 78, r"BOKIN  {\c&H91D9FF&\fs26\fsp3}KARAOKE", r"\an4\fad(180,340)")
    event(0, min(3200,n), "Title", 940, 411, safe(p["title"]), r"\fad(260,480)")
    event(0, min(3060,n), "Label", 940, 526, "BOLERO    •    " + safe(p["key_label"]).upper(), r"\fad(260,450)")
    for a,b in zip(p["lines"],p["lines"][1:]):
        if b["show_ms"] - a["hide_ms"] >= 2000:
            event(a["hide_ms"],b["show_ms"]-220,"Label",960,819,"NHẠC DẠO",r"\fad(270,300)")
    for cue in p.get("countins", []):
        ticks = cue["ticks_ms"]
        for i, (at,until) in enumerate(zip(ticks,ticks[1:]+[cue["entry_ms"]])):
            event(at,until,"Cue",803 if cue["slot"]==0 else 1117,672 if cue["slot"]==0 else 836,
                  "  ".join(r"{\c&H6CDFFF&}●" if j>=i else r"{\c&H736355&}●" for j in range(3)))
    for l in p["lines"]:
        x,y = ((803,775),(1117,900))[l["slot"]]
        lead = min(120, l["tokens"][0]["start_ms"]-l["show_ms"])
        tail = min(150, l["hide_ms"]-l["tokens"][-1]["end_ms"])
        event(l["show_ms"],l["hide_ms"],"Song",x,y,tags(l),r"\q2\fad(%d,%d)"%(lead,tail),1)
    return "".join(rows)


def media(s):
    path = (ROOT / s).resolve()
    require(path.is_relative_to((ROOT/"media").resolve()) and path.is_file(), "Tệp phải nằm trong media/")
    return path


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def render(p, out):
    audio, bg = media(p["assets"]["backing"]), media(p["assets"]["background"])
    require(shutil.which("ffmpeg") and shutil.which("ffprobe"), "Cần FFmpeg và ffprobe trên PATH")
    with wave.open(str(audio),"rb") as stream:
        require(stream.getnchannels()==2 and stream.getframerate()==48000, "Dùng WAV stereo 48 kHz cho demo")
        require(abs(stream.getnframes()/48 - p["duration_ms"]) <= 1, "WAV sai độ dài")
    for name in ("NotoSans-Bold.ttf","NotoSerif-Italic.ttf"):
        require((ROOT/"fonts"/name).is_file(), "Thiếu font " + name)
    rel = out.relative_to(ROOT).as_posix()
    dest, tmp = out/"demo.mp4", out/"pending.mp4"
    filters = "fps=30,scale=1920:1080,setsar=1,ass=filename="+rel+"/lyrics.ass:fontsdir=fonts:shaping=complex,format=yuv420p"
    cmd = ["ffmpeg","-nostdin","-v","error","-n","-stream_loop","-1","-i",str(bg),"-i",str(audio),
           "-map","0:v:0","-map","1:a:0","-vf",filters,"-t",str(p["duration_ms"]/1000),"-c:v","libx264",
           "-preset","veryfast","-crf","17","-threads","3","-colorspace","bt709","-color_primaries","bt709",
           "-color_trc","bt709","-c:a","aac","-b:a","256k","-ar","48000","-ac","2","-movflags","+faststart",str(tmp)]
    subprocess.run(cmd,cwd=ROOT,check=True)
    info = json.loads(subprocess.check_output(["ffprobe","-v","error","-of","json","-show_streams","-show_format",str(tmp)]))
    streams=info["streams"]
    require(len(streams)==2, "Sai số luồng")
    v,a = streams
    require((v["codec_name"],v["width"],v["height"],v["pix_fmt"],v["avg_frame_rate"]) ==
            ("h264",1920,1080,"yuv420p","30/1"),"Sai profile video")
    require((a["codec_name"],a["sample_rate"],a["channels"]) == ("aac","48000",2),"Sai profile audio")
    for s in streams:
        require(abs(float(s["start_time"]))<=1/30, "Lệch gốc")
        require(abs(float(s["duration"])-p["duration_ms"]/1000) <= 1/30+0.001,"Lệch độ dài")
    subprocess.run(["ffmpeg","-nostdin","-v","error","-xerror","-i",str(tmp),"-map","0","-f","null","-"],check=True)
    tmp.rename(dest)
    info["format"]["filename"]="demo.mp4"
    info["sha256"] = {f.name:digest(f) for f in (audio,bg,out/"lyrics.ass",dest,out/"snapshot.json")}
    info["ffmpeg"] = subprocess.check_output(["ffmpeg","-version"]).decode(errors="replace").splitlines()[0]
    (out/"probe.json").write_text(json.dumps(info,indent=2,ensure_ascii=False),encoding="utf-8")
    print(dest)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project",nargs="?",default=ROOT/"example/demo.json",type=Path)
    parser.add_argument("--ass-only",action="store_true")
    args=parser.parse_args()
    p=json.loads(args.project.read_text(encoding="utf-8-sig"))
    sub=compile_ass(p)
    out=ROOT/"runs"/datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    out.mkdir(parents=True,exist_ok=False)
    (out/"snapshot.json").write_text(json.dumps(p,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    (out/"lyrics.ass").write_text(sub,encoding="utf-8")
    print(out/"lyrics.ass",flush=True)
    if not args.ass_only:
        render(p,out)


if __name__=="__main__":
    main()
