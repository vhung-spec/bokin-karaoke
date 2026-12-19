"""Visual regression check only for the supplied 'moon-v1' example at 30 fps.
Use python check_video.py [path_to_demo.mp4]. No additional Python packages.
"""
import json
import subprocess as sp
import sys
from pathlib import Path
from karaoke_demo import ROOT, require


def verify(f):
    # The two windows exclude the moon, village lights, countdown and branding.
    frames=[84,95,132,152,162,174,209,235,251,288,348,409,463,563,582,703,805,825,858,902,921,950]
    filt="select='"+"+".join("eq(n,%d)"%x for x in frames)+"',crop=1920:250:0:710,scale=768:100,format=rgb24"
    raw=sp.check_output(["ffmpeg","-nostdin","-v","error","-i",str(f),"-an","-vf",filt,
                         "-fps_mode","passthrough","-f","rawvideo","-pix_fmt","rgb24","-"])
    size=768*100*3
    require(len(raw)==len(frames)*size, "Thiếu khung hình mẫu")
    counts={}
    for i,n in enumerate(frames):
        pixels=raw[i*size:(i+1)*size]
        def count(b):
            return sum(r>185 and g>145 and r-blue>85 and g-blue>42
                       for r,g,blue in zip(b[0::3],b[1::3],b[2::3]))
        counts[n]=[count(pixels[:size//2]),count(pixels[size//2:])]
    a=lambda n: counts[n][0]
    b=lambda n: counts[n][1]
    require(a(84)<10 and a(95)>50 and a(132)>a(95), "Câu 1 không chờ/không quét")
    require(abs(a(152)-a(162)) < max(40,a(152)*.025) and a(174)>a(162)+50, "Quét vào khoảng lấy hơi")
    require(a(209)>a(174) and a(235)>a(209) and b(235)<10, "Câu kế chạy quá sớm hoặc cắt chữ cũ")
    require(0<b(251)<b(288)<b(348)<b(409), "Câu 2 ngừng quét sai mốc")
    require(sum(counts[463])<10 and a(563)<10 and a(582)>40, "Lỗi gian tấu hoặc vào lại")
    require(a(703)>a(582) and b(703)<10 and b(805)>50, "Lỗi đổi dòng")
    require(b(825)<b(858)<b(902)<b(921) and b(950)<10, "Lỗi nốt ngân cuối")
    return {"result":"PASS","scope":"demo only","frames":len(frames),"gold_pixel_counts_by_frame":counts}


if __name__=="__main__":
    files=sorted((ROOT/"runs").glob("*/demo.mp4"))
    if len(sys.argv)==1 and not files:
        raise SystemExit("Hãy chạy python karaoke_demo.py trước")
    print(json.dumps(verify(Path(sys.argv[1]) if len(sys.argv)>1 else files[-1]),indent=2))
