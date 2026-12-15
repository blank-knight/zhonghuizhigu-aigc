# -*- coding: utf-8 -*-
"""声浪 v2 启动器: uvicorn 后台化 + 健康探测
开发(WSL)与打包(Windows)同源: 所有路径/端口/密钥经 ZHG_* 环境变量注入。
开发态: ZHG_PORT=8901 ZHG_ROOT=<repo>/dev-data ZHG_KEY_FILE=~/dev-slg.key 可选
"""
import os, subprocess, sys, time

PORT = int(os.environ.get("ZHG_PORT", "8901"))
# 多实例坑(12-16 实锤): PID/LOG 不分端口 → 起 8905 时 SIGTERM 了 8903(共用 slg_api.pid),
# 日志共用还产生 NUL 空洞交错——默认名按端口分家, 单实例行为不变
LOG = os.environ.get("ZHG_LOG", f"/tmp/slg_api_{PORT}.log")
PIDF = os.environ.get("ZHG_PIDF", f"/tmp/slg_api_{PORT}.pid")

# 关键: 清代理 — 开发环境的 HTTP_PROXY 会污染 edge-tts/抖音
ENV = dict(os.environ)
for k in list(ENV):
    if k.lower().endswith("_proxy"):
        del ENV[k]

# 残留进程清理(同端口旧实例 → 假重启坑)
import urllib.request
def _alive():
    try:
        urllib.request.urlopen(f"http://127.0.0.1:{PORT}/api/health", timeout=1)
        return True
    except Exception:
        return False

if os.path.exists(PIDF):
    try:
        old = int(open(PIDF).read().strip())
        os.kill(old, 15)
        for _ in range(20):
            if not _alive(): break
            time.sleep(0.15)
    except Exception:
        pass

cwd = os.path.dirname(os.path.abspath(__file__))
p = subprocess.Popen(
    [sys.executable, "-m", "uvicorn", "server:app", "--host", "127.0.0.1", "--port", str(PORT)],
    cwd=cwd, env=ENV, stdout=open(LOG, "w"), stderr=subprocess.STDOUT,
    start_new_session=True)
open(PIDF, "w").write(str(p.pid))

ok = False
for i in range(30):
    if _alive():
        ok = True
        break
    time.sleep(0.5)
if not ok:
    print("HEALTH FAIL; log tail:")
    try:
        print(open(LOG, encoding="utf-8", errors="replace").read()[-1500:])
    except Exception:
        pass
    sys.exit(1)
print(f"HEALTH OK on {PORT}, pid={p.pid}")
