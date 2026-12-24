"""Regression tests for WeChat 贴图 (upload-note) and Toutiao 微头条 (upload-note + verify weitoutiao)."""
from __future__ import annotations

import json
from pathlib import Path
import unittest

import sau_cli
from uploader.toutiao_uploader.article import _filter_toutiao_items
from uploader.toutiao_uploader.note import (
    TOUTIAO_NOTE_CONTENT_MAX,
    TOUTIAO_NOTE_MAX_IMAGES,
    ToutiaoNote,
    compose_weitoutiao_body,
)
from uploader.wechat_uploader.constants import WECHAT_NOTE_CONTENT_MAX, WECHAT_NOTE_TITLE_MAX
from uploader.wechat_uploader.note import WechatNote, build_note_url, compose_note_body


class WechatNoteTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp_dir = Path("/tmp/sau_test_wechat_note")
        self._tmp_dir.mkdir(parents=True, exist_ok=True)
        self.img = self._tmp_dir / "card1.png"
        self.img.write_bytes(b"\x89PNG\r\n\x1a\n")
        self.account = self._tmp_dir / "wechat_test.json"
        self.account.write_text("{}", encoding="utf-8")
        self.identity = self.account.with_suffix(".identity.json")
        self.identity.write_text(json.dumps({"nickname": "测试号"}, ensure_ascii=False), encoding="utf-8")

    def test_build_note_url_uses_create_type_8(self) -> None:
        url = build_note_url("123456789")
        self.assertIn("createType=8", url)
        self.assertIn("token=123456789", url)

    def test_compose_note_body_formats_tags(self) -> None:
        body = compose_note_body("正文内容", ["AI工具", "#效率神器"])
        self.assertEqual(body, "正文内容\n\n#AI工具 #效率神器")

    def test_validate_upload_args_accepts_valid_inputs(self) -> None:
        app = WechatNote(
            images=[self.img],
            title="AI改图8遍不毁脸！",
            account_file=self.account,
            note="极简干货正文",
            tags=["AI工具", "效率神器"],
            broadcast=False,
        )
        app.validate_upload_args()
        self.assertEqual(app.identity["nickname"], "测试号")

    def test_validate_rejects_overlong_title_and_body(self) -> None:
        with self.assertRaises(ValueError):
            WechatNote(
                images=[self.img],
                title="字" * (WECHAT_NOTE_TITLE_MAX + 1),
                account_file=self.account,
            ).validate_upload_args()

        with self.assertRaises(ValueError):
            WechatNote(
                images=[self.img],
                title="短标题",
                account_file=self.account,
                note="正" * (WECHAT_NOTE_CONTENT_MAX + 1),
            ).validate_upload_args()

    def test_cli_parses_wechat_upload_note(self) -> None:
        parser = sau_cli.build_parser()
        args = parser.parse_args([
            "wechat", "upload-note",
            "--account", "main",
            "--images", str(self.img),
            "--title", "短标题测试",
            "--note", "正文",
            "--tags", "AI工具,科技资讯",
            "--no-broadcast",
            "--prepare-only",
        ])
        self.assertEqual(args.platform, "wechat")
        self.assertEqual(args.action, "upload-note")
        self.assertTrue(args.no_broadcast)
        self.assertTrue(args.prepare_only)
        self.assertFalse(args.headless)


class ToutiaoNoteTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp_dir = Path("/tmp/sau_test_toutiao_note")
        self._tmp_dir.mkdir(parents=True, exist_ok=True)
        self.img = self._tmp_dir / "card1.png"
        self.img.write_bytes(b"\x89PNG\r\n\x1a\n")
        self.account = self._tmp_dir / "toutiao_test.json"
        self.account.write_text("{}", encoding="utf-8")

    def test_compose_weitoutiao_body(self) -> None:
        body = compose_weitoutiao_body("标题钩子", "正文内容", ["AI工具", "#科技资讯#"])
        self.assertEqual(body, "标题钩子\n\n正文内容\n\n#AI工具# #科技资讯#")

    def test_validate_upload_args_limits(self) -> None:
        app = ToutiaoNote(
            images=[self.img],
            account_file=self.account,
            title="AI改图8遍不毁脸！",
            note="正文内容",
            tags=["AI工具"],
            declarations="ai",
        )
        app.validate_upload_args()

        with self.assertRaises(ValueError):
            ToutiaoNote(
                images=[self.img] * (TOUTIAO_NOTE_MAX_IMAGES + 1),
                account_file=self.account,
                note="正文",
            ).validate_upload_args()

        with self.assertRaises(ValueError):
            ToutiaoNote(
                images=[self.img],
                account_file=self.account,
                note="字" * (TOUTIAO_NOTE_CONTENT_MAX + 1),
            ).validate_upload_args()

    def test_filter_toutiao_weitoutiao(self) -> None:
        items = [
            {"group_id": "1", "title": "文章A", "type": "文章"},
            {"group_id": "2", "title": "AI改图8遍不毁脸", "type": "微头条"},
        ]
        matched = _filter_toutiao_items(items, content_type="weitoutiao", title="AI改图")
        self.assertEqual(len(matched), 1)
        self.assertEqual(matched[0]["group_id"], "2")

    def test_cli_parses_toutiao_upload_note_and_verify_weitoutiao(self) -> None:
        parser = sau_cli.build_parser()
        args = parser.parse_args([
            "toutiao", "upload-note",
            "--account", "main",
            "--images", str(self.img),
            "--title", "AI改图8遍不毁脸",
            "--note", "正文",
            "--tags", "AI工具,科技资讯",
            "--declarations", "ai",
        ])
        self.assertEqual(args.platform, "toutiao")
        self.assertEqual(args.action, "upload-note")
        self.assertFalse(args.headless)
        self.assertFalse(args.first_publish)

        fp_args = parser.parse_args([
            "toutiao", "upload-note",
            "--account", "main",
            "--images", str(self.img),
            "--title", "AI改图8遍不毁脸",
            "--note", "正文",
            "--declarations", "ai",
            "--first-publish",
        ])
        self.assertTrue(fp_args.first_publish)

        vargs = parser.parse_args([
            "toutiao", "verify",
            "--account", "main",
            "--type", "weitoutiao",
            "--title", "AI改图",
        ])
        self.assertEqual(vargs.content_type, "weitoutiao")


if __name__ == "__main__":
    unittest.main()
