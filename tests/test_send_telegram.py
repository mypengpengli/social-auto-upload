"""Unit tests for Telegram push (`sau telegram send-note` and `send_telegram.py`)."""
from __future__ import annotations

import asyncio
from contextlib import redirect_stdout
import importlib.util
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import sau_cli
from sau_commands import telegram as tg_cmd

SCRIPT_PATH = Path(__file__).resolve().parents[1] / "skills" / "ai-daily-roundup" / "scripts" / "send_telegram.py"
SPEC = importlib.util.spec_from_file_location("send_telegram", SCRIPT_PATH)
assert SPEC is not None and SPEC.loader is not None
send_telegram = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(send_telegram)


class SendTelegramTests(unittest.TestCase):
    def test_format_copy_message_includes_title_body_and_tags(self) -> None:
        msg = send_telegram.format_copy_message(
            "ChatGPT看屏控Win！剧本直出动漫",
            "第一行正文\n第二行正文",
            ["AI工具", "#效率神器", " 科技资讯 "],
        )
        self.assertIn("【标题（20字）】\nChatGPT看屏控Win！剧本直出动漫", msg)
        self.assertIn("【正文（直接复制）】\n第一行正文\n第二行正文", msg)
        self.assertTrue(msg.endswith("#AI工具 #效率神器 #科技资讯"))

    def test_resolve_config_reads_env_file_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            env_path = Path(tmp) / ".env"
            env_path.write_text(
                'TELEGRAM_BOT_TOKEN="123456:TEST_TOKEN"\nTELEGRAM_HOME_CHANNEL=987654321\n',
                encoding="utf-8",
            )
            with patch.dict(os.environ, {}, clear=True):
                token, chat_id = send_telegram.resolve_telegram_config(env_path, None)
        self.assertEqual(token, "123456:TEST_TOKEN")
        self.assertEqual(chat_id, "987654321")

    def test_resolve_config_prefers_explicit_override_and_env(self) -> None:
        with patch.dict(
            os.environ,
            {"TELEGRAM_BOT_TOKEN": "999:ENV_TOKEN", "TELEGRAM_CHAT_ID": "11111"},
            clear=True,
        ):
            token, chat_id = send_telegram.resolve_telegram_config(None, "22222")
        self.assertEqual(token, "999:ENV_TOKEN")
        self.assertEqual(chat_id, "22222")

    def test_sau_telegram_send_note_config_dry_run_resolves_relative_paths(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cards = root / "cards"
            cards.mkdir()
            (cards / "01.png").write_bytes(b"\x89PNG\r\n\x1a\n")
            (cards / "02.png").write_bytes(b"\x89PNG\r\n\x1a\n")
            note = root / "note.txt"
            note.write_text("测试正文内容", encoding="utf-8")
            cfg = root / "2026-12-25_telegram.json"
            cfg.write_text(
                json.dumps(
                    {
                        "images": ["cards/01.png", "cards/02.png"],
                        "title": "ChatGPT造音效！改视频直接改代码",
                        "notef": "note.txt",
                        "tags": ["AI工具", "效率神器"],
                        "date": "2026-12-25",
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            parser = sau_cli.build_parser()
            args = parser.parse_args(["telegram", "send-note", "--config", str(cfg), "--dry-run"])
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = asyncio.run(sau_cli.dispatch(args))
            self.assertEqual(rc, 0)
            out = json.loads(buf.getvalue())
            self.assertTrue(out["ok"])
            self.assertTrue(out["dry_run"])
            self.assertEqual(out["images_count"], 2)
            self.assertEqual(out["tags"], ["AI工具", "效率神器"])
            self.assertEqual(out["date"], "2026-12-25")

    def test_sau_telegram_send_note_config_dispatches_media_group_and_message(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            img1 = root / "01.png"
            img2 = root / "02.png"
            img1.write_bytes(b"img1")
            img2.write_bytes(b"img2")
            note = root / "note.txt"
            note.write_text("正文第一行", encoding="utf-8")
            cfg = root / "tg.json"
            cfg.write_text(
                json.dumps(
                    {
                        "images": [str(img1), str(img2)],
                        "title": "测试短标题",
                        "notef": str(note),
                        "tags": "AI工具,科技资讯",
                        "date": "2026-12-25",
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            parser = sau_cli.build_parser()
            args = parser.parse_args(["telegram", "send-note", "--config", str(cfg)])
            buf = io.StringIO()
            with patch.dict(
                os.environ,
                {"TELEGRAM_BOT_TOKEN": "123:SECRET_TOKEN", "TELEGRAM_CHAT_ID": "8408798508"},
                clear=True,
            ), patch.object(
                tg_cmd,
                "_post_multipart",
                return_value={"ok": True, "result": [{"message_id": 101}, {"message_id": 102}]},
            ) as mock_mp, patch.object(
                tg_cmd,
                "_post_json",
                return_value={"ok": True, "result": {"message_id": 103}},
            ) as mock_js, redirect_stdout(buf):
                rc = asyncio.run(sau_cli.dispatch(args))

            self.assertEqual(rc, 0)
            mock_mp.assert_called_once()
            mock_js.assert_called_once()
            raw_out = buf.getvalue()
            self.assertNotIn("SECRET_TOKEN", raw_out)
            out = json.loads(raw_out)
            self.assertEqual(out["photos_sent"], 2)
            self.assertEqual(out["media_message_ids"], [101, 102])
            self.assertEqual(out["text_message_id"], 103)

    def test_script_supports_config_dry_run(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            img = root / "01.png"
            img.write_bytes(b"png")
            note = root / "note.txt"
            note.write_text("hello", encoding="utf-8")
            cfg = root / "cfg.json"
            cfg.write_text(
                json.dumps({"images": ["01.png"], "title": "标题", "notef": "note.txt", "tags": ["AI工具"]}),
                encoding="utf-8",
            )
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = send_telegram.main(["--config", str(cfg), "--dry-run"])
            self.assertEqual(rc, 0)
            out = json.loads(buf.getvalue())
            self.assertTrue(out["ok"])
            self.assertEqual(out["images_count"], 1)


if __name__ == "__main__":
    unittest.main()
