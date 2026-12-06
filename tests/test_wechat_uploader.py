"""微信公众号 uploader 的纯逻辑与 CLI 注册验证（不依赖真实浏览器）。"""
import asyncio
import tempfile
import unittest
from pathlib import Path

from sau_cli import build_parser
from uploader.wechat_uploader.article import (
    BODY_EDITOR, TITLE_EDITOR, WechatArticle, build_article_url, is_wechat_edit_url,
)
from uploader.wechat_uploader.constants import WECHAT_ARTICLE_PATH
from uploader.wechat_uploader.session import (
    read_wechat_identity, wechat_is_login_url, wechat_token_from_url,
)


class WechatUrlTests(unittest.TestCase):
    def test_token_from_valid_home_url(self):
        url = "https://mp.weixin.qq.com/cgi-bin/home?t=home/index&token=123456789&lang=zh_CN"
        self.assertEqual(wechat_token_from_url(url), "123456789")

    def test_token_missing_or_malformed_returns_none(self):
        self.assertIsNone(wechat_token_from_url("https://mp.weixin.qq.com/cgi-bin/home?lang=zh_CN"))
        self.assertIsNone(wechat_token_from_url("https://mp.weixin.qq.com/cgi-bin/home?token=abc"))

    def test_article_url_contains_current_token_and_new_params(self):
        url = build_article_url("123456789")
        self.assertIn(WECHAT_ARTICLE_PATH, url)
        self.assertIn("token=123456789", url)
        self.assertIn("isNew=1", url)
        self.assertIn("type=77", url)
        self.assertNotIn("token=987654321", url)

    def test_login_url_detection(self):
        self.assertTrue(wechat_is_login_url("https://mp.weixin.qq.com/"))
        self.assertTrue(wechat_is_login_url("https://mp.weixin.qq.com/cgi-bin/loginpage"))
        self.assertFalse(wechat_is_login_url(
            "https://mp.weixin.qq.com/cgi-bin/home?token=123456789"))


class WechatArticleValidationTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name)
        self.content = self.root / "article.txt"
        self.content.write_text("正文第一段，用来验证校验逻辑。", encoding="utf-8")

    def _article(self, **kwargs):
        options = dict(title="标题", content_file=self.content, account_file=self.root / "wechat_a.json")
        options.update(kwargs)
        return WechatArticle(**options)

    def test_validate_rejects_overlong_title_and_digest(self):
        with self.assertRaises(ValueError):
            self._article(title="字" * 65).validate_upload_args()
        with self.assertRaises(ValueError):
            self._article(digest="字" * 121).validate_upload_args()

    def test_validate_rejects_invalid_originality(self):
        with self.assertRaises(ValueError):
            self._article(originality="unknown").validate_upload_args()

    def test_validate_rejects_invalid_creation_source_and_origin_url(self):
        with self.assertRaises(ValueError):
            self._article(creation_source="bad").validate_upload_args()
        with self.assertRaises(ValueError):
            self._article(origin_url="jiazhuangai.com").validate_upload_args()

    def test_validate_rejects_missing_account(self):
        with self.assertRaises(FileNotFoundError):
            self._article().validate_upload_args()


class WechatCliTests(unittest.TestCase):
    def test_wechat_commands_registered(self):
        parser = build_parser()
        args = parser.parse_args(["wechat", "login", "--account", "creator"])
        self.assertEqual(args.platform, "wechat")
        self.assertEqual(args.action, "login")

    def test_upload_article_flags(self):
        parser = build_parser()
        with tempfile.NamedTemporaryFile("w", suffix=".txt", encoding="utf-8", delete=False) as handle:
            handle.write("正文")
            content_path = handle.name
        self.addCleanup(lambda: Path(content_path).unlink(missing_ok=True))
        args = parser.parse_args([
            "wechat", "upload-article", "--account", "creator",
            "--title", "标题", "--content-file", content_path,
            "--no-broadcast", "--prepare-only", "--originality", "original",
            "--creation-source", "ai", "--origin-url", "https://jiazhuangai.com/",
        ])
        self.assertTrue(args.no_broadcast)
        self.assertTrue(args.prepare_only)
        self.assertEqual(args.originality, "original")
        self.assertEqual(args.creation_source, "ai")
        self.assertEqual(args.origin_url, "https://jiazhuangai.com/")


class _FakeLocator:
    def __init__(self, text_fn):
        self._text_fn = text_fn
        self.first = self

    async def count(self):
        return 1 if self._text_fn() else 0

    async def inner_text(self, timeout=2000):
        return self._text_fn()


class _FakePage:
    def __init__(self, dom_sequence=None, js_name="", title=""):
        self._dom_sequence = list(dom_sequence or [])
        self._js_name = js_name
        self._title = title
        self._calls = 0

    async def wait_for_load_state(self, state, timeout=15000):
        return None

    def locator(self, selector):
        def _current():
            if selector != ".weui-desktop-account__nickname":
                return ""
            idx = min(self._calls, len(self._dom_sequence) - 1) if self._dom_sequence else -1
            self._calls += 1
            return self._dom_sequence[idx] if idx >= 0 else ""

        return _FakeLocator(_current)

    async def evaluate(self, script):
        return self._js_name

    async def title(self):
        return self._title


class WechatIdentityAndSelectorTests(unittest.TestCase):
    def test_read_identity_waits_for_delayed_dom_nickname(self):
        page = _FakePage(dom_sequence=["", "", "  小汪玩Ai  "])
        identity = asyncio.run(read_wechat_identity(page, timeout_ms=2000, poll_interval=0.01))
        self.assertEqual(identity, {"nickname": "小汪玩Ai"})

    def test_read_identity_falls_back_to_js_common_data_and_unescapes(self):
        page = _FakePage(dom_sequence=[""], js_name="AI &amp; Lab")
        identity = asyncio.run(read_wechat_identity(page, timeout_ms=500, poll_interval=0.01))
        self.assertEqual(identity, {"nickname": "AI & Lab"})

    def test_read_identity_falls_back_to_page_title(self):
        page = _FakePage(dom_sequence=[""], js_name="", title="公众号后台 - 测试号")
        identity = asyncio.run(read_wechat_identity(page, timeout_ms=500, poll_interval=0.01))
        self.assertEqual(identity, {"nickname": "测试号"})

    def test_read_identity_raises_with_title_on_timeout(self):
        page = _FakePage(dom_sequence=[""], js_name="", title="微信公众平台")
        with self.assertRaises(RuntimeError) as ctx:
            asyncio.run(read_wechat_identity(page, timeout_ms=50, poll_interval=0.01))
        self.assertIn("微信公众平台", str(ctx.exception))

    def test_editor_selectors_target_editable_prosemirror_only(self):
        self.assertNotIn(", .title-editor__input", TITLE_EDITOR)
        self.assertIn("contenteditable", TITLE_EDITOR)
        self.assertIn("#ueditor_0", BODY_EDITOR)
        self.assertNotIn(", .ProseMirror", BODY_EDITOR)

    def test_edit_url_detection_avoids_false_publish_completion(self):
        self.assertTrue(is_wechat_edit_url(build_article_url("123456789")))
        self.assertFalse(is_wechat_edit_url("https://mp.weixin.qq.com/cgi-bin/home?t=home/index&token=123456789"))
        self.assertFalse(is_wechat_edit_url("https://mp.weixin.qq.com/cgi-bin/appmsgpublish?sub=list&token=123456789"))


if __name__ == "__main__":
    unittest.main()
