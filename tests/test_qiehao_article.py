import asyncio
import tempfile
import unittest
from argparse import Namespace
from pathlib import Path
from unittest.mock import AsyncMock, patch

import sau_cli
from uploader.qiehao_uploader.article import (
    QiehaoArticle,
    _filter_qiehao_works,
    _normalize_qiehao_work_item,
    normalize_qiehao_declaration,
    normalize_qiehao_tags,
    validate_qiehao_title,
)
from uploader.qiehao_uploader.session import qiehao_is_login_url


class QiehaoArticleUnitTests(unittest.TestCase):
    def test_login_url_detection(self):
        self.assertTrue(qiehao_is_login_url("https://om.qq.com/userAuth/index"))
        self.assertTrue(qiehao_is_login_url("https://om.qq.com/"))
        self.assertTrue(qiehao_is_login_url("https://open.weixin.qq.com/connect/qrconnect"))
        self.assertFalse(qiehao_is_login_url("https://om.qq.com/main"))
        self.assertFalse(qiehao_is_login_url("https://om.qq.com/main/creation/article"))

    def test_title_declaration_and_tags_validation(self):
        self.assertEqual(validate_qiehao_title("昨日AI圈11大新动态"), "昨日AI圈11大新动态")
        with self.assertRaises(ValueError):
            validate_qiehao_title("太短了")
        with self.assertRaises(ValueError):
            validate_qiehao_title("字" * 65)

        self.assertIsNone(normalize_qiehao_declaration(None))
        self.assertIsNone(normalize_qiehao_declaration("none"))
        self.assertEqual(normalize_qiehao_declaration("ai"), "该文章由AI生成")
        self.assertEqual(normalize_qiehao_declaration("ai-assist"), "该文章由AI辅助创作")
        self.assertEqual(normalize_qiehao_declaration("个人观点，仅供参考"), "个人观点，仅供参考")
        with self.assertRaises(ValueError):
            normalize_qiehao_declaration("bad_decl")

        self.assertEqual(normalize_qiehao_tags("#AI日报,开源大模型,AI日报,科技资讯"), ["AI日报", "开源大模型", "科技资讯"])
        with self.assertRaises(ValueError):
            normalize_qiehao_tags(["这是一个超过八个字的标签"])

    def test_validate_upload_args_conflicts(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            cookie = Path(tmp_dir) / "qh.json"
            cookie.write_text("{}", encoding="utf-8")
            md = Path(tmp_dir) / "art.md"
            md.write_text("这是正文测试内容。", encoding="utf-8")
            cover = Path(tmp_dir) / "cover.png"
            cover.write_bytes(b"\x89PNG\r\n\x1a\n")

            app_conflict = QiehaoArticle(
                "合法标题五个字以上", md, cookie, draft=True, prepare_only=True
            )
            with self.assertRaises(ValueError):
                app_conflict.validate_upload_args()

            app_ok = QiehaoArticle(
                "合法标题五个字以上",
                md,
                cookie,
                cover=cover,
                category="科技",
                tags=["AI日报", "科技资讯"],
                declaration="ai-assist",
            )
            app_ok.validate_upload_args()
            self.assertEqual(app_ok.effective_cover, cover.resolve())
            self.assertEqual(app_ok.declaration, "该文章由AI辅助创作")

    def test_normalize_and_filter_qiehao_works(self):
        raw = [
            {
                "article_id": "20261207A01ABC",
                "title": "昨日AI圈11大新动态：阿里开源低价新模型",
                "type": "0",
                "status": "2",
                "pub_time": "2026-12-07 21:10:00",
                "cover_pics": ["https://inews.gtimg.com/cover.jpg"],
                "read": 5,
            },
            {
                "article_id": "20240305V09GVB",
                "title": "女儿喜欢的可爱猫咪",
                "type": "56",
                "status": "1",
                "pub_time": "2024-03-07 11:20:00",
                "vid": "l3541nwrahh",
            },
        ]
        items = [_normalize_qiehao_work_item(x) for x in raw]
        self.assertEqual(items[0]["media_type"], "article")
        self.assertEqual(items[0]["status"], "审核中")
        self.assertEqual(items[1]["media_type"], "video")
        self.assertEqual(items[1]["status"], "已发布")

        matched = _filter_qiehao_works(items, title_query="昨日ai圈", media_type="article")
        self.assertEqual(len(matched), 1)
        self.assertEqual(matched[0]["article_id"], "20261207A01ABC")

    def test_cli_parser_and_dispatch(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            md = Path(tmp_dir) / "art.md"
            md.write_text("测试正文", encoding="utf-8")
            cover = Path(tmp_dir) / "c.png"
            cover.write_bytes(b"png")

            parser = sau_cli.build_parser()
            args = parser.parse_args([
                "qiehao", "upload-article",
                "--account", "main",
                "--title", "昨日AI圈11大新动态测试",
                "--content-file", str(md),
                "--theme", "plain",
                "--cover", str(cover),
                "--category", "科技",
                "--tags", "AI日报,科技资讯",
                "--declaration", "ai-assist",
                "--prepare-only",
            ])
            self.assertEqual(args.category, "科技")
            self.assertEqual(args.declaration, "ai-assist")
            self.assertTrue(args.prepare_only)

        v_args = Namespace(
            platform="qiehao",
            action="verify",
            account="main",
            title="昨日AI圈",
            article_id=None,
            type="article",
            limit=10,
            headless=True,
        )
        with patch(
            "sau_commands.qiehao.verify_qiehao_works",
            new=AsyncMock(return_value={"ok": True, "matched_count": 1, "items": [{"article_id": "1"}]}),
        ):
            self.assertEqual(asyncio.run(sau_cli.dispatch(v_args)), 0)


if __name__ == "__main__":
    unittest.main()
