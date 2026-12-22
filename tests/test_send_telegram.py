"""Unit tests for skills/ai-daily-roundup/scripts/send_telegram.py."""
from __future__ import annotations

import importlib.util
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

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


if __name__ == "__main__":
    unittest.main()
