# Language: 中文
import asyncio
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from uploader.douyin_uploader import main as douyin_main
from uploader.douyin_uploader.main import DouYinNote, DouYinVideo


class DouyinDeclarationTests(unittest.TestCase):
    def test_upload_only_sets_explicit_declaration(self):
        video = DouYinVideo(
            "标题", "/tmp/demo.mp4", [], 0, "/tmp/cookie.json",
            declaration="已确认声明原文",
        )
        self.assertEqual(video.declaration, "已确认声明原文")

    def test_missing_declaration_does_not_fall_back_to_personal_opinion(self):
        video = DouYinVideo("标题", "/tmp/demo.mp4", [], 0, "/tmp/cookie.json")
        self.assertIsNone(video.declaration)

    def test_legacy_positional_runtime_flags_keep_their_meaning(self):
        video = DouYinVideo(
            "标题", "/tmp/demo.mp4", [], 0, "/tmp/cookie.json",
            None, "", "", None, "",
            "scheduled", False, False,
        )
        self.assertEqual(video.publish_strategy, "scheduled")
        self.assertFalse(video.debug)
        self.assertFalse(video.headless)
        self.assertIsNone(video.declaration)

    def test_apply_declaration_skips_when_unspecified(self):
        video = DouYinVideo("标题", "/tmp/demo.mp4", [], 0, "/tmp/cookie.json")
        video.set_self_declaration = AsyncMock()
        asyncio.run(video.apply_self_declaration(object()))
        video.set_self_declaration.assert_not_awaited()

    def test_apply_declaration_uses_exact_explicit_text(self):
        page = object()
        video = DouYinVideo(
            "标题", "/tmp/demo.mp4", [], 0, "/tmp/cookie.json",
            declaration="已确认声明原文",
        )
        video.set_self_declaration = AsyncMock(return_value=True)
        asyncio.run(video.apply_self_declaration(page))
        video.set_self_declaration.assert_awaited_once_with(page, "已确认声明原文")

    def test_explicit_declaration_failure_blocks_publish(self):
        video = DouYinVideo(
            "标题", "/tmp/demo.mp4", [], 0, "/tmp/cookie.json",
            declaration="已确认声明原文",
        )
        video.set_self_declaration = AsyncMock(return_value=False)
        with self.assertRaisesRegex(RuntimeError, "自主声明"):
            asyncio.run(video.apply_self_declaration(object()))

    def test_declaration_failure_closes_browser_resources(self):
        video = DouYinVideo(
            "标题", "/tmp/demo.mp4", [], 0, "/tmp/cookie.json",
            declaration="已确认声明原文",
        )
        video.validate_upload_args = AsyncMock()
        video.fill_title_and_description = AsyncMock()
        video.set_thumbnail = AsyncMock()
        video.apply_self_declaration = AsyncMock(side_effect=RuntimeError("抖音自主声明设置失败"))

        locator = MagicMock()
        locator.first = locator
        locator.wait_for = AsyncMock()
        locator.set_input_files = AsyncMock()
        locator.count = AsyncMock(return_value=1)
        page = MagicMock()
        page.goto = AsyncMock()
        page.wait_for_url = AsyncMock()
        page.wait_for_selector = AsyncMock()
        page.wait_for_timeout = AsyncMock()
        page.locator.return_value = locator

        context = MagicMock()
        context.new_page = AsyncMock(return_value=page)
        context.close = AsyncMock(side_effect=OSError("close failed"))
        browser = MagicMock()
        browser.new_context = AsyncMock(return_value=context)
        browser.close = AsyncMock()
        playwright = MagicMock()
        playwright.chromium.launch = AsyncMock(return_value=browser)

        with (
            patch.object(douyin_main, "set_init_script", AsyncMock(return_value=context)),
            patch.object(douyin_main.asyncio, "sleep", AsyncMock()),
            self.assertRaisesRegex(RuntimeError, "自主声明"),
        ):
            asyncio.run(video.upload(playwright))

        context.close.assert_awaited_once()
        browser.close.assert_awaited_once()

    def test_note_supports_explicit_declaration_and_prepare_only(self):
        note = DouYinNote(
            image_paths=["a.png"],
            note="正文内容",
            tags=["AI日报"],
            publish_date=0,
            account_file="/tmp/cookie.json",
            title="测试标题",
            declaration="内容为个人观点或见解",
            prepare_only=True,
        )
        self.assertEqual(note.declaration, "内容为个人观点或见解")
        self.assertTrue(note.prepare_only)
        note.set_self_declaration = AsyncMock(return_value=True)
        page = object()
        asyncio.run(note.apply_self_declaration(page))
        note.set_self_declaration.assert_awaited_once_with(page, "内容为个人观点或见解")

    def test_filter_douyin_creator_works_dedupes_and_matches_title_or_id(self):
        works = [
            {
                "aweme_id": "7676863077953867043",
                "item_title": "昨日AI新内容｜11条更新3个能直接用",
                "desc": "昨日AI新内容｜11条更新3个能直接用 正文",
                "create_time": 1796552000,
                "is_pic_word": True,
                "status": {"in_reviewing": False, "reviewed": True},
            },
            {
                "aweme_id": "7676863077953867043",
                "item_title": "昨日AI新内容｜11条更新3个能直接用",
                "desc": "duplicate page item",
                "create_time": 1796552000,
            },
            {
                "aweme_id": "7347693504186895654",
                "item_title": "",
                "desc": "另一条视频 #猫咪",
                "create_time": 1710768212,
            },
        ]
        by_title = douyin_main.filter_douyin_creator_works(works, title="昨日ai新内容")
        self.assertEqual(len(by_title), 1)
        self.assertEqual(by_title[0]["aweme_id"], "7676863077953867043")
        self.assertTrue(by_title[0]["is_pic_word"])

        by_id = douyin_main.filter_douyin_creator_works(works, video_id="7347693504186895654")
        self.assertEqual(len(by_id), 1)
        self.assertIn("猫咪", by_id[0]["desc"])


if __name__ == "__main__":
    unittest.main()
