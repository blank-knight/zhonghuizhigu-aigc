import zipfile, shutil, os, subprocess
from pathlib import Path

D = Path(r"D:\zhonghuizhigu\desktop")
z = D / "ff611b.zip"
tmp = D / "ff_extract"
if tmp.exists():
    shutil.rmtree(tmp)
tmp.mkdir()

with zipfile.ZipFile(z) as zf:
    names = [n for n in zf.namelist() if n.endswith((".exe",))]
    print("exes:", [n.split("/")[-1] for n in names][:6])
    # 找 bin 下的 ffmpeg/ffprobe
    for n in names:
        base = n.split("/")[-1]
        if base in ("ffmpeg.exe", "ffprobe.exe"):
            zf.extract(n, tmp)
            print("extracted:", n)

# 定位解出来的文件
ff = next(tmp.rglob("ffmpeg.exe"))
fp = next(tmp.rglob("ffprobe.exe"))
print("found:", ff, fp)

# 替换 backend/ffmpeg
dst = D / "backend" / "ffmpeg"
for f in dst.glob("*.exe"):
    f.unlink()
shutil.copy2(ff, dst / "ffmpeg.exe")
shutil.copy2(fp, dst / "ffprobe.exe")

# 版本 + drawtext 中文测试 (不带 FONTCONFIG_FILE, 纯 freetype)
r = subprocess.run([str(dst / "ffmpeg.exe"), "-version"], capture_output=True, text=True, timeout=15)
print("ver:", r.stdout.splitlines()[0])

env = dict(os.environ)
env.pop("FONTCONFIG_FILE", None)
outmp4 = D / "backend" / "outputs" / "font_test2.mp4"
r = subprocess.run([str(dst / "ffmpeg.exe"), "-y",
    "-i", r"D:\zhonghuizhigu\desktop\backend\silent_video.mp4",
    "-vf", "drawtext=fontfile='D\\:\\zhonghuizhigu\\desktop\\backend\\fonts\\SourceHanSansCN-Normal.ttf':text='中汇智谷测试':fontsize=52:fontcolor=white:x=100:y=200:expansion=none",
    "-t", "1", "-c:v", "libx264", "-preset", "veryfast", str(outmp4)],
    capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, timeout=60)
print("drawtext rc:", r.returncode)
print("out exists:", outmp4.exists(), outmp4.stat().st_size if outmp4.exists() else 0)
if r.returncode != 0:
    print("stderr tail:", (r.stderr or "")[-300:])
