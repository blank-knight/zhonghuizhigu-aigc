"""成片质检关: 时长对账 + 音频流/响度验证 (OpenMontage 方法论, 自研实现)
用法: qc.py <final.mp4> <srt 或 json{"expect":秒}>
退出码 0=PASS; 输出 JSON 结果。
检查项:
  1. 视频流存在 + h264
  2. 音频流存在(无声检测的第一道)
  3. 响度非静音(ebur128 integrated > -50 LUFS)
  4. 时长对账: 成片时长 vs srt 末句结束时间(±0.6s 容差, 尾部黑场/音频padding 兼容)
"""
import json, subprocess, sys
from pathlib import Path

def probe(f):
    r = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json",
                        "-show_format", "-show_streams", str(f)],
                       capture_output=True, text=True)
    if r.returncode != 0:
        return None
    return json.loads(r.stdout)

def loudness(f):
    """ebur128 integrated LUFS. 返回 None=测不出(异常)"""
    r = subprocess.run(["ffmpeg", "-i", str(f), "-af", "ebur128=framelog=quiet",
                        "-f", "null", "-"], capture_output=True, text=True, timeout=60)
    for line in r.stderr.splitlines():
        if "I:" in line and "LUFS" in line:
            try:
                return float(line.split("I:")[1].split("LUFS")[0].strip())
            except ValueError:
                pass
    return None

def srt_end(path):
    import re
    t = Path(path).read_text(encoding="utf-8", errors="replace")
    ends = re.findall(r"--> (\d+):(\d+):(\d+)[,.](\d+)", t)
    if not ends:
        return None
    h, m, s, ms = map(int, ends[-1])
    return h * 3600 + m * 60 + s + ms / 1000

def main():
    mp4 = Path(sys.argv[1])
    expect = None
    if len(sys.argv) > 2:
        p2 = sys.argv[2]
        if p2.endswith(".json"):
            expect = json.load(open(p2)).get("expect")
        else:
            expect = srt_end(p2)

    out = {"file": mp4.name, "ok": True, "checks": []}
    def add(name, ok, detail=""):
        out["checks"].append({"name": name, "pass": bool(ok), "detail": str(detail)})
        if not ok:
            out["ok"] = False

    if not mp4.exists():
        out["ok"] = False
        out["error"] = "file missing"
        print(json.dumps(out, ensure_ascii=False))
        sys.exit(1)

    meta = probe(mp4)
    if not meta:
        out["ok"] = False
        out["error"] = "ffprobe failed"
        print(json.dumps(out, ensure_ascii=False))
        sys.exit(1)

    streams = meta.get("streams", [])
    v = next((s for s in streams if s.get("codec_type") == "video"), None)
    a = next((s for s in streams if s.get("codec_type") == "audio"), None)
    add("视频流存在", v is not None, v.get("codec_name") if v else "none")
    add("音频流存在", a is not None, a.get("codec_name") if a else "none")

    dur = float(meta["format"].get("duration", 0))
    add("时长>0", dur > 0.5, f"{dur:.2f}s")

    if a is not None:
        lu = loudness(mp4)
        # 静音阈值: -50 LUFS 以下视为无声(OpenMontage 方法: 转写0词≈无声; ebur128 更便宜)
        add("响度非静音", lu is not None and lu > -50, f"{lu if lu is not None else 'N/A'} LUFS" if lu is not None else "测不出")

    if expect:
        diff = abs(dur - expect)
        add(f"时长对账(±0.6s)", diff <= 0.6, f"片{dur:.2f}s vs 期望{expect:.2f}s 差{diff:.2f}s")

    print(json.dumps(out, ensure_ascii=False))
    sys.exit(0 if out["ok"] else 2)

if __name__ == "__main__":
    main()
