import os, signal, subprocess, sys
# 启动 uvicorn, 10秒后自杀, 全部输出落盘
p = subprocess.Popen(
    [sys.executable, "-m", "uvicorn", "server:app", "--host", "127.0.0.1", "--port", "8765"],
    cwd=os.path.dirname(os.path.abspath(__file__)),
    stdout=open("/tmp/zhg_api.log", "w"), stderr=subprocess.STDOUT)
import time; time.sleep(10)
if p.poll() is None:
    p.send_signal(signal.SIGTERM)
    print("alive after 10s -> likely OK, log:")
else:
    print(f"DIED rc={p.returncode}, log:")
print(open("/tmp/zhg_api.log").read()[:1500])
