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


def _v1_to_v2(proj: dict) -> list:
    """v1 {bgm:{file,volume,offset}, sfx:[{file,at,volume}]} → v2 tracks 列表"""
    tracks = []
    bgm = proj.get("bgm")
    if bgm:
        tracks.append({"id": "music", "kind": "Audio", "role": "bgm", "muted": False,
                       "clips": [{"id": "c-bgm", "src": bgm.get("file", ""), "at": 0,
                                  "in": None, "out": None, "volume": bgm.get("volume", 0.18),
                                  "loop": True, "fades": []}]})
    sfx = proj.get("sfx") or []
    if sfx:
        tracks.append({"id": "sfx", "kind": "Audio", "role": "sfx", "muted": False, "collapsed": True,
                       "clips": [{"id": f"s-{i}", "src": s.get("file", ""), "at": s.get("at", 0),
                                  "in": None, "out": None, "volume": s.get("volume", 0.9),
                                  "loop": False, "fades": []} for i, s in enumerate(sfx)]})
    return tracks


def esc_drawtext(s: str) -> str:
    """drawtext text 值转义: 单引号内只需处理 \\ 和 ' (expansion=none 免 % 转义)"""
    return s.replace("\\", "\\\\").replace("'", "\\'")


def _ff_path(p: str) -> str:
    """filter 里用的 Windows 路径: 反斜杠→正斜杠, 冒号转义(盘符D:), 单引号防护"""
    return p.replace("\\", "/").replace(":", r"\:").replace("'", r"'\''")


# 字幕样式预设(1.1 包装层): classic=默认白字黑边底条; 其余只改 drawtext 视觉参数
STYLES = {
    "classic": {"label": "经典", "fontcolor": "white", "borderw": 2, "bordercolor": "black@0.9",
                "box": 1, "boxcolor": "black@0.35", "boxborderw": 14, "size": 52},
    "clean":   {"label": "纯净", "fontcolor": "white", "borderw": 0, "bordercolor": None,
                "box": 1, "boxcolor": "black@0.55", "boxborderw": 10, "size": 46},
    "bold":    {"label": "爆款金", "fontcolor": "0xFFD400", "borderw": 3, "bordercolor": "black",
                "box": 0, "boxcolor": None, "boxborderw": 0, "size": 58},
    "outline": {"label": "蓝边", "fontcolor": "white", "borderw": 4, "bordercolor": "0x1E6FFF@0.95",
                "box": 0, "boxcolor": None, "boxborderw": 0, "size": 52},
    "minimal": {"label": "极简", "fontcolor": "white", "borderw": 1, "bordercolor": "black@0.5",
                "box": 0, "boxcolor": None, "boxborderw": 0, "size": 42},
}


def build_filter(subs: list[tuple[float, float, str]], width: int, height: int,
                 fontsize: int, margin_bottom: int, tmpdir: Path | None = None,
                 style: str = "classic") -> str:
    st = STYLES.get(style, STYLES["classic"])
    fontsize = st["size"]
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
        vis = (f"fontcolor={st['fontcolor']}:borderw={st['borderw']}"
               + (f":bordercolor={st['bordercolor']}" if st["bordercolor"] else "")
               + (f":box={st['box']}:boxcolor={st['boxcolor']}:boxborderw={st['boxborderw']}"
                  if st["box"] else ""))
        parts.append(
            f"drawtext=fontfile='{font_arg}':{text_arg}:fontsize={fontsize}:{vis}:"
            f"x=(w-text_w)/2:y=h-text_h-{margin_bottom}:expansion=none:"
            f"enable='between(t,{start:.3f},{end:.3f})'"
        )
    return ",".join(parts)


def _fades_chain(clip: dict, dur: float) -> str:
    """fades=[{at,len}] → afade 曲线段(at=None=淡出挂到片段尾)"""
    parts = []
    for f in clip.get("fades") or []:
        ln = max(0.05, float(f.get("len", 0.5)))
        at_f = f.get("at")
        if at_f is None:   # 尾淡出: 在(时长-ln)处起
            parts.append(f"afade=t=out:st={max(0.0, dur - ln):.3f}:d={ln:.3f}")
        else:
            parts.append(f"afade=t=in:st={max(0.0, float(at_f)):.3f}:d={ln:.3f}")
    return ",".join(parts)

def _envelope_expr(clip: dict, dur: float) -> str | None:
    """envelope 关键帧 → volume 分段线性表达式(OpenCut 包络模型的 ffmpeg 落地)
    envelope=[{t: 秒(片段本地), v: 线性增益0..4}]; t=0 与 t=dur 端点自动补齐到 base volume"""
    env = clip.get("envelope") or []
    pts = sorted((max(0.0, float(p.get("t", 0))), max(0.0, min(4.0, float(p.get("v", 1)))))
                 for p in env if isinstance(p, dict))
    if not pts:
        return None
    base = min(1.0, max(0.0, float(clip.get("volume", 0.18))))
    pts = [p for p in pts if p[1] != p[1]] or pts  # noop keep
    # 端点补齐
    if pts[0][0] > 0.01:
        pts.insert(0, (0.0, base))
    if pts[-1][0] < dur - 0.01:
        pts.append((dur, base))
    # 去重(同 t)
    dedup = []
    for t, v in pts:
        if not dedup or abs(dedup[-1][0] - t) > 0.01:
            dedup.append((t, v))
    if len(dedup) < 2:
        return None
    # ffmpeg volume filter 的 eval=frame: expression(t) 分段线性
    # piecewise: between t_i and t_{i+1}: v_i + (v_{i+1}-v_i)*(t-t_i)/(t_{i+1}-t_i)
    segs = []
    for i in range(len(dedup) - 1):
        (t0, v0), (t1, v1) = dedup[i], dedup[i + 1]
        if t1 <= t0:
            continue
        slope = (v1 - v0) / (t1 - t0)
        expr = f"{v0:.4f}+{slope:.4f}*(t-{t0:.3f})"
        cond = f"between(t,{t0:.3f},{t1:.3f})"
        segs.append((cond, expr))
    if not segs:
        return None
    # 兜底段(超出尾部): 用最后值; 嵌套 if(ffmpeg 表达式原生支持)
    last_v = dedup[-1][1]
    expr = f"{last_v:.4f}"
    for cond, e in reversed(segs):
        expr = f"if({cond},{e},{expr})"
    return expr

def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--video", required=True)
    ap.add_argument("--audio", required=True)
    ap.add_argument("--srt", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--width", type=int, default=720)
    ap.add_argument("--height", type=int, default=1280)
    ap.add_argument("--fontsize", type=int, default=52)
    ap.add_argument("--style", default="classic", choices=list(STYLES),
                    help="字幕样式预设(1.1 包装层): " + "/".join(k for k in STYLES))
    ap.add_argument("--margin-bottom", type=int, default=170)
    ap.add_argument("--audio-tracks", default="",
                    help="多轨音频工程 JSON v2: {version:2, tracks:[{id,kind,role,muted,ducking,collapsed,clips:[{id,src,at,in,out,volume,loop,fades:[{at,len}]}]}]}")
    args = ap.parse_args()

    video, audio, srt, out = map(Path, (args.video, args.audio, args.srt, args.out))
    subs = load_srt(srt)
    a_dur = ffprobe_duration(audio)
    v_dur = ffprobe_duration(video)
    print(f"[compose] 底板 {v_dur:.1f}s / 音频 {a_dur:.1f}s / 字幕 {len(subs)} 条")

    # ---- 音轨工程 v2 解析(轨道/片段两层, OTIO+OpenShot 共识模型) ----
    # clips 语义: src=文件, at=时间线落点秒, in/out=源内截取窗秒(None=到源尾), volume=0..1,
    #             loop=BGM 循环铺满, fades=[{at, len}] (at=None 挂尾); role: voice|bgm|sfx
    proj = json.loads(args.audio_tracks) if args.audio_tracks else {}
    tracks_v2 = proj.get("tracks") or []
    if not tracks_v2 and (proj.get("bgm") or proj.get("sfx")):
        # v1 兼容: {bgm:{...}, sfx:[...]} → 升 v2 轨道模型
        tracks_v2 = _v1_to_v2(proj)

    extra_inputs: list[str] = []   # -i 序列(追加在 video[0] audio[1] 之后)
    afilter: list[str] = []        # 各轨处理链(分号连接)
    mix_labels: list[str] = []     # amix 输入
    sidechain_labels: list[str] = []   # 走 ducking 压制的轨
    voice_label = "[1:a]"
    next_i = 2
    need_amix = False


    for tr in tracks_v2:
        role = tr.get("role") or ("bgm" if "music" in tr.get("id", "") else "sfx")
        if tr.get("muted"):
            print(f"[compose] 轨道 {tr.get('id')} muted, 跳过")
            continue
        ducking = float(tr.get("ducking") or 0.0)
        for k, c in enumerate(tr.get("clips") or []):
            src = c.get("src", "")
            if not src or not Path(src).exists():
                print(f"[compose] 跳过缺失音源: {src}")
                continue
            vol = min(1.0, max(0.0, float(c.get("volume", 0.18 if role == "bgm" else 0.9))))
            at = max(0.0, float(c.get("at", 0.0)))
            in_s = c.get("in")
            out_s = c.get("out")
            loop = bool(c.get("loop"))
            # 截取窗: in→out (源内秒), out=None=源尾
            src_dur = ffprobe_duration(Path(src))
            in_v = max(0.0, float(in_s)) if in_s is not None else 0.0
            out_v = min(src_dur, float(out_s)) if out_s is not None else src_dur
            if out_v <= in_v:
                print(f"[compose] 截取窗空({in_v}→{out_v}), 跳过 {Path(src).name}")
                continue
            use_dur = out_v - in_v
            _dur = a_dur - at if loop else use_dur   # fades 时间轴=铺满后总长(循环) 或窗口长
            lbl = f"[t{next_i}]"
            # 包络: envelope 关键帧存在时逐帧求值(volume=expr, eval=frame), 否则固定值
            env_expr = _envelope_expr(c, _dur)
            vol_str = (f"volume=volume='{env_expr}':eval=frame" if env_expr
                       else f"volume={vol:.3f}")
            if loop:
                # BGM 循环: 裁窗后循环铺满到片长-at
                extra_inputs += ["-stream_loop", "-1", "-i", str(src)]
                fill = max(0.1, a_dur - at)
                chain = (f"atrim=start={in_v:.3f}:duration={fill:.3f},"
                         f"asetpts=N/SR/TB,{vol_str}")
            else:
                extra_inputs += ["-i", str(src)]
                chain = (f"atrim=start={in_v:.3f}:end={out_v:.3f},"
                         f"asetpts=N/SR/TB,{vol_str}")
            fc = _fades_chain(c, _dur)
            if fc:
                chain += "," + fc
            if at > 0:
                ms = int(at * 1000)
                chain += f",adelay={ms}|{ms}"
            afilter.append(f"[{next_i}:a]{chain}{lbl}")
            if role == "voice":
                # voice 整轨走原 [1:a](TTS 产物), v2 若显式给了 voice clip 且 src=voice.mp3 仍由主输入承担
                pass
            else:
                mix_labels.append(lbl)
                if ducking > 0 and role == "bgm":
                    sidechain_labels.append(lbl)
            next_i += 1
            print(f"[compose] {role} {Path(src).name} @{at}s in={in_v:.1f} out={out_v:.1f} vol={vol} loop={loop}"
                  + (" env" if env_expr else "")
                  + (f" ducking={ducking}" if ducking and role == "bgm" else "")
                  + (f" fades[{fc}]" if fc else ""))   # fades 链入日志: E2E 数值钉死 _dur 语义

    if mix_labels:
        need_amix = True
    # ducking: bgm 轨被 voice(主输入[1:a]) sidechaincompress 压制(人声出现→配乐自动降)
    plain = mix_labels[:]
    if sidechain_labels:
        # voice 分两路: 一路进 amix, 一路做 sidechain 观察信号(asplit 在下方按段数分裂)
        voice_label = "[voice_mix]"
        # 多段配乐: 每段一个独立 sidechain 观察信号(输出标签只能消费一次, [voice_sc]×N 会撞)
        n_sc = len(sidechain_labels)
        sc_splits = "".join(f"[voice_sc{k}]" for k in range(n_sc))
        afilter.append(f"[1:a]asplit={n_sc + 1}[voice_mix]{sc_splits}")
        for k, l in enumerate(sidechain_labels):
            # ducked 输出标签逐 clip 唯一, 固定[bgmd]在≥2段时同样撞车(matches no streams)
            dl = f"[bgmd{k}]"
            afilter.append(f"{l}[voice_sc{k}]sidechaincompress=threshold=0.02:ratio=6:attack=80:release=400{dl}")
            plain.remove(l)
            plain.append(dl)
    mix_labels = plain
    if need_amix or afilter:
        tmpdir = out.parent / "_subs"
        tmpdir.mkdir(exist_ok=True)
        all_labels = [voice_label] + mix_labels
        # 注意: amix 前必须分号分隔(多输入 label 串接前一条链的输出会粘连解析失败)
        af = ";".join(afilter) + ";" + "".join(all_labels) + \
             f"amix=inputs={len(all_labels)}:normalize=0:duration=longest[aout]"
        amap = ["-filter_complex",
                f"[0:v]{build_filter(subs, args.width, args.height, args.fontsize, args.margin_bottom, tmpdir, args.style)}[v];{af}",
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
            "-filter_complex", f"[0:v]{build_filter(subs, args.width, args.height, args.fontsize, args.margin_bottom, tmpdir, args.style)}[v]",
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
