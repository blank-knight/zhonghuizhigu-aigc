import os, subprocess, urllib.request, json, time
# 起服务后直接在 server 进程 env 视角下手工跑 compose (模拟 _run 的 env 构造)
# 先取 server 的真实环境 — 通过 health 探测失败则直接查 boot ENV
BK = r"D:\zhonghuizhigu\desktop\backend"

# 模拟 server.py _run 的 env 构造 (boot.py 起的 uvicorn 里 os.environ 含 ZHG_*)
env = {k: v for k, v in os.environ.items() if not k.lower().endswith("_proxy")}
env.update({
    "ZHG_FFPROBE": BK + r"\ffmpeg\ffprobe.exe",
    "ZHG_FFMPEG": BK + r"\ffmpeg\ffmpeg.exe",
    "ZHG_FONT": BK + r"\fonts\SourceHanSansCN-Normal.ttf",
})
r = subprocess.run(
    [BK + r"\python\python.exe", BK + r"\pipeline\compose.py",
     "--video", BK + r"\silent_video.mp4",
     "--audio", BK + r"\outputs\20261104_075313_885fd1\voice.mp3",
     "--srt", BK + r"\outputs\20261104_075313_885fd1\voice.srt",
     "--out", BK + r"\outputs\compose_manual2.mp4"],
    capture_output=True, text=True, encoding="utf-8", errors="replace",
    env=env, timeout=240)
print("RC:", r.returncode)
import sys as _s
try:
    _s.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass
print("OUT:", repr((r.stdout or "")[-300:]))
print("ERR:", repr((r.stderr or "")[-400:]))
