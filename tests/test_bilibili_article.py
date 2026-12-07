import asyncio
import tempfile
import unittest
from argparse import Namespace
from pathlib import Path
from unittest.mock import AsyncMock, patch

import sau_cli
from uploader.bilibili_uploader.article import (
    BilibiliArticle,
    _filter_bilibili_works,
    _merge_bilibili_work_lists,
    _normalize_bilibili_opus_item,
    normalize_bilibili_visibility,
    validate_bilibili_title,
)
from uploader.bilibili_uploader.web_session import (
    bilibili_is_login_url,
    resolve_bilibili_web_account_file,
)


class BilibiliArticleUnitTests(unittest.TestCase):
    def test_web_session_helpers(self):
        self.assertTrue(bilibili_is_login_url("https://passport.bilibili.com/login"))
        self.assertFalse(bilibili_is_login_url("https://member.bilibili.com/platform/home"))
        p = resolve_bilibili_web_account_file("/tmp/bilibili_main.json")
        self.assertEqual(p.name, "bilibili_main_web.json")
        self.assertEqual(resolve_bilibili_web_account_file(p).name, "bilibili_main_web.json")

    def test_title_and_visibility_validation(self):
        self.assertEqual(validate_bilibili_title("昨日AI圈11大动态"), "昨日AI圈11大动态")
        with self.assertRaises(ValueError):
            validate_bilibili_title("   ")
        with self.assertRaises(ValueError):
            validate_bilibili_title("字" * 51)
        self.assertEqual(normalize_bilibili_visibility(None), "public")
        self.assertEqual(normalize_bilibili_visibility("仅自己可见"), "private")
        with self.assertRaises(ValueError):
            normalize_bilibili_visibility("friends")

    def test_validate_upload_args_checks_conflicts_and_files(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            cookie = Path(tmp_dir) / "bilibili_main_web.json"
            cookie.write_text("{}", encoding="utf-8")
            md = Path(tmp_dir) / "art.md"
            md.write_text("正文内容测试。", encoding="utf-8")
            cover = Path(tmp_dir) / "cover.png"
            cover.write_bytes(b"\x89PNG\r\n\x1a\n")

            app_conflict = BilibiliArticle(
                "合法标题", md, Path(tmp_dir) / "bilibili_main.json", draft=True, prepare_only=True
            )
            with self.assertRaises(ValueError):
                app_conflict.validate_upload_args()

            app_ok = BilibiliArticle(
                "合法标题",
                md,
                Path(tmp_dir) / "bilibili_main.json",
                cover=cover,
                ai_declaration=True,
                original=False,
            )
            app_ok.validate_upload_args()
            self.assertEqual(app_ok.effective_cover, cover.resolve())
            self.assertTrue(app_ok.ai_declaration)

    def test_normalize_and_filter_bilibili_works(self):
        raw = [
            {
                "dyn_id": "1224838258129633319",
                "rid": 51470212,
                "title": "关于Coding Plan",
                "state": 0,
                "publish_time": 1796653066,
                "stat": {"view": 10, "like": 2},
            },
            {
                "dyn_id": "1225000000000000001",
                "title": "昨日AI圈11大动态：阿里开源低价模型",
                "state": -4,
            },
        ]
        items = [_normalize_bilibili_opus_item(x) for x in raw]
        self.assertEqual(items[0]["opus_id"], "1224838258129633319")
        self.assertEqual(items[0]["cv_id"], "51470212")
        self.assertEqual(items[0]["status"], "已发布")
        self.assertEqual(items[0]["url"], "https://www.bilibili.com/opus/1224838258129633319")
        self.assertEqual(items[1]["status"], "审核中")

        matched = _filter_bilibili_works(items, title_query="昨日ai圈")
        self.assertEqual(len(matched), 1)
        self.assertEqual(matched[0]["opus_id"], "1225000000000000001")

    def test_merge_bilibili_work_lists_deduplicates_by_cv_id(self):
        creation_items = [
            {
                "dyn_id": "1279107776925138952",
                "rid": 54270534,
                "title": "昨日AI圈11大动态：阿里开源低价模型",
                "pub_time": "2026-12-07 22:31",
            }
        ]
        article_items = [
            {
                "id": 54270534,
                "title": "昨日AI圈11大动态：阿里开源低价模型",
                "state": 0,
                "publish_time": 1796653894,
                "stats": {"view": 12, "like": 3},
            },
            {
                "id": 54270001,
                "title": "另一篇旧专栏",
                "state": 0,
                "publish_time": 1796500000,
                "stats": {"view": 50, "like": 5},
            },
        ]
        merged = _merge_bilibili_work_lists(creation_items, article_items)
        self.assertEqual(len(merged), 2)
        first = merged[0]
        self.assertEqual(first["opus_id"], "1279107776925138952")
        self.assertEqual(first["cv_id"], "54270534")
        self.assertEqual(first["status"], "已发布")
        self.assertEqual(first["state_code"], 0)
        self.assertEqual(first["view_count"], 12)
        self.assertEqual(first["cv_url"], "https://www.bilibili.com/read/cv54270534")

    def test_cli_parser_and_dispatch_verify(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            md = Path(tmp_dir) / "art.md"
            md.write_text("测试正文", encoding="utf-8")
            cover = Path(tmp_dir) / "c.png"
            cover.write_bytes(b"png")

            parser = sau_cli.build_parser()
            args = parser.parse_args([
                "bilibili", "upload-article",
                "--account", "main",
                "--title", "昨日AI圈11大动态：阿里开源低价模型",
                "--content-file", str(md),
                "--theme", "plain",
                "--cover", str(cover),
                "--ai-declaration",
                "--prepare-only",
            ])
            self.assertTrue(args.ai_declaration)
            self.assertTrue(args.prepare_only)

        v_args = Namespace(
            platform="bilibili",
            action="verify",
            account="main",
            title="昨日AI圈",
            opus_id=None,
            limit=10,
            headless=True,
        )
        with patch(
            "sau_commands.bilibili.verify_bilibili_works",
            new=AsyncMock(return_value={"ok": True, "matched_count": 1, "items": [{"opus_id": "1"}]}),
        ):
            self.assertEqual(asyncio.run(sau_cli.dispatch(v_args)), 0)


if __name__ == "__main__":
    unittest.main()
