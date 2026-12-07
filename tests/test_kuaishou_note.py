import asyncio
import tempfile
import unittest
from argparse import Namespace
from pathlib import Path
from unittest.mock import AsyncMock, patch

import sau_cli
import sau_commands.kuaishou
from uploader.ks_uploader.main import (
    KSNote,
    _filter_kuaishou_works,
    _normalize_kuaishou_work_item,
    compose_kuaishou_note_text,
    normalize_kuaishou_declaration,
    normalize_kuaishou_visibility,
)


class KuaishouHelperTests(unittest.TestCase):
    def test_normalize_declaration_aliases_and_exact_labels(self):
        self.assertIsNone(normalize_kuaishou_declaration(None))
        self.assertIsNone(normalize_kuaishou_declaration(""))
        self.assertIsNone(normalize_kuaishou_declaration("none"))
        self.assertEqual(normalize_kuaishou_declaration("ai"), "内容为AI生成")
        self.assertEqual(normalize_kuaishou_declaration("personal"), "个人观点，仅供参考")
        self.assertEqual(normalize_kuaishou_declaration("opinion"), "个人观点，仅供参考")
        self.assertEqual(normalize_kuaishou_declaration("network"), "素材来源于网络")
        self.assertEqual(normalize_kuaishou_declaration("fiction"), "演绎情节，仅供娱乐")
        self.assertEqual(normalize_kuaishou_declaration("内容为AI生成"), "内容为AI生成")
        with self.assertRaises(ValueError):
            normalize_kuaishou_declaration("unknown_decl")

    def test_normalize_visibility(self):
        self.assertEqual(normalize_kuaishou_visibility(None), "public")
        self.assertEqual(normalize_kuaishou_visibility("friends"), "friends")
        self.assertEqual(normalize_kuaishou_visibility("仅自己可见"), "private")
        with self.assertRaises(ValueError):
            normalize_kuaishou_visibility("secret")

    def test_compose_note_text_fallback_and_tag_cap(self):
        body, tags, total_len = compose_kuaishou_note_text(
            note="",
            title="只有标题也能发",
            tags=["#AI日报", "开源大模型", "AI日报", "科技资讯", "第四个被截断"],
        )
        self.assertEqual(body, "只有标题也能发")
        self.assertEqual(tags, ["AI日报", "开源大模型", "科技资讯"])
        expected = "只有标题也能发\n#AI日报 #开源大模型 #科技资讯 "
        self.assertEqual(total_len, len(expected))

    def test_validate_upload_args_enforces_char_and_image_limits(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            cookie = Path(tmp_dir) / "ks.json"
            cookie.write_text("{}", encoding="utf-8")
            img = Path(tmp_dir) / "1.png"
            img.write_bytes(b"\x89PNG\r\n\x1a\n")

            with patch("uploader.ks_uploader.main.cookie_auth", new=AsyncMock(return_value=True)):
                too_long = KSNote(
                    image_paths=[str(img)],
                    note="字" * 495,
                    tags=["AI日报", "科技资讯"],
                    publish_date=0,
                    account_file=str(cookie),
                )
                with self.assertRaises(ValueError) as ctx:
                    asyncio.run(too_long.validate_upload_args())
                self.assertIn("500", str(ctx.exception))

                too_many_imgs = KSNote(
                    image_paths=[str(img)] * 32,
                    note="正常文案",
                    tags=["AI日报"],
                    publish_date=0,
                    account_file=str(cookie),
                )
                with self.assertRaises(ValueError) as ctx2:
                    asyncio.run(too_many_imgs.validate_upload_args())
                self.assertIn("31", str(ctx2.exception))

                ok_note = KSNote(
                    image_paths=[str(img)],
                    note="昨日AI圈11大动态",
                    tags=["AI日报"],
                    publish_date=0,
                    account_file=str(cookie),
                    declaration="ai",
                    visibility="friends",
                    prepare_only=True,
                )
                asyncio.run(ok_note.validate_upload_args())
                self.assertEqual(ok_note.declaration, "内容为AI生成")
                self.assertEqual(ok_note.visibility, "friends")

    def test_normalize_and_filter_kuaishou_works(self):
        raw_items = [
            {
                "workId": "3xp63ijpt8kyh8e",
                "title": "昨日AI圈11大硬核更新 #AI日报",
                "publishStatus": 4,
                "showAtlasIcon": True,
                "publishCoverUrl": "https://example.com/cover.jpg",
                "uploadTime": 1796645571978,
                "playCount": 120,
                "likeCount": 15,
                "commentCount": 2,
            },
            {
                "photoId": 999888,
                "title": "其他视频作品",
                "statusText": "审核中",
                "photoType": "video",
                "createTime": "2026-12-07 18:00:00",
            },
        ]
        normalized = [_normalize_kuaishou_work_item(x) for x in raw_items]
        self.assertEqual(normalized[0]["photo_id"], "3xp63ijpt8kyh8e")
        self.assertEqual(normalized[0]["media_type"], "note")
        self.assertEqual(normalized[0]["status"], "已发布")
        self.assertEqual(normalized[0]["cover_url"], "https://example.com/cover.jpg")
        self.assertEqual(normalized[0]["view_count"], 120)
        self.assertTrue(normalized[0]["create_time"].startswith("2026-12-07"))
        self.assertEqual(normalized[1]["media_type"], "video")
        self.assertEqual(normalized[1]["status"], "审核中")

        by_title = _filter_kuaishou_works(normalized, title_query="昨日ai圈11大")
        self.assertEqual(len(by_title), 1)
        self.assertEqual(by_title[0]["photo_id"], "3xp63ijpt8kyh8e")

        by_id = _filter_kuaishou_works(normalized, photo_id="999888")
        self.assertEqual(len(by_id), 1)
        self.assertEqual(by_id[0]["caption"], "其他视频作品")


class KuaishouCliTests(unittest.TestCase):
    def test_parser_accepts_upload_note_new_flags_without_title(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            img = Path(tmp_dir) / "1.png"
            img.write_bytes(b"img")
            note_file = Path(tmp_dir) / "note.txt"
            note_file.write_text("从文件读取的图文正文", encoding="utf-8")

            parser = sau_cli.build_parser()
            args = parser.parse_args(
                [
                    "kuaishou",
                    "upload-note",
                    "--account",
                    "main",
                    "--images",
                    str(img),
                    "--notef",
                    str(note_file),
                    "--tags",
                    "AI日报,开源大模型",
                    "--declaration",
                    "ai",
                    "--visibility",
                    "private",
                    "--prepare-only",
                ]
            )
        self.assertEqual(args.title, "")
        self.assertEqual(args.notef, note_file)
        self.assertEqual(args.declaration, "ai")
        self.assertEqual(args.visibility, "private")
        self.assertTrue(args.prepare_only)

    def test_dispatch_upload_note_reads_notef_and_forwards_options(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            img = Path(tmp_dir) / "1.png"
            img.write_bytes(b"img")
            note_file = Path(tmp_dir) / "note.txt"
            note_file.write_text("多行正文\n第二行", encoding="utf-8")

            args = Namespace(
                platform="kuaishou",
                action="upload-note",
                account="main",
                images=[img],
                title="",
                note="",
                notef=note_file,
                tags="AI日报,开源大模型",
                declaration="ai",
                visibility="public",
                prepare_only=True,
                schedule=None,
                debug=False,
                headless=True,
            )
            with patch(
                "sau_commands.kuaishou.upload_kuaishou_note",
                new=AsyncMock(return_value={"status": "prepared"}),
            ) as mock_upload:
                code = asyncio.run(sau_cli.dispatch(args))

        self.assertEqual(code, 0)
        req = mock_upload.await_args.args[0]
        self.assertEqual(req.note, "多行正文\n第二行")
        self.assertEqual(req.declaration, "ai")
        self.assertTrue(req.prepare_only)

    def test_dispatch_verify_exit_codes(self):
        args_ok = Namespace(
            platform="kuaishou",
            action="verify",
            account="main",
            title="昨日AI圈",
            photo_id=None,
            status="all",
            limit=10,
            headless=True,
        )
        with patch(
            "sau_commands.kuaishou.verify_kuaishou_account_works",
            new=AsyncMock(return_value={"ok": True, "matched_count": 1, "items": [{"photo_id": "1"}]}),
        ):
            self.assertEqual(asyncio.run(sau_cli.dispatch(args_ok)), 0)

        with patch(
            "sau_commands.kuaishou.verify_kuaishou_account_works",
            new=AsyncMock(return_value={"ok": True, "matched_count": 0, "items": []}),
        ):
            self.assertEqual(asyncio.run(sau_cli.dispatch(args_ok)), 1)


if __name__ == "__main__":
    unittest.main()
