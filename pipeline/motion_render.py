#!/usr/bin/env python3
"""链路1.5: .motion 风格模板 → 无声底板 mp4 (帧确定性渲染)

用法: motion_render.py --template <dir> --out <mp4> [--params '{"title":..}'] [--cycles N]
契约: 模板 dir 内 index.html 实现 window.film = { duration, ready, frame(t) }
      同一时间 t 永远画同一帧 → 渲染产物逐帧可复现
策略: 模板页自报 duration(循环单元长度), 渲染 N 个循环 → compose -stream_loop 补齐全片
产物: 无声 mp4, 直接喂 compose.py 当底板
"""
import argparse
import json
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

FFMPEG = shutil.which("ffmpeg") or "ffmpeg"

# 模板目录(env 注入覆盖, 打包态用 ZHG_ROOT 相对路径)
TPL_DIR_DEFAULT = str(Path(__file__).parent / "motion_templates")


def render_loop(template_dir: Path, out: Path, params: dict | None, cycles: int) -> dict:
    html = template_dir / "index.html"
    if not html.exists():
        raise FileNotFoundError(f"模板缺少 index.html: {template_dir}")

    meta = json.loads((template_dir / "motion.json").read_text(encoding="utf-8"))
    layout = meta.get("layout", {})
    W, H, FPS = layout.get("width", 720), layout.get("height", 1280), layout.get("fps", 30)

    # 合并默认参数(从 params.schema.json 读 default) + 用户覆盖
    user = dict(params or {})
    schema_f = template_dir / "params.schema.json"
    if schema_f.exists():
        try:
            props = json.loads(schema_f.read_text(encoding="utf-8")).get("properties", {})
            for k, v in props.items():
                user.setdefault(k, v.get("default"))
        except Exception:
            pass

    t0 = time.time()
    tmpd = Path(tempfile.mkdtemp(prefix="motion_"))
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": W, "height": H}, device_scale_factor=1)
            # file:// 直载模板页; 参数经 URL hash 注入(模板页自行解析)
            url = html.resolve().as_uri() + "#params=" + json.dumps(user, ensure_ascii=False)
            page.goto(url)
            page.wait_for_function("window.film && window.film.ready !== false")
            duration = page.evaluate("() => window.film.duration || 6")
            if duration is None or duration <= 0:
                duration = 6.0
            unit_frames = int(round(duration * FPS))
            total_frames = unit_frames * max(1, cycles)

            for i in range(total_frames):
                t = (i % unit_frames) / FPS  # 循环单元: t 永远落在 [0, duration)
                page.evaluate("t => window.film.frame(t)", t)
                page.screenshot(path=str(tmpd / f"f{i:05d}.png"),
                                clip={"x": 0, "y": 0, "width": W, "height": H})
            browser.close()

        # PNG 序列 → h264 无声 mp4 (yuv420p 兼容一切播放器)
        r = subprocess.run(
            [FFMPEG, "-y", "-v", "error",
             "-framerate", str(FPS), "-i", str(tmpd / "f%05d.png"),
             "-c:v", "libx264", "-preset", "veryfast", "-tune", "stillimage",
             "-crf", "18", "-pix_fmt", "yuv420p", str(out)],
            capture_output=True, encoding="utf-8", errors="replace")
        if r.returncode != 0:
            raise RuntimeError(f"ffmpeg 编码失败: {r.stderr[-600:]}")
        dur = total_frames / FPS
        print(f"[motion_render] {template_dir.name} → {out.name}: {total_frames}帧 "
              f"({dur:.1f}s, {unit_frames}帧循环×{max(1, cycles)}) 用时 {time.time()-t0:.1f}s")
        return {"ok": True, "file": str(out), "duration": dur,
                "unit_frames": unit_frames, "cycles": max(1, cycles),
                "params": user, "template": meta.get("id", template_dir.name)}
    finally:
        shutil.rmtree(tmpd, ignore_errors=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--template", required=True, help="模板目录(motion.json 所在)")
    ap.add_argument("--out", required=True, help="输出 mp4")
    ap.add_argument("--params", default="", help="JSON 参数覆盖")
    ap.add_argument("--cycles", type=int, default=1, help="渲染循环单元次数")
    args = ap.parse_args()

    params = {}
    if args.params:
        try:
            params = json.loads(args.params)
        except json.JSONDecodeError as e:
            print(f"[motion_render] 参数 JSON 非法: {e}", file=sys.stderr)
            sys.exit(2)
    info = render_loop(Path(args.template), Path(args.out), params, args.cycles)
    print(json.dumps(info, ensure_ascii=False))


if __name__ == "__main__":
    main()
