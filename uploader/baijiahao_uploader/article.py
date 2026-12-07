# -*- coding: utf-8 -*-
"""百家号图文文章发布与只读后台核验。

基于 2026 版百家号图文编辑器实机 DOM：
- 标题：Lexical 富文本编辑器 `[data-testid="news-title-input"] [contenteditable="true"]`（2–64 字）
- 正文：UEditor v2 `iframe#ueditor_0` 内 `body[contenteditable="true"]`（支持 HTML/Markdown/TXT 原稿与段间插图）
- 封面：`选择封面` 弹窗 `正文/本地上传`（必填；未传 `--cover` 时自动回退正文首图）
- 声明：`创作声明`（采用AI生成内容）、`智能创作`（自动生成视频/自动生成播客）
- 提交：支持 `--prepare-only`（仅预填）、`--draft`（存草稿）、正式 `发布`（`[data-testid="publish-btn"]`）
- 核验：只读查询 `/pcui/article/lists` 与 `/user-ui/cms/settingInfo`，同时支持文章、视频与草稿核对
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlencode
from uuid import uuid4

from patchright.async_api import Locator, Page, Playwright, TimeoutError as PWTimeoutError, async_playwright

from conf import LOCAL_CHROME_HEADLESS
from uploader.baijiahao_uploader.main import (
    BAIJIAHAO_HOME_URL,
    BAIJIAHAO_SUCCESS_URL_PREFIX,
    _build_launch_kwargs,
    _msg,
    _resolve_account_file,
    cookie_auth,
)
from utils.article_render import ARTICLE_THEMES, load_article
from utils.log import baijiahao_logger

BAIJIAHAO_ARTICLE_EDIT_URL = "https://baijiahao.baidu.com/builder/rc/edit?type=news&is_from_cms=1"
BAIJIAHAO_CONTENT_URL = "https://baijiahao.baidu.com/builder/rc/content"
BAIJIAHAO_ARTICLE_LIST_API = "https://baijiahao.baidu.com/pcui/article/lists"
BAIJIAHAO_SETTING_INFO_API = "https://baijiahao.baidu.com/user-ui/cms/settingInfo"
BAIJIAHAO_TITLE_MIN = 2
BAIJIAHAO_TITLE_MAX = 64
BAIJIAHAO_IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp", ".gif"}

TITLE_CONTAINER_SELECTOR = '[data-testid="news-title-input"]'
TITLE_EDITOR_SELECTOR = '[data-testid="news-title-input"] [contenteditable="true"]'
BODY_IFRAME_SELECTOR = "iframe#ueditor_0"
INSERT_IMAGE_BTN_SELECTOR = ".edui-for-insertimage"
PUBLISH_BTN_SELECTOR = '[data-testid="publish-btn"]'


def validate_baijiahao_title(title: str) -> str:
    cleaned = (title or "").strip()
    if not (BAIJIAHAO_TITLE_MIN <= len(cleaned) <= BAIJIAHAO_TITLE_MAX):
        raise ValueError(f"百家号图文标题需为 {BAIJIAHAO_TITLE_MIN}–{BAIJIAHAO_TITLE_MAX} 字，当前为 {len(cleaned)} 字")
    return cleaned


def _prepare_body_html_and_markers(parts: list[str | Path]) -> tuple[str, list[tuple[str, Path]]]:
    """把原稿拆成不含本地 <img> 的 HTML 字符串及按顺序排列的图片位置标记列表。"""
    html_chunks: list[str] = []
    insertions: list[tuple[str, Path]] = []
    for part in parts:
        if isinstance(part, Path):
            marker = f"SAU_BJH_IMG_{uuid4().hex}"
            html_chunks.append(f"<p>{marker}</p>")
            insertions.append((marker, part))
        else:
            html_chunks.append(part)
    # UEditor 对 section/figure 兼容性较差，统一转换为 div 保留结构与样式。
    html = re.sub(r"<(\/?)(?:section|figure)(?=[\s>])", r"<\1div", "".join(html_chunks), flags=re.I)
    return html, insertions


async def _set_checkbox_by_label(page: Page, label_text: str, desired: bool) -> bool:
    """按 Cheetah 复选框标签文案精确设置勾选状态，返回是否找到并处理。"""
    wrapper = page.locator("label.cheetah-checkbox-wrapper").filter(has_text=label_text).first
    if not await wrapper.count():
        return False
    await wrapper.scroll_into_view_if_needed()
    checkbox = wrapper.locator('input[type="checkbox"]').first
    if not await checkbox.count():
        return False
    is_checked = await checkbox.is_checked()
    if is_checked != desired:
        await wrapper.click()
        await page.wait_for_timeout(400)
        is_checked = await checkbox.is_checked()
        if is_checked != desired:
            await checkbox.click(force=True)
            await page.wait_for_timeout(400)
    return True


async def _select_marker_in_frame_body(body: Locator, marker: str) -> None:
    """在 UEditor iframe 的 body 内精准选中唯一文本标记。"""
    await body.evaluate(
        """(body, marker) => {
            const doc = body.ownerDocument;
            const win = doc.defaultView;
            body.focus();
            const walker = doc.createTreeWalker(body, NodeFilter.SHOW_TEXT);
            let node;
            while ((node = walker.nextNode())) {
                const offset = node.textContent.indexOf(marker);
                if (offset < 0) continue;
                const range = doc.createRange();
                range.setStart(node, offset);
                range.setEnd(node, offset + marker.length);
                const selection = win.getSelection();
                selection.removeAllRanges();
                selection.addRange(range);
                return;
            }
            throw new Error('正文中未找到图片位置标记: ' + marker);
        }""",
        marker,
    )


class BaiJiaHaoArticle:
    """百家号图文文章发布器（支持 HTML / Markdown / TXT 原稿、段间插图、封面、AI 声明与草稿/发布）。"""

    def __init__(
        self,
        title: str,
        content_file: str | Path,
        account_file: str | Path,
        *,
        cover: str | Path | None = None,
        theme: str | None = None,
        ai_declaration: bool = False,
        auto_video: bool = True,
        auto_podcast: bool = True,
        draft: bool = False,
        prepare_only: bool = False,
        headless: bool = LOCAL_CHROME_HEADLESS,
        debug: bool = False,
        upload_timeout: int = 60,
    ):
        self.title = title
        self.content_file = Path(content_file).expanduser().resolve()
        self.account_file = _resolve_account_file(account_file)
        self.cover = Path(cover).expanduser().resolve() if cover else None
        self.theme = theme
        self.ai_declaration = bool(ai_declaration)
        self.auto_video = bool(auto_video)
        self.auto_podcast = bool(auto_podcast)
        self.draft = bool(draft)
        self.prepare_only = bool(prepare_only)
        self.headless = bool(headless)
        self.debug = bool(debug)
        self.upload_timeout = int(upload_timeout)
        self.document = None
        self.effective_cover: Path | None = None

    def validate_upload_args(self) -> None:
        self.title = validate_baijiahao_title(self.title)
        if self.draft and self.prepare_only:
            raise ValueError("--draft 与 --prepare-only 不能同时指定")
        if self.theme is not None and self.theme not in ARTICLE_THEMES:
            raise ValueError(f"--theme 必须为: {', '.join(ARTICLE_THEMES)}")
        if self.upload_timeout <= 0:
            raise ValueError("--upload-timeout 必须大于 0")
        if not os.path.exists(self.account_file):
            raise FileNotFoundError(f"百家号 cookie 不存在，请先运行 `sau baijiahao login`: {self.account_file}")
        if not self.content_file.is_file():
            raise FileNotFoundError(f"正文文件不存在: {self.content_file}")

        self.document = load_article(self.content_file, theme=self.theme)
        if not "".join(self.document.text).strip():
            raise ValueError("百家号图文正文不能为空")

        for img in self.document.images:
            if not img.is_file():
                raise FileNotFoundError(f"正文图片不存在: {img}")
            if img.suffix.lower() not in BAIJIAHAO_IMAGE_SUFFIXES:
                raise ValueError(f"正文图片格式不支持: {img.suffix}")

        if self.cover is not None:
            if not self.cover.is_file():
                raise FileNotFoundError(f"封面图片不存在: {self.cover}")
            if self.cover.suffix.lower() not in BAIJIAHAO_IMAGE_SUFFIXES:
                raise ValueError(f"封面图片格式不支持: {self.cover.suffix}")
            self.effective_cover = self.cover
        elif self.document.images:
            self.effective_cover = self.document.images[0]
        else:
            raise ValueError("百家号图文「设置封面」为必填项：请提供 --cover 或在正文中至少包含一张本地图片")

    async def _wait_editor_ready(self, page: Page) -> None:
        """百家号图文编辑页采用微前端按需加载（实机约 12–20 秒），需显式等待标题与 UEditor 挂载。"""
        title_box = page.locator(TITLE_EDITOR_SELECTOR).first
        await title_box.wait_for(state="visible", timeout=45000)
        body_iframe = page.locator(BODY_IFRAME_SELECTOR).first
        await body_iframe.wait_for(state="visible", timeout=30000)
        body = page.frame_locator(BODY_IFRAME_SELECTOR).locator('body[contenteditable="true"]')
        await body.wait_for(state="visible", timeout=30000)
        await page.wait_for_timeout(1500)

    async def _fill_title(self, page: Page) -> None:
        title_editor = page.locator(TITLE_EDITOR_SELECTOR).first
        await title_editor.click()
        await page.keyboard.press("ControlOrMeta+A")
        await page.keyboard.press("Backspace")
        await page.keyboard.insert_text(self.title)
        await page.wait_for_timeout(500)
        actual = (await title_editor.inner_text()).strip()
        if actual != self.title:
            # 兜底：部分环境下 Lexical 对 insert_text 需逐字输入触发状态同步
            await title_editor.click()
            await page.keyboard.press("ControlOrMeta+A")
            await page.keyboard.press("Backspace")
            await page.keyboard.type(self.title, delay=15)
            await page.wait_for_timeout(500)
            actual = (await title_editor.inner_text()).strip()
        if actual != self.title:
            raise RuntimeError(f"百家号标题写入不一致：期望 {self.title!r}，实际 {actual!r}")
        baijiahao_logger.info(_msg("🏷️", f"标题已填写: {self.title}"))

    async def _insert_inline_image(self, page: Page, body: Locator, marker: str, image_path: Path, index: int, total: int) -> None:
        """在正文中定位 marker、删除占位符并通过 UEditor 图片弹窗上传本地图片。"""
        await _select_marker_in_frame_body(body, marker)
        await body.press("Backspace")
        await page.wait_for_timeout(300)

        before_imgs = await body.locator("img").count()
        img_btn = page.locator(INSERT_IMAGE_BTN_SELECTOR).first
        await img_btn.wait_for(state="visible", timeout=10000)
        await img_btn.click()

        modal = page.locator(".cheetah-ui-pro-image-modal .cheetah-modal-content").first
        try:
            await modal.wait_for(state="visible", timeout=10000)
        except PWTimeoutError:
            modal = page.locator(".cheetah-modal-content").filter(has_text="本地图片").first
            await modal.wait_for(state="visible", timeout=10000)

        file_input = modal.locator('input[type="file"]').first
        await file_input.wait_for(state="attached", timeout=10000)
        await file_input.set_input_files(str(image_path))
        baijiahao_logger.info(_msg("📤", f"正在上传正文第 {index}/{total} 张图片: {image_path.name}"))

        confirm_btn = modal.locator("button.cheetah-btn-primary").filter(has_text=re.compile(r"确定|确认")).first
        deadline = time.monotonic() + self.upload_timeout
        while time.monotonic() < deadline:
            if await confirm_btn.count():
                try:
                    if await confirm_btn.is_visible() and not await confirm_btn.is_disabled():
                        break
                except Exception:
                    pass
            await asyncio.sleep(0.5)
        if not await confirm_btn.count() or await confirm_btn.is_disabled():
            if self.debug:
                btns = await modal.evaluate(
                    """m => [...m.querySelectorAll('button')].map(b => ({
                        text: (b.innerText || '').trim(),
                        cls: b.className,
                        disabled: b.disabled,
                        ariaDisabled: b.getAttribute('aria-disabled'),
                        visible: b.offsetParent !== null,
                    }))"""
                )
                baijiahao_logger.warning(f"debug modal buttons: {btns}")
            raise TimeoutError(f"正文图片上传超时，确认按钮未启用: {image_path.name}")

        baijiahao_logger.info(_msg("🏃", f"正文图确认按钮已就绪，点击确认: {image_path.name}"))
        await confirm_btn.click(timeout=15000)
        baijiahao_logger.info(_msg("🏃", f"已点击正文图确认，等待编辑器写入: {image_path.name}"))
        hide_deadline = time.monotonic() + 15
        while time.monotonic() < hide_deadline:
            try:
                if not await modal.is_visible():
                    break
            except Exception:
                break
            await asyncio.sleep(0.4)

        # 等待编辑器正文内新 <img> 节点落盘并加载完成
        img_deadline = time.monotonic() + 20
        while time.monotonic() < img_deadline:
            if await body.locator("img").count() >= before_imgs + 1:
                break
            await asyncio.sleep(0.5)
        if await body.locator("img").count() < before_imgs + 1:
            raise RuntimeError(f"正文第 {index} 张图片确认后未出现在编辑区: {image_path.name}")

        # 确认无残留 marker
        body_text = await body.inner_text()
        if marker in body_text:
            await _select_marker_in_frame_body(body, marker)
            await body.press("Backspace")
        await page.wait_for_timeout(600)
        baijiahao_logger.success(_msg("🖼️", f"正文图片 {index}/{total} 已插入: {image_path.name}"))

    async def _fill_body(self, page: Page) -> None:
        assert self.document is not None
        html, insertions = _prepare_body_html_and_markers(self.document.parts)
        await page.context.grant_permissions(
            ["clipboard-read", "clipboard-write"],
            origin="https://baijiahao.baidu.com",
        )
        await page.evaluate(
            """async html => navigator.clipboard.write([
                new ClipboardItem({'text/html': new Blob([html], {type: 'text/html'})})
            ])""",
            html,
        )

        body = page.frame_locator(BODY_IFRAME_SELECTOR).locator('body[contenteditable="true"]')
        await body.click()
        shortcut = "Meta" if sys.platform == "darwin" else "Control"
        await body.press(f"{shortcut}+A")
        await body.press("Backspace")
        await body.press(f"{shortcut}+V")
        await page.wait_for_timeout(2000)

        first_text = next((t.strip() for t in self.document.text if t.strip()), "")
        body_text = (await body.inner_text()).strip()
        if not first_text or first_text[:12] not in body_text:
            raise RuntimeError("百家号正文粘贴后首段内容未出现在编辑器中，停止提交")
        baijiahao_logger.info(_msg("✍️", f"正文富文本已粘贴（约 {len(body_text)} 字），准备插入 {len(insertions)} 张正文图"))

        for idx, (marker, image_path) in enumerate(insertions, 1):
            await self._insert_inline_image(page, body, marker, image_path, idx, len(insertions))

        # 校验所有正文图片加载就绪
        img_count = await body.locator("img").count()
        for i in range(img_count):
            img = body.locator("img").nth(i)
            load_deadline = time.monotonic() + 15
            while time.monotonic() < load_deadline:
                loaded = await img.evaluate("e => e.complete && e.naturalWidth > 0")
                if loaded:
                    break
                await asyncio.sleep(0.5)

    async def _upload_cover(self, page: Page) -> None:
        assert self.effective_cover is not None
        cover_item = page.locator(".cheetah-form-item").filter(has_text="设置封面").first
        if await cover_item.count():
            await cover_item.scroll_into_view_if_needed()

        # 勾选「单图」
        single_radio = page.locator("label.cheetah-radio-wrapper").filter(has_text="单图").first
        if await single_radio.count():
            await single_radio.scroll_into_view_if_needed()
            radio_input = single_radio.locator('input[type="radio"]').first
            if await radio_input.count() and not await radio_input.is_checked():
                await single_radio.click()
                await page.wait_for_timeout(400)

        cover_trigger = page.get_by_text("选择封面", exact=True).first
        trigger_visible = False
        try:
            await cover_trigger.wait_for(state="visible", timeout=5000)
            trigger_visible = True
        except PWTimeoutError:
            trigger_visible = False

        if not trigger_visible:
            # 当编辑页恢复了自动草稿或正文插图已自动填充封面时，「选择封面」会变为已选封面图 + 覆盖按钮「更换封面」。
            if self.cover is None and await cover_item.locator("img").count():
                baijiahao_logger.success(_msg("🖼️", "封面已由正文首图自动填充"))
                return
            replace_btn = cover_item.locator('button[aria-label="更换封面"]').first
            if not await replace_btn.count():
                replace_btn = cover_item.locator('button').filter(has_text=re.compile(r"更换|替换|编辑")).first
            if await replace_btn.count():
                await replace_btn.click(force=True)
                baijiahao_logger.info(_msg("🏃", "检测到已有封面，已点击「更换封面」"))
            else:
                preview = cover_item.locator("img").first
                if await preview.count():
                    await preview.click(force=True)
                else:
                    raise RuntimeError("未找到「选择封面」入口，也未检测到已自动填充的封面预览")
        else:
            await cover_trigger.scroll_into_view_if_needed()
            await cover_trigger.click()

        modal = page.locator(".cheetah-modal-content").filter(has_text="正文/本地上传").first
        await modal.wait_for(state="visible", timeout=15000)

        # 若更换封面时弹窗里已有旧选中图，先点缩略图右上角清除或直接上传新图并选中新上传项
        file_input = modal.locator('input[type="file"]').first
        await file_input.wait_for(state="attached", timeout=10000)
        await file_input.set_input_files(str(self.effective_cover))
        baijiahao_logger.info(_msg("📤", f"正在上传封面图: {self.effective_cover.name}"))
        await page.wait_for_timeout(1500)

        confirm_btn = modal.locator("button.cheetah-btn-primary").filter(has_text=re.compile(r"确定|确认")).first
        deadline = time.monotonic() + self.upload_timeout
        while time.monotonic() < deadline:
            if await confirm_btn.count():
                try:
                    if await confirm_btn.is_visible() and not await confirm_btn.is_disabled():
                        break
                except Exception:
                    pass
            await asyncio.sleep(0.5)
        if not await confirm_btn.count() or await confirm_btn.is_disabled():
            raise TimeoutError(f"封面图片上传超时，确定按钮未启用: {self.effective_cover.name}")

        await confirm_btn.click()
        hide_deadline = time.monotonic() + 15
        while time.monotonic() < hide_deadline:
            try:
                if not await modal.is_visible():
                    break
            except Exception:
                break
            await asyncio.sleep(0.4)
        await page.wait_for_timeout(1200)
        baijiahao_logger.success(_msg("🖼️", f"封面已设置: {self.effective_cover.name}"))

    async def _apply_options(self, page: Page) -> None:
        """按参数自主勾选「智能创作」与「创作声明」选项。"""
        await _set_checkbox_by_label(page, "自动生成视频", self.auto_video)
        await _set_checkbox_by_label(page, "自动生成播客", self.auto_podcast)
        if self.ai_declaration:
            ok = await _set_checkbox_by_label(page, "采用AI生成内容", True)
            if not ok:
                raise RuntimeError("未找到「采用AI生成内容」勾选框，无法完成 AI 声明")
            baijiahao_logger.info(_msg("🧾", "已勾选「采用AI生成内容」"))
        else:
            await _set_checkbox_by_label(page, "采用AI生成内容", False)

    async def _save_draft(self, page: Page, timeout: int = 25) -> dict[str, Any]:
        draft_btn = page.locator('button:has-text("存草稿")').first
        await draft_btn.wait_for(state="visible", timeout=15000)
        await draft_btn.click()
        baijiahao_logger.info(_msg("💾", "已点击「存草稿」，等待保存确认"))

        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            toast = page.locator(".cheetah-message-success, .cheetah-message-notice").first
            if await toast.count() and await toast.is_visible():
                txt = (await toast.inner_text()).strip()
                if any(k in txt for k in ("保存成功", "已保存", "草稿")):
                    baijiahao_logger.success(_msg("🥳", f"草稿已保存: {txt}"))
                    return {"status": "draft_saved", "message": txt, "url": page.url}
            if "article_id=" in page.url:
                await page.wait_for_timeout(1000)
                return {"status": "draft_saved", "message": "草稿已保存", "url": page.url}
            await asyncio.sleep(0.6)
        return {"status": "draft_saved", "message": "已触发存草稿，请通过 verify --collection draft 核对", "url": page.url}

    async def _submit_publish(self, page: Page, publish_responses: list[dict], timeout: int = 45) -> dict[str, Any]:
        publish_btn = page.locator(PUBLISH_BTN_SELECTOR).first
        if not await publish_btn.count():
            publish_btn = page.locator('button:text-is("发布")').first
        await publish_btn.wait_for(state="visible", timeout=15000)
        await publish_btn.click()
        baijiahao_logger.info(_msg("🚀", "已点击「发布」，等待百家号确认"))

        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            # 1) 检查是否有二次确认弹窗（例如封面裁剪确认 / 发文提醒）
            confirm_modal = page.locator(".cheetah-modal-content:visible, .bjh-modal:visible").first
            if await confirm_modal.count():
                try:
                    mtxt = (await confirm_modal.inner_text()).strip()
                    if "百度安全验证" in mtxt:
                        raise RuntimeError("出现百度安全验证，需人工在可见窗口完成验证")
                    if any(k in mtxt for k in ("继续发布", "确认发布")):
                        btn = confirm_modal.locator('button:has-text("继续发布"), button:has-text("确认发布"), button:has-text("确定")').last
                        if await btn.count() and await btn.is_visible() and not await btn.is_disabled():
                            await btn.click()
                            baijiahao_logger.info(_msg("🏃", "已确认二次发布弹窗"))
                except RuntimeError:
                    raise
                except Exception:
                    pass

            # 2) 检查百度安全验证
            if await page.locator('text="百度安全验证"').count():
                raise RuntimeError("出现百度安全验证，需人工完成验证；请勿自动重发，先执行 verify 核实")

            # 3) 检查成功跳转
            url = page.url
            if BAIJIAHAO_SUCCESS_URL_PREFIX in url or "/rc/content" in url or "/rc/home" in url:
                article_id = _extract_article_id(publish_responses, url)
                baijiahao_logger.success(_msg("🥳", f"百家号图文发布成功 (article_id={article_id or 'pending'})"))
                return {
                    "status": "published",
                    "article_id": article_id,
                    "url": url,
                }

            # 4) 检查发布接口直接返回成功或业务错误
            for resp in publish_responses:
                errno = resp.get("errno")
                if errno == 0 and (resp.get("article_id") or resp.get("is_publish")):
                    await page.wait_for_timeout(1500)
                    return {
                        "status": "published",
                        "article_id": resp.get("article_id") or _extract_article_id(publish_responses, page.url),
                        "url": page.url,
                    }
                if errno not in (None, 0) and resp.get("errmsg"):
                    raise RuntimeError(f"百家号发布接口返回错误 (errno={errno}): {resp['errmsg']}")

            # 5) 检查错误 toast
            err_toast = page.locator(".cheetah-message-error, .cheetah-message-warning").first
            if await err_toast.count():
                try:
                    if await err_toast.is_visible():
                        err_txt = (await err_toast.inner_text()).strip()
                        if err_txt:
                            baijiahao_logger.warning(_msg("⚠️", f"页面提示: {err_txt}"))
                except Exception:
                    pass
            await asyncio.sleep(1.0)

        raise TimeoutError(
            f"等待百家号图文发布确认超时（{timeout}s，当前 URL: {page.url}）。"
            "请先运行 `sau baijiahao verify --account <alias>` 核对后台作品管理，切勿盲目重发。"
        )

    async def upload(self, playwright: Playwright) -> dict[str, Any]:
        baijiahao_logger.info(_msg("🧍", "先校验百家号登录态、文章原稿与封面"))
        self.validate_upload_args()
        if not await cookie_auth(self.account_file):
            raise RuntimeError(f"百家号 cookie 已失效，请先重新登录: {self.account_file}")

        browser = await playwright.chromium.launch(**_build_launch_kwargs(headless=self.headless))
        context = await browser.new_context(
            storage_state=self.account_file,
            viewport={"width": 1440, "height": 1100},
        )
        publish_responses: list[dict] = []

        try:
            page = await context.new_page()

            async def _on_response(resp):
                url = resp.url
                if "baijiahao.baidu.com" in url and any(
                    k in url for k in ("/article/publish", "/article/save", "/news/publish", "/pcui/article/")
                ):
                    if resp.request.method != "POST":
                        return
                    try:
                        data = await resp.json()
                    except Exception:
                        return
                    if isinstance(data, dict):
                        payload_data = data.get("data") if isinstance(data.get("data"), dict) else {}
                        aid = str(payload_data.get("article_id") or payload_data.get("nid") or "")
                        publish_responses.append({
                            "url": url,
                            "errno": data.get("errno"),
                            "errmsg": data.get("errmsg") or "",
                            "article_id": aid,
                            "is_publish": "publish" in url,
                        })

            page.on("response", _on_response)

            await page.goto(BAIJIAHAO_ARTICLE_EDIT_URL, timeout=90000, wait_until="domcontentloaded")
            await self._wait_editor_ready(page)
            baijiahao_logger.info(_msg("🧭", "百家号图文编辑器已加载完毕"))

            await self._fill_title(page)
            if self.cover is not None:
                # 显式传入独立封面时先设封面，避免正文插图后百家号自动占用封面槽导致「选择封面」入口消失。
                await self._upload_cover(page)
                await self._fill_body(page)
            else:
                await self._fill_body(page)
                await self._upload_cover(page)
            await self._apply_options(page)

            if self.prepare_only:
                baijiahao_logger.success(_msg("🧪", "prepare-only 模式完成：标题、正文、图片、封面与声明均已填好，未点击发布"))
                result = {
                    "status": "prepared",
                    "title": self.title,
                    "cover": str(self.effective_cover),
                    "inline_images": len(self.document.images) if self.document else 0,
                    "ai_declaration": self.ai_declaration,
                    "url": page.url,
                }
            elif self.draft:
                draft_res = await self._save_draft(page)
                result = {
                    **draft_res,
                    "title": self.title,
                    "cover": str(self.effective_cover),
                    "inline_images": len(self.document.images) if self.document else 0,
                    "ai_declaration": self.ai_declaration,
                }
            else:
                pub_res = await self._submit_publish(page, publish_responses)
                result = {
                    **pub_res,
                    "title": self.title,
                    "cover": str(self.effective_cover),
                    "inline_images": len(self.document.images) if self.document else 0,
                    "ai_declaration": self.ai_declaration,
                }

            await context.storage_state(path=self.account_file)
            return result
        finally:
            await context.close()
            await browser.close()

    async def main(self) -> dict[str, Any]:
        async with async_playwright() as playwright:
            return await self.upload(playwright)


def _extract_article_id(responses: list[dict], url: str) -> str:
    for resp in reversed(responses):
        if resp.get("article_id"):
            return str(resp["article_id"])
    match = re.search(r"(?:article_id|nid|id)=(\d+)", url or "")
    return match.group(1) if match else ""


def _summarize_article_item(item: dict[str, Any]) -> dict[str, Any]:
    article_id = str(item.get("article_id") or item.get("id") or "")
    status_val = item.get("status")
    status_map = {
        "publish": "已发布",
        "draft": "草稿",
        "audit": "审核中",
        "reject": "未通过",
        "withdraw": "已撤回",
        "pre_publish": "待发布",
    }
    return {
        "article_id": article_id,
        "title": item.get("title") or "",
        "type": item.get("type") or "",
        "status": status_val or "",
        "status_label": status_map.get(str(status_val), str(status_val or "")),
        "publish_at": item.get("publish_at") or item.get("updated_at") or "",
        "audit_msg": item.get("audit_msg") or "",
        "preview_url": f"https://baijiahao.baidu.com/builder/preview/s?id={article_id}" if article_id else "",
    }


async def verify_baijiahao_content(
    account_file: str | Path,
    *,
    title: str | None = None,
    article_id: str | None = None,
    content_type: str = "all",
    collection: str = "all",
    page_size: int = 20,
    headless: bool = True,
) -> dict[str, Any]:
    """只读核验百家号「作品管理」列表中的文章、视频或草稿（拦截页面原生 API 响应，复用完整前端鉴权头）。"""
    resolved = _resolve_account_file(account_file)
    if not os.path.exists(resolved):
        raise FileNotFoundError(f"百家号 cookie 不存在，请先运行 `sau baijiahao login`: {resolved}")

    type_param = "" if content_type == "all" else content_type
    collection_param = "" if collection == "all" else collection
    content_url = f"{BAIJIAHAO_CONTENT_URL}?" + urlencode({
        "currentPage": 1,
        "pageSize": page_size,
        "search": title or "",
        "type": type_param,
        "collection": collection_param,
        "startDate": "",
        "endDate": "",
    })

    captured: dict[str, Any] = {"setting": None, "list": None}

    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(**_build_launch_kwargs(headless=headless))
        context = await browser.new_context(
            storage_state=resolved,
            viewport={"width": 1440, "height": 1100},
        )
        try:
            page = await context.new_page()

            async def _on_response(resp):
                url = resp.url
                if "/user-ui/cms/settingInfo" in url and resp.status == 200:
                    try:
                        data = await resp.json()
                        if isinstance(data, dict) and data.get("errno") == 0:
                            captured["setting"] = data
                    except Exception:
                        pass
                elif "/pcui/article/lists" in url and resp.status == 200:
                    try:
                        data = await resp.json()
                        if isinstance(data, dict) and data.get("errno") == 0:
                            captured["list"] = data
                    except Exception:
                        pass

            page.on("response", _on_response)
            await page.goto(content_url, wait_until="domcontentloaded", timeout=60000)

            deadline = time.monotonic() + 25
            while time.monotonic() < deadline:
                if "login" in page.url.lower():
                    raise RuntimeError("百家号会话已失效，已跳转登录页；请重新执行 `sau baijiahao login`")
                if captured["list"] is not None:
                    break
                await asyncio.sleep(0.5)

            if captured["list"] is None:
                if await page.get_by_text("注册/登录百家号").count():
                    raise RuntimeError("百家号会话已失效，请重新执行 `sau baijiahao login`")
                raise TimeoutError("等待百家号「作品管理」列表接口超时（25s）")

            account_name = ""
            if isinstance(captured["setting"], dict):
                account_name = (captured["setting"].get("data") or {}).get("name") or ""

            data = captured["list"].get("data") or {}
            raw_items = data.get("list") or []
            page_info = data.get("page") or {}
            total_count = int(page_info.get("totalCount") or len(raw_items))
            items = [_summarize_article_item(it) for it in raw_items if isinstance(it, dict)]

            matched = items
            if article_id:
                matched = [it for it in matched if it["article_id"] == str(article_id)]
            if title:
                matched = [it for it in matched if title in it["title"]]

            await context.storage_state(path=resolved)
            return {
                "platform": "baijiahao",
                "account_name": account_name,
                "content_type": content_type,
                "collection": collection,
                "total_count": total_count,
                "returned_count": len(items),
                "matched_count": len(matched),
                "matched": matched,
                "recent": items[:5],
            }
        finally:
            await context.close()
            await browser.close()
