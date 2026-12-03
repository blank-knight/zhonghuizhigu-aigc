import subprocess, os
env = dict(os.environ)
env["ELECTRON_CACHE"] = r"D:\electron-cache"
env["ELECTRON_MIRROR"] = "https://npmmirror.com/mirrors/electron/"
env["ELECTRON_BUILDER_BINARIES_MIRROR"] = "https://npmmirror.com/mirrors/electron-builder-binaries/"
r = subprocess.run(["cmd", "/c",
    "cd /d D:\\zhonghuizhigu\\desktop && D:\\nodeJS\\npm.cmd install --no-audit --no-fund --loglevel=error --registry=https://registry.npmmirror.com"],
    capture_output=True, text=True, timeout=1800, env=env,
    executable=r"C:\Windows\System32\cmd.exe")
print("RC:", r.returncode)
print(r.stdout[-500:])
print(r.stderr[-500:] if r.stderr else "")
