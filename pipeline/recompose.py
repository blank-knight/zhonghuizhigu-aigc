"""剪辑台重合成: 选中句集(删/排/改/拆后的 sentences) → 裁切原配音 → 重建 srt → 输出给 compose.py
用法: recompose.py --old <原任务目录> --sentences <sentences.json> --out <新任务目录>
      [--video <原任务 base.mp4>]   # 真素材模式(毛片粗剪): 底板按同一句集裁切重排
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

def cut_video_by_sents(video: Path, segs: list, out: Path):
    """真素材模式: 底板按句集区间裁切并按新顺序 concat(与音频同语义, trim 帧精确)"""
    n = len(segs)
    parts, labels = [], []
    for i, s in enumerate(segs):
        parts.append(f"[0:v]trim=start={s['start']:.3f}:end={s['end']:.3f},"
                     f"setpts=PTS-STARTPTS[v{i}]")
        labels.append(f"[v{i}]")
    if n > 1:
        parts.append("".join(labels) + f"concat=n={n}:v=1:a=0[vc]")
        vsrc = "[vc]"
    else:
        vsrc = "[v0]"
    parts.append(f"{vsrc}format=yuv420p[vout]")
    script = out / ".vfilter.txt"
    script.write_text(";".join(parts), encoding="utf-8")
    try:
        run(["ffmpeg", "-y", "-i", str(video), "-filter_complex_script", str(script),
             "-map", "[vout]", "-an", "-c:v", "libx264", "-preset", "veryfast",
             "-crf", "20", str(out / "base.mp4")])
    finally:
        script.unlink(missing_ok=True)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--old", required=True)
    ap.add_argument("--sentences", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--video", default="",
                    help="真素材模式: 原任务 base.mp4, 按句集同步裁切重排(画面=声音同语义)")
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
    # 4. 真素材模式: 底板按同一句集裁切重排
    if a.video:
        cut_video_by_sents(Path(a.video), segs, out)

    print(json.dumps({"ok": True, "segs": len(segs), "dur": round(t, 2),
                      "base_cut": bool(a.video)}))

if __name__ == "__main__":
    main()
