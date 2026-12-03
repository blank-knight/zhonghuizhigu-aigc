import subprocess, time, urllib.request
# 跑便携 boot → 探健康 → 跑一条全流程任务 → 30s 后查状态
r = subprocess.run(["cmd", "/c", r"D:\zhonghuizhigu\desktop\backend\python\python.exe D:\zhonghuizhigu\desktop\backend\boot.py"],
                   capture_output=True, text=True, timeout=60,
                   executable=r"C:\Windows\System32\cmd.exe")
print("boot:", (r.stdout or "")[-200:], (r.stderr or "")[-200:])
time.sleep(2)
try:
    h = urllib.request.urlopen("http://127.0.0.1:8899/api/health", timeout=5)
    print("HEALTH:", h.read().decode())
except Exception as e:
    print("HEALTH FAIL:", e)
    raise SystemExit
req = urllib.request.Request("http://127.0.0.1:8899/api/generate",
    data=b'{"mode":"text","text":"\xe4\xbe\xbf\xe6\x90\xba\xe7\x89\x88\xe7\x8b\xac\xe7\xab\x8b\xe6\xb5\x8b\xe8\xaf\x95\xe3\x80\x82\xe4\xb8\xad\xe6\xb1\x87\xe6\x99\xba\xe8\xb0\xb7\xef\xbc\x8c\xe8\xae\xa9\xe5\x88\x9b\xe4\xbd\x9c\xe6\x9b\xb4\xe7\xae\x80\xe5\x8d\x95\xef\xbc\x81"}',
    headers={"Content-Type": "application/json"})
tid = urllib.request.urlopen(req, timeout=10).read().decode()
print("task:", tid)
time.sleep(45)
import json
t = json.load(urllib.request.urlopen("http://127.0.0.1:8899/api/tasks", timeout=5))
print(json.dumps(t[0], ensure_ascii=False))
