#!/usr/bin/env python3
"""多平台 AI 日报封面与信息卡套图渲染器（支持 2.0 高点击大字报 poster 主题与 1.0 深蓝 tech 主题）。"""
from __future__ import annotations

import argparse
import asyncio
import html
import json
import re
import shutil
import sys
from pathlib import Path
from typing import Any

from patchright.async_api import async_playwright

PRESETS = {
    "wechat": {"width": 900, "height": 383, "scale": 2, "padding": "34px 46px", "title_size": 46, "sub_size": 20},
    "feed": {"width": 1280, "height": 720, "scale": 1, "padding": "56px 72px", "title_size": 64, "sub_size": 28},
    "bjh": {"width": 1200, "height": 900, "scale": 1, "padding": "64px 72px", "title_size": 66, "sub_size": 28},
    "xhs": {"width": 1080, "height": 1440, "scale": 1, "padding": "72px 68px", "title_size": 68, "sub_size": 30},
}


def format_highlights(text: str) -> str:
    """将 ==关键词== 转为荧光强调高亮，同时对普通文本进行 HTML 转义。"""
    parts = re.split(r"(==[^=]+==)", str(text))
    rendered: list[str] = []
    for part in parts:
        if part.startswith("==") and part.endswith("==") and len(part) > 4:
            rendered.append(f'<span class="hl">{html.escape(part[2:-2])}</span>')
        else:
            rendered.append(html.escape(part))
    return "".join(rendered)


POSTER_COVER_TEMPLATE = """<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body {
    width: __WIDTH__px;
    height: __HEIGHT__px;
    overflow: hidden;
    font-family: "Noto Sans CJK SC", "PingFang SC", "Microsoft YaHei", "WenQuanYi Zen Hei", sans-serif;
    background: #faf7f0;
    color: #111827;
    position: relative;
    padding: __PADDING__;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
  }
  .top-stripe {
    position: absolute;
    top: 0; left: 0; right: 0;
    height: 10px;
    background: linear-gradient(90deg, #e11d48 0%, #f97316 55%, #facc15 100%);
  }
  .dot-bg {
    position: absolute;
    inset: 0;
    background-image: radial-gradient(rgba(17, 24, 39, 0.08) 1.2px, transparent 1.2px);
    background-size: 24px 24px;
    pointer-events: none;
  }
  .top-row, .center, .tags { position: relative; z-index: 2; }
  .top-row {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 16px;
  }
  .kicker {
    display: inline-flex;
    align-items: center;
    gap: 10px;
    padding: 7px 18px;
    border-radius: 10px;
    background: #111827;
    color: #fef08a;
    font-size: __KICKER_SIZE__px;
    font-weight: 900;
    letter-spacing: 0.5px;
  }
  .brand-right {
    font-size: __KICKER_SIZE__px;
    font-weight: 800;
    color: #4b5563;
    padding: 6px 14px;
    border-radius: 10px;
    background: rgba(17, 24, 39, 0.06);
    border: 1.5px solid rgba(17, 24, 39, 0.14);
  }
  .title {
    font-size: __TITLE_SIZE__px;
    font-weight: 900;
    line-height: 1.18;
    color: #0f172a;
    letter-spacing: -0.5px;
  }
  .hl {
    display: inline;
    background: linear-gradient(180deg, transparent 54%, #fde047 54%, #fde047 94%, transparent 94%);
    color: #be123c;
    padding: 0 5px;
  }
  .subtitle {
    margin-top: 14px;
    font-size: __SUB_SIZE__px;
    color: #374151;
    font-weight: 700;
    line-height: 1.42;
  }
  .tags {
    display: flex;
    flex-wrap: nowrap;
    gap: 12px;
    align-items: center;
  }
  .tag {
    padding: 8px 16px;
    border-radius: 10px;
    background: #ffffff;
    border: 2px solid #111827;
    box-shadow: 3px 3px 0 #111827;
    color: #111827;
    font-size: __TAG_SIZE__px;
    font-weight: 800;
    white-space: nowrap;
  }
  .tag.accent {
    background: #e11d48;
    border-color: #111827;
    color: #ffffff;
  }
</style>
</head>
<body>
  <div class="top-stripe"></div>
  <div class="dot-bg"></div>
  <div class="top-row">
    <div class="kicker">__KICKER__</div>
    <div class="brand-right">__BRAND_RIGHT__</div>
  </div>
  <div class="center">
    <div class="title">__TITLE__</div>
    <div class="subtitle">__SUBTITLE__</div>
  </div>
  <div class="tags">__TAGS_HTML__</div>
</body>
</html>
"""

HTML_TEMPLATE = """<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body {
    width: __WIDTH__px;
    height: __HEIGHT__px;
    overflow: hidden;
    font-family: "Noto Sans CJK SC", "PingFang SC", "Microsoft YaHei", "WenQuanYi Zen Hei", sans-serif;
    background: radial-gradient(circle at 86% 18%, rgba(56, 189, 248, 0.28), transparent 46%),
                radial-gradient(circle at 12% 90%, rgba(99, 102, 241, 0.26), transparent 45%),
                linear-gradient(135deg, #0b1220 0%, #111c33 52%, #0f172a 100%);
    color: #f8fafc;
    position: relative;
    padding: __PADDING__;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
  }
  .grid-overlay {
    position: absolute;
    inset: 0;
    background-image:
      linear-gradient(rgba(148, 163, 184, 0.06) 1px, transparent 1px),
      linear-gradient(90deg, rgba(148, 163, 184, 0.06) 1px, transparent 1px);
    background-size: 36px 36px;
    pointer-events: none;
  }
  .top-row {
    position: relative;
    z-index: 2;
    display: flex;
    align-items: center;
    justify-content: space-between;
  }
  .badge {
    display: inline-flex;
    align-items: center;
    gap: 10px;
    padding: 8px 18px;
    border-radius: 999px;
    background: rgba(56, 189, 248, 0.14);
    border: 1px solid rgba(56, 189, 248, 0.42);
    color: #7dd3fc;
    font-size: 18px;
    font-weight: 700;
  }
  .dot {
    width: 9px;
    height: 9px;
    border-radius: 50%;
    background: #38bdf8;
    box-shadow: 0 0 10px #38bdf8;
  }
  .date-pill {
    font-size: 18px;
    font-weight: 700;
    color: #cbd5e1;
    background: rgba(15, 23, 42, 0.72);
    border: 1px solid rgba(148, 163, 184, 0.26);
    padding: 7px 18px;
    border-radius: 10px;
  }
  .center { position: relative; z-index: 2; }
  .title {
    font-size: __TITLE_SIZE__px;
    font-weight: 900;
    line-height: 1.2;
    background: linear-gradient(90deg, #ffffff 0%, #e0f2fe 70%, #7dd3fc 100%);
    -webkit-background-clip: text;
    -webkit-text-fill-color: transparent;
  }
  .subtitle {
    margin-top: 14px;
    font-size: __SUB_SIZE__px;
    color: #cbd5e1;
    font-weight: 500;
    line-height: 1.48;
  }
  .bullets {
    position: relative;
    z-index: 2;
    margin-top: 28px;
    display: flex;
    flex-direction: column;
    gap: 18px;
  }
  .bullet {
    padding: 22px 26px;
    border-radius: 16px;
    background: rgba(15, 23, 42, 0.72);
    border: 1px solid rgba(56, 189, 248, 0.25);
    font-size: 26px;
    line-height: 1.45;
    color: #e2e8f0;
    font-weight: 600;
  }
  .bullet-num {
    color: #38bdf8;
    margin-right: 12px;
    font-weight: 800;
  }
  .tags {
    position: relative;
    z-index: 2;
    display: flex;
    flex-wrap: wrap;
    gap: 10px;
  }
  .tag {
    padding: 7px 15px;
    border-radius: 8px;
    background: rgba(30, 41, 59, 0.85);
    border: 1px solid rgba(148, 163, 184, 0.24);
    color: #e2e8f0;
    font-size: 16px;
    font-weight: 600;
    white-space: nowrap;
  }
  .tag.accent {
    background: rgba(14, 165, 233, 0.22);
    border-color: rgba(56, 189, 248, 0.48);
    color: #bae6fd;
  }
</style>
</head>
<body>
  <div class="grid-overlay"></div>
  <div class="top-row">
    <div class="badge"><span class="dot"></span><span>__BRAND__ · AI 每日精选</span></div>
    <div class="date-pill">__DATE__ · 共 __COUNT__ 篇</div>
  </div>
  <div class="center">
    <div class="title">__TITLE__</div>
    <div class="subtitle">__SUBTITLE__</div>
    __BULLETS_HTML__
  </div>
  <div class="tags">__TAGS_HTML__</div>
</body>
</html>
"""


def detect_chrome_executable() -> str | None:
    """优先读仓库 conf.LOCAL_CHROME_PATH，再自动检测系统 Chrome；均无则回退 Patchright 内置浏览器。"""
    repo_root = Path(__file__).resolve().parents[3]
    if (repo_root / "conf.py").is_file():
        sys.path.insert(0, str(repo_root))
        try:
            import conf  # type: ignore
            configured = getattr(conf, "LOCAL_CHROME_PATH", "") or ""
            if configured and Path(configured).is_file():
                return configured
        except Exception:
            pass
    for candidate in (
        "google-chrome",
        "google-chrome-stable",
        "chromium",
        "chromium-browser",
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    ):
        found = shutil.which(candidate) if not candidate.startswith("/") else (candidate if Path(candidate).is_file() else None)
        if found:
            return found
    return None


async def render(output_path: Path, preset_name: str, brand: str, date_str: str, count: int,
                 title: str, subtitle: str, tags: list[str], bullets: list[str],
                 theme: str = "poster", kicker: str = "") -> tuple[int, int]:
    preset = PRESETS[preset_name]
    if theme == "poster":
        max_tags = 3 if preset_name in ("wechat", "feed", "bjh") else 4
        tags_html = "".join(
            f'<div class="tag{" accent" if idx == 0 else ""}">{html.escape(tag)}</div>'
            for idx, tag in enumerate(tags[:max_tags])
        )
        kicker_text = kicker or f"{brand} · 实测避坑"
        brand_right = f"{date_str} · 精选 Top 3 / 筛完 {count} 篇" if count else f"{brand} · {date_str}"
        title_size = {"wechat": 52, "feed": 74, "bjh": 76, "xhs": 78}[preset_name]
        sub_size = {"wechat": 22, "feed": 31, "bjh": 31, "xhs": 32}[preset_name]
        kicker_size = {"wechat": 18, "feed": 24, "bjh": 24, "xhs": 24}[preset_name]
        tag_size = {"wechat": 17, "feed": 22, "bjh": 22, "xhs": 22}[preset_name]
        page_html = (
            POSTER_COVER_TEMPLATE
            .replace("__WIDTH__", str(preset["width"]))
            .replace("__HEIGHT__", str(preset["height"]))
            .replace("__PADDING__", preset["padding"])
            .replace("__TITLE_SIZE__", str(title_size))
            .replace("__SUB_SIZE__", str(sub_size))
            .replace("__KICKER_SIZE__", str(kicker_size))
            .replace("__TAG_SIZE__", str(tag_size))
            .replace("__KICKER__", html.escape(kicker_text))
            .replace("__BRAND_RIGHT__", html.escape(brand_right))
            .replace("__TITLE__", format_highlights(title))
            .replace("__SUBTITLE__", format_highlights(subtitle))
            .replace("__TAGS_HTML__", tags_html)
        )
    else:
        tags_html = "".join(
            f'<div class="tag{" accent" if idx == 0 else ""}">{html.escape(tag)}</div>'
            for idx, tag in enumerate(tags[:6])
        )
        if bullets:
            items = "".join(
                f'<div class="bullet"><span class="bullet-num">0{idx}</span>{html.escape(item)}</div>'
                for idx, item in enumerate(bullets[:6], 1)
            )
            bullets_html = f'<div class="bullets">{items}</div>'
        else:
            bullets_html = ""

        page_html = (
            HTML_TEMPLATE
            .replace("__WIDTH__", str(preset["width"]))
            .replace("__HEIGHT__", str(preset["height"]))
            .replace("__PADDING__", preset["padding"])
            .replace("__TITLE_SIZE__", str(preset["title_size"]))
            .replace("__SUB_SIZE__", str(preset["sub_size"]))
            .replace("__BRAND__", html.escape(brand))
            .replace("__DATE__", html.escape(date_str))
            .replace("__COUNT__", str(count))
            .replace("__TITLE__", html.escape(title))
            .replace("__SUBTITLE__", html.escape(subtitle))
            .replace("__BULLETS_HTML__", bullets_html)
            .replace("__TAGS_HTML__", tags_html)
        )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    exe = detect_chrome_executable()
    launch_kwargs = {"headless": True}
    if exe:
        launch_kwargs["executable_path"] = exe
        if "chrome" in Path(exe).name.lower():
            launch_kwargs["channel"] = "chrome"

    async with async_playwright() as p:
        browser = await p.chromium.launch(**launch_kwargs)
        try:
            page = await browser.new_page(
                viewport={"width": preset["width"], "height": preset["height"]},
                device_scale_factor=preset["scale"],
            )
            await page.set_content(page_html, wait_until="load")
            await page.screenshot(path=str(output_path), type="png")
        finally:
            await browser.close()
    return preset["width"] * preset["scale"], preset["height"] * preset["scale"]


DECK_CSS = """
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body {
    width: 1080px;
    height: 1440px;
    overflow: hidden;
    font-family: "Noto Sans CJK SC", "PingFang SC", "Microsoft YaHei", "WenQuanYi Zen Hei", sans-serif;
    background: radial-gradient(circle at 86% 10%, rgba(56, 189, 248, 0.24), transparent 44%),
                radial-gradient(circle at 12% 92%, rgba(99, 102, 241, 0.22), transparent 44%),
                linear-gradient(145deg, #09101d 0%, #101b30 52%, #0d1526 100%);
    color: #f8fafc;
    position: relative;
    padding: 46px 50px 40px 50px;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
    gap: 20px;
  }
  .grid-overlay {
    position: absolute;
    inset: 0;
    background-image:
      linear-gradient(rgba(148, 163, 184, 0.05) 1px, transparent 1px),
      linear-gradient(90deg, rgba(148, 163, 184, 0.05) 1px, transparent 1px);
    background-size: 36px 36px;
    pointer-events: none;
  }
  .top-bar, .main, .footer-bar { position: relative; z-index: 2; }
  .top-bar {
    display: flex;
    align-items: center;
    justify-content: space-between;
  }
  .brand-pill {
    display: inline-flex;
    align-items: center;
    gap: 10px;
    padding: 8px 18px;
    border-radius: 999px;
    background: rgba(56, 189, 248, 0.14);
    border: 1px solid rgba(56, 189, 248, 0.42);
    color: #7dd3fc;
    font-size: 20px;
    font-weight: 700;
  }
  .dot {
    width: 9px; height: 9px; border-radius: 50%;
    background: #38bdf8; box-shadow: 0 0 10px #38bdf8;
  }
  .meta-pills { display: flex; gap: 10px; align-items: center; }
  .pill {
    font-size: 19px; font-weight: 700; color: #cbd5e1;
    background: rgba(15, 23, 42, 0.78);
    border: 1px solid rgba(148, 163, 184, 0.28);
    padding: 7px 16px; border-radius: 10px;
  }
  .pill.page {
    color: #38bdf8;
    border-color: rgba(56, 189, 248, 0.45);
    background: rgba(14, 165, 233, 0.14);
  }
  .main {
    flex: 1;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
    gap: 18px;
    min-height: 0;
  }
  .cover-hero { margin-top: 8px; }
  .cover-title {
    font-size: 72px; font-weight: 900; line-height: 1.15;
    background: linear-gradient(90deg, #ffffff 0%, #e0f2fe 65%, #7dd3fc 100%);
    -webkit-background-clip: text; -webkit-text-fill-color: transparent;
  }
  .cover-sub {
    margin-top: 14px; font-size: 27px; color: #cbd5e1; line-height: 1.45; font-weight: 500;
  }
  .cover-hooks {
    display: flex; flex-direction: column; gap: 12px; margin-top: 22px;
  }
  .hook-row {
    padding: 16px 22px; border-radius: 14px;
    background: rgba(14, 165, 233, 0.12);
    border: 1px solid rgba(56, 189, 248, 0.36);
    font-size: 24px; font-weight: 700; color: #e0f2fe; line-height: 1.38;
  }
  .hook-tag {
    display: inline-block; padding: 2px 10px; border-radius: 6px;
    background: #0284c7; color: #fff; font-size: 18px; margin-right: 10px; vertical-align: 1px;
  }
  .toc-box {
    flex: 1;
    padding: 24px 26px;
    border-radius: 18px;
    background: rgba(15, 23, 42, 0.78);
    border: 1px solid rgba(148, 163, 184, 0.22);
    display: flex; flex-direction: column; gap: 16px;
  }
  .toc-head {
    font-size: 22px; font-weight: 800; color: #7dd3fc;
    display: flex; justify-content: space-between; align-items: center;
  }
  .toc-grid {
    flex: 1;
    display: grid; grid-template-columns: 1fr 1fr; gap: 14px 18px;
    align-content: space-between;
  }
  .toc-item {
    display: flex; align-items: center; gap: 10px;
    font-size: 21px; line-height: 1.35; color: #e2e8f0; font-weight: 600;
    padding: 12px 14px; border-radius: 10px; background: rgba(30, 41, 59, 0.62);
    border: 1px solid rgba(148, 163, 184, 0.14);
  }
  .toc-num { color: #38bdf8; font-weight: 900; flex-shrink: 0; font-size: 19px; }
  .toc-cat { color: #94a3b8; font-size: 16px; font-weight: 500; margin-left: auto; flex-shrink: 0; }

  .sec-banner {
    display: flex; align-items: baseline; justify-content: space-between;
    padding-bottom: 10px; border-bottom: 1px solid rgba(148, 163, 184, 0.22);
  }
  .sec-title { font-size: 36px; font-weight: 900; color: #f8fafc; }
  .sec-range { font-size: 21px; font-weight: 700; color: #7dd3fc; }

  .items-stack {
    flex: 1; display: flex; flex-direction: column; gap: 20px; min-height: 0;
  }
  .item-card {
    flex: 1;
    padding: 24px 28px;
    border-radius: 20px;
    background: rgba(15, 23, 42, 0.82);
    border: 1px solid rgba(56, 189, 248, 0.26);
    display: flex; flex-direction: column; justify-content: space-between; gap: 13px;
  }
  .item-top {
    display: flex; align-items: center; justify-content: space-between; gap: 12px;
  }
  .item-top-left { display: flex; align-items: center; gap: 12px; }
  .num-badge {
    display: inline-flex; align-items: center; justify-content: center;
    min-width: 52px; height: 38px; padding: 0 12px; border-radius: 10px;
    background: linear-gradient(135deg, #0284c7, #2563eb);
    color: #fff; font-size: 24px; font-weight: 900;
  }
  .cat-badge {
    padding: 5px 14px; border-radius: 8px;
    background: rgba(30, 41, 59, 0.92); border: 1px solid rgba(148, 163, 184, 0.3);
    color: #cbd5e1; font-size: 19px; font-weight: 700;
  }
  .status-badge {
    padding: 5px 14px; border-radius: 8px; font-size: 18px; font-weight: 800;
  }
  .status-badge.green { background: rgba(16, 185, 129, 0.16); border: 1px solid rgba(52, 211, 153, 0.45); color: #6ee7b7; }
  .status-badge.amber { background: rgba(245, 158, 11, 0.16); border: 1px solid rgba(251, 191, 36, 0.45); color: #fcd34d; }
  .status-badge.rose  { background: rgba(244, 63, 94, 0.16); border: 1px solid rgba(251, 113, 133, 0.45); color: #fda4af; }
  .item-title {
    font-size: 31px; font-weight: 900; color: #ffffff; line-height: 1.28;
  }
  .metrics-row { display: flex; flex-wrap: wrap; gap: 10px; }
  .metric-chip {
    padding: 6px 14px; border-radius: 8px;
    background: rgba(14, 165, 233, 0.15); border: 1px solid rgba(56, 189, 248, 0.35);
    color: #bae6fd; font-size: 19px; font-weight: 700;
  }
  .item-summary {
    font-size: 23px; line-height: 1.5; color: #e2e8f0; font-weight: 500;
  }
  .info-box {
    padding: 13px 18px; border-radius: 12px; font-size: 21px; line-height: 1.45; font-weight: 600;
  }
  .info-box.how {
    background: rgba(16, 185, 129, 0.10);
    border-left: 4px solid #34d399;
    color: #d1fae5;
  }
  .info-box.pitfall {
    background: rgba(245, 158, 11, 0.11);
    border-left: 4px solid #fbbf24;
    color: #fef3c7;
  }
  .info-label { font-weight: 900; margin-right: 6px; }

  .action-card {
    flex: 1;
    padding: 24px 28px;
    border-radius: 20px;
    background: rgba(15, 23, 42, 0.86);
    border: 1px solid rgba(99, 102, 241, 0.35);
    display: flex; flex-direction: column; justify-content: space-between; gap: 14px;
  }
  .action-title { font-size: 30px; font-weight: 900; color: #e0e7ff; }
  .action-bands { display: flex; flex-direction: column; gap: 12px; flex: 1; justify-content: space-between; }
  .band {
    padding: 14px 18px; border-radius: 13px; font-size: 21px; line-height: 1.45;
  }
  .band.green { background: rgba(16, 185, 129, 0.12); border: 1px solid rgba(52, 211, 153, 0.35); color: #d1fae5; }
  .band.amber { background: rgba(245, 158, 11, 0.12); border: 1px solid rgba(251, 191, 36, 0.35); color: #fef3c7; }
  .band.blue  { background: rgba(56, 189, 248, 0.12); border: 1px solid rgba(56, 189, 248, 0.35); color: #e0f2fe; }
  .band-head { font-size: 22px; font-weight: 900; margin-bottom: 4px; }

  .footer-bar {
    display: flex; align-items: center; justify-content: space-between;
    font-size: 19px; color: #94a3b8; font-weight: 600;
    padding-top: 8px; border-top: 1px solid rgba(148, 163, 184, 0.18);
  }
  .footer-cta { color: #7dd3fc; font-weight: 700; }
"""


POSTER_DECK_CSS = """
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body {
    width: 1080px;
    height: 1440px;
    overflow: hidden;
    font-family: "Noto Sans CJK SC", "PingFang SC", "Microsoft YaHei", "WenQuanYi Zen Hei", sans-serif;
    background: #faf7f0;
    color: #111827;
    position: relative;
    padding: 50px 54px 44px 54px;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
    gap: 24px;
  }
  .top-stripe {
    position: absolute; top: 0; left: 0; right: 0; height: 12px;
    background: linear-gradient(90deg, #e11d48 0%, #f97316 55%, #facc15 100%);
  }
  .dot-bg {
    position: absolute; inset: 0;
    background-image: radial-gradient(rgba(17, 24, 39, 0.075) 1.3px, transparent 1.3px);
    background-size: 26px 26px;
    pointer-events: none;
  }
  .top-bar, .main, .footer-bar { position: relative; z-index: 2; }
  .top-bar {
    display: flex; align-items: center; justify-content: space-between;
  }
  .kicker-pill {
    display: inline-flex; align-items: center; gap: 10px;
    padding: 10px 22px; border-radius: 12px;
    background: #111827; color: #fef08a;
    font-size: 24px; font-weight: 900;
  }
  .page-pill {
    padding: 9px 20px; border-radius: 12px;
    background: #ffffff; border: 2.5px solid #111827;
    box-shadow: 3px 3px 0 #111827;
    color: #111827; font-size: 23px; font-weight: 900;
  }
  .main {
    flex: 1; display: flex; flex-direction: column; justify-content: space-between; gap: 22px; min-height: 0;
  }
  .hl {
    display: inline;
    background: linear-gradient(180deg, transparent 54%, #fde047 54%, #fde047 94%, transparent 94%);
    color: #be123c;
    padding: 0 5px;
  }
  /* Poster Cover */
  .pc-hero {
    display: flex; flex-direction: column; gap: 20px; padding-top: 6px;
  }
  .pc-badge-row { display: flex; gap: 12px; align-items: center; }
  .pc-red-tag {
    padding: 8px 20px; border-radius: 10px;
    background: #e11d48; color: #ffffff;
    font-size: 25px; font-weight: 900;
    border: 2.5px solid #111827; box-shadow: 3px 3px 0 #111827;
  }
  .pc-sub-tag {
    padding: 8px 18px; border-radius: 10px;
    background: #ffffff; color: #374151;
    font-size: 23px; font-weight: 800; border: 2px solid #d1d5db;
  }
  .pc-title {
    font-size: 82px; font-weight: 900; line-height: 1.15; color: #0f172a; letter-spacing: -1px;
  }
  .pc-sub {
    font-size: 33px; font-weight: 700; line-height: 1.45; color: #374151;
  }
  .pc-top3-wrap {
    flex: 1;
    display: flex; flex-direction: column; justify-content: space-between; gap: 18px;
    padding: 26px 28px; border-radius: 22px;
    background: #ffffff; border: 3px solid #111827; box-shadow: 7px 7px 0 #111827;
  }
  .pc-top3-head {
    display: flex; justify-content: space-between; align-items: center;
    padding-bottom: 12px; border-bottom: 2px dashed #cbd5e1;
    font-size: 26px; font-weight: 900; color: #111827;
  }
  .pc-top3-head span.accent { color: #e11d48; }
  .pc-top-item {
    display: flex; align-items: flex-start; gap: 18px;
    padding: 18px 20px; border-radius: 16px;
    background: #f8fafc; border: 2px solid #e2e8f0;
  }
  .pc-num {
    flex-shrink: 0; width: 64px; height: 64px; border-radius: 14px;
    background: #111827; color: #fde047;
    display: flex; align-items: center; justify-content: center;
    font-size: 32px; font-weight: 900;
  }
  .pc-top-body { display: flex; flex-direction: column; gap: 6px; }
  .pc-top-title { font-size: 32px; font-weight: 900; color: #0f172a; line-height: 1.25; }
  .pc-top-desc { font-size: 25px; font-weight: 600; color: #475569; line-height: 1.38; }
  .pc-tail-bar {
    padding: 16px 22px; border-radius: 14px;
    background: #fff1f2; border: 2px solid #fda4af;
    font-size: 25px; font-weight: 800; color: #9f1239;
    text-align: center;
  }
  /* Spotlight Card (1 Top item per card) */
  .sp-card {
    flex: 1; display: flex; flex-direction: column; justify-content: space-between; gap: 20px;
    padding: 34px 36px; border-radius: 24px;
    background: #ffffff; border: 3px solid #111827; box-shadow: 7px 7px 0 #111827;
  }
  .sp-top {
    display: flex; align-items: center; justify-content: space-between; gap: 14px;
  }
  .sp-rank {
    padding: 8px 20px; border-radius: 12px;
    background: #e11d48; color: #ffffff;
    font-size: 26px; font-weight: 900; border: 2px solid #111827;
  }
  .sp-verdict {
    padding: 8px 20px; border-radius: 12px; font-size: 24px; font-weight: 900; border: 2px solid #111827;
  }
  .sp-verdict.green { background: #dcfce7; color: #166534; }
  .sp-verdict.amber { background: #fef3c7; color: #92400e; }
  .sp-verdict.rose  { background: #ffe4e6; color: #9f1239; }
  .sp-title {
    font-size: 50px; font-weight: 900; line-height: 1.22; color: #0f172a;
  }
  .sp-pain {
    padding: 20px 24px; border-radius: 16px;
    background: #f3f4f6; border-left: 7px solid #111827;
    font-size: 27px; font-weight: 700; line-height: 1.48; color: #1f2937;
  }
  .sp-pain-label { color: #e11d48; font-weight: 900; margin-right: 8px; }
  .sp-metrics {
    display: grid; grid-template-columns: repeat(3, 1fr); gap: 14px;
  }
  .sp-metric {
    padding: 18px 16px; border-radius: 16px; text-align: center;
    background: #fef9c3; border: 2.5px solid #111827;
  }
  .sp-metric-val { font-size: 32px; font-weight: 900; color: #be123c; line-height: 1.2; }
  .sp-metric-lbl { margin-top: 6px; font-size: 20px; font-weight: 700; color: #374151; }
  .sp-explain {
    font-size: 28px; font-weight: 600; line-height: 1.55; color: #1f2937;
  }
  .sp-box {
    padding: 20px 24px; border-radius: 16px; font-size: 26px; font-weight: 700; line-height: 1.48;
  }
  .sp-box.try {
    background: #ecfdf5; border: 2.5px solid #10b981; color: #065f46;
  }
  .sp-box.warn {
    background: #fff7ed; border: 2.5px solid #f97316; color: #9a3412;
  }
  .sp-box-head { font-size: 24px; font-weight: 900; margin-bottom: 6px; display: block; }
  /* Quick Roundup Card */
  .qr-head {
    display: flex; flex-direction: column; gap: 8px;
  }
  .qr-title { font-size: 46px; font-weight: 900; color: #0f172a; line-height: 1.2; }
  .qr-sub { font-size: 25px; font-weight: 700; color: #4b5563; }
  .qr-list {
    flex: 1; display: flex; flex-direction: column; justify-content: space-between; gap: 9px;
    padding: 18px 24px; border-radius: 22px;
    background: #ffffff; border: 3px solid #111827; box-shadow: 7px 7px 0 #111827;
  }
  .qr-list.spacious {
    gap: 16px;
    padding: 24px 26px;
  }
  .qr-list.roomy {
    gap: 11px;
    padding: 18px 24px;
  }
  .qr-list.compact {
    gap: 6px;
    padding: 14px 20px;
  }
  .qr-list.dense {
    gap: 5px;
    padding: 12px 18px;
  }
  .qr-row {
    display: flex; align-items: baseline; gap: 12px;
    padding: 9px 13px; border-radius: 12px; background: #f8fafc;
    border-left: 6px solid #94a3b8;
    font-size: 21px; line-height: 1.36; color: #1f2937; font-weight: 600;
  }
  .qr-list.spacious .qr-row,
  .qr-list.roomy .qr-row {
    flex-direction: column;
    align-items: stretch;
    border-left-width: 7px;
    border-radius: 16px;
  }
  .qr-list.spacious .qr-row {
    padding: 18px 22px;
    gap: 9px;
    font-size: 25px;
    line-height: 1.48;
  }
  .qr-list.roomy .qr-row {
    padding: 13px 20px;
    gap: 6px;
    font-size: 23px;
    line-height: 1.42;
  }
  .qr-row-head {
    display: flex;
    align-items: center;
    gap: 12px;
  }
  .qr-list.spacious .qr-name { font-size: 28px; line-height: 1.25; }
  .qr-list.roomy .qr-name { font-size: 25px; line-height: 1.25; }
  .qr-row-body { color: #1f2937; font-weight: 600; }
  .qr-list.compact .qr-row {
    padding: 7px 12px;
    font-size: 19px;
    line-height: 1.32;
    gap: 10px;
  }
  .qr-list.dense .qr-row {
    padding: 5px 10px;
    font-size: 17.5px;
    line-height: 1.28;
    gap: 9px;
  }
  .qr-row.green { border-left-color: #10b981; background: #f0fdf4; }
  .qr-row.amber { border-left-color: #f59e0b; background: #fffbeb; }
  .qr-row.rose  { border-left-color: #e11d48; background: #fff1f2; }
  .qr-name { font-weight: 900; color: #0f172a; flex-shrink: 0; }
  .qr-tag {
    flex-shrink: 0; font-size: 17px; font-weight: 800; padding: 2px 9px; border-radius: 6px;
    background: #e2e8f0; color: #334155;
  }
  .qr-list.spacious .qr-tag { font-size: 20px; padding: 3px 11px; border-radius: 8px; }
  .qr-list.roomy .qr-tag { font-size: 18px; padding: 2px 10px; border-radius: 7px; }
  .qr-list.compact .qr-tag { font-size: 16px; padding: 2px 7px; }
  .qr-list.dense .qr-tag { font-size: 15px; padding: 1px 6px; }
  .qr-row.green .qr-tag { background: #dcfce7; color: #166534; }
  .qr-row.amber .qr-tag { background: #fef3c7; color: #92400e; }
  .qr-row.rose .qr-tag  { background: #ffe4e6; color: #9f1239; }
  .qr-cta-box {
    padding: 20px 26px; border-radius: 18px;
    background: #111827; color: #ffffff;
    font-size: 26px; font-weight: 800; line-height: 1.45;
  }
  .qr-cta-box .hl {
    background: #fde047; color: #111827; padding: 1px 9px; border-radius: 7px; font-weight: 900;
  }
  /* Footer */
  .footer-bar {
    display: flex; align-items: center; justify-content: space-between;
    font-size: 22px; color: #4b5563; font-weight: 700;
    padding-top: 10px; border-top: 2px solid rgba(17, 24, 39, 0.14);
  }
  .footer-cta { color: #e11d48; font-weight: 900; }
"""


def _render_item_html(item: dict[str, Any]) -> str:
    num = html.escape(str(item.get("num", "")))
    cat = html.escape(str(item.get("category", "")))
    status = html.escape(str(item.get("status", "")))
    tone = item.get("status_tone", "green")
    if tone not in ("green", "amber", "rose"):
        tone = "green"
    title = html.escape(str(item.get("title", "")))
    summary = html.escape(str(item.get("summary", "")))
    how = html.escape(str(item.get("how", "")))
    pitfall = html.escape(str(item.get("pitfall", "")))
    metrics = [html.escape(str(m)) for m in (item.get("metrics") or [])[:4]]
    metrics_html = "".join(f'<span class="metric-chip">{m}</span>' for m in metrics)
    status_html = f'<span class="status-badge {tone}">{status}</span>' if status else ""
    how_html = f'<div class="info-box how"><span class="info-label">怎么上手：</span>{how}</div>' if how else ""
    pitfall_html = f'<div class="info-box pitfall"><span class="info-label">避坑提醒：</span>{pitfall}</div>' if pitfall else ""
    return f"""
    <div class="item-card">
      <div class="item-top">
        <div class="item-top-left">
          <span class="num-badge">{num}</span>
          <span class="cat-badge">{cat}</span>
        </div>
        {status_html}
      </div>
      <div class="item-title">{title}</div>
      {f'<div class="metrics-row">{metrics_html}</div>' if metrics_html else ''}
      <div class="item-summary">{summary}</div>
      {how_html}
      {pitfall_html}
    </div>
    """


def _render_action_box_html(action_box: dict[str, Any]) -> str:
    title = html.escape(str(action_box.get("title", "一图决策：现在能试 vs 先观望")))
    bands_html = []
    for band in action_box.get("bands") or []:
        tone = band.get("tone", "blue")
        if tone not in ("green", "amber", "blue"):
            tone = "blue"
        head = html.escape(str(band.get("head", "")))
        body = html.escape(str(band.get("body", "")))
        bands_html.append(
            f'<div class="band {tone}"><div class="band-head">{head}</div><div>{body}</div></div>'
        )
    return f"""
    <div class="action-card">
      <div class="action-title">{title}</div>
      <div class="action-bands">{"".join(bands_html)}</div>
    </div>
    """


def build_poster_deck_card_html(deck: dict[str, Any], card: dict[str, Any], index: int, total: int) -> str:
    brand = html.escape(str(deck.get("brand", "小汪玩Ai")))
    date_str = html.escape(str(deck.get("date", "")))
    total_articles = int(deck.get("count", 0))
    page_label = f"{index:02d} / {total:02d}"
    kicker = html.escape(str(card.get("kicker") or deck.get("kicker") or f"{brand} · 替你实测排雷"))
    card_type = card.get("type", "spotlight")

    if card_type == "poster_cover":
        red_tag = html.escape(str(card.get("red_tag", f"筛完 {total_articles} 篇精选")))
        sub_tag = html.escape(str(card.get("sub_tag", f"{date_str} 实话版")))
        title_html = format_highlights(card.get("title", ""))
        subtitle_html = format_highlights(card.get("subtitle", ""))
        top_items = card.get("top3") or []
        top_html = "".join(
            f"""
            <div class="pc-top-item">
              <div class="pc-num">{idx:02d}</div>
              <div class="pc-top-body">
                <div class="pc-top-title">{format_highlights(it.get("title", ""))}</div>
                <div class="pc-top-desc">{format_highlights(it.get("desc", ""))}</div>
              </div>
            </div>
            """
            for idx, it in enumerate(top_items[:3], 1)
        )
        tail_bar = html.escape(str(card.get("tail_bar", f"其余 {max(total_articles - 3, 0)} 条一句话听个响 + 避坑清单在末页 →")))
        main_html = f"""
        <div class="pc-hero">
          <div class="pc-badge-row">
            <span class="pc-red-tag">{red_tag}</span>
            <span class="pc-sub-tag">{sub_tag}</span>
          </div>
          <div class="pc-title">{title_html}</div>
          <div class="pc-sub">{subtitle_html}</div>
        </div>
        <div class="pc-top3-wrap">
          <div class="pc-top3-head">
            <span>今天只盯这 <span class="accent">3 个狠货</span> 就够了</span>
            <span class="accent">左滑逐个拆解 →</span>
          </div>
          {top_html}
          <div class="pc-tail-bar">{tail_bar}</div>
        </div>
        """
        footer_cta = html.escape(str(card.get("footer_cta", "左滑看 Top 1 实操与避坑 →")))
    elif card_type == "quick_roundup":
        title_html = format_highlights(card.get("title", "顺带一提：其余动态一句话听个响"))
        sub = html.escape(str(card.get("subtitle", "替你过滤掉参数废话，知道值不值得等就行")))
        items_list = card.get("items") or []
        list_cls = "qr-list"
        stacked = False
        if len(items_list) <= 4:
            list_cls = "qr-list spacious"
            stacked = True
        elif len(items_list) == 5:
            list_cls = "qr-list roomy"
            stacked = True
        elif len(items_list) >= 11:
            list_cls = "qr-list dense"
        elif len(items_list) >= 9:
            list_cls = "qr-list compact"
        rows_html = []
        for it in items_list:
            tone = it.get("tone", "amber")
            if tone not in ("green", "amber", "rose"):
                tone = "amber"
            tag = html.escape(str(it.get("tag", "观望")))
            name = html.escape(str(it.get("name", "")))
            one_liner = format_highlights(it.get("text", ""))
            if stacked:
                rows_html.append(
                    f'<div class="qr-row {tone}">'
                    f'<div class="qr-row-head"><span class="qr-tag">{tag}</span><span class="qr-name">{name}</span></div>'
                    f'<div class="qr-row-body">{one_liner}</div>'
                    f'</div>'
                )
            else:
                rows_html.append(
                    f'<div class="qr-row {tone}"><span class="qr-tag">{tag}</span>'
                    f'<div><span class="qr-name">{name}：</span>{one_liner}</div></div>'
                )
        cta_box = format_highlights(card.get("cta_box", "评论区扣个数字：今天你最想先试哪个？ ① / ② / ③"))
        main_html = f"""
        <div class="qr-head">
          <div class="qr-title">{title_html}</div>
          <div class="qr-sub">{sub}</div>
        </div>
        <div class="{list_cls}">{"".join(rows_html)}</div>
        <div class="qr-cta-box">{cta_box}</div>
        """
        footer_cta = html.escape(str(card.get("footer_cta", "先点赞收藏 📌 评论区扣数字聊两句")))
    else:
        rank = html.escape(str(card.get("rank", f"TOP {max(index - 1, 1)} / 3")))
        verdict = html.escape(str(card.get("verdict", "今天就能试")))
        tone = card.get("verdict_tone", "green")
        if tone not in ("green", "amber", "rose"):
            tone = "green"
        title_html = format_highlights(card.get("title", ""))
        pain = format_highlights(card.get("pain", ""))
        metrics = card.get("metrics") or []
        metrics_html = "".join(
            f'<div class="sp-metric"><div class="sp-metric-val">{html.escape(str(m.get("val", "")))}</div>'
            f'<div class="sp-metric-lbl">{html.escape(str(m.get("label", "")))}</div></div>'
            for m in metrics[:3]
        )
        explain = format_highlights(card.get("explain", ""))
        how = format_highlights(card.get("how", ""))
        pitfall = format_highlights(card.get("pitfall", ""))
        main_html = f"""
        <div class="sp-card">
          <div class="sp-top">
            <span class="sp-rank">{rank}</span>
            <span class="sp-verdict {tone}">{verdict}</span>
          </div>
          <div class="sp-title">{title_html}</div>
          <div class="sp-pain"><span class="sp-pain-label">痛点直击：</span>{pain}</div>
          <div class="sp-metrics">{metrics_html}</div>
          <div class="sp-explain">{explain}</div>
          <div class="sp-box try"><span class="sp-box-head">✅ 怎么上手</span>{how}</div>
          <div class="sp-box warn"><span class="sp-box-head">⚠️ 避坑提醒</span>{pitfall}</div>
        </div>
        """
        default_cta = "下一页看其余动态一句话听个响 →" if index == total - 1 else f"左滑看下一个 ({index + 1:02d}/{total:02d}) →"
        footer_cta = html.escape(str(card.get("footer_cta", default_cta)))

    return f"""<!doctype html>
<html lang="zh-CN">
<head><meta charset="utf-8" /><style>{POSTER_DECK_CSS}</style></head>
<body>
  <div class="top-stripe"></div>
  <div class="dot-bg"></div>
  <div class="top-bar">
    <div class="kicker-pill">{kicker}</div>
    <div class="page-pill">{page_label}</div>
  </div>
  <div class="main">{main_html}</div>
  <div class="footer-bar">
    <span>{brand} · 不吹不黑聊 AI（{date_str}）</span>
    <span class="footer-cta">{footer_cta}</span>
  </div>
</body>
</html>"""


def build_deck_card_html(deck: dict[str, Any], card: dict[str, Any], index: int, total: int) -> str:
    if deck.get("theme") == "poster" or card.get("type") in ("poster_cover", "spotlight", "quick_roundup"):
        return build_poster_deck_card_html(deck, card, index, total)
    brand = html.escape(str(deck.get("brand", "小汪玩Ai")))
    date_str = html.escape(str(deck.get("date", "")))
    total_articles = int(deck.get("count", 0))
    page_label = f"{index:02d} / {total:02d}"
    card_type = card.get("type", "detail")

    if card_type == "cover":
        title = html.escape(str(card.get("title", "昨日 AI 相关新内容")))
        subtitle = html.escape(str(card.get("subtitle", "")))
        hooks = card.get("hooks") or []
        hooks_html = "".join(
            f'<div class="hook-row"><span class="hook-tag">{html.escape(str(h.get("tag", "焦点")))}</span>'
            f'{html.escape(str(h.get("text", "")))}</div>'
            for h in hooks[:3]
        )
        toc = card.get("toc") or []
        toc_items = "".join(
            f'<div class="toc-item"><span class="toc-num">{html.escape(str(t.get("num", "")))}</span>'
            f'<span>{html.escape(str(t.get("name", "")))}</span>'
            f'<span class="toc-cat">{html.escape(str(t.get("cat", "")))}</span></div>'
            for t in toc
        )
        main_html = f"""
        <div class="cover-hero">
          <div class="cover-title">{title}</div>
          <div class="cover-sub">{subtitle}</div>
          <div class="cover-hooks">{hooks_html}</div>
        </div>
        <div class="toc-box">
          <div class="toc-head"><span>本期全 {total_articles} 条目录（严格连续编号 01–{total_articles:02d}）</span><span>左滑看完整拆解 →</span></div>
          <div class="toc-grid">{toc_items}</div>
        </div>
        """
        footer_cta = html.escape(str(card.get("footer_cta", "左滑查看每条详细数据、上手方式与避坑清单 →")))
    elif card_type == "summary":
        sec_title = html.escape(str(card.get("section", "一图决策与避坑清单")))
        sec_range = html.escape(str(card.get("range_label", f"覆盖全 {total_articles} 条")))
        main_html = f"""
        <div class="sec-banner">
          <div class="sec-title">{sec_title}</div>
          <div class="sec-range">{sec_range}</div>
        </div>
        {_render_action_box_html(card.get("action_box") or card)}
        """
        footer_cta = html.escape(str(card.get("footer_cta", "建议先收藏 📌 评论区聊聊你最想试哪一个")))
    else:
        sec_title = html.escape(str(card.get("section", "深度速览")))
        sec_range = html.escape(str(card.get("range_label", "")))
        blocks = [_render_item_html(item) for item in (card.get("items") or [])]
        if card.get("action_box"):
            blocks.append(_render_action_box_html(card["action_box"]))
        main_html = f"""
        <div class="sec-banner">
          <div class="sec-title">{sec_title}</div>
          <div class="sec-range">{sec_range}</div>
        </div>
        <div class="items-stack">{"".join(blocks)}</div>
        """
        default_cta = "建议收藏 📌 评论区聊聊你最想试哪一个" if index == total else f"左滑继续看下一页 ({index + 1:02d}/{total:02d}) →"
        footer_cta = html.escape(str(card.get("footer_cta", default_cta)))

    return f"""<!doctype html>
<html lang="zh-CN">
<head><meta charset="utf-8" /><style>{DECK_CSS}</style></head>
<body>
  <div class="grid-overlay"></div>
  <div class="top-bar">
    <div class="brand-pill"><span class="dot"></span><span>{brand} · AI 每日精选</span></div>
    <div class="meta-pills">
      <div class="pill">{date_str} · 共 {total_articles} 篇</div>
      <div class="pill page">{page_label}</div>
    </div>
  </div>
  <div class="main">{main_html}</div>
  <div class="footer-bar">
    <span>{brand} · 昨日 AI 相关新内容（{date_str}）</span>
    <span class="footer-cta">{footer_cta}</span>
  </div>
</body>
</html>"""


async def render_deck(cards_json_path: Path, out_dir: Path) -> list[dict[str, Any]]:
    deck = json.loads(cards_json_path.read_text(encoding="utf-8"))
    cards = deck.get("cards") or []
    if not cards:
        raise ValueError(f"{cards_json_path} 缺少非空的 cards 列表")
    out_dir.mkdir(parents=True, exist_ok=True)
    exe = detect_chrome_executable()
    launch_kwargs: dict[str, Any] = {"headless": True}
    if exe:
        launch_kwargs["executable_path"] = exe
        if "chrome" in Path(exe).name.lower():
            launch_kwargs["channel"] = "chrome"

    outputs: list[dict[str, Any]] = []
    total = len(cards)
    async with async_playwright() as p:
        browser = await p.chromium.launch(**launch_kwargs)
        try:
            page = await browser.new_page(viewport={"width": 1080, "height": 1440}, device_scale_factor=1)
            for idx, card in enumerate(cards, 1):
                filename = card.get("filename") or f"{idx:02d}_{card.get('type', 'card')}.png"
                target = out_dir / filename
                page_html = build_deck_card_html(deck, card, idx, total)
                await page.set_content(page_html, wait_until="load")
                await page.screenshot(path=str(target), type="png")
                outputs.append({"index": idx, "path": str(target), "width": 1080, "height": 1440})
        finally:
            await browser.close()
    return outputs


def main() -> int:
    parser = argparse.ArgumentParser(description="渲染多平台 AI 日报封面图或高密度信息卡套图")
    parser.add_argument("--cards-json", help="批量渲染深度图文套图的 JSON 配置文件路径（配合 --out-dir 使用）")
    parser.add_argument("--out-dir", help="批量套图输出目录（--cards-json 模式必填）")
    parser.add_argument("--preset", choices=sorted(PRESETS.keys()), default="wechat", help="画幅预设：wechat / bjh / feed / xhs")
    parser.add_argument("--theme", choices=("poster", "tech"), default="poster", help="封面视觉主题：poster（2.0浅底高点击大字报，默认）/ tech（1.0深蓝科技风）")
    parser.add_argument("--kicker", default="", help="poster 主题左上角强痛点短标（可选）")
    parser.add_argument("--out", help="单图模式输出 PNG 路径")
    parser.add_argument("--date", help="日期显示，如 2026.12.05")
    parser.add_argument("--count", type=int, help="收录篇数")
    parser.add_argument("--title", default="昨日 AI 相关新内容", help="主标题（poster 主题支持 ==关键词== 荧光高亮）")
    parser.add_argument("--subtitle", help="副标题（核心看点）")
    parser.add_argument("--brand", default="小汪玩Ai", help="账号品牌名")
    parser.add_argument("--tags", nargs="+", help="底部看点标签（poster 主题建议 3 个短标签）")
    parser.add_argument("--bullets", nargs="*", default=[], help="可选正文要点卡片（仅 tech 主题）")
    args = parser.parse_args()

    if args.cards_json:
        if not args.out_dir:
            parser.error("--cards-json 模式必须指定 --out-dir")
        rendered = asyncio.run(render_deck(
            Path(args.cards_json).expanduser().resolve(),
            Path(args.out_dir).expanduser().resolve(),
        ))
        print(json.dumps({"mode": "deck", "count": len(rendered), "cards": rendered}, ensure_ascii=False, indent=2))
        return 0

    missing = [name for name in ("out", "date", "count", "subtitle", "tags") if getattr(args, name) in (None, "")]
    if missing:
        parser.error(f"单图模式缺少必填参数: {', '.join('--' + m for m in missing)}")

    w, h = asyncio.run(render(
        Path(args.out).expanduser().resolve(), args.preset, args.brand, args.date,
        args.count, args.title, args.subtitle, args.tags, args.bullets,
        theme=args.theme, kicker=args.kicker,
    ))
    print(json.dumps({"cover": args.out, "preset": args.preset, "width": w, "height": h}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
