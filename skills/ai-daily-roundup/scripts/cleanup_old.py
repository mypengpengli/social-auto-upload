#!/usr/bin/env python3
"""按日期自动清理 ai-daily-roundup 的历史素材与草稿产物（默认保留最近 3 天）。

仅清理 work-dir 下 data/、drafts/、runs/ 目录中文件名包含合法 YYYY-MM-DD 日期且早于截止日期的
文件或子目录；不含日期的脚本、配置或说明文件绝不会被误删。
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Iterable

CST = timezone(timedelta(hours=8), "Asia/Shanghai")
DATE_RE = re.compile(r"(?<!\d)(\d{4}-\d{2}-\d{2})(?!\d)")
DEFAULT_SUBDIRS = ("data", "drafts", "runs")


def extract_date_from_name(name: str) -> date | None:
    """从文件或目录名中提取第一个合法的 YYYY-MM-DD 日期。"""
    for match in DATE_RE.finditer(name):
        raw = match.group(1)
        try:
            return datetime.strptime(raw, "%Y-%m-%d").date()
        except ValueError:
            continue
    return None


def _path_size_bytes(path: Path) -> int:
    if path.is_symlink() or path.is_file():
        try:
            return path.lstat().st_size
        except OSError:
            return 0
    total = 0
    if path.is_dir():
        for child in path.rglob("*"):
            if child.is_symlink() or child.is_file():
                try:
                    total += child.lstat().st_size
                except OSError:
                    pass
    return total


def cleanup_old_artifacts(
    work_dir: Path,
    keep_days: int = 3,
    *,
    today: date | None = None,
    exclude_dates: Iterable[str | date] = (),
    dry_run: bool = False,
    subdirs: Iterable[str] = DEFAULT_SUBDIRS,
) -> dict:
    """清理 work_dir 下超过 keep_days 天的按日产物。

    规则：
    - keep_days <= 0 时跳过清理（视为关闭自动清理）。
    - cutoff_date = today(北京时间) - timedelta(days=keep_days)。
      例如今天 2026-12-06、keep_days=3，则 cutoff_date=2026-12-03：
      保留 12-03、12-04、12-05（以及 12-06），删除 12-02 及更早产物。
    - exclude_dates 中指定的日期永远跳过，防止回填旧日期素材时误删当前工作日期。
    """
    work_dir = Path(work_dir).expanduser().resolve()
    ref_today = today or datetime.now(CST).date()

    excluded: set[date] = set()
    for item in exclude_dates:
        if isinstance(item, date):
            excluded.add(item)
        else:
            parsed = extract_date_from_name(str(item))
            if parsed is not None:
                excluded.add(parsed)

    if keep_days <= 0:
        return {
            "work_dir": str(work_dir),
            "keep_days": keep_days,
            "today": ref_today.isoformat(),
            "cutoff_date": None,
            "dry_run": dry_run,
            "skipped": True,
            "removed_count": 0,
            "freed_bytes": 0,
            "removed": [],
            "kept_count": 0,
        }

    cutoff_date = ref_today - timedelta(days=keep_days)
    removed: list[dict] = []
    freed_bytes = 0
    kept_count = 0

    for sub in subdirs:
        target_dir = work_dir / sub
        if not target_dir.is_dir() or target_dir.is_symlink():
            continue
        for entry in sorted(target_dir.iterdir(), key=lambda p: p.name):
            entry_date = extract_date_from_name(entry.name)
            if entry_date is None:
                continue
            if entry_date in excluded or entry_date >= cutoff_date:
                kept_count += 1
                continue

            size_bytes = _path_size_bytes(entry)
            is_dir = entry.is_dir() and not entry.is_symlink()
            if not dry_run:
                if entry.is_symlink() or entry.is_file():
                    entry.unlink()
                elif is_dir:
                    shutil.rmtree(entry)
            removed.append({
                "path": str(entry),
                "date": entry_date.isoformat(),
                "type": "dir" if is_dir else "file",
                "bytes": size_bytes,
            })
            freed_bytes += size_bytes

    return {
        "work_dir": str(work_dir),
        "keep_days": keep_days,
        "today": ref_today.isoformat(),
        "cutoff_date": cutoff_date.isoformat(),
        "dry_run": dry_run,
        "skipped": False,
        "removed_count": len(removed),
        "freed_bytes": freed_bytes,
        "removed": removed,
        "kept_count": kept_count,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="按日期清理 ai-daily-roundup 历史产物（默认保留最近 3 天）")
    parser.add_argument("--work-dir", default="./ai-daily-output", help="日报产物根目录（包含 data/ 与 drafts/）")
    parser.add_argument("--keep-days", type=int, default=3, help="保留最近 N 天产物（默认 3；传 0 表示不清理）")
    parser.add_argument("--today", default="", help="可选基准日期 YYYY-MM-DD（默认北京时间今天）")
    parser.add_argument("--exclude-date", action="append", default=[], help="保护指定日期 YYYY-MM-DD 不被删除，可重复传入")
    parser.add_argument("--dry-run", action="store_true", help="仅预览将删除的条目，不实际删除")
    args = parser.parse_args()

    ref_today = None
    if args.today:
        ref_today = datetime.strptime(args.today, "%Y-%m-%d").date()

    report = cleanup_old_artifacts(
        Path(args.work_dir),
        keep_days=args.keep_days,
        today=ref_today,
        exclude_dates=args.exclude_date,
        dry_run=args.dry_run,
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
