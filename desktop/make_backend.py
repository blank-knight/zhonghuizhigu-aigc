import subprocess, os, shutil, sys
from pathlib import Path

ROOT = Path(r"D:\zhonghuizhigu")
BK = ROOT / "desktop" / "backend"
PY = r"C:\Users\84673\AppData\Local\Programs\Python\Python313\python.exe"
FF = Path(r"C:\Users\84673\AppData\Local\Microsoft\WinGet\Packages\Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe\ffmpeg-8.1.1-full_build\bin")
FONT = Path(r"C:\Windows\Fonts\SourceHanSansCN-Normal.ttf")

steps = []

# 1. 便携 python (embeddable 不带 pip, 直接拷已装好的 winenv 更省事 — 但绝对路径会失效)
#    方案: embeddable python + 现场装依赖 → 最干净
if BK.exists():
    shutil.rmtree(BK)
BK.mkdir(parents=True)

emb = BK / "python"
emb.mkdir()
r = subprocess.run(["cmd", "/c", f"{PY} -c \"import sys; print(sys.base_prefix)\""],
                   capture_output=True, text=True)
print("base:", r.stdout.strip())

# 拷 winenv (它是 venv, pyvenv.cfg 指向 Python313 — 安装机没有就崩)
# 更稳: 用 pip download + embeddable
# 第一步: 下载 embeddable
r = subprocess.run(["cmd", "/c",
    f"curl -sL -o {BK}\\python-embed.zip https://www.python.org/ftp/python/3.13.1/python-3.13.1-embed-amd64.zip"],
    capture_output=True, text=True, timeout=300)
steps.append(("download embed", r.returncode))
r = subprocess.run(["cmd", "/c",
    f"tar -xf {BK}\\python-embed.zip -C {emb}"],
    capture_output=True, text=True, timeout=120)
steps.append(("extract embed", r.returncode))

# 启用 pip (解注释 import site)
pc = emb / "python313._pth"
pc.write_text(pc.read_text().replace("#import site", "import site"))

# get-pip
r = subprocess.run(["cmd", "/c",
    f"curl -sL -o {BK}\\get-pip.py https://bootstrap.pypa.io/get-pip.py && "
    f"{emb}\\python.exe {BK}\\get-pip.py --no-warn-script-location"],
    capture_output=True, text=True, timeout=600)
steps.append(("pip bootstrap", r.returncode))

# 装依赖 (清华源)
deps = ["fastapi", "uvicorn", "pydantic", "python-multipart", "edge-tts", "httpx", "playwright"]
r = subprocess.run(["cmd", "/c",
    f"{emb}\\python.exe -m pip install -q -i https://pypi.tuna.tsinghua.edu.cn/simple "
    + " ".join(deps) + " --no-warn-script-location"],
    capture_output=True, text=True, timeout=1800)
steps.append(("pip deps", r.returncode))
print(r.stdout[-300:], r.stderr[-500:] if r.returncode else "")

# playwright edge: 用系统 Edge channel (免下载 chromium) — 无需额外动作

# 2. ffmpeg + 字体
ff_dst = BK / "ffmpeg"
ff_dst.mkdir()
for f in ("ffmpeg.exe", "ffprobe.exe"):
    shutil.copy2(FF / f, ff_dst / f)
(BK / "fonts").mkdir()
shutil.copy2(FONT, BK / "fonts" / "SourceHanSansCN-Normal.ttf")
steps.append(("ffmpeg+font", 0))

# 3. pipeline + server 代码
shutil.copytree(ROOT / "pipeline", BK / "pipeline",
                ignore=shutil.ignore_patterns("__pycache__"))
(BK / "server").mkdir()
shutil.copy2(ROOT / "server" / "server.py", BK / "server" / "server.py")
steps.append(("code", 0))

# 4. 默认底板 (server.py 按 ROOT/demo/silent_video.mp4 寻址; 兼容旧位置双放)
(BK / "demo").mkdir(exist_ok=True)
shutil.copy2(ROOT / "demo" / "silent_video.mp4", BK / "demo" / "silent_video.mp4")
shutil.copy2(ROOT / "demo" / "silent_video.mp4", BK / "silent_video.mp4")
steps.append(("base video", 0))

# 5. Windows 启动器 boot.py (写死相对路径)
(BK / "boot.py").write_text('''# -*- coding: utf-8 -*-
"""打包版启动器: resources/backend/boot.py — 相对路径自包含"""
import os, subprocess, sys, time
from pathlib import Path

BK = Path(__file__).resolve().parent
PORT = "8899"
if os.path.exists(r"D:\\zhonghuizhigu\\server\\boot.py") and not os.environ.get("ZHG_PORTABLE"):
    pass  # 开发机已有服务则跳过 (避免端口冲突)
PY = BK / "python" / "python.exe"
ENV = dict(os.environ)
# 清代理: Windows侧系统代理(7890等)会污染 edge-tts websocket, 当年WSL版就踩过
for k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy", "ALL_PROXY", "all_proxy"):
    ENV.pop(k, None)
ENV.update({
    "ZHG_FFMPEG_DIR": str(BK / "ffmpeg"),
    "ZHG_FFMPEG": str(BK / "ffmpeg" / "ffmpeg.exe"),
    "ZHG_FFPROBE": str(BK / "ffmpeg" / "ffprobe.exe"),
    "ZHG_FONT": str(BK / "fonts" / "SourceHanSansCN-Normal.ttf"),
    "ZHG_PY": str(PY),
    "ZHG_WINPY": str(PY),
    "ZHG_PIPE": str(BK / "pipeline"),
    "ZHG_WINPIPE": str(BK / "pipeline" / "win_douyin.py"),
    "ZHG_ROOT": str(BK),
    "ZHG_UI": str(BK.parent / "ui"),  # UI打进resources/ui(与backend平级); 不设则server找backend/ui/dist必404(2026-12-03装机实锤)
})
p = subprocess.Popen(
    [str(PY), "-m", "uvicorn", "server:app", "--host", "127.0.0.1", "--port", PORT,
     "--app-dir", str(BK / "server")],
    env=ENV, stdout=open(BK / "api.log", "w"), stderr=subprocess.STDOUT,
    cwd=str(BK), creationflags=0x08000000)  # CREATE_NO_WINDOW
open(BK / "backend.pid", "w").write(str(p.pid))
time.sleep(3)
import urllib.request
try:
    r = urllib.request.urlopen(f"http://127.0.0.1:{PORT}/api/health", timeout=3)
    print("HEALTH OK:", r.read().decode())
except Exception as e:
    print("HEALTH FAIL:", e)
    print((BK / "api.log").read_text(encoding="utf-8", errors="replace")[:800] if (BK / "api.log").exists() else "")
''', encoding="utf-8")
steps.append(("boot.py", 0))

print("=== steps:", steps)
total = sum(f.stat().st_size for f in BK.rglob("*") if f.is_file())
print(f"backend bundle: {total/1e6:.1f} MB")
