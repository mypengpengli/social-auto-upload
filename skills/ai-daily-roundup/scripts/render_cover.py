#!/usr/bin/env python3
"""多平台 AI 日报封面与信息卡渲染器（便携版，支持 wechat / feed / xhs 三种预设比例）。"""
from __future__ import annotations

import argparse
import asyncio
import html
import json
import shutil
import sys
from pathlib import Path

from patchright.async_api import async_playwright

PRESETS = {
    "wechat": {"width": 900, "height": 383, "scale": 2, "padding": "36px 46px", "title_size": 46, "sub_size": 20},
    "feed": {"width": 1280, "height": 720, "scale": 1, "padding": "56px 72px", "title_size": 64, "sub_size": 28},
    "xhs": {"width": 1080, "height": 1440, "scale": 1, "padding": "72px 68px", "title_size": 68, "sub_size": 30},
}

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
                 title: str, subtitle: str, tags: list[str], bullets: list[str]) -> tuple[int, int]:
    preset = PRESETS[preset_name]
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


def main() -> int:
    parser = argparse.ArgumentParser(description="渲染多平台 AI 日报封面图或信息卡")
    parser.add_argument("--preset", choices=sorted(PRESETS.keys()), default="wechat", help="画幅预设：wechat / feed / xhs")
    parser.add_argument("--out", required=True, help="输出 PNG 路径")
    parser.add_argument("--date", required=True, help="日期显示，如 2026.12.05")
    parser.add_argument("--count", type=int, required=True, help="收录篇数")
    parser.add_argument("--title", default="昨日 AI 相关新内容", help="主标题")
    parser.add_argument("--subtitle", required=True, help="副标题（核心看点）")
    parser.add_argument("--brand", default="小汪玩Ai", help="账号品牌名")
    parser.add_argument("--tags", nargs="+", required=True, help="底部看点标签")
    parser.add_argument("--bullets", nargs="*", default=[], help="可选正文要点卡片（尤其适合 xhs 竖版卡片）")
    args = parser.parse_args()
    w, h = asyncio.run(render(
        Path(args.out).expanduser().resolve(), args.preset, args.brand, args.date,
        args.count, args.title, args.subtitle, args.tags, args.bullets,
    ))
    print(json.dumps({"cover": args.out, "preset": args.preset, "width": w, "height": h}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
