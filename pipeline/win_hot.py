# -*- coding: utf-8 -*-
"""从抖音热榜抓几条新鲜视频链接 (仅用于测试下载链路)"""
import re
import sys
from pathlib import Path
from playwright.sync_api import sync_playwright

OUT = Path(__file__).parent.parent / "samples" / "d2" / "hot_links.txt"

with sync_playwright() as p:
    browser = p.chromium.launch(headless=False, channel="msedge",
                                args=["--mute-audio", "--no-sandbox"])
    ctx = browser.new_context(locale="zh-CN", viewport={"width": 1280, "height": 900})
    ctx.add_init_script(
        "Object.defineProperty(navigator,'webdriver',{get:()=>undefined});"
    )
    page = ctx.new_page()
    page.goto("https://www.douyin.com/hot", wait_until="domcontentloaded", timeout=60_000)
    page.wait_for_timeout(8000)
    links = page.eval_on_selector_all(
        "a[href*='/video/']", "els => els.map(e => e.href)")
    browser.close()

ids = []
for u in links:
    m = re.search(r"/video/(\d{10,})", u)
    if m and m.group(1) not in ids:
        ids.append(m.group(1))
print(f"got {len(ids)} video ids")
for i in ids[:10]:
    print("  https://www.douyin.com/video/" + i)
if ids:
    OUT.write_text("\n".join("https://www.douyin.com/video/" + i for i in ids[:10]),
                   encoding="utf-8")
    print("saved ->", OUT)
