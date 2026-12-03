import os, subprocess
# 模拟 server 内部环境: boot.py 传了哪些, compose 收到哪些
print("ZHG_FFPROBE =", os.environ.get("ZHG_FFPROBE"))
print("ZHG_FONT =", os.environ.get("ZHG_FONT"))
r = subprocess.run([os.environ.get("ZHG_FFPROBE", "ffprobe"), "-version"],
                   capture_output=True, text=True)
print("ffprobe rc:", r.returncode, (r.stdout or r.stderr)[:80])
