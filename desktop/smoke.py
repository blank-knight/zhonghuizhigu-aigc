import subprocess
r = subprocess.run(["cmd", "/c", "cd /d D:\\zhonghuizhigu\\desktop && node_modules\\.bin\\electron.cmd . --no-sandbox"],
    capture_output=True, text=True, timeout=45,
    executable=r"C:\Windows\System32\cmd.exe")
print("RC:", r.returncode)
print("OUT:", (r.stdout or "")[-400:])
print("ERR:", (r.stderr or "")[-400:])
