# -*- coding: utf-8 -*-
"""声浪 backend v2 组装(Windows 侧执行): D:\\shenglang\\desktop\\backend
复用 12-03 中汇智谷实证链: embed python 3.13.1 + 便携 ffmpeg/字体(从旧 backend 拷贝, 依赖已装好)
只更新代码层: server.py(新) + pipeline(新) + ui-dist(声浪双页) + demo 底板
"""
import shutil, subprocess, sys
from pathlib import Path

OLD = Path(r"D:\zhonghuizhigu\desktop\backend")     # 旧实证 backend(python/ffmpeg/fonts)
SRC = Path(r"D:\shenglang\src")                     # WSL 侧源码经由 D:\shenglang\src 中转
BK  = Path(r"D:\shenglang\desktop\backend")

def run(cmd, **kw):
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=kw.pop("timeout", 600), **kw)
    print(" ".join(map(str, cmd[:4])), "→", r.returncode)
    if r.returncode != 0:
        print(r.stdout[-400:], r.stderr[-400:])
        sys.exit(1)
    return r

steps = []

# 0. 清场
if BK.exists():
    shutil.rmtree(BK)
BK.mkdir(parents=True)

# 1. python 运行时(整个拷: python.exe + Lib/site-packages 依赖已齐 — fastapi/uvicorn/edge-tts/httpx/playwright)
shutil.copytree(OLD / "python", BK / "python")
steps.append(("python runtime(copy)", True))

# 2. ffmpeg + 字体
shutil.copytree(OLD / "ffmpeg", BK / "ffmpeg")
(BK / "fonts").mkdir()
shutil.copy2(OLD / "fonts" / "SourceHanSansCN-Normal.ttf", BK / "fonts" / "SourceHanSansCN-Normal.ttf")
steps.append(("ffmpeg+fonts(copy)", True))

# 3. 代码层(新)
(BK / "server").mkdir()
shutil.copy2(SRC / "server" / "server.py", BK / "server" / "server.py")
shutil.copy2(SRC / "server" / "boot2.py", BK / "server" / "boot2.py")
shutil.copytree(SRC / "pipeline", BK / "pipeline", ignore=shutil.ignore_patterns("__pycache__"))
steps.append(("server+pipeline(new)", True))

# 4. UI(声浪双页: index.html=s4 工作台 + editor/player=Remotion)
shutil.copytree(SRC / "ui-dist", BK / "ui")
steps.append(("ui-dist(new)", True))

# 5. 默认底板
(BK / "demo").mkdir()
shutil.copy2(SRC / "demo" / "silent_video.mp4", BK / "demo" / "silent_video.mp4")
steps.append(("base video", True))

# 6. 依赖完整性烟测(Windows python 直接 import)
r = run([str(BK / "python" / "python.exe"), "-c",
         "import fastapi, uvicorn, edge_tts, httpx, multipart; print('deps OK')"])
print(r.stdout.strip())
steps.append(("deps smoke", "deps OK" in r.stdout))

print("\n=== STEPS ===")
for name, ok in steps:
    print(("PASS " if ok else "FAIL "), name)
sys.exit(0 if all(ok for _, ok in steps) else 1)
