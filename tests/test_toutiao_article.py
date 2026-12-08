import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import sau_cli
from uploader.toutiao_uploader.article import (
    ToutiaoArticle,
    _filter_toutiao_items,
    _summarize_toutiao_cell,
    parse_toutiao_declarations,
    validate_toutiao_title,
)
from uploader.toutiao_uploader.session import toutiao_is_login_url


class ToutiaoArticleUnitTests(unittest.TestCase):
    def test_validate_title_bounds_and_login_url(self):
        self.assertEqual(validate_toutiao_title("  头条测试标题  "), "头条测试标题")
        with self.assertRaises(ValueError):
            validate_toutiao_title("短")
        with self.assertRaises(ValueError):
            validate_toutiao_title("字" * 31)

        self.assertTrue(toutiao_is_login_url("https://mp.toutiao.com/auth/page/login"))
        self.assertTrue(toutiao_is_login_url("https://mp.toutiao.com/"))
        self.assertFalse(toutiao_is_login_url("https://mp.toutiao.com/profile_v4/index"))

    def test_parse_declarations_validation(self):
        self.assertEqual(parse_toutiao_declarations("network,ai,network"), ["network", "ai"])
        self.assertEqual(parse_toutiao_declarations("none"), [])
        with self.assertRaises(ValueError):
            parse_toutiao_declarations("unknown_key")

    def test_validate_upload_args_cover_and_conflicts(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cookie = root / "tt.json"
            cookie.write_text("{}", encoding="utf-8")
            img = root / "cover.png"
            img.write_bytes(b"\x89PNG\r\n\x1a\n")
            txt = root / "demo.txt"
            txt.write_text("正文内容测试段落", encoding="utf-8")

            # 纯文本未传封面时自动回退无封面
            app_no_img = ToutiaoArticle(title="测试纯文本无图", content_file=txt, account_file=cookie)
            app_no_img.validate_upload_args()
            self.assertTrue(app_no_img.no_cover)
            self.assertIsNone(app_no_img.effective_cover)

            # --cover 与 --no-cover 互斥
            app_conflict = ToutiaoArticle(
                title="冲突封面选项", content_file=txt, account_file=cookie, cover=img, no_cover=True
            )
            with self.assertRaises(ValueError):
                app_conflict.validate_upload_args()

            # --draft 与 --prepare-only 互斥
            app_conflict2 = ToutiaoArticle(
                title="冲突模式选项", content_file=txt, account_file=cookie, draft=True, prepare_only=True
            )
            with self.assertRaises(ValueError):
                app_conflict2.validate_upload_args()

    def test_summarize_toutiao_cell_parses_origin_content(self):
        raw = {
            "assembleCell": {
                "itemCell": {
                    "articleBase": {
                        "gidStr": "7347693529893700131",
                        "title": "昨日AI圈11大动态",
                        "publishTime": 1710768214,
                        "itemStatus": 20,
                    },
                    "shareInfo": {"shareURL": "https://www.toutiao.com/i7347693529893700131?foo=bar"},
                    "extra": {
                        "origin_content": json.dumps({
                            "ArticleAttr": {
                                "Gid": "7347693529893700131",
                                "TypeDesc": "文章",
                                "StatusDesc": "已发布",
                            }
                        })
                    },
                }
            }
        }
        summary = _summarize_toutiao_cell(raw)
        assert summary is not None
        self.assertEqual(summary["group_id"], "7347693529893700131")
        self.assertEqual(summary["type"], "文章")
        self.assertEqual(summary["status_label"], "已发布")
        self.assertEqual(summary["url"], "https://www.toutiao.com/i7347693529893700131")

    def test_filter_toutiao_items_by_content_type_and_title(self):
        items = [
            {"group_id": "1", "title": "昨日AI圈12条", "type": "文章"},
            {"group_id": "2", "title": "昨日AI圈12条", "type": "微头条"},
            {"group_id": "3", "title": "猫咪视频", "type": "视频"},
        ]
        arts = _filter_toutiao_items(items, content_type="article", title="昨日AI圈12条")
        self.assertEqual([x["group_id"] for x in arts], ["1"])
        vids = _filter_toutiao_items(items, content_type="video")
        self.assertEqual([x["group_id"] for x in vids], ["3"])
        all_items = _filter_toutiao_items(items, content_type="all", title="昨日AI圈12条")
        self.assertEqual([x["group_id"] for x in all_items], ["1", "2"])

    def test_cli_parser_and_dispatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            md = root / "post.md"
            md.write_text("正文第一段", encoding="utf-8")
            cover = root / "cover.png"
            cover.write_bytes(b"png")

            parser = sau_cli.build_parser()
            args = parser.parse_args([
                "toutiao", "upload-article",
                "--account", "main",
                "--title", "昨日AI圈11大动态：阿里开源低价模型",
                "--content-file", str(md),
                "--cover", str(cover),
                "--declarations", "network,ai",
                "--no-weitoutiao",
                "--draft",
            ])
            with patch("sau_commands.toutiao.upload_toutiao_article", new=AsyncMock(return_value={"status": "draft_saved"})) as mock_up:
                code = asyncio.run(sau_cli.dispatch(args))
            self.assertEqual(code, 0)
            req = mock_up.await_args.args[0]
            self.assertEqual(req.declarations, ["network", "ai"])
            self.assertFalse(req.weitoutiao)
            self.assertTrue(req.draft)
            self.assertFalse(req.headless)

            v_args = parser.parse_args(["toutiao", "verify", "--account", "main", "--title", "昨日AI"])
            with patch(
                "sau_commands.toutiao.verify_toutiao_content",
                new=AsyncMock(return_value={"matched_count": 1, "matched": [{"group_id": "123", "title": "昨日AI"}]}),
            ):
                v_code = asyncio.run(sau_cli.dispatch(v_args))
            self.assertEqual(v_code, 0)


if __name__ == "__main__":
    unittest.main()
