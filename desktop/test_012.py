import subprocess, time, urllib.request, os
for im in ("中汇智谷AIGC.exe", "python.exe"):
    subprocess.run(["cmd", "/c", f"taskkill /F /IM {im}"], capture_output=True)
time.sleep(2)
r = subprocess.run(["cmd", "/c", r"D:\zhonghuizhigu\desktop\release\中汇智谷AIGC-Setup-0.1.2.exe /S"],
                   capture_output=True, timeout=600, executable=r"C:\Windows\System32\cmd.exe")
print("install rc:", r.returncode)
appdata = os.path.expandvars(r"%LOCALAPPDATA%\Programs\zhg-aigc")
base = os.path.join(appdata, "resources", "backend", "silent_video.mp4")
for i in range(60):
    time.sleep(5)
    if os.path.exists(base):
        print(f"[{(i+1)*5}s] base video size:", os.path.getsize(base))
        break
# 拉起 + 全流程(默认底板=老板视频)
exe = os.path.join(appdata, "中汇智谷AIGC.exe")
subprocess.Popen([exe], cwd=appdata)
for i in range(24):
    time.sleep(3)
    try:
        urllib.request.urlopen("http://127.0.0.1:8899/api/health", timeout=3)
        ui = urllib.request.urlopen("http://127.0.0.1:8899/", timeout=3)
        print(f"HEALTH+UI OK ({(i+1)*3}s)")
        break
    except Exception:
        if i == 23: raise SystemExit("never up")
import json
req = urllib.request.Request("http://127.0.0.1:8899/api/generate",
    data=json.dumps({"mode": "text", "text": "零点一点二终测。默认底板已是专属形象，开箱即用。中汇智谷，让创作更简单！"}).encode(),
    headers={"Content-Type": "application/json"})
tid = json.loads(urllib.request.urlopen(req, timeout=10).read())["task_id"]
print("task:", tid)
time.sleep(45)
t = json.loads(urllib.request.urlopen("http://127.0.0.1:8899/api/tasks", timeout=5).read())[0]
print(t["status"], t["note"], t.get("result"))
