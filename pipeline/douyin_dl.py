#!/usr/bin/env python3
"""链路3: 抖音分享链接 → 无水印mp4 + 元数据json

用法:
  python douyin_dl.py --url "https://v.douyin.com/xxxx/" --out samples/d2/douyin_demo

排雷结论(2026-11-03):
  ✗ iesdouyin iteminfo 老 API: 已加密下线 (status_code 11110 encrypt_data_miss)
  ✗ aweme/v1/web/aweme/detail: ArgusSecurityPlugin 403 (a_bogus 签名墙, ttwid 游客cookie也不行)
  ✗ spider UA (Baiduspider/Googlebot): 504
  ✓ Playwright 真浏览器开分享页 + 嗅探视频请求 (主通道)
  ✓ yt-dlp --cookies <浏览器导出> (备通道, 抖音提取器需要 s_v_web_id 等签名 cookie)

注意:
  - 视频直链(playaw)有签名时效, 嗅探到立刻下载
  - 下载 UA 必须与浏览器一致, Referer 带 douyin.com
"""
import argparse
import json
import re
import subprocess
from pathlib import Path

import httpx

MOBILE_UA = ("Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 "
             "(KHTML, like Gecko) Chrome/122.0.0.0 Mobile Safari/537.36")
DESKTOP_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36")


def probe_duration(path: Path) -> float | None:
    r = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=nw=1:nk=1", str(path)],
        capture_output=True, text=True,
    )
    return float(r.stdout.strip()) if r.returncode == 0 and r.stdout.strip() else None


def resolve_share(url: str) -> str:
    """分享短链 → 最终长链 (httpx follow)"""
    r = httpx.get(url, headers={"User-Agent": MOBILE_UA}, follow_redirects=True, timeout=30)
    return str(r.url)


def sniff_with_playwright(final_url: str) -> dict:
    """真浏览器开分享页, 嗅探视频直链 + 元数据"""
    from playwright.sync_api import sync_playwright

    video_url: str | None = None
    meta: dict = {"desc": "", "author": "", "item_id": ""}

    m = re.search(r"/video/(\d{10,})", final_url)
    if m:
        meta["item_id"] = m.group(1)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, args=["--mute-audio", "--no-sandbox"])
        ctx = browser.new_context(user_agent=MOBILE_UA, viewport={"width": 414, "height": 896},
                                  locale="zh-CN")
        page = ctx.new_page()

        def on_response(resp):
            nonlocal video_url
            if video_url:
                return
            u = resp.url
            # 命中特征: aweme 播放接口 或 video/tos CDN 路径
            if re.search(r"(aweme/v1/play|/video/tos/|douyinvod\.com|\.mp4\?|\.mp4$)", u):
                video_url = u

        page.on("response", on_response)
        page.goto(final_url, wait_until="domcontentloaded", timeout=60_000)
        page.wait_for_timeout(8000)  # 等自动播放触发视频请求

        # DOM 兜底: <video> src (可能是 blob:, 则挖 source)
        if not video_url:
            try:
                src = page.eval_on_selector(
                    "video", "v => v.currentSrc || v.src || (v.querySelector('source')||{}).src")
                if src and not src.startswith("blob:"):
                    video_url = src
            except Exception:
                pass

        # 元数据: title / 作者
        try:
            title = page.title()
            meta["desc"] = re.sub(r("\s*[-|].*$"), "", title).strip()[:80]
        except Exception:
            pass
        try:
            el = page.query_selector("[class*='author'] , [class*='nickname']")
            if el:
                meta["author"] = (el.text_content() or "").strip()[:40]
        except Exception:
            pass

        browser.close()

    if not video_url:
        raise RuntimeError("playwright 未嗅探到视频直链 (页面可能要求登录/风控)")
    # playwm → playaw 去水印 (老规则, 新链多数本就无水印)
    return {**meta, "url": video_url.replace("playwm", "playaw")}


def download(url: str, path: Path) -> int:
    headers = {"User-Agent": MOBILE_UA, "Referer": "https://www.douyin.com/"}
    size = 0
    with httpx.Client(timeout=120, follow_redirects=True, headers=headers) as c:
        with c.stream("GET", url) as r:
            r.raise_for_status()
            with open(path, "wb") as f:
                for chunk in r.iter_bytes(1 << 16):
                    f.write(chunk)
                    size += len(chunk)
    return size


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", required=True, help="抖音分享链接(短链或长链)")
    ap.add_argument("--out", required=True, help="输出前缀, 生成 <out>.mp4/.json")
    args = ap.parse_args()

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    mp4, meta_p = out.with_suffix(".mp4"), out.with_suffix(".json")

    print("[douyin] 解析分享链接...")
    final = resolve_share(args.url)
    print(f"[douyin] 最终页: {final}")

    meta = sniff_with_playwright(final)
    print(f"[douyin] 直链: {meta['url'][:110]}...")

    size = download(meta["url"], mp4)
    dur = probe_duration(mp4)
    meta_out = {k: v for k, v in meta.items() if k != "url"}
    meta_out.update({"file": str(mp4), "bytes": size, "duration": dur,
                     "source_url": args.url})
    meta_p.write_text(json.dumps(meta_out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"[douyin] OK {mp4} ({size/1e6:.2f} MB, {dur or '?'}s)")
    if not dur:
        raise SystemExit("警告: ffprobe 读不到时长, 文件可能无效")


if __name__ == "__main__":
    main()
