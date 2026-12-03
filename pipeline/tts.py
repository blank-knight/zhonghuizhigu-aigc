#!/usr/bin/env python3
"""链路1: 文案 → TTS语音(mp3) + 逐句字幕(srt) + 元数据(json)

用法:
  python tts.py --text-file script.txt --out samples/d2/tts_demo
  python tts.py --text "你好世界" --out samples/d2/tts_demo [--voice zh-CN-YunxiNeural] [--rate +10%]

策略: 按句切分 → 每句独立合成(edge-tts) → ffprobe 实测每段时长 → ffmpeg concat 重编码
     → SRT 时间轴 = 实测时长累加(精确, 不依赖 WordBoundary 的中文行为)
"""
import argparse
import asyncio
import json
import os
import re
import subprocess
import tempfile
from pathlib import Path

import edge_tts

# 环境自适应: 打包版通过 ZHG_* 环境变量注入便携 ffmpeg; WSL 开发环境直接用 PATH
FFMPEG = os.environ.get("ZHG_FFMPEG", "ffmpeg")
FFPROBE = os.environ.get("ZHG_FFPROBE", "ffprobe")

DEFAULT_VOICE = "zh-CN-YunxiNeural"  # 男声, 口播感强; 备选: zh-CN-YunjianNeural(浑厚) zh-CN-XiaoxiaoNeural(女)


def split_sentences(text: str, max_len: int = 13) -> list[str]:
    """中文文案 → 字幕句列表。先按句末标点切, 超长句按逗号/顿号二级切, 无标点长句硬切。
    max_len=13: 720px 宽 / 52px 字号下单行安全字数 (drawtext 不自动换行, 必须入口控制)。"""
    text = re.sub(r"\s+", " ", text.strip())
    primary = re.split(r"(?<=[。！？!?…])", text)
    out: list[str] = []
    for p in primary:
        p = p.strip()
        if not p:
            continue
        # 二级切分: 逗号/顿号/分号/冒号, 尽量凑到 max_len 以内
        subs = re.split(r"(?<=[，,、；;：:])", p) if len(p) > max_len else [p]
        buf = ""
        for s in subs:
            if buf and len(buf) + len(s) > max_len:
                out.append(buf.strip())
                buf = s
            else:
                buf += s
        if buf.strip():
            out.append(buf.strip())
    # 兜底: 仍超长的无标点句 → 硬切 (严格 max_len, 52px 全角字 × 13 + 边距 ≈ 704px < 720px)
    final: list[str] = []
    for s in out:
        while len(s) > max_len:
            final.append(s[:max_len])
            s = s[max_len:]
        if s.strip():
            final.append(s.strip())
    # 纯标点残尾并入前句: 纯标点句 edge-tts 无法发声(NoAudioReceived), 2026-12-03修复
    merged: list[str] = []
    for s in final:
        if merged and not re.search(r"[\w\u4e00-\u9fff]", s):
            merged[-1] += s
        elif re.search(r"[\w\u4e00-\u9fff]", s):
            merged.append(s)
    return merged


async def synth_one(text: str, voice: str, rate: str, pitch: str, path: Path, tries: int = 3) -> None:
    """单句合成, 带重试: edge-tts 服务端偶发 NoAudioReceived(连续快速开连时),
    2026-12-03恢复版补上(原项目遗留TODO'演示日网络抖动保险')。"""
    for attempt in range(tries):
        try:
            comm = edge_tts.Communicate(text, voice, rate=rate, pitch=pitch)
            with open(path, "wb") as f:
                async for chunk in comm.stream():
                    if chunk["type"] == "audio":
                        f.write(chunk.get("data") or b"")
            size = path.stat().st_size if path.exists() else 0
            if size < 1024:
                raise RuntimeError(f"audio too small: {size}B")
            return
        except Exception:
            if attempt == tries - 1:
                raise
            await asyncio.sleep(1.5 * (attempt + 1))


def ffprobe_duration(path: Path) -> float:
    r = subprocess.run(
        [FFPROBE, "-v", "error", "-show_entries", "format=duration",
         "-of", "default=nw=1:nk=1", str(path)],
        capture_output=True, text=True, check=True, encoding="utf-8", errors="replace",
    )
    return float(r.stdout.strip())


def fmt_srt_ts(sec: float) -> str:
    ms = int(round(sec * 1000))
    h, ms = divmod(ms, 3600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--text-file")
    ap.add_argument("--text")
    ap.add_argument("--out", required=True, help="输出前缀, 生成 <out>.mp3/.srt/.json")
    ap.add_argument("--voice", default=DEFAULT_VOICE)
    ap.add_argument("--rate", default="+0%")
    ap.add_argument("--pitch", default="+0Hz")
    args = ap.parse_args()

    text = Path(args.text_file).read_text(encoding="utf-8") if args.text_file else args.text
    sentences = split_sentences(text)
    if not sentences:
        raise SystemExit("文案切分后为空")
    print(f"[tts] {len(sentences)} 句: " + " / ".join(sentences[:3]) + (" ..." if len(sentences) > 3 else ""))

    out_prefix = Path(args.out)
    out_prefix.parent.mkdir(parents=True, exist_ok=True)

    # 每句独立合成 + 实测时长
    entries = []  # (sentence, duration)
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        part_files = []
        for i, s in enumerate(sentences):
            p = td / f"part{i:03d}.mp3"
            asyncio.run(synth_one(s, args.voice, args.rate, args.pitch, p))
            d = ffprobe_duration(p)
            entries.append((s, d))
            part_files.append(p)
            print(f"[tts] {i+1}/{len(sentences)} {d:6.2f}s  {s[:18]}")

        # concat 重编码为单一 mp3 (样本级衔接)
        list_file = td / "list.txt"
        list_file.write_text("".join(f"file '{p}'\n" for p in part_files), encoding="utf-8")
        mp3_path = out_prefix.with_suffix(".mp3")
        subprocess.run(
            [FFMPEG, "-y", "-v", "error", "-f", "concat", "-safe", "0",
             "-i", str(list_file), "-c:a", "libmp3lame", "-q:a", "4", str(mp3_path)],
            check=True,
        )

    # SRT: 实测时长累加
    srt_path = out_prefix.with_suffix(".srt")
    t = 0.0
    lines = []
    for i, (s, d) in enumerate(entries, 1):
        lines.append(f"{i}\n{fmt_srt_ts(t)} --> {fmt_srt_ts(t + d)}\n{s}\n")
        t += d
    srt_path.write_text("\n".join(lines), encoding="utf-8")

    meta = {
        "voice": args.voice, "rate": args.rate,
        "sentences": len(entries), "total_duration": round(t, 3),
        "timeline": [{"i": i, "start": round(sum(d for _, d in entries[:i - 1]), 3),
                      "dur": round(d, 3), "text": s} for i, (s, d) in enumerate(entries, 1)],
    }
    json_path = out_prefix.with_suffix(".json")
    json_path.write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")

    print(f"[tts] OK 总时长 {t:.2f}s\n  {mp3_path}\n  {srt_path}\n  {json_path}")


if __name__ == "__main__":
    main()
