import subprocess, time, urllib.request, os
exe = r"C:\Users\84673\AppData\Local\Programs\zhg-aigc\中汇智谷AIGC.exe"
p = subprocess.Popen([exe], cwd=os.path.dirname(exe))
print("pid:", p.pid)
for i in range(25):
    time.sleep(3)
    try:
        h = urllib.request.urlopen("http://127.0.0.1:8899/api/health", timeout=3)
        print(f"HEALTH {(i+1)*3}s:", h.read().decode())
        r = urllib.request.urlopen("http://127.0.0.1:8899/", timeout=3)
        body = r.read(200)
        print("UI status:", r.status, body[:60])
        break
    except Exception as e:
        if i == 24:
            print("never up:", e)
            log = r"C:\Users\84673\AppData\Local\Programs\zhg-aigc\resources\backend\api.log"
            print(open(log, encoding="utf-8", errors="replace").read()[-400:])
