import os, subprocess, sys
BK = r"D:\zhonghuizhigu\desktop\backend"
env = dict(os.environ)
env.update({
    "ZHG_FFMPEG": BK + r"\ffmpeg\ffmpeg.exe",
    "ZHG_FFPROBE": BK + r"\ffmpeg\ffprobe.exe",
    "ZHG_FONT": BK + r"\fonts\SourceHanSansCN-Normal.ttf",
})
r = subprocess.run([BK + r"\python\python.exe", BK + r"\pipeline\compose.py",
    "--video", BK + r"\silent_video.mp4",
    "--audio", BK + r"\outputs\20261104_074922_62f1e2\voice.mp3",
    "--srt", BK + r"\outputs\20261104_074922_62f1e2\voice.srt",
    "--out", BK + r"\outputs\compose_manual.mp4"],
    capture_output=True, text=True, env=env, timeout=180)
print("RC:", r.returncode)
print("OUT:", (r.stdout or "")[-400:])
print("ERR:", (r.stderr or "")[-500:])
