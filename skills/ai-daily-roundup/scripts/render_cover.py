#!/usr/bin/env python3
"""多平台 AI 日报封面与高密度信息卡套图渲染器（支持单图 wechat/feed/xhs 与批量 --cards-json 深度轮播套图）。"""
from __future__ import annotations

import argparse
import asyncio
import html
import json
import shutil
import sys
from pathlib import Path
from typing import Any

from patchright.async_api import async_playwright

PRESETS = {
    "wechat": {"width": 900, "height": 383, "scale": 2, "padding": "36px 46px", "title_size": 46, "sub_size": 20},
    "feed": {"width": 1280, "height": 720, "scale": 1, "padding": "56px 72px", "title_size": 64, "sub_size": 28},
    "bjh": {"width": 1200, "height": 900, "scale": 1, "padding": "64px 72px", "title_size": 66, "sub_size": 28},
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


def build_deck_card_html(deck: dict[str, Any], card: dict[str, Any], index: int, total: int) -> str:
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
    parser.add_argument("--preset", choices=sorted(PRESETS.keys()), default="wechat", help="画幅预设：wechat / feed / xhs")
    parser.add_argument("--out", help="单图模式输出 PNG 路径")
    parser.add_argument("--date", help="日期显示，如 2026.12.05")
    parser.add_argument("--count", type=int, help="收录篇数")
    parser.add_argument("--title", default="昨日 AI 相关新内容", help="主标题")
    parser.add_argument("--subtitle", help="副标题（核心看点）")
    parser.add_argument("--brand", default="小汪玩Ai", help="账号品牌名")
    parser.add_argument("--tags", nargs="+", help="底部看点标签")
    parser.add_argument("--bullets", nargs="*", default=[], help="可选正文要点卡片（尤其适合 xhs 竖版卡片）")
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
    ))
    print(json.dumps({"cover": args.out, "preset": args.preset, "width": w, "height": h}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
