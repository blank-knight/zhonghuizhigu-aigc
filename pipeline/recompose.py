"""剪辑台重合成: 选中句集(删/排/改/拆后的 sentences) → 裁切原配音 → 重建 srt → 输出给 compose.py
用法: recompose.py --old <原任务目录> --sentences <sentences.json> --out <新任务目录>
sentences.json = [{"start":12.3,"end":15.8,"text":"..."}, ...]  (start/end=原音频秒)
"""
import argparse, json, subprocess, sys
from pathlib import Path

def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"ffmpeg 失败: {r.stderr[-400:]}")
    return r

def fmt_srt(t):
    ms = int(round(t * 1000))
    h, rem = divmod(ms, 3600000)
    m, rem = divmod(rem, 60000)
    s, ms = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--old", required=True)
    ap.add_argument("--sentences", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    old, out = Path(a.old), Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    segs = json.load(open(a.sentences, encoding="utf-8"))
    if not segs:
        raise RuntimeError("句集为空")

    # 1. 按原区间裁切(统一重编码, concat 安全)
    seg_files = []
    for i, s in enumerate(segs):
        seg = out / f"seg_{i:03d}.mp3"
        run(["ffmpeg", "-y", "-ss", f"{s['start']:.3f}", "-to", f"{s['end']:.3f}",
             "-i", str(old / "voice.mp3"), "-vn", "-acodec", "libmp3lame", "-q:a", "2", str(seg)])
        seg_files.append(seg)

    # 2. concat 重编码成新 voice.mp3
    lst = out / "concat.txt"
    lst.write_text("\n".join(f"file '{f.name}'" for f in seg_files), encoding="utf-8")
    run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(lst),
         "-c:a", "libmp3lame", "-q:a", "2", str(out / "voice.mp3")])
    for f in seg_files:
        f.unlink()
    lst.unlink()

    # 3. 重建 srt(按新累计时间轴)
    lines, t = [], 0.0
    for i, s in enumerate(segs, 1):
        d = s["end"] - s["start"]
        lines.append(f"{i}\n{fmt_srt(t)} --> {fmt_srt(t + d)}\n{s['text']}\n")
        t += d
    (out / "voice.srt").write_text("\n".join(lines), encoding="utf-8")
    print(json.dumps({"ok": True, "segs": len(segs), "dur": round(t, 2)}))

if __name__ == "__main__":
    main()
