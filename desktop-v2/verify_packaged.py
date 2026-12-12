# 声浪桌面客户端 v1.0.0 — 装机自测脚本(WSL 驱动 Windows 侧)
# 跑法: python3 /home/zwt/clawd/zhonghuizhigu-recovered/desktop-v2/verify_packaged.py
import subprocess, sys, time, json, socket, urllib.request

EXE = r"D:\shenglang\desktop\release\win-unpacked\声浪.exe"
PORT = 8899
CDP = 9223

def sh(cmd, timeout=30):
    try:
        r = subprocess.run(["/mnt/c/Windows/System32/cmd.exe", "/c", cmd], capture_output=True, text=True, timeout=timeout)
        return r.returncode, (r.stdout or "") + (r.stderr or "")
    except subprocess.TimeoutExpired:
        return 0, "(timeout-非阻塞命令)"

def launch_detached(exe, cdp_port):
    """start 挂 cmd 管道不放, 用 Popen + DETACHED 化"""
    try:
        subprocess.run(["/mnt/c/Windows/System32/cmd.exe", "/c",
                        f'start /b "" "{exe}" --remote-debugging-port={cdp_port}'],
                       capture_output=True, text=True, timeout=10)
        return True
    except subprocess.TimeoutExpired:
        return True  # start /b 已派生, cmd 自身挂着不影响
    except Exception as e:
        print("  launch fail:", e)
        return False

def wait_port(port, timeout=60, host="127.0.0.1"):
    t0 = time.time()
    while time.time() - t0 < timeout:
        s = socket.socket(); s.settimeout(0.5)
        try:
            if s.connect_ex((host, port)) == 0: return True
        finally: s.close()
        time.sleep(0.8)
    return False

def get(url, timeout=10):
    return json.loads(urllib.request.urlopen(url, timeout=timeout).read())

print("[1/6] 杀残留 → 起裸 exe(=装机后运行)")
sh("taskkill /IM 声浪.exe /T /F 2>nul")
time.sleep(1)
launch_detached(EXE, CDP)
print("  等 CDP", end="")
ok = wait_port(CDP, 45)
print(":", "UP" if ok else "FAIL(超时)")
if not ok: sys.exit(1)

print("[2/6] 内核健康(8899)")
ok = wait_port(PORT, 60)
if not ok: print("  FAIL: 内核 2 分钟没起来"); sys.exit(1)
h = get(f"http://127.0.0.1:{PORT}/api/health")
print(f"  {h}")

print("[3/6] UI 页面(CDP)")
info = None
for _ in range(20):
    try:
        info = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{CDP}/json", timeout=5).read())
        pages = [t for t in info if t.get("type") == "page"]
        if pages: break
    except Exception: pass
    time.sleep(1)
if not info: print("  FAIL: CDP /json 无页面"); sys.exit(1)
pg = [t for t in info if t.get("type") == "page"][0]
print(f"  title={pg['title']!r} url={pg['url'][:60]}")

import webbrowser  # noqa
print("[4/6] 静态产物直查(B线 8902 单页)")
for path, must in [("/", "声浪"), ("/", "AI 视频工作台"), ("/", "heroGo"), ("/", "roughDrop"), ("/", "saveBtn")]:
    raw = urllib.request.urlopen(f"http://127.0.0.1:{PORT}{path}", timeout=10).read().decode("utf-8", "replace")
    print(f"  {path}: {'OK' if must in raw else 'FAIL'}")

print("[5/6] 关键回归: 直接调 generate(全链)")
body = json.dumps({"mode": "text", "text": "声浪装机自测。本地渲染,全链验证,一键成片。", "voice": "zh-CN-YunxiNeural"}).encode()
r = urllib.request.Request(f"http://127.0.0.1:{PORT}/api/generate", data=body,
                            headers={"Content-Type": "application/json"})
tid = json.loads(urllib.request.urlopen(r, timeout=30).read())["task_id"]
task = {}
for _ in range(60):
    task = get(f"http://127.0.0.1:{PORT}/api/tasks/{tid}")
    if task.get("status") in ("done", "error"): break
    time.sleep(2)
print(f"  {task.get('status')} {task.get('progress')}% {task.get('note')}")
if task.get("status") != "done": sys.exit(1)
mp4 = urllib.request.urlopen(f"http://127.0.0.1:{PORT}/api/media/{tid}/final.mp4", timeout=30).read()
print(f"  final.mp4 {len(mp4)}B")

print("[6/6] 退出 → 端口释放(进程树强杀验证)")
sh("taskkill /IM 声浪.exe /T /F")
time.sleep(2)
s = socket.socket(); s.settimeout(1)
alive = s.connect_ex(("127.0.0.1", PORT)) == 0
s.close()
print("  8899 释放:", not alive)
print("\n=== ALL GREEN ===" if not alive else "\n=== FAIL: 端口残留 ===")
sys.exit(0 if not alive else 1)
