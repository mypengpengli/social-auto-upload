"""Unit tests for poster quick_roundup adaptive density layout in render_cover.py."""
from __future__ import annotations

import importlib.util
from pathlib import Path
import unittest

SCRIPT_PATH = Path(__file__).resolve().parents[1] / "skills" / "ai-daily-roundup" / "scripts" / "render_cover.py"
SPEC = importlib.util.spec_from_file_location("render_cover", SCRIPT_PATH)
assert SPEC is not None and SPEC.loader is not None
render_cover = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(render_cover)


def _make_items(count: int) -> list[dict[str, str]]:
    return [
        {
            "tone": "amber",
            "tag": f"标签{i}",
            "name": f"项目{i}",
            "text": "这是一条约四十五到五十五字的清晰两行说明，讲清楚发生了什么事、核心指标以及普通人上手的门槛。",
        }
        for i in range(1, count + 1)
    ]


class QuickRoundupAdaptiveDensityTests(unittest.TestCase):
    def _build_html(self, item_count: int) -> str:
        deck = {"theme": "poster", "brand": "小汪玩Ai", "date": "2026.12.20", "count": item_count + 3}
        card = {
            "filename": "05_quick_roundup.png",
            "type": "quick_roundup",
            "title": f"顺带一提：另外 =={item_count} 条==一句话听个响",
            "items": _make_items(item_count),
        }
        return render_cover.build_poster_deck_card_html(deck, card, 5, 5)

    def test_up_to_8_items_uses_default_list_class(self) -> None:
        html_out = self._build_html(8)
        self.assertIn('<div class="qr-list">', html_out)
        self.assertNotIn("qr-list compact", html_out)
        self.assertNotIn("qr-list dense", html_out)

    def test_9_to_10_items_uses_compact_list_class(self) -> None:
        for count in (9, 10):
            html_out = self._build_html(count)
            self.assertIn('<div class="qr-list compact">', html_out)

    def test_11_or_more_items_uses_dense_list_class(self) -> None:
        for count in (11, 12):
            html_out = self._build_html(count)
            self.assertIn('<div class="qr-list dense">', html_out)


if __name__ == "__main__":
    unittest.main()
