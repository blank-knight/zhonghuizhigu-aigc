import subprocess
r = subprocess.run(["powershell", "-NoProfile", "-Command",
                    "(Get-Process -Id 32984).ProcessName; (Get-Process -Id 32984).Path"],
                   capture_output=True, text=True, executable=r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe")
print(r.stdout, r.stderr[-200:] if r.stderr else "")
