import asyncio
import hashlib
import io
import json
import os
import subprocess
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import sau_cli
from uploader.douyin_uploader import open_cli


class DouyinOpenCliUnitTests(unittest.TestCase):
    def test_find_douyin_open_cli_prefers_env_override(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            fake_bin = Path(tmp_dir) / "douyin-open-cli"
            fake_bin.write_text("#!/bin/sh\n", encoding="utf-8")
            with patch.dict(os.environ, {open_cli.DOUYIN_OPEN_CLI_BIN_ENV: str(fake_bin)}, clear=False):
                self.assertEqual(open_cli.find_douyin_open_cli(), fake_bin.resolve())

    def test_find_douyin_open_cli_errors_when_env_override_missing(self):
        with patch.dict(os.environ, {open_cli.DOUYIN_OPEN_CLI_BIN_ENV: "/nonexistent/douyin-open-cli"}, clear=False):
            with self.assertRaises(FileNotFoundError):
                open_cli.find_douyin_open_cli()

    def test_get_open_cli_auth_dir_isolates_by_account_and_rejects_traversal(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            with patch.object(open_cli, "BASE_DIR", Path(tmp_dir)):
                auth_dir = open_cli.get_open_cli_auth_dir("creator")
                self.assertEqual(auth_dir, (Path(tmp_dir) / "cookies" / "douyin_open_cli_creator").resolve())
                self.assertTrue(auth_dir.is_dir())
                with self.assertRaises(ValueError):
                    open_cli.get_open_cli_auth_dir("../escape")

    def test_install_douyin_open_cli_verifies_sha256_and_extracts(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            buf = io.BytesIO()
            with tarfile.open(fileobj=buf, mode="w:gz") as tf:
                bin_bytes = b"#!/bin/sh\necho douyin-open-cli\n"
                info = tarfile.TarInfo(name="douyin-open-cli")
                info.size = len(bin_bytes)
                tf.addfile(info, io.BytesIO(bin_bytes))

                skill_bytes = b"# Douyin Open CLI\n"
                sinfo = tarfile.TarInfo(name="skills/douyin-open-cli/SKILL.md")
                sinfo.size = len(skill_bytes)
                tf.addfile(sinfo, io.BytesIO(skill_bytes))

            archive_bytes = buf.getvalue()
            sha256_hex = hashlib.sha256(archive_bytes).hexdigest()
            archive_name = "douyin-open-cli-1.0.12-linux-amd64.tar.gz"
            sums_text = f"{sha256_hex}  {archive_name}\n"

            def fake_get(url, **kwargs):
                resp = MagicMock()
                resp.raise_for_status = MagicMock()
                if url.endswith("SHA256SUMS-1.0.12"):
                    resp.text = sums_text
                    return resp
                if url.endswith(archive_name):
                    resp.iter_content = MagicMock(return_value=[archive_bytes])
                    resp.__enter__ = MagicMock(return_value=resp)
                    resp.__exit__ = MagicMock(return_value=False)
                    return resp
                raise AssertionError(f"Unexpected URL: {url}")

            with (
                patch.dict(os.environ, {open_cli.DOUYIN_OPEN_CLI_HOME_ENV: tmp_dir}, clear=False),
                patch.object(open_cli, "_normalize_os", return_value="linux"),
                patch.object(open_cli, "_normalize_arch", return_value="amd64"),
                patch.object(open_cli.requests, "get", side_effect=fake_get),
            ):
                result = open_cli.install_douyin_open_cli(version="1.0.12")
                self.assertTrue(result["success"])
                self.assertEqual(result["status"], "installed")
                self.assertEqual(result["sha256"], sha256_hex)
                self.assertTrue((Path(tmp_dir) / "douyin-open-cli").is_file())
                self.assertTrue((Path(tmp_dir) / "upstream-skill" / "SKILL.md").is_file())

                # Second call without --force skips re-download.
                second = open_cli.install_douyin_open_cli(version="1.0.12")
                self.assertEqual(second["status"], "already_up_to_date")

    def test_install_douyin_open_cli_rejects_bad_checksum(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            archive_name = "douyin-open-cli-1.0.12-linux-amd64.tar.gz"
            sums_text = f"{'0' * 64}  {archive_name}\n"

            def fake_get(url, **kwargs):
                resp = MagicMock()
                resp.raise_for_status = MagicMock()
                if url.endswith("SHA256SUMS-1.0.12"):
                    resp.text = sums_text
                    return resp
                resp.iter_content = MagicMock(return_value=[b"corrupted"])
                resp.__enter__ = MagicMock(return_value=resp)
                resp.__exit__ = MagicMock(return_value=False)
                return resp

            with (
                patch.dict(os.environ, {open_cli.DOUYIN_OPEN_CLI_HOME_ENV: tmp_dir}, clear=False),
                patch.object(open_cli, "_normalize_os", return_value="linux"),
                patch.object(open_cli, "_normalize_arch", return_value="amd64"),
                patch.object(open_cli.requests, "get", side_effect=fake_get),
                self.assertRaisesRegex(RuntimeError, "校验失败"),
            ):
                open_cli.install_douyin_open_cli(version="1.0.12")

    def test_run_open_cli_sets_isolated_auth_dir_and_parses_json(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            fake_bin = Path(tmp_dir) / "douyin-open-cli"
            fake_bin.write_text("", encoding="utf-8")
            completed = subprocess.CompletedProcess(
                args=[str(fake_bin), "auth", "status", "--output", "json"],
                returncode=0,
                stdout='{"ok": true, "data": {"logged_in": true}}',
                stderr="",
            )
            with (
                patch.object(open_cli, "BASE_DIR", Path(tmp_dir)),
                patch.object(open_cli, "require_douyin_open_cli", return_value=fake_bin),
                patch.object(open_cli.subprocess, "run", return_value=completed) as mock_run,
            ):
                result = open_cli.open_cli_auth_status("creator")

            self.assertTrue(result["ok"])
            self.assertTrue(result["data"]["logged_in"])
            passed_env = mock_run.call_args.kwargs["env"]
            self.assertEqual(
                passed_env["DOUYIN_OPEN_CLI_AUTH_DIR"],
                str((Path(tmp_dir) / "cookies" / "douyin_open_cli_creator").resolve()),
            )

    def test_verify_published_video_matches_title_and_video_id(self):
        mock_payload = {
            "ok": True,
            "_returncode": 0,
            "data": {
                "list": [
                    {"item_id": "7600123456", "title": "今日 AI 工具效率实测 #效率"},
                    {"item_id": "7600999999", "title": "另一条视频"},
                ]
            },
        }
        with patch.object(open_cli, "open_cli_list_videos", return_value=mock_payload):
            hit = open_cli.verify_published_video("creator", title="AI 工具效率")
            self.assertTrue(hit["verified"])
            self.assertEqual(hit["matched_count"], 1)
            self.assertEqual(hit["matches"][0]["video_id"], "7600123456")

            miss = open_cli.verify_published_video("creator", video_id="999999")
            self.assertFalse(miss["verified"])
            self.assertEqual(miss["matched_count"], 0)

    def test_sau_cli_parses_new_douyin_open_cli_subcommands(self):
        parser = sau_cli.build_parser()

        args = parser.parse_args(["douyin", "open-setup", "--version", "1.0.12"])
        self.assertEqual(args.platform, "douyin")
        self.assertEqual(args.action, "open-setup")
        self.assertEqual(args.version, "1.0.12")

        args = parser.parse_args(["douyin", "open-login", "--account", "main", "--begin"])
        self.assertEqual(args.action, "open-login")
        self.assertTrue(args.begin)
        self.assertFalse(args.complete)

        args = parser.parse_args(["douyin", "list-videos", "--account", "main", "--count", "10", "--dry-run"])
        self.assertEqual(args.action, "list-videos")
        self.assertEqual(args.count, 10)
        self.assertTrue(args.dry_run)

        args = parser.parse_args(["douyin", "video-text", "--account", "main", "--video-id", "7600123456"])
        self.assertEqual(args.action, "video-text")
        self.assertEqual(args.video_id, "7600123456")

        args = parser.parse_args(["douyin", "list-favorites", "--account", "main", "--count", "5"])
        self.assertEqual(args.action, "list-favorites")
        self.assertEqual(args.count, 5)

        args = parser.parse_args(["douyin", "verify", "--account", "main", "--title", "测试标题"])
        self.assertEqual(args.action, "verify")
        self.assertEqual(args.title, "测试标题")

    def test_sau_cli_dispatch_verify_returns_zero_when_verified(self):
        parser = sau_cli.build_parser()
        args = parser.parse_args(["douyin", "verify", "--account", "main", "--title", "实测"])
        with patch("sau_commands.douyin.verify_published_video", return_value={"success": True, "verified": True}):
            code = asyncio.run(sau_cli.dispatch(args))
        self.assertEqual(code, 0)


if __name__ == "__main__":
    unittest.main()
