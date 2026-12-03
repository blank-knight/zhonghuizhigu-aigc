import subprocess, time, urllib.request, os, json
t0 = time.time()
def log(msg): print(f"[{time.time()-t0:6.1f}s] {msg}", flush=True)

# ===== 阶段0: 冷启动 (杀干净再拉, 模拟演示日开机第一次双击) =====
for im in ("中汇智谷AIGC.exe", "python.exe"):
    subprocess.run(["cmd", "/c", f"taskkill /F /IM {im}"], capture_output=True)
time.sleep(3)
appdata = os.path.expandvars(r"%LOCALAPPDATA%\Programs\zhg-aigc")
subprocess.Popen([os.path.join(appdata, "中汇智谷AIGC.exe")], cwd=appdata)
log("app launched, waiting for backend...")
for i in range(40):
    time.sleep(1)
    try:
        urllib.request.urlopen("http://127.0.0.1:8899/api/health", timeout=2)
        ui = urllib.request.urlopen("http://127.0.0.1:8899/", timeout=2)
        log(f"COLD START OK (health + UI {ui.status})")
        break
    except Exception:
        if i == 39: raise SystemExit("COLD START FAIL")
        if i % 5 == 0: log(f"  ...waiting {i}s")

def gen(name, payload, expect_s):
    t = time.time()
    req = urllib.request.Request("http://127.0.0.1:8899/api/generate",
        data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"})
    tid = json.loads(urllib.request.urlopen(req, timeout=10).read())["task_id"]
    log(f"{name} submitted: {tid}")
    for _ in range(120):
        time.sleep(2)
        tasks = json.loads(urllib.request.urlopen("http://127.0.0.1:8899/api/tasks", timeout=5).read())
        trec = next(x for x in tasks if x["id"] == tid)
        if trec["status"] in ("done", "error"):
            dur = time.time() - t
            log(f"{name}: {trec['status']} in {dur:.1f}s  note={trec['note'][:40]}")
            return trec
    raise SystemExit(f"{name} TIMEOUT")

# ===== 演示1: text 模板 (默认底板=老板视频) =====
r1 = gen("DEMO1-text", {"mode": "text", "text": "各位朋友大家好。今天给大家演示中汇智谷AIGC一键成片。你看到的画面就是默认形象底板，配上文案，自动配音，自动字幕，三十秒出片。中汇智谷，让创作更简单！"}, 90)

# ===== 演示2: link 王牌 =====
r2 = gen("DEMO2-link", {"mode": "link", "url": "https://www.douyin.com/video/7699695263643913499", "text": "粘贴爆款链接，换上自己的文案，三十秒后它就变成你的口播视频。这就是中汇智谷的效率。"}, 180)

# ===== 演示3: upload 自定义底板 =====
up = subprocess.run(["cmd", "/c",
    r"curl -s -F file=@D:\zhonghuizhigu\demo\boss_video.mp4 http://127.0.0.1:8899/api/upload"],
    capture_output=True, text=True, timeout=60)
bv = json.loads(up.stdout)["base_video"]
log(f"upload base: {bv}")
r3 = gen("DEMO3-upload", {"mode": "text", "text": "上传任意视频当底板，一样一键成片。底板配音字幕，全部按需定制。", "base_video": bv}, 90)

# ===== 阶段5: 关开循环 (僵尸检测) =====
subprocess.run(["cmd", "/c", "taskkill /F /IM 中汇智谷AIGC.exe"], capture_output=True)
time.sleep(4)
r = subprocess.run(["cmd", "/c", "tasklist | findstr python.exe"], capture_output=True, text=True)
log(f"app killed, python residue: {'YES ⚠' if r.stdout.strip() else 'NONE ✓'}")

print("\n===== SUMMARY =====")
for name, r in (("DEMO1", r1), ("DEMO2", r2), ("DEMO3", r3)):
    print(name, r["status"], (r.get("result") or "")[:80])
