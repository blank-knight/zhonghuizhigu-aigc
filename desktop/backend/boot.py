# -*- coding: utf-8 -*-
"""打包版启动器: resources/backend/boot.py — 相对路径自包含, 进程内跑 uvicorn
(electron 直接 spawn 本进程, app 退出 kill 本进程 = 干净收摊, 无僵尸占口)
"""
import os
import sys
import time
from pathlib import Path

BK = Path(__file__).resolve().parent
PORT = 8899

# GBK 管道保护
try:
    for _s in (sys.stdout, sys.stderr):
        if _s and getattr(_s, "encoding", "").lower().replace("-", "") not in ("utf8", ""):
            _s.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

PY = BK / "python" / "python.exe"
os.environ.update({
    "ZHG_FFMPEG_DIR": str(BK / "ffmpeg"),
    "ZHG_FFMPEG": str(BK / "ffmpeg" / "ffmpeg.exe"),
    "ZHG_FFPROBE": str(BK / "ffmpeg" / "ffprobe.exe"),
    "ZHG_FONT": str(BK / "fonts" / "SourceHanSansCN-Normal.ttf"),
    "ZHG_PY": str(PY),
    "ZHG_WINPY": str(PY),
    "ZHG_PIPE": str(BK / "pipeline"),
    "ZHG_WINPIPE": str(BK / "pipeline" / "win_douyin.py"),
    "ZHG_ROOT": str(BK),
    "ZHG_BASE_VIDEO": str(BK / "silent_video.mp4"),
    "ZHG_UI": str(BK.parent / "ui"),
})

sys.path.insert(0, str(BK / "server"))
os.chdir(str(BK))

# 端口被占 (上次僵尸) → 先抢杀旧进程再起
import urllib.request
try:
    urllib.request.urlopen(f"http://127.0.0.1:{PORT}/api/health", timeout=2)
    # 有响应说明有旧实例: 找 backend.pid 杀掉
    pidf = BK / "backend.pid"
    if pidf.exists():
        old = pidf.read_text().strip()
        if old.isdigit():
            os.system(f"taskkill /F /PID {old} >nul 2>&1")
            time.sleep(1)
except Exception:
    pass  # 端口空闲, 正常起

import uvicorn
pidf = BK / "backend.pid"
pidf.write_text(str(os.getpid()))
print(f"[boot] uvicorn in-process on :{PORT}", flush=True)
uvicorn.run("server:app", host="127.0.0.1", port=PORT, log_level="warning")
