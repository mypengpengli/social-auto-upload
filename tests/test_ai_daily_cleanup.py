import importlib.util
import tempfile
import unittest
from datetime import date
from pathlib import Path


SCRIPT_PATH = (
    Path(__file__).resolve().parent.parent
    / "skills"
    / "ai-daily-roundup"
    / "scripts"
    / "cleanup_old.py"
)
SPEC = importlib.util.spec_from_file_location("ai_daily_cleanup_old", SCRIPT_PATH)
cleanup_mod = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(cleanup_mod)


class AiDailyCleanupTests(unittest.TestCase):
    def _populate_sample_tree(self, root: Path) -> None:
        data_dir = root / "data"
        drafts_dir = root / "drafts"
        data_dir.mkdir(parents=True)
        drafts_dir.mkdir(parents=True)

        # Dated files in data/
        for day in ("2026-11-30", "2026-12-02", "2026-12-03", "2026-12-05", "2026-12-06"):
            (data_dir / f"{day}.json").write_text("{}", encoding="utf-8")
            (data_dir / f"{day}_source.md").write_text("# source", encoding="utf-8")

        # Dated files & directories in drafts/
        (drafts_dir / "2026-12-02_昨日AI相关新内容.md").write_text("old", encoding="utf-8")
        (drafts_dir / "2026-12-02_cover.png").write_bytes(b"png-old")
        old_cards = drafts_dir / "cards_v2_2026-12-02"
        old_cards.mkdir()
        (old_cards / "01_cover.png").write_bytes(b"1234567890")
        old_xhs = drafts_dir / "xhs_2026-12-01"
        old_xhs.mkdir()
        (old_xhs / "note.txt").write_text("old xhs", encoding="utf-8")

        (drafts_dir / "2026-12-03_cover.png").write_bytes(b"png-boundary")
        new_cards = drafts_dir / "cards_v2_2026-12-05"
        new_cards.mkdir()
        (new_cards / "01_cover.png").write_bytes(b"new")

        # Non-dated & invalid-date entries that must NEVER be touched
        (root / "2026-11-01_root_script.py").write_text("print(1)", encoding="utf-8")
        (data_dir / "README.md").write_text("keep", encoding="utf-8")
        (drafts_dir / "PROMPT_DAILY_ROUNDUP.md").write_text("keep", encoding="utf-8")
        (drafts_dir / "2026-13-45_invalid_date.md").write_text("keep", encoding="utf-8")

    def test_extract_date_from_name(self):
        self.assertEqual(cleanup_mod.extract_date_from_name("2026-12-05_source.md"), date(2026, 12, 5))
        self.assertEqual(cleanup_mod.extract_date_from_name("cards_v2_2026-12-05"), date(2026, 12, 5))
        self.assertIsNone(cleanup_mod.extract_date_from_name("README.md"))
        self.assertIsNone(cleanup_mod.extract_date_from_name("2026-13-45_bad.md"))
        self.assertIsNone(cleanup_mod.extract_date_from_name("92026-12-051_embedded.md"))

    def test_keep_3_days_removes_strictly_older_and_preserves_safe_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._populate_sample_tree(root)

            report = cleanup_mod.cleanup_old_artifacts(
                root,
                keep_days=3,
                today=date(2026, 12, 6),
            )

            self.assertEqual(report["cutoff_date"], "2026-12-03")
            self.assertFalse(report["skipped"])
            self.assertGreater(report["freed_bytes"], 0)

            # Older than 2026-12-03 removed
            self.assertFalse((root / "data" / "2026-11-30.json").exists())
            self.assertFalse((root / "data" / "2026-12-02_source.md").exists())
            self.assertFalse((root / "drafts" / "2026-12-02_昨日AI相关新内容.md").exists())
            self.assertFalse((root / "drafts" / "cards_v2_2026-12-02").exists())
            self.assertFalse((root / "drafts" / "xhs_2026-12-01").exists())

            # Boundary (2026-12-03) and newer kept
            self.assertTrue((root / "data" / "2026-12-03.json").exists())
            self.assertTrue((root / "data" / "2026-12-05_source.md").exists())
            self.assertTrue((root / "data" / "2026-12-06.json").exists())
            self.assertTrue((root / "drafts" / "2026-12-03_cover.png").exists())
            self.assertTrue((root / "drafts" / "cards_v2_2026-12-05" / "01_cover.png").exists())

            # Non-dated / invalid-date / root files preserved
            self.assertTrue((root / "2026-11-01_root_script.py").exists())
            self.assertTrue((root / "data" / "README.md").exists())
            self.assertTrue((root / "drafts" / "PROMPT_DAILY_ROUNDUP.md").exists())
            self.assertTrue((root / "drafts" / "2026-13-45_invalid_date.md").exists())

    def test_dry_run_and_exclude_dates_and_disable(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._populate_sample_tree(root)

            dry_report = cleanup_mod.cleanup_old_artifacts(
                root,
                keep_days=3,
                today=date(2026, 12, 6),
                dry_run=True,
            )
            self.assertEqual(dry_report["removed_count"], 8)
            self.assertTrue((root / "data" / "2026-12-02.json").exists())
            self.assertTrue((root / "drafts" / "cards_v2_2026-12-02").exists())

            disabled_report = cleanup_mod.cleanup_old_artifacts(
                root,
                keep_days=0,
                today=date(2026, 12, 6),
            )
            self.assertTrue(disabled_report["skipped"])
            self.assertEqual(disabled_report["removed_count"], 0)
            self.assertTrue((root / "data" / "2026-12-02.json").exists())

            excl_report = cleanup_mod.cleanup_old_artifacts(
                root,
                keep_days=3,
                today=date(2026, 12, 6),
                exclude_dates=["2026-12-02"],
            )
            self.assertEqual(excl_report["removed_count"], 3)
            self.assertTrue((root / "data" / "2026-12-02.json").exists())
            self.assertTrue((root / "drafts" / "cards_v2_2026-12-02").exists())
            self.assertFalse((root / "data" / "2026-11-30.json").exists())
            self.assertFalse((root / "drafts" / "xhs_2026-12-01").exists())


if __name__ == "__main__":
    unittest.main()
