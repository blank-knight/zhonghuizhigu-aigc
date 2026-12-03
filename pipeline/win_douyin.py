# -*- coding: utf-8 -*-
"""Windows 侧抖音下载 (最终版): 分享链接 → 无水印mp4 + meta.json

用法: winenv\\Scripts\\python.exe pipeline\\win_douyin.py --url <分享/长链> --out samples\\d2\\douyin_demo [--headed]

链路(2026-11-03/04 排雷定稿):
  1. 短链/分享链 → item_id → 桌面页 https://www.douyin.com/video/{id}
  2. 桌面 UA 打开 → 嗅探 video/tos/ DASH 流 (media-video + media-audio_u, 无水印原始上传流)
  3. 浏览器会话内下载两路 (context.request 带 cookie, 裸 httpx 404)
  4. ffmpeg -c copy 合流 → mp4
  兜底: 移动 UA playaw 分流链 (有水印, 仅保命用)

坑位备忘:
  - WSL 侧 chromium 出口被代理到台湾 → 抖音风控错误页; 必须 Windows 侧跑
  - 旧视频(已删除)也报同样错误页 → 测试用新鲜链接
  - playaw 直链裸 httpx 404 → 必须会话内下载
"""
import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import httpx

# cmd.exe 管道默认 GBK, 中文会变 mojibake → 强制 UTF-8 (server 侧按 utf-8 解码)
try:
    for _s in (sys.stdout, sys.stderr):
        if _s and getattr(_s, "encoding", "").lower().replace("-", "") != "utf8":
            _s.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
except Exception:
    pass

MOBILE_UA = ("Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 "
             "(KHTML, like Gecko) Chrome/122.0.0.0 Mobile Safari/537.36")
DESKTOP_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36")

FFPROBE = os.environ.get("ZHG_FFPROBE", r"D:\ctools\ffmpeg\bin\ffprobe.exe")
FFMPEG = os.environ.get("ZHG_FFMPEG", r"D:\ctools\ffmpeg\bin\ffmpeg.exe")


def probe_duration(path: Path):
    exe = FFPROBE if Path(FFPROBE).exists() else "ffprobe"
    try:
        r = subprocess.run([exe, "-v", "error", "-show_entries", "format=duration",
                            "-of", "default=nw=1:nk=1", str(path)],
                           capture_output=True, text=True, timeout=30,
                           encoding="utf-8", errors="replace")
        return float(r.stdout.strip()) if r.stdout.strip() else None
    except Exception:
        return None


def resolve_item_id(url: str) -> tuple[str, str]:
    """任意链接 → (item_id, 桌面页URL)"""
    if m := re.search(r"/video/(\d{10,})", url):
        vid = m.group(1)
    else:  # 短链, 跟 302
        r = httpx.get(url, headers={"User-Agent": MOBILE_UA}, follow_redirects=True, timeout=30)
        m2 = re.search(r"/video/(\d{10,})", str(r.url))
        if not m2:
            raise RuntimeError(f"链接里挖不到 video id: {url} -> {r.url}")
        vid = m2.group(1)
    return vid, f"https://www.douyin.com/video/{vid}"


def sniff_desktop(page_url: str, headed: bool, workdir: Path) -> dict:
    """桌面 UA 嗅探 tos DASH 流并会话内下载, 返回 {'v': path, 'a': path, 'desc':...}"""
    from playwright.sync_api import sync_playwright

    v_url = a_url = None
    desc = ""
    out: dict = {}

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=not headed, channel="msedge",
                                    args=["--mute-audio", "--no-sandbox",
                                          "--autoplay-policy=no-user-gesture-required"])
        ctx = browser.new_context(user_agent=DESKTOP_UA, locale="zh-CN",
                                  viewport={"width": 1280, "height": 900})
        ctx.add_init_script(
            "Object.defineProperty(navigator,'webdriver',{get:()=>undefined});"
            "window.chrome={runtime:{}};"
            "Object.defineProperty(navigator,'languages',{get:()=>['zh-CN','zh','en']});"
            "Object.defineProperty(navigator,'plugins',{get:()=>[1,2,3,4,5]});"
        )
        page = ctx.new_page()
        cands: list[str] = []
        live: dict[str, "object"] = {}  # kind -> Response (播放器真实加载的响应, 免二次请求)

        def on_response(resp):
            u = resp.url
            if re.search(r"(douyinvod\.com|aweme/v1/play|\.mp4)", u):
                if u not in cands:
                    cands.append(u)
                if re.search(r"media-video|video/tos/cn/tos-cn-v[d]", u) and "v" not in live:
                    live["v"] = resp
                elif re.search(r"media-audio|audio_u", u) and "a" not in live:
                    live["a"] = resp

        page.on("response", on_response)
        page.goto(page_url, wait_until="domcontentloaded", timeout=60_000)
        page.wait_for_timeout(10_000)
        desc = re.sub(r"\s*[-|].*$", "", page.title()).strip()[:80]

        for u in cands:
            if v_url is None and re.search(r"media-video|video/tos/cn/tos-cn-v[d]", u):
                v_url = u
            if a_url is None and re.search(r"media-audio|audio_u", u):
                a_url = u

        def save(kind: str, url: str, target: Path) -> bool:
            """优先用播放器已加载的响应体(需>50KB, 流式/探测请求常只有1KB); 失败再带 Referer 重请求"""
            try:
                resp = live.get(kind)
                if resp is not None and hasattr(resp, "body"):
                    body = resp.body()
                    if len(body) > 50_000:
                        target.write_bytes(body)
                        out[f"{kind}"] = target
                        out["bytes"] = len(body)
                        print(f"[douyin] tos {kind}: live-body {len(body)//1024}KB", flush=True)
                        return True
                    print(f"[douyin] tos {kind}: live-body 仅{len(body)//1024}KB(流式未缓冲), 改重请求", flush=True)
            except Exception as e:
                print(f"[douyin] tos {kind} live-body fail: {str(e)[:80]}", flush=True)
            dl = ctx.request.get(url, headers={
                "Referer": "https://www.douyin.com/",
                "Range": "bytes=0-",
            })
            if dl.ok and len(dl.body()) > 50_000:
                target.write_bytes(dl.body())
                out[f"{kind}"] = target
                out["bytes"] = len(dl.body())
                print(f"[douyin] tos {kind}: re-fetch {len(dl.body())//1024}KB", flush=True)
                return True
            print(f"[douyin] tos {kind} dl fail status={dl.status} size={len(dl.body())//1024}KB", flush=True)
            return False

        if v_url:
            print(f"[douyin] tos video: {v_url[:110]}", flush=True)
            save("v", v_url, workdir / "tos_v.m4v")
        if a_url:
            print(f"[douyin] tos audio: {a_url[:110]}", flush=True)
            save("a", a_url, workdir / "tos_a.m4a")
        # 截图存档 (排障用)
        page.screenshot(path=str(workdir / "douyin_page.png"))
        browser.close()

    out["desc"] = desc
    return out


def mux(vp: Path, ap: Path | None, dst: Path) -> None:
    exe = FFMPEG if Path(FFMPEG).exists() else "ffmpeg"
    cmd = [exe, "-y", "-v", "error", "-i", str(vp)]
    if ap and ap.exists():
        cmd += ["-i", str(ap), "-c", "copy", "-map", "0:v:0", "-map", "1:a:0"]
    else:
        cmd += ["-c", "copy"]
    cmd += [str(dst)]
    subprocess.run(cmd, check=True, capture_output=True, encoding="utf-8", errors="replace")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--headed", action="store_true")
    args = ap.parse_args()
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    workdir = out.parent / (out.name + "_parts")
    workdir.mkdir(exist_ok=True)

    vid, page_url = resolve_item_id(args.url)
    print(f"[douyin] item: {vid} -> {page_url}", flush=True)

    info = sniff_desktop(page_url, args.headed, workdir)
    if "v" not in info:
        raise RuntimeError("桌面嗅探失败, 无 tos 视频流 (截图: " + str(workdir / "douyin_page.png") + ")")

    mp4 = out.with_suffix(".mp4")
    mux(info["v"], info.get("a"), mp4)
    dur = probe_duration(mp4)
    size = mp4.stat().st_size
    meta = {"item_id": vid, "desc": info["desc"], "file": str(mp4),
            "bytes": size, "duration": dur, "source_url": args.url}
    out.with_suffix(".json").write_text(json.dumps(meta, ensure_ascii=False, indent=1),
                                        encoding="utf-8")
    # 清理分片
    for f in workdir.glob("tos_*"):
        f.unlink()
    print(f"[douyin] OK {mp4} ({size/1e6:.2f} MB, {dur}s)")


if __name__ == "__main__":
    main()
