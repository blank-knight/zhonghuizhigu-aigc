import subprocess
# 经 cmd /c start 分离 — UNC cwd 问题是 wsl 调 cmd 的, start 内部用新 cwd
ps = 'Start-Process -FilePath "D:\\zhonghuizhigu\\winenv\\Scripts\\python.exe" -ArgumentList \'"D:\\zhonghuizhigu\\desktop\\full_rehearsal.py"\' -WorkingDirectory "D:\\zhonghuizhigu\\desktop" -WindowStyle Hidden -RedirectStandardOutput "D:\\zhonghuizhigu\\desktop\\rehearsal.log" -RedirectStandardError "D:\\zhonghuizhigu\\desktop\\rehearsal_err.log"'
r = subprocess.run(["powershell", "-NoProfile", "-Command", ps],
                   capture_output=True, text=True, timeout=30,
                   executable=r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe")
print("rc:", r.returncode, (r.stderr or "")[-200:] if r.returncode else "launched")
