# -*- coding: utf-8 -*-
"""Windows 侧独立验证: 模拟 Electron 打包态拉起内核 + 全链 API 烟测"""
import os, subprocess, sys, time, json, urllib.request
from pathlib import Path

BK = Path(r"D:\shenglang\desktop\backend")
PORT = 8898
PY = BK / "python" / "python.exe"
DATA = Path(r"D:\shenglang\desktop\test-data")

ENV = dict(os.environ)
for k in list(ENV):
    if k.lower().endswith("_proxy"):
        del ENV[k]
ENV.update({
    "ZHG_ROOT": str(DATA),
    "ZHG_UI": str(BK / "ui"),
    "ZHG_PY": str(PY),
    "ZHG_PIPE": str(BK / "pipeline"),
    "ZHG_FFMPEG_DIR": str(BK / "ffmpeg"),
    "ZHG_FFMPEG": str(BK / "ffmpeg" / "ffmpeg.exe"),
    "ZHG_FFPROBE": str(BK / "ffmpeg" / "ffprobe.exe"),
    "ZHG_FONT": str(BK / "fonts" / "SourceHanSansCN-Normal.ttf"),
    "ZHG_WINPY": str(PY),
    "ZHG_WINPIPE": str(BK / "pipeline" / "win_douyin.py"),
    "ZHG_BASE_VIDEO": str(BK / "demo" / "silent_video.mp4"),
})

def get(path):
    return json.loads(urllib.request.urlopen(f"http://127.0.0.1:{PORT}{path}", timeout=10).read())

def post(path, body):
    r = urllib.request.Request(f"http://127.0.0.1:{PORT}{path}",
        data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(r, timeout=30).read())

print("[1/5] 拉起内核(打包态 env)...")
p = subprocess.Popen([str(PY), "-m", "uvicorn", "server:app", "--host", "127.0.0.1",
                      "--port", str(PORT), "--app-dir", str(BK / "server")],
                     env=ENV, stdout=open(BK.parent / "verify.log", "w", encoding="utf-8"),
                     stderr=subprocess.STDOUT, creationflags=0x08000000)
ok = False
for i in range(30):
    try:
        get("/api/health"); ok = True; break
    except Exception:
        time.sleep(1)
print("  health:", "OK" if ok else "FAIL")
if not ok:
    print(open(BK.parent / "verify.log", encoding="utf-8", errors="replace").read()[-1200:])
    sys.exit(1)

print("[2/5] 静态 UI: index.html / editor.html / assets")
for path, must in [("/", "声浪"), ("/editor.html", "root")]:
    try:
        raw = urllib.request.urlopen(f"http://127.0.0.1:{PORT}{path}", timeout=10).read().decode("utf-8", "replace")
        print(f"  {path}: {'OK' if must in raw else '内容缺失: ' + raw[:80]}")
    except Exception as e:
        print(f"  {path}: FAIL {e}")

print("[3/5] generate 全链(TTS→ffmpeg→质检)...")
t = post("/api/generate", {"mode": "text", "text": "声浪桌面版独立验证。全链路本地渲染,配音字幕成片一次完成,改动看得见撤得回。", "voice": "zh-CN-YunxiNeural"})
tid = t["task_id"]
task = {}
for i in range(60):
    task = get(f"/api/tasks/{tid}")
    if task["status"] in ("done", "error"): break
    time.sleep(2)
print(f"  {task['status']} {task['progress']}% {task['note']}")
if task["status"] != "done": sys.exit(1)

print("[4/5] 产物落 userData 式数据目录 + 媒体路由...")
mp4 = urllib.request.urlopen(f"http://127.0.0.1:{PORT}/api/media/{tid}/final.mp4", timeout=30).read()
srt = urllib.request.urlopen(f"http://127.0.0.1:{PORT}/api/media/{tid}/voice.srt", timeout=10).read().decode()
print(f"  final.mp4 {len(mp4)}B, srt {len(srt)}ch, data dir: {(DATA / 'outputs').exists()}")

print("[5/5] 关键: 收尾清理")
subprocess.run(["taskkill", "/pid", str(p.pid), "/T", "/F"], capture_output=True)
time.sleep(1)
import socket
s = socket.socket()
s.settimeout(1)
alive = None
try:
    alive = s.connect_ex(("127.0.0.1", PORT)) == 0
finally:
    s.close()
print("  端口已释放:", not alive)
print("\nALL GREEN" if not alive else "\nFAIL: 端口残留")
sys.exit(0 if not alive else 1)
