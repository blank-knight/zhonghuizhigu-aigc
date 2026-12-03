import subprocess, os
from pathlib import Path
FF = r"D:\zhonghuizhigu\desktop\backend\ffmpeg\ffmpeg.exe"
BK = r"D:\zhonghuizhigu\desktop\backend"
tf = Path(BK) / "outputs" / "_smoke_subs" / "sub000.txt"
tf.parent.mkdir(parents=True, exist_ok=True)
tf.write_text("便携版独立测试", encoding="utf-8")

def run(tag, vf):
    r = subprocess.run([FF, "-y", "-v", "error", "-i", BK + r"\silent_video.mp4",
                        "-t", "1", "-vf", vf, "-c:v", "libx264", "-preset", "veryfast",
                        BK + r"\outputs\_t.mp4"],
                       capture_output=True, encoding="utf-8", errors="replace", timeout=60)
    ok = os.path.exists(BK + r"\outputs\_t.mp4") and os.path.getsize(BK + r"\outputs\_t.mp4") > 0
    if os.path.exists(BK + r"\outputs\_t.mp4"):
        os.remove(BK + r"\outputs\_t.mp4")
    print(f"{tag:34s} rc={r.returncode} out={'Y' if ok else 'N'} err={(r.stderr or '')[:90]!r}")

font = "D\\:/zhonghuizhigu/desktop/backend/fonts/SourceHanSansCN-Normal.ttf"
tfp = "D\\:/zhonghuizhigu/desktop/backend/outputs/_smoke_subs/sub000.txt"

run("1 text=直中文", f"drawtext=fontfile='{font}':text='测试':fontsize=52:fontcolor=white:x=100:y=200:expansion=none")
run("2 textfile=单条", f"drawtext=fontfile='{font}':textfile='{tfp}':fontsize=52:fontcolor=white:x=100:y=200:expansion=none")
run("3 textfile+enable", f"drawtext=fontfile='{font}':textfile='{tfp}':fontsize=52:fontcolor=white:x=100:y=200:expansion=none:enable='between(t,0.000,2.500)'")
run("4 两条textfile串联", f"drawtext=fontfile='{font}':textfile='{tfp}':fontsize=52:fontcolor=white:x=100:y=200:expansion=none:enable='between(t,0.000,2.500)',drawtext=fontfile='{font}':textfile='{tfp}':fontsize=52:fontcolor=white:x=100:y=400:expansion=none:enable='between(t,2.500,5.900)'")
