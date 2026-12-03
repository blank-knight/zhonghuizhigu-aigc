import subprocess, time, urllib.request, os
exe = r"C:\Users\84673\AppData\Local\Programs\zhg-aigc\中汇智谷AIGC.exe"
p = subprocess.Popen(["cmd", "/c", "start", "", exe], executable=r"C:\Windows\System32\cmd.exe")
print("launched")
for i in range(20):
    time.sleep(3)
    try:
        h = urllib.request.urlopen("http://127.0.0.1:8899/api/health", timeout=3)
        print(f"HEALTH ({(i+1)*3}s):", h.read().decode())
        break
    except Exception:
        if i == 19:
            print("backend never came up")
            # 查 backend 日志
            log = os.path.join(os.environ["LOCALAPPDATA"], r"Programs\zhg-aigc\resources\backend\api.log")
            if os.path.exists(log):
                print(open(log, encoding="utf-8", errors="replace").read()[-500:])
            else:
                print("no api.log at", log)
