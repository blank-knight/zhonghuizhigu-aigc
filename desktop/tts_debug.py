import subprocess, os
BK = r"C:\Users\84673\AppData\Local\Programs\zhg-aigc\resources\backend"
os.makedirs(BK + r"\outputs\_ttsdbg", exist_ok=True)
open(BK + r"\outputs\_ttsdbg\script.txt", "w", encoding="utf-8").write("网络诊断测试。")
r = subprocess.run([BK + r"\python\python.exe", BK + r"\pipeline\tts.py",
                    "--script", BK + r"\outputs\_ttsdbg\script.txt",
                    "--outdir", BK + r"\outputs\_ttsdbg"],
                   capture_output=True, encoding="utf-8", errors="replace", timeout=120)
import sys
try: sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception: pass
print("RC:", r.returncode)
print("OUT:", (r.stdout or "")[-300:])
print("ERR:", (r.stderr or "")[-800:])
