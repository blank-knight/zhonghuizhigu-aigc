# -*- coding: utf-8 -*-
"""水印变体实验: 同一视频, 不同 playaw 参数 → 各下一份 → 首帧 OCR 对比水印"""
import re
from pathlib import Path
from playwright.sync_api import sync_playwright

MOBILE_UA = ("Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 "
             "(KHTML, like Gecko) Chrome/122.0.0.0 Mobile Safari/537.36")
DESKTOP_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36")
URL = "https://www.douyin.com/video/7699695263643913499"
OUT = Path(r"D:\zhonghuizhigu\samples\d2\wm_test")
OUT.mkdir(parents=True, exist_ok=True)

cands: list[str] = []
with sync_playwright() as p:
    browser = p.chromium.launch(headless=True, channel="msedge", args=["--mute-audio", "--no-sandbox"])
    # 桌面 UA: 桌面播放器走 video/tos/
    ctx = browser.new_context(user_agent=DESKTOP_UA, locale="zh-CN",
                              viewport={"width": 1280, "height": 900})
    ctx.add_init_script("Object.defineProperty(navigator,'webdriver',{get:()=>undefined});")
    page = ctx.new_page()
    page.on("response", lambda r: cands.append(r.url)
            if re.search(r"(/video/tos/|douyinvod\.com|aweme/v1/play|\.mp4)", r.url) else None)
    page.goto(URL, wait_until="domcontentloaded", timeout=60_000)
    page.wait_for_timeout(10_000)
    browser.close()

print("candidates:")
for u in cands:
    print(" ", u[:150])
tos = [u for u in cands if "/video/tos/" in u or "douyinvod" in u]
print("\ntos/cdn sources:", len(tos))
if tos:
    (OUT / "tos_url.txt").write_text(tos[0], encoding="utf-8")
    print("saved first tos url")
