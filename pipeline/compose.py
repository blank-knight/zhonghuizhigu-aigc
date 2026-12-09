#!/usr/bin/env python3
"""链路2: 底板视频 + TTS音频 + SRT字幕 → 成片mp4 (纯ffmpeg兜底链路, 不依赖任何云端)

用法:
  python compose.py --video demo/silent_video.mp4 --audio samples/d2/tts_demo.mp3 \
      --srt samples/d2/tts_demo.srt --out samples/d2/compose_demo.mp4

行为:
  - 视频短于音频 → 自动循环底板; 长于 → 截到音频结束
  - 统一 cover 裁切到 720x1280 竖屏 (demo规格统一)
  - drawtext 烧录字幕: 思源黑体, 白字黑描边+半透明底条
"""
import argparse
import json
import os
import re
import subprocess
from pathlib import Path

# 环境自适应: ZHG_FONT 注入打包版字体; 默认 WSL 的思源黑体路径
FONT = os.environ.get("ZHG_FONT", "/mnt/c/Windows/Fonts/SourceHanSansCN-Normal.ttf")
FFMPEG = os.environ.get("ZHG_FFMPEG", "ffmpeg")
FFPROBE = os.environ.get("ZHG_FFPROBE", "ffprobe")
SRT_TS = re.compile(r"(\d{2}):(\d{2}):(\d{2})[,.](\d{3})\s*-->\s*(\d{2}):(\d{2}):(\d{2})[,.](\d{3})")


def load_srt(path: Path) -> list[tuple[float, float, str]]:
    blocks = re.split(r"\n\s*\n", path.read_text(encoding="utf-8").strip())
    out = []
    for b in blocks:
        lines = [l for l in b.strip().splitlines() if l.strip()]
        if len(lines) < 2:
            continue
        m = SRT_TS.search(lines[1] if SRT_TS.search(lines[1]) else lines[0])
        if not m:
            continue
        g = [int(x) for x in m.groups()]
        start = g[0] * 3600 + g[1] * 60 + g[2] + g[3] / 1000
        end = g[4] * 3600 + g[5] * 60 + g[6] + g[7] / 1000
        text = " ".join(lines[2:]) if SRT_TS.search(lines[1]) else " ".join(lines[1:])
        out.append((start, end, text.strip()))
    return out


def ffprobe_duration(path: Path) -> float:
    r = subprocess.run(
        [FFPROBE, "-v", "error", "-show_entries", "format=duration",
         "-of", "default=nw=1:nk=1", str(path)],
        capture_output=True, text=True, check=True, encoding="utf-8", errors="replace",
    )
    return float(r.stdout.strip())


def esc_drawtext(s: str) -> str:
    """drawtext text 值转义: 单引号内只需处理 \\ 和 ' (expansion=none 免 % 转义)"""
    return s.replace("\\", "\\\\").replace("'", "\\'")


def _ff_path(p: str) -> str:
    """filter 里用的 Windows 路径: 反斜杠→正斜杠, 冒号转义(盘符D:), 单引号防护"""
    return p.replace("\\", "/").replace(":", r"\:").replace("'", r"'\''")


def build_filter(subs: list[tuple[float, float, str]], width: int, height: int,
                 fontsize: int, margin_bottom: int, tmpdir: Path | None = None) -> str:
    parts = [f"scale={width}:{height}:force_original_aspect_ratio=increase",
             f"crop={width}:{height}"]
    for i, (start, end, text) in enumerate(subs):
        font_arg = _ff_path(FONT)
        # Windows argv 编码地狱 → 文字走 textfile(UTF-8文件), 不进命令行
        if tmpdir is not None:
            tf = tmpdir / f"sub{i:03d}.txt"
            tf.write_text(text, encoding="utf-8")
            text_arg = f"textfile='{_ff_path(str(tf))}'"
        else:
            text_arg = f"text='{esc_drawtext(text)}'"
        parts.append(
            f"drawtext=fontfile='{font_arg}':{text_arg}:fontsize={fontsize}:fontcolor=white:"
            f"borderw=2:bordercolor=black@0.9:box=1:boxcolor=black@0.35:boxborderw=14:"
            f"x=(w-text_w)/2:y=h-text_h-{margin_bottom}:expansion=none:"
            f"enable='between(t,{start:.3f},{end:.3f})'"
        )
    return ",".join(parts)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--video", required=True)
    ap.add_argument("--audio", required=True)
    ap.add_argument("--srt", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--width", type=int, default=720)
    ap.add_argument("--height", type=int, default=1280)
    ap.add_argument("--fontsize", type=int, default=52)
    ap.add_argument("--margin-bottom", type=int, default=170)
    ap.add_argument("--audio-tracks", default="",
                    help="多轨音频工程 JSON: {bgm: {file, volume, offset}|null, sfx: [{file, at, volume}]}")
    args = ap.parse_args()

    video, audio, srt, out = map(Path, (args.video, args.audio, args.srt, args.out))
    subs = load_srt(srt)
    a_dur = ffprobe_duration(audio)
    v_dur = ffprobe_duration(video)
    print(f"[compose] 底板 {v_dur:.1f}s / 音频 {a_dur:.1f}s / 字幕 {len(subs)} 条")

    # 多轨音频: BGM(循环铺满+音量) + 音效(钉在秒位, adelay)
    tracks = json.loads(args.audio_tracks) if args.audio_tracks else {}
    bgm = tracks.get("bgm") or None
    sfx = tracks.get("sfx") or []
    extra_inputs = []       # -i 追加序号
    afilter = []            # [N:a] 处理链
    mix_labels = ["[1:a]"]  # voice 恒在混音里
    next_i = 2
    if bgm and Path(bgm["file"]).exists():
        extra_inputs += ["-stream_loop", "-1", "-i", bgm["file"]]
        vol = float(bgm.get("volume", 0.18))
        off = max(0.0, float(bgm.get("offset", 0.0)))
        afilter.append(f"[{next_i}:a]volume={vol},atrim=0:{a_dur + off:.3f},adelay={int(off*1000)}|{int(off*1000)}[bgm]")
        mix_labels.append("[bgm]")
        next_i += 1
        print(f"[compose] BGM {Path(bgm['file']).name} vol={vol} offset={off}s")
    for k, s in enumerate(sfx):
        f = s.get("file", "")
        if not f or not Path(f).exists():
            continue
        extra_inputs += ["-i", f]
        vol = float(s.get("volume", 0.9))
        at = max(0.0, float(s.get("at", 0.0)))
        ms = int(at * 1000)
        # aloop 补尾量防 adelay 后不足; 音效自身时长内播完
        afilter.append(f"[{next_i}:a]volume={vol},adelay={ms}|{ms}[sfx{k}]")
        mix_labels.append(f"[sfx{k}]")
        next_i += 1
        print(f"[compose] SFX {Path(f).name} @{at}s vol={vol}")
    if len(mix_labels) > 1:
        # amix 轨数=labels; normalize=0 保住 voice 响度(各轨已各自控音量)
        tmpdir = out.parent / "_subs"
        tmpdir.mkdir(exist_ok=True)
        # 各轨处理链之间用分号连接, voice(无链)直接进 amix 输入
        af = ";".join(afilter) + ";[1:a]" + "".join(mix_labels[1:]) + f"amix=inputs={len(mix_labels)}:normalize=0:duration=longest[aout]"
        amap = ["-filter_complex",
                f"[0:v]{build_filter(subs, args.width, args.height, args.fontsize, args.margin_bottom, tmpdir)}[v];{af}",
                "-map", "[v]", "-map", "[aout]"]
    else:
        af = None
        amap = []

    out.parent.mkdir(parents=True, exist_ok=True)
    # 字幕文字一律走 textfile (Windows argv 编码安全)
    tmpdir = out.parent / "_subs"
    tmpdir.mkdir(exist_ok=True)
    cmd = [FFMPEG, "-y", "-v", "error"]
    if a_dur > v_dur:  # 底板不够长 → 无限循环
        cmd += ["-stream_loop", "-1"]
    cmd += [
        "-i", str(video), "-i", str(audio),
    ]
    cmd += extra_inputs
    if af is not None:
        cmd += amap
    else:
        cmd += [
            "-filter_complex", f"[0:v]{build_filter(subs, args.width, args.height, args.fontsize, args.margin_bottom, tmpdir)}[v]",
            "-map", "[v]", "-map", "1:a",
        ]
    cmd += [
        "-t", f"{a_dur:.3f}",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart",
        str(out),
    ]
    r = subprocess.run(cmd, capture_output=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        raise RuntimeError(f"ffmpeg({r.returncode}): {(r.stderr or '')[-600:]}")
    o_dur = ffprobe_duration(out)
    print(f"[compose] OK {out} ({out.stat().st_size/1e6:.2f} MB, {o_dur:.2f}s)")


if __name__ == "__main__":
    main()
