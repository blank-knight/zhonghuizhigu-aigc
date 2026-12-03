import subprocess, time, urllib.request, os
# 先杀旧版
for im in ("中汇智谷AIGC.exe", "python.exe"):
    subprocess.run(["cmd", "/c", f"taskkill /F /IM {im}"], capture_output=True)
time.sleep(2)
# 装 0.1.1 (oneClick 覆盖安装)
r = subprocess.run(["cmd", "/c", r"D:\zhonghuizhigu\desktop\release\中汇智谷AIGC-Setup-0.1.1.exe /S"],
                   capture_output=True, timeout=600, executable=r"C:\Windows\System32\cmd.exe")
print("install rc:", r.returncode)
appdata = os.path.expandvars(r"%LOCALAPPDATA%\Programs\zhg-aigc")
boot = os.path.join(appdata, "resources", "backend", "boot.py")
for i in range(60):
    time.sleep(5)
    if os.path.exists(boot):
        # 验 boot 是新版 (进程内 uvicorn)
        s = open(boot, encoding="utf-8").read()
        print(f"[{(i+1)*5}s] boot has in-process uvicorn:", "uvicorn.run" in s, "| ZHG_UI:", "ZHG_UI" in s)
        break
else:
    print("boot not found"); raise SystemExit
# 等安装器拉起 electron → 探服务+UI
for i in range(24):
    time.sleep(3)
    try:
        urllib.request.urlopen("http://127.0.0.1:8899/api/health", timeout=3)
        ui = urllib.request.urlopen("http://127.0.0.1:8899/", timeout=3)
        print(f"HEALTH+UI OK ({(i+1)*3}s):", ui.status)
        break
    except Exception:
        if i == 23:
            print("service never up — need manual launch")
            subprocess.Popen([os.path.join(appdata, "中汇智谷AIGC.exe")], cwd=appdata)
            time.sleep(12)
            ui = urllib.request.urlopen("http://127.0.0.1:8899/", timeout=3)
            print("manual launch UI:", ui.status)
