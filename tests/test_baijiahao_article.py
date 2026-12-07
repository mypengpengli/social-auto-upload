import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import sau_cli
from uploader.baijiahao_uploader.article import (
    BaiJiaHaoArticle,
    _extract_article_id,
    _prepare_body_html_and_markers,
    _summarize_article_item,
    validate_baijiahao_title,
)


class BaijiahaoArticleUnitTests(unittest.TestCase):
    def test_validate_title_bounds(self):
        self.assertEqual(validate_baijiahao_title("  测试标题  "), "测试标题")
        with self.assertRaises(ValueError):
            validate_baijiahao_title("短")
        with self.assertRaises(ValueError):
            validate_baijiahao_title("字" * 65)

    def test_prepare_body_html_replaces_images_and_sections(self):
        img = Path("/tmp/demo.png")
        html, insertions = _prepare_body_html_and_markers(
            ["<section><p>首段</p>", img, "<figure><figcaption>说明</figcaption></figure></section>"]
        )
        self.assertEqual(len(insertions), 1)
        marker, path = insertions[0]
        self.assertEqual(path, img)
        self.assertIn(marker, html)
        self.assertNotIn("<section", html)
        self.assertNotIn("<figure", html)
        self.assertIn("<div", html)

    def test_validate_upload_args_auto_uses_first_body_image_as_cover(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cookie = root / "bjh.json"
            cookie.write_text("{}", encoding="utf-8")
            img = root / "cover.png"
            img.write_bytes(b"\x89PNG\r\n\x1a\n")
            html_file = root / "demo.html"
            html_file.write_text('<p>正文第一段内容</p><img src="cover.png">', encoding="utf-8")

            app = BaiJiaHaoArticle(
                title="百家号测试文章标题",
                content_file=html_file,
                account_file=cookie,
            )
            app.validate_upload_args()
            self.assertEqual(app.effective_cover, img.resolve())

    def test_validate_upload_args_requires_cover_when_no_body_image(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cookie = root / "bjh.json"
            cookie.write_text("{}", encoding="utf-8")
            txt_file = root / "demo.txt"
            txt_file.write_text("纯文本正文内容", encoding="utf-8")

            app = BaiJiaHaoArticle(
                title="百家号纯文本标题",
                content_file=txt_file,
                account_file=cookie,
            )
            with self.assertRaises(ValueError):
                app.validate_upload_args()

    def test_validate_upload_args_rejects_draft_and_prepare_only_together(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cookie = root / "bjh.json"
            cookie.write_text("{}", encoding="utf-8")
            img = root / "cover.png"
            img.write_bytes(b"png")
            txt_file = root / "demo.txt"
            txt_file.write_text("正文内容", encoding="utf-8")

            app = BaiJiaHaoArticle(
                title="冲突选项标题",
                content_file=txt_file,
                account_file=cookie,
                cover=img,
                draft=True,
                prepare_only=True,
            )
            with self.assertRaises(ValueError):
                app.validate_upload_args()

    def test_extract_article_id_and_summarize(self):
        aid = _extract_article_id([{"article_id": "1799999"}], "https://baijiahao.baidu.com/builder/rc/clue")
        self.assertEqual(aid, "1799999")
        aid_url = _extract_article_id([], "https://baijiahao.baidu.com/builder/rc/edit?article_id=1888888")
        self.assertEqual(aid_url, "1888888")

        summary = _summarize_article_item({
            "article_id": "1793950730364240447",
            "title": "测试作品",
            "type": "news",
            "status": "publish",
            "publish_at": "2026-12-06 22:30:00",
        })
        self.assertEqual(summary["status_label"], "已发布")
        self.assertEqual(summary["preview_url"], "https://baijiahao.baidu.com/builder/preview/s?id=1793950730364240447")

    def test_cli_parser_and_dispatch_for_upload_article_and_verify(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            md_file = root / "post.md"
            md_file.write_text("# 标题\n\n正文内容", encoding="utf-8")
            cover_file = root / "cover.png"
            cover_file.write_bytes(b"png")

            parser = sau_cli.build_parser()
            args = parser.parse_args([
                "baijiahao",
                "upload-article",
                "--account", "main",
                "--title", "测试百家号文章标题",
                "--content-file", str(md_file),
                "--cover", str(cover_file),
                "--ai-declaration",
                "--no-auto-video",
                "--draft",
            ])
            self.assertTrue(args.ai_declaration)
            self.assertTrue(args.no_auto_video)
            self.assertFalse(args.no_auto_podcast)
            self.assertTrue(args.draft)

            with patch("sau_commands.baijiahao.upload_baijiahao_article", new=AsyncMock(return_value={"status": "draft_saved"})) as mock_up:
                code = asyncio.run(sau_cli.dispatch(args))
            self.assertEqual(code, 0)
            req = mock_up.await_args.args[0]
            self.assertFalse(req.auto_video)
            self.assertTrue(req.auto_podcast)
            self.assertTrue(req.ai_declaration)
            self.assertTrue(req.draft)

            v_args = parser.parse_args([
                "baijiahao", "verify", "--account", "main", "--title", "昨日AI", "--type", "news",
            ])
            with patch(
                "sau_commands.baijiahao.verify_baijiahao_content",
                new=AsyncMock(return_value={"matched_count": 1, "matched": [{"article_id": "123", "title": "昨日AI"}]}),
            ):
                v_code = asyncio.run(sau_cli.dispatch(v_args))
            self.assertEqual(v_code, 0)


if __name__ == "__main__":
    unittest.main()
