import subprocess, os, sys
sys.path.insert(0, r"D:\zhonghuizhigu\desktop\backend\pipeline")
BK = r"D:\zhonghuizhigu\desktop\backend"
os.environ.update({
    "ZHG_FFMPEG": BK + r"\ffmpeg\ffmpeg.exe",
    "ZHG_FFPROBE": BK + r"\ffmpeg\ffprobe.exe",
    "ZHG_FONT": BK + r"\fonts\SourceHanSansCN-Normal.ttf",
})
from pathlib import Path
import compose

subs = [(0.0, 2.5, "便携版独立测试"), (2.5, 5.9, "中汇智谷让创作更简单")]
tmpdir = Path(BK) / "outputs" / "_smoke_subs"
tmpdir.mkdir(parents=True, exist_ok=True)
f = compose.build_filter(subs, 720, 1280, 52, 170, tmpdir)
print("FILTER:", f[:200])

cmd = [BK + r"\ffmpeg\ffmpeg.exe", "-y", "-v", "warning",
       "-i", BK + r"\silent_video.mp4", "-i", BK + r"\outputs\20261104_082612_4dbdf7\voice.mp3",
       "-t", "5.9", "-filter_complex", f"[0:v]{f}[v]",
       "-map", "[v]", "-map", "1:a",
       "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
       "-c:a", "aac", "-b:a", "160k", BK + r"\outputs\_smoke_final.mp4"]
r = subprocess.run(cmd, capture_output=True, encoding="utf-8", errors="replace", timeout=120)
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass
print("RC:", r.returncode)
print("STDERR:", (r.stderr or "")[-500:])
print("EXISTS:", os.path.exists(BK + r"\outputs\_smoke_final.mp4"))
