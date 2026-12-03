import subprocess, time, urllib.request
# 静默安装 oneClick NSIS → 等 backend 拉起 → 探健康
r = subprocess.run(["cmd", "/c", r"D:\zhonghuizhigu\desktop\release\中汇智谷AIGC-Setup-0.1.0.exe /S"],
                   capture_output=True, text=True, timeout=600,
                   executable=r"C:\Windows\System32\cmd.exe")
print("install rc:", r.returncode)
# NSIS /S 异步, 轮询安装目录出现 + 服务起来
import os
appdata = os.path.expandvars(r"%LOCALAPPDATA%\Programs\中汇智谷AIGC")
for i in range(60):
    time.sleep(5)
    exe = os.path.join(appdata, "中汇智谷AIGC.exe")
    if os.path.exists(exe):
        print("installed at:", exe, f"({(i+1)*5}s)")
        break
else:
    print("install dir NOT found:", appdata)
    raise SystemExit
time.sleep(8)  # 给 electron 拉后端的时间
try:
    h = urllib.request.urlopen("http://127.0.0.1:8899/api/health", timeout=5)
    print("HEALTH:", h.read().decode())
except Exception as e:
    print("HEALTH FAIL:", e)
    # 看 electron 是否起了
    r2 = subprocess.run(["cmd", "/c", "tasklist | findstr 中汇智谷AIGC"],
                        capture_output=True, text=True)
    print("proc:", (r2.stdout or "")[:200])
