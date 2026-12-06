#!/usr/bin/env python3
"""从 jiazhuangai.com 拉取指定北京时间日期的全部中文文章与正文内容（便携无硬编码版）。"""
from __future__ import annotations

import argparse
import html
import json
import re
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
import sys

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from cleanup_old import cleanup_old_artifacts

CST = timezone(timedelta(hours=8), "Asia/Shanghai")
API_BASE = "https://api.jiazhuangai.com/api/articles"
SITE_BASE = "https://jiazhuangai.com"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/130.0.0.0 Safari/537.36",
    "Accept-Language": "zh-CN,zh;q=0.9",
}


class _HTMLTextExtractor(HTMLParser):
    BLOCK_TAGS = {"p", "div", "section", "article", "h1", "h2", "h3", "h4", "li", "tr", "blockquote", "br"}

    def __init__(self):
        super().__init__()
        self.parts: list[str] = []
        self.images: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if tag in {"script", "style"}:
            self._skip += 1
            return
        if tag == "img":
            src = (dict(attrs).get("src") or "").strip()
            if src:
                self.images.append(src)
        if tag in {"h1", "h2", "h3", "h4"}:
            self.parts.append(f"\n{'#' * int(tag[1])} ")
        elif tag == "li":
            self.parts.append("\n- ")
        elif tag in self.BLOCK_TAGS:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in {"script", "style"} and self._skip > 0:
            self._skip -= 1
            return
        if tag in self.BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data):
        if self._skip == 0:
            self.parts.append(data)

    def get_text(self) -> str:
        raw = html.unescape("".join(self.parts))
        lines = [re.sub(r"[ \t]+", " ", line).strip() for line in raw.splitlines()]
        cleaned: list[str] = []
        for line in lines:
            if not line:
                if cleaned and cleaned[-1] != "":
                    cleaned.append("")
            else:
                cleaned.append(line)
        return "\n".join(cleaned).strip()


def fetch_json(url: str) -> dict:
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=25) as resp:
        return json.loads(resp.read().decode("utf-8"))


def parse_cst_dt(iso_str: str) -> datetime:
    return datetime.fromisoformat(iso_str.replace("Z", "+00:00")).astimezone(CST)


def fetch_articles_for_date(target_date: str, max_pages: int = 8) -> list[dict]:
    """按北京时间 target_date (YYYY-MM-DD) 翻页拉取全部中文文章及其正文。"""
    matched_stubs: list[tuple[datetime, dict]] = []
    seen_ids: set[int] = set()
    for page in range(1, max_pages + 1):
        qs = urllib.parse.urlencode({
            "page": str(page),
            "limit": "12",
            "sortBy": "display_date",
            "orderDirection": "desc",
            "language": "zh-CN",
        })
        payload = fetch_json(f"{API_BASE}?{qs}")
        items = payload.get("items") or []
        if not items:
            break
        oldest_date_on_page = None
        for item in items:
            if item["id"] in seen_ids:
                continue
            seen_ids.add(item["id"])
            dt_cst = parse_cst_dt(item["display_date"])
            day_str = dt_cst.strftime("%Y-%m-%d")
            oldest_date_on_page = day_str
            if day_str == target_date:
                matched_stubs.append((dt_cst, item))
        if oldest_date_on_page and oldest_date_on_page < target_date:
            break

    results: list[dict] = []
    for dt_cst, stub in sorted(matched_stubs, key=lambda pair: pair[0]):
        slug = stub["slug"]
        detail = fetch_json(f"{API_BASE}/{urllib.parse.quote(slug)}")
        extractor = _HTMLTextExtractor()
        extractor.feed(detail.get("content") or "")
        text = extractor.get_text()
        cat_obj = detail.get("category") or stub.get("category") or {}
        results.append({
            "id": detail["id"],
            "slug": slug,
            "url": f"{SITE_BASE}/articles/{slug}",
            "title": detail.get("title") or stub.get("title"),
            "category": cat_obj.get("name") or "其他",
            "category_slug": cat_obj.get("slug") or "",
            "published_cst": dt_cst.strftime("%Y-%m-%d %H:%M"),
            "cover_image": detail.get("cover_image"),
            "images": extractor.images,
            "text": text,
            "char_count": len(text),
        })
    return results


def main() -> int:
    default_yesterday = (datetime.now(CST) - timedelta(days=1)).strftime("%Y-%m-%d")
    parser = argparse.ArgumentParser(description="拉取 jiazhuangai.com 指定日期的中文文章汇总素材")
    parser.add_argument("--date", default=default_yesterday, help=f"目标日期 (YYYY-MM-DD，北京时间，默认昨日 {default_yesterday})")
    parser.add_argument("--out-dir", default="./ai-daily-output/data", help="输出目录（默认 ./ai-daily-output/data）")
    parser.add_argument("--keep-days", type=int, default=3, help="自动清理超过 N 天的历史产物（默认保留 3 天；传 0 关闭自动清理）")
    parser.add_argument("--work-dir", default="", help="清理扫描根目录（默认当 out-dir 名为 data 时取其父目录，否则取 out-dir）")
    args = parser.parse_args()

    out_dir = Path(args.out_dir).expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    articles = fetch_articles_for_date(args.date)

    json_path = out_dir / f"{args.date}.json"
    json_path.write_text(json.dumps({
        "date": args.date,
        "timezone": "Asia/Shanghai",
        "source": SITE_BASE,
        "count": len(articles),
        "articles": articles,
    }, ensure_ascii=False, indent=2), encoding="utf-8")

    grouped: dict[str, list[dict]] = {}
    for art in articles:
        grouped.setdefault(art["category"], []).append(art)

    lines = [
        f"# jiazhuangai.com 原始素材汇总（{args.date}，北京时间）",
        f"- 文章总数：{len(articles)} 篇",
        f"- 覆盖版块（{len(grouped)} 个）：{', '.join(grouped.keys())}",
        "",
    ]
    for cat, cat_articles in grouped.items():
        lines.append(f"## 版块：{cat}（{len(cat_articles)} 篇）")
        lines.append("")
        for idx, art in enumerate(cat_articles, 1):
            lines.append(f"### {idx}. {art['title']}")
            lines.append(f"- 发布时间：{art['published_cst']} | 链接：{art['url']} | 正文字数：{art['char_count']}")
            if art["images"]:
                lines.append(f"- 文内配图：{len(art['images'])} 张（首图：{art['images'][0]}）")
            lines.append("")
            lines.append(art["text"])
            lines.append("")
            lines.append("---")
            lines.append("")

    md_path = out_dir / f"{args.date}_source.md"
    md_path.write_text("\n".join(lines), encoding="utf-8")

    work_dir = Path(args.work_dir).expanduser().resolve() if args.work_dir else (out_dir.parent if out_dir.name == "data" else out_dir)
    cleanup_report = cleanup_old_artifacts(
        work_dir,
        keep_days=args.keep_days,
        exclude_dates=[args.date],
    )
    print(json.dumps({
        "date": args.date,
        "count": len(articles),
        "categories": {k: len(v) for k, v in grouped.items()},
        "json_path": str(json_path),
        "source_md_path": str(md_path),
        "cleanup": {
            "work_dir": cleanup_report["work_dir"],
            "keep_days": cleanup_report["keep_days"],
            "cutoff_date": cleanup_report["cutoff_date"],
            "removed_count": cleanup_report["removed_count"],
            "freed_bytes": cleanup_report["freed_bytes"],
        },
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
