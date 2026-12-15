#!/usr/bin/env python3
"""链路3: 口播毛片 → 词级转录 → 自动粗剪 → 剪辑台可用的任务目录

用法:
  python roughcut.py --video <毛片路径> --out <任务目录> [--silence 0.4] [--lang zh] [--model small]

产出(与 generate 任务同构, 剪辑台/重合成直接可用):
  base.mp4      粗剪底板(竖屏 720x1280 cover 归一, 无音轨) — recompose 真素材模式按句集同步裁切
  voice.mp3     粗剪音频(切口 40ms 淡入出防爆音)
  voice.srt     新时间轴句级字幕(与 base/voice 同轴)
  script.txt    转写全文(仅保留句)
  words.json    词级时间戳(原始)
  cutplan.json  剪辑方案: 保留区间 + 每处删减的原因(可审计)
  roughcut.json 任务标记 {mode:"roughcut", stats, source}

粗剪规则(v1 启发式, 零 LLM):
  1. 头尾废帧: 首词前留 0.15s, 末词后留 0.30s, 其余砍掉
  2. 停顿收紧: 句间静音 > --silence 时, 收到 ≈0.32s(lead 0.12 + trail 0.20)
  3. 坏 take: 前句被后句以相同 6 字前缀重说 → 前句整句删(口播重录模式)
  4. 碎片: 无标点短碎片(<4字)并入邻句; 纯语气词(嗯/呃/啊…)删除
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

# 国内网络: HF 直连不可达时走镜像(必须在 import huggingface 系列之前)
os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")

FFMPEG = os.environ.get("ZHG_FFMPEG", "ffmpeg")
FFPROBE = os.environ.get("ZHG_FFPROBE", "ffprobe")
ASR_MODEL = os.environ.get("ZHG_ASR_MODEL", "small")

END_PUNCT = set("。！？!?；;")
ALL_PUNCT = "，。！？!?；;：:、…,. \u3000"
FILLERS = {"嗯", "呃", "啊", "额", "哦", "唉", "喂"}

# 句间保留的静音(收紧后)
LEAD_PAD = 0.12   # 句首向静音里的延伸
TRAIL_PAD = 0.20  # 句尾向静音里的延伸
HEAD_PAD = 0.15   # 片头保留
TAIL_PAD = 0.30   # 片尾保留
FADE_MS = 40      # 切口淡入出(防爆音)


def run(cmd, **kw):
    r = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if r.returncode != 0:
        raise RuntimeError(f"ffmpeg 失败: {r.stderr[-500:]}")
    return r


def ffprobe_duration(path: Path) -> float:
    r = subprocess.run([FFPROBE, "-v", "error", "-show_entries", "format=duration",
                        "-of", "default=nw=1:nk=1", str(path)],
                       capture_output=True, text=True, check=True)
    return float(r.stdout.strip())


def fmt_srt(t):
    ms = int(round(t * 1000))
    h, rem = divmod(ms, 3600000)
    m, rem = divmod(rem, 60000)
    s, ms = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


# ---------- 1. 转录 ----------

def transcribe(video: Path, work_dir: Path, lang: str, model_name: str) -> list[dict]:
    """返回词列表 [{t,s,e}] (t=去标点正文); 临时 wav 落任务目录(勿写共享 uploads, 防并发同名碰撞)"""
    wav = work_dir / ".asr.wav"
    run([FFMPEG, "-y", "-i", str(video), "-vn", "-ac", "1", "-ar", "16000",
         "-c:a", "pcm_s16le", str(wav)])
    try:
        from faster_whisper import WhisperModel
        model = WhisperModel(model_name, device="cpu", compute_type="int8")
        segments, info = model.transcribe(
            str(wav), language=None if lang == "auto" else lang,
            vad_filter=True, word_timestamps=True,
            # 简体钉子(12-16 实测): small 模型中文默认蹦繁体(視頻/裡/腳本), initial_prompt 偏置回简体
            initial_prompt="以下是关于视频剪辑软件的普通话简体中文口播，正确使用简体中文与标点。",
            vad_parameters={"min_silence_duration_ms": 250})
        words = []
        for seg in segments:
            for w in (seg.words or []):
                t = "".join(ch for ch in (w.word or "").strip() if ch not in ALL_PUNCT)
                if t:
                    words.append({"t": t, "s": round(float(w.start), 3), "e": round(float(w.end), 3)})
        if not words:
            raise RuntimeError("未检测到语音(转录词数为 0)")
        return words
    finally:
        wav.unlink(missing_ok=True)


# ---------- 2. 分句 + 剪辑方案 ----------

def group_sentences(words: list[dict], gap_break: float = 0.55) -> list[dict]:
    """词 → 句: 标点句末/长停顿处断句; 无标点短碎片并入邻句"""
    sents: list[dict] = []
    cur: list[dict] = []

    def flush():
        nonlocal cur
        if cur:
            sents.append({"words": cur, "start": cur[0]["s"], "end": cur[-1]["e"],
                          "text": "".join(w["t"] for w in cur)})
            cur = []

    prev_end = None
    for w in words:
        if prev_end is not None and w["s"] - prev_end > gap_break:
            flush()
        cur.append(w)
        prev_end = w["e"]
    flush()

    # 碎片合并: 无句末标点的 <4 字句并入前句(无前句并入后句)
    merged: list[dict] = []
    for s in sents:
        if len(s["text"]) < 4:
            if merged:
                merged[-1]["words"] += s["words"]
                merged[-1]["end"] = s["end"]
                merged[-1]["text"] += s["text"]
            else:
                merged.append(s)
        else:
            merged.append(s)
    # 剩余孤立短句(前面没有可并的)尝试并入后句
    out: list[dict] = []
    for s in merged:
        if len(s["text"]) < 3 and out:
            out[-1]["words"] += s["words"]
            out[-1]["end"] = s["end"]
            out[-1]["text"] += s["text"]
        else:
            out.append(s)
    return out


def plan_cuts(sents: list[dict], silence: float, media_dur: float) -> tuple[list, list]:
    """返回 (ranges, dropped)。ranges=保留区间(区间内含一组相邻句), dropped=删减记录。

    组段规则: 相邻保留句之间静音 <= silence → 不切(整段连播);
    > silence → 切开, 两侧各留 LEAD/TRAIL 垫(共 ~0.32s)。
    """
    n = len(sents)
    drop = [False] * n
    dropped = []

    # 坏 take: 前句被后句同前缀重说 → 删前句
    for i in range(n):
        a = sents[i]["text"]
        if len(a) < 5:
            continue
        pref = a[:6]
        for j in range(i + 1, min(n, i + 10)):
            if sents[j]["start"] - sents[i]["end"] > 45:
                break
            b = sents[j]["text"]
            if len(b) >= 5 and b != a and b.startswith(pref):
                drop[i] = True
                dropped.append({"text": a, "at": round(sents[i]["start"], 2), "reason": "retake"})
                break
    # 纯语气词
    for i, s in enumerate(sents):
        if not drop[i] and (s["text"] in FILLERS or (len(s["text"]) <= 2 and s["end"] - s["start"] < 0.8)):
            drop[i] = True
            dropped.append({"text": s["text"], "at": round(s["start"], 2), "reason": "filler"})

    kept = [s for i, s in enumerate(sents) if not drop[i]]
    if not kept:
        raise RuntimeError("粗剪后无有效句(全部被判定为坏 take/语气词)")

    # 组段: 静音 <= silence 的相邻句并入同一保留区间
    groups: list[list[dict]] = [[kept[0]]]
    for prev, s in zip(kept, kept[1:]):
        gap = s["start"] - prev["end"]
        if gap <= silence:
            groups[-1].append(s)
        else:
            groups.append([s])

    ranges = []
    for gi, g in enumerate(groups):
        first, last = g[0], g[-1]
        lead = HEAD_PAD if gi == 0 else LEAD_PAD
        trail = TAIL_PAD if gi == len(groups) - 1 else TRAIL_PAD
        a = max(0.0, first["start"] - lead)
        b = min(media_dur, last["end"] + trail)
        if ranges and a < ranges[-1]["b"] + 0.01:
            a = ranges[-1]["b"] + 0.01
        if b <= a:
            b = a + 0.05
        removed = a - (ranges[-1]["b"] if ranges else 0.0)
        reason = "keep" if removed <= 0.05 else f"cut {removed:.2f}s"
        ranges.append({"a": round(a, 3), "b": round(b, 3), "reason": reason,
                       "text": "".join(s["text"] for s in g), "sents": g})
    return ranges, dropped


# ---------- 3. 渲染 ----------

def render(video: Path, out_dir: Path, ranges: list, width: int, height: int):
    """base.mp4(视频, 竖屏归一) + voice.mp3(音频, 切口淡入出)"""
    n = len(ranges)

    # 视频链: trim → setpts → concat → 竖屏 cover
    vparts, vlabels = [], []
    for i, r in enumerate(ranges):
        vparts.append(f"[0:v]trim=start={r['a']:.3f}:end={r['b']:.3f},"
                      f"setpts=PTS-STARTPTS[v{i}]")
        vlabels.append(f"[v{i}]")
    if n > 1:
        vparts.append("".join(vlabels) + f"concat=n={n}:v=1:a=0[vc]")
        vsrc = "[vc]"
    else:
        vsrc = "[v0]"
    vparts.append(f"{vsrc}scale={width}:{height}:force_original_aspect_ratio=increase,"
                  f"crop={width}:{height},setsar=1,format=yuv420p[vout]")
    vf = out_dir / ".vfilter.txt"
    try:
        vf.write_text(";".join(vparts), encoding="utf-8")
        run([FFMPEG, "-y", "-i", str(video), "-filter_complex_script", str(vf),
             "-map", "[vout]", "-an", "-c:v", "libx264", "-preset", "veryfast",
             "-crf", "20", "-movflags", "+faststart", str(out_dir / "base.mp4")])
    finally:
        vf.unlink(missing_ok=True)

    # 音频链: atrim → asetpts → 切口 40ms 淡入出 → concat
    aparts, alabels = [], []
    for i, r in enumerate(ranges):
        d = r["b"] - r["a"]
        aparts.append(f"[0:a]atrim=start={r['a']:.3f}:end={r['b']:.3f},asetpts=PTS-STARTPTS,"
                      f"afade=t=in:st=0:d={FADE_MS / 1000:.3f},"
                      f"afade=t=out:st={max(0.0, d - FADE_MS / 1000):.3f}:d={FADE_MS / 1000:.3f}[a{i}]")
        alabels.append(f"[a{i}]")
    if n > 1:
        aparts.append("".join(alabels) + f"concat=n={n}:v=0:a=1[aout]")
        asrc = "[aout]"
    else:
        asrc = "[a0]"
    af = out_dir / ".afilter.txt"
    try:
        af.write_text(";".join(aparts), encoding="utf-8")
        run([FFMPEG, "-y", "-i", str(video), "-filter_complex_script", str(af),
             "-map", asrc, "-c:a", "libmp3lame", "-q:a", "2", str(out_dir / "voice.mp3")])
    finally:
        af.unlink(missing_ok=True)


# ---------- main ----------

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--video", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--silence", type=float, default=0.4)
    ap.add_argument("--lang", default="zh")
    ap.add_argument("--model", default=ASR_MODEL)
    ap.add_argument("--width", type=int, default=720)
    ap.add_argument("--height", type=int, default=1280)
    a = ap.parse_args()

    try:
        _run_pipeline(a)
    except Exception as e:
        # 业务错误以 ok:false JSON 收口(服务端转任务 error), 不抛裸栈给用户
        print(json.dumps({"ok": False, "error": str(e)[:200]}, ensure_ascii=False))


def _run_pipeline(a):
    video, out_dir = Path(a.video), Path(a.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    t0 = time.time()

    dur = ffprobe_duration(video)
    words = transcribe(video, out_dir, a.lang, a.model)
    sents = group_sentences(words)
    ranges, dropped = plan_cuts(sents, a.silence, dur)

    # 渲染
    render(video, out_dir, ranges, a.width, a.height)

    # 新时间轴 srt(与 base/voice 同轴; 句时间=区间内偏移映射) + 全文 + 词级数据 + 方案落盘
    lines, t = [], 0.0
    kept_sents = []
    for r in ranges:
        for s in r["sents"]:
            ns, ne = t + (s["start"] - r["a"]), t + (s["end"] - r["a"])
            lines.append(f"{len(lines) + 1}\n{fmt_srt(ns)} --> {fmt_srt(ne)}\n{s['text']}\n")
            kept_sents.append(s)
        t += r["b"] - r["a"]
    (out_dir / "voice.srt").write_text("\n".join(lines), encoding="utf-8")
    (out_dir / "script.txt").write_text("\n".join(s["text"] for s in kept_sents), encoding="utf-8")
    (out_dir / "words.json").write_text(json.dumps(words, ensure_ascii=False), encoding="utf-8")

    out_dur = ffprobe_duration(out_dir / "voice.mp3")
    removed = round(dur - out_dur, 2)
    stats = {"src_dur": round(dur, 2), "out_dur": round(out_dur, 2),
             "sentences": len(ranges), "dropped": len(dropped),
             "removed_sec": removed, "words": len(words),
             "model": a.model, "cost_sec": round(time.time() - t0, 1)}
    (out_dir / "cutplan.json").write_text(
        json.dumps({"ranges": ranges, "dropped": dropped, "stats": stats}, ensure_ascii=False, indent=1),
        encoding="utf-8")
    (out_dir / "roughcut.json").write_text(
        json.dumps({"mode": "roughcut", "source": video.name, "stats": stats,
                    "silence": a.silence, "lang": a.lang}, ensure_ascii=False, indent=1),
        encoding="utf-8")

    print("[roughcut] 句=" + str(len(ranges)) + f" 删{removed:.1f}s 坏take/{len(dropped)}处")
    print(json.dumps({"ok": True, **stats}))


if __name__ == "__main__":
    main()
