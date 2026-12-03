import subprocess, os
env = dict(os.environ)
env["ELECTRON_CACHE"] = r"D:\electron-cache"
env["ELECTRON_MIRROR"] = "https://npmmirror.com/mirrors/electron/"
env["ELECTRON_BUILDER_BINARIES_MIRROR"] = "https://npmmirror.com/mirrors/electron-builder-binaries/"
env["PYTHONIOENCODING"] = "utf-8"
env["CSC_IDENTITY_AUTO_DISCOVERY"] = "false"  # 免签名, 绕开 winCodeSign 符号链接权限
# 输出落文件, 不经 python 管道
with open(r"D:\zhonghuizhigu\desktop\builder.log", "w", encoding="utf-8") as log:
    r = subprocess.run(["cmd", "/c",
        "cd /d D:\\zhonghuizhigu\\desktop && node_modules\\.bin\\electron-builder.cmd --win"],
        stdout=log, stderr=subprocess.STDOUT, timeout=1800, env=env,
        executable=r"C:\Windows\System32\cmd.exe")
print("RC:", r.returncode)
