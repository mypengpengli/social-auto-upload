"""Unit tests for poster quick_roundup 5-tier adaptive density layout in render_cover.py."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import unittest

SCRIPT_PATH = Path(__file__).resolve().parents[1] / "skills" / "ai-daily-roundup" / "scripts" / "render_cover.py"
DECK_EXAMPLE_PATH = Path(__file__).resolve().parents[1] / "skills" / "ai-daily-roundup" / "references" / "deck-example.json"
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
            "text": "这是一条通俗易懂的拆解说明：讲清楚它到底是干啥的、普通人能拿来做啥、核心成本和门槛在哪。",
        }
        for i in range(1, count + 1)
    ]


class QuickRoundupAdaptiveDensityTests(unittest.TestCase):
    def _build_html(self, item_count: int) -> str:
        deck = {"theme": "poster", "brand": "小汪玩Ai", "date": "2026.12.21", "count": item_count + 3}
        card = {
            "filename": "05_quick_roundup.png",
            "type": "quick_roundup",
            "title": f"顺带一提：另外 =={item_count} 条==一句话听个响",
            "items": _make_items(item_count),
        }
        return render_cover.build_poster_deck_card_html(deck, card, 5, 5)

    def test_up_to_4_items_uses_spacious_stacked_cards(self) -> None:
        for count in (3, 4):
            html_out = self._build_html(count)
            self.assertIn('<div class="qr-list spacious">', html_out)
            self.assertIn('<div class="qr-row-head">', html_out)
            self.assertIn('<div class="qr-row-body">', html_out)

    def test_5_items_uses_roomy_stacked_cards(self) -> None:
        html_out = self._build_html(5)
        self.assertIn('<div class="qr-list roomy">', html_out)
        self.assertIn('<div class="qr-row-head">', html_out)

    def test_6_to_8_items_uses_default_inline_list_class(self) -> None:
        for count in (6, 7, 8):
            html_out = self._build_html(count)
            self.assertIn('<div class="qr-list">', html_out)
            self.assertNotIn('<div class="qr-row-head">', html_out)

    def test_9_to_10_items_uses_compact_list_class(self) -> None:
        for count in (9, 10):
            html_out = self._build_html(count)
            self.assertIn('<div class="qr-list compact">', html_out)

    def test_11_or_more_items_uses_dense_list_class(self) -> None:
        for count in (11, 12):
            html_out = self._build_html(count)
            self.assertIn('<div class="qr-list dense">', html_out)

    def test_deck_example_json_renders_all_5_cards_cleanly(self) -> None:
        deck = json.loads(DECK_EXAMPLE_PATH.read_text(encoding="utf-8"))
        self.assertEqual(deck["theme"], "poster")
        self.assertEqual(deck["brand"], "小汪玩Ai")
        cards = deck["cards"]
        self.assertEqual(len(cards), 5)
        self.assertEqual(
            [c["type"] for c in cards],
            ["poster_cover", "spotlight", "spotlight", "spotlight", "quick_roundup"],
        )
        qr = cards[-1]
        self.assertNotIn("说人话", qr["title"])
        self.assertNotIn("说人话", qr["subtitle"])
        for idx, card in enumerate(cards, 1):
            html_out = render_cover.build_deck_card_html(deck, card, idx, len(cards))
            self.assertIn("小汪玩Ai", html_out)
            self.assertNotIn("==", html_out)
            self.assertNotIn("替你实测排雷", html_out)

    def test_default_poster_kicker_does_not_claim_unverified_hands_on_testing(self) -> None:
        html_out = self._build_html(5)
        self.assertIn("小汪玩Ai · 替你排雷", html_out)
        self.assertNotIn("实测", html_out)


if __name__ == "__main__":
    unittest.main()
