import os, subprocess, sys, time
# 正式启动器: uvicorn 后台化, PID+日志落盘, 健康探测
PORT = int(os.environ.get("ZHG_PORT", "8899"))
LOG = os.environ.get("ZHG_LOG", "/tmp/zhg_api.log")
PIDF = os.environ.get("ZHG_PIDF", "/tmp/zhg_api.pid")
# 关键: 清代理 — WSL 环境的 HTTP_PROXY 指向台湾节点, edge-tts/抖音都会被污染
ENV = {k: v for k, v in os.environ.items()
       if not k.lower().endswith("_proxy") and k != "NO_PROXY"}
if os.path.exists(PIDF):
    try:
        old = int(open(PIDF).read().strip())
        os.kill(old, 15)
        time.sleep(1)
    except Exception:
        pass
cwd = os.path.dirname(os.path.abspath(__file__))
p = subprocess.Popen(
    [sys.executable, "-m", "uvicorn", "server:app", "--host", "127.0.0.1", "--port", str(PORT)],
    cwd=cwd, env=ENV, stdout=open(LOG, "w"), stderr=subprocess.STDOUT,
    start_new_session=True)
open(PIDF, "w").write(str(p.pid))
time.sleep(4)
import urllib.request
try:
    r = urllib.request.urlopen(f"http://127.0.0.1:{PORT}/api/health", timeout=3)
    print("HEALTH OK:", r.read().decode())
except Exception as e:
    print("HEALTH FAIL:", e)
    print(open(LOG).read()[:800])
