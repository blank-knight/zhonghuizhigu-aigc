import subprocess, os, zipfile, shutil
from pathlib import Path
D = Path(r"D:\zhonghuizhigu\desktop")
url = "https://github.com/BtbN/FFmpeg-Builds/releases/download/autobuild-6.1/ffmpeg-6.1-latest-win64-gpl.zip"
z = D / "ff61.zip"
if z.exists():
    z.unlink()
r = subprocess.run(["cmd", "/c", f"curl -sL --max-time 480 -o {z} {url}"],
                   capture_output=True, text=True, timeout=500,
                   executable=r"C:\Windows\System32\cmd.exe")
sz = z.stat().st_size if z.exists() else -1
print("dl rc:", r.returncode, "size:", sz)
if sz < 50_000_000:
    raise SystemExit("download failed")
tmp = D / "ff61_extract"
if tmp.exists():
    shutil.rmtree(tmp)
with zipfile.ZipFile(z) as zf:
    for n in zf.namelist():
        if n.endswith(("ffmpeg.exe", "ffprobe.exe")):
            zf.extract(n, tmp)
            print("got:", n)
dst = D / "backend" / "ffmpeg"
for f in dst.glob("*.exe"):
    f.unlink()
for exe in tmp.rglob("*.exe"):
    shutil.copy2(exe, dst / exe.name)
print("ver:", subprocess.run([str(dst / "ffmpeg.exe"), "-version"],
      capture_output=True, text=True).stdout.splitlines()[0][:60])
