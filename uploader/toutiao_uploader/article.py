# -*- coding: utf-8 -*-
"""今日头条（头条号 mp.toutiao.com）图文文章发布与只读后台核验。

基于 2026 版头条号图文编辑器实机 DOM：
- 标题：`<textarea placeholder="请输入文章标题（2～30个字）">`（2–30 字）
- 正文：主文档 `.ProseMirror[contenteditable="true"]`（支持 HTML/Markdown/TXT 原稿与段间插图）
- 插图与封面：共用 Byte Drawer `.mp-ic-img-drawer`，文件输入为 `.btn-upload-handle input[type="file"]`
- 声明与发布选项：`展示封面`（单图/无封面）、`投放广告`、`声明首发`（默认关闭，防止多平台同步误勾）、
  `同时发布微头条`（默认开启）、`作品声明`（7 项多选复选框）
- 提交：支持 `--prepare-only`、`--draft`（等待自动草稿落盘）、两步正式发布（`预览并发布` → `确认发布`）
- 核验：只读拦截「作品管理」`/api/feed/mp_provider/v1/`（及草稿箱 `/mp/agw/creator_center/draft_list`）
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from patchright.async_api import Locator, Page, Playwright, TimeoutError as PWTimeoutError, async_playwright

from conf import LOCAL_CHROME_HEADLESS
from uploader.toutiao_uploader.session import (
    TOUTIAO_ARTICLE_EDIT_URL,
    TOUTIAO_CONTENT_URL,
    _msg,
    build_toutiao_launch_kwargs,
    check_toutiao_account,
    toutiao_is_login_url,
)
from utils.article_render import ARTICLE_THEMES, load_article
from utils.log import toutiao_logger

CST = timezone(timedelta(hours=8), "Asia/Shanghai")
TOUTIAO_TITLE_MIN = 2
TOUTIAO_TITLE_MAX = 30
TOUTIAO_IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
TOUTIAO_CONTENT_ARTICLE_URL = "https://mp.toutiao.com/profile_v4/manage/content/article"
TOUTIAO_DRAFT_URL = "https://mp.toutiao.com/profile_v4/manage/draft"

TOUTIAO_DECLARATION_LABELS = {
    "network": "取材网络",
    "in-site": "引用站内",
    "personal": "个人观点，仅供参考",
    "ai": "引用AI",
    "fiction": "虚构演绎，故事经历",
    "investment": "投资观点，仅供参考",
    "medical": "健康医疗分享，仅供参考",
}

TITLE_TEXTAREA_SELECTOR = 'textarea[placeholder*="请输入文章标题"]'
BODY_EDITOR_SELECTOR = '.ProseMirror[contenteditable="true"]'
INLINE_IMG_TOOLBAR_SELECTOR = ".syl-toolbar-tool.image button"
IMG_DRAWER_SELECTOR = ".mp-ic-img-drawer"
COVER_ADD_SELECTOR = ".article-cover-add"
PREVIEW_PUBLISH_BTN_SELECTOR = "button.publish-btn-last"


def validate_toutiao_title(title: str) -> str:
    cleaned = (title or "").strip()
    if not (TOUTIAO_TITLE_MIN <= len(cleaned) <= TOUTIAO_TITLE_MAX):
        raise ValueError(f"今日头条文章标题需为 {TOUTIAO_TITLE_MIN}–{TOUTIAO_TITLE_MAX} 字，当前为 {len(cleaned)} 字")
    return cleaned


def parse_toutiao_declarations(raw: str | list[str] | None) -> list[str]:
    if not raw:
        return []
    if isinstance(raw, str):
        tokens = [part.strip().lower() for part in raw.split(",") if part.strip()]
    else:
        tokens = [str(part).strip().lower() for part in raw if str(part).strip()]
    result: list[str] = []
    for tok in tokens:
        if tok == "none":
            continue
        if tok not in TOUTIAO_DECLARATION_LABELS:
            raise ValueError(
                f"不支持的头条作品声明: {tok!r}，可选: {', '.join(TOUTIAO_DECLARATION_LABELS)}"
            )
        if tok not in result:
            result.append(tok)
    return result


def _prepare_body_html_and_markers(parts: list[str | Path]) -> tuple[str, list[tuple[str, Path]]]:
    html_chunks: list[str] = []
    insertions: list[tuple[str, Path]] = []
    for part in parts:
        if isinstance(part, Path):
            marker = f"SAU_TT_IMG_{uuid4().hex}"
            html_chunks.append(f"<p>{marker}</p>")
            insertions.append((marker, part))
        else:
            html_chunks.append(part)
    html = re.sub(r"<(\/?)(?:section|figure)(?=[\s>])", r"<\1div", "".join(html_chunks), flags=re.I)
    return html, insertions


async def _dismiss_editor_popups(page: Page) -> None:
    """清理首发激励弹窗与蓝底功能提示气泡，避免遮挡编辑与封面按钮。"""
    for _ in range(5):
        closed = False
        for sel in (
            ".byte-modal-close-icon",
            '.byte-modal [class*="close"]',
            'button:has-text("我知道了")',
            ".tips-btn",
        ):
            loc = page.locator(sel)
            count = await loc.count()
            for i in range(count):
                el = loc.nth(i)
                try:
                    if await el.is_visible():
                        await el.click(timeout=2000)
                        await page.wait_for_timeout(300)
                        closed = True
                except Exception:
                    continue
        if not closed:
            break


async def _select_marker_in_body(body: Locator, marker: str) -> None:
    await body.evaluate(
        """(body, marker) => {
            body.focus();
            const walker = document.createTreeWalker(body, NodeFilter.SHOW_TEXT);
            let node;
            while ((node = walker.nextNode())) {
                const offset = node.textContent.indexOf(marker);
                if (offset < 0) continue;
                const range = document.createRange();
                range.setStart(node, offset);
                range.setEnd(node, offset + marker.length);
                const selection = window.getSelection();
                selection.removeAllRanges();
                selection.addRange(range);
                return;
            }
            throw new Error('正文中未找到图片位置标记: ' + marker);
        }""",
        marker,
    )


async def _set_byte_checkbox(page: Page, label_text: str, desired: bool) -> bool:
    """按 Byte Design 复选框文本精确设置勾选状态。"""
    label = page.locator("label.byte-checkbox").filter(has_text=label_text).first
    if not await label.count():
        return False
    await label.scroll_into_view_if_needed()
    cls = (await label.get_attribute("class")) or ""
    inp = label.locator('input[type="checkbox"]').first
    checked = ("byte-checkbox-checked" in cls) or (await inp.is_checked() if await inp.count() else False)
    if checked != desired:
        await label.click()
        await page.wait_for_timeout(400)
        cls_after = (await label.get_attribute("class")) or ""
        checked_after = ("byte-checkbox-checked" in cls_after) or (await inp.is_checked() if await inp.count() else False)
        if checked_after != desired:
            # 兜底：若被协议弹窗拦截或需强制点选
            await label.click(force=True)
            await page.wait_for_timeout(400)
            cls_after = (await label.get_attribute("class")) or ""
            checked_after = ("byte-checkbox-checked" in cls_after) or (await inp.is_checked() if await inp.count() else False)
        return checked_after == desired
    return True


async def _select_byte_radio(page: Page, label_text: str) -> bool:
    radio = page.locator("label.byte-radio").filter(has_text=label_text).first
    if not await radio.count():
        return False
    await radio.scroll_into_view_if_needed()
    await radio.click()
    await page.wait_for_timeout(400)
    return True


class ToutiaoArticle:
    """今日头条图文文章发布器（支持 HTML/Markdown/TXT、段间插图、封面、多选作品声明、草稿与两步发布）。"""

    def __init__(
        self,
        title: str,
        content_file: str | Path,
        account_file: str | Path,
        *,
        cover: str | Path | None = None,
        no_cover: bool = False,
        theme: str | None = None,
        declarations: str | list[str] | None = None,
        first_publish: bool = False,
        weitoutiao: bool = True,
        ads: bool = True,
        draft: bool = False,
        prepare_only: bool = False,
        headless: bool = LOCAL_CHROME_HEADLESS,
        debug: bool = False,
        upload_timeout: int = 60,
    ):
        self.title = title
        self.content_file = Path(content_file).expanduser().resolve()
        self.account_file = Path(account_file).expanduser().resolve()
        self.cover = Path(cover).expanduser().resolve() if cover else None
        self.no_cover = bool(no_cover)
        self.theme = theme
        self.declarations = parse_toutiao_declarations(declarations)
        self.first_publish = bool(first_publish)
        self.weitoutiao = bool(weitoutiao)
        self.ads = bool(ads)
        self.draft = bool(draft)
        self.prepare_only = bool(prepare_only)
        self.headless = bool(headless)
        self.debug = bool(debug)
        self.upload_timeout = int(upload_timeout)
        self.document = None
        self.effective_cover: Path | None = None

    def validate_upload_args(self) -> None:
        self.title = validate_toutiao_title(self.title)
        if self.draft and self.prepare_only:
            raise ValueError("--draft 与 --prepare-only 不能同时指定")
        if self.cover is not None and self.no_cover:
            raise ValueError("--cover 与 --no-cover 不能同时指定")
        if self.theme is not None and self.theme not in ARTICLE_THEMES:
            raise ValueError(f"--theme 必须为: {', '.join(ARTICLE_THEMES)}")
        if self.upload_timeout <= 0:
            raise ValueError("--upload-timeout 必须大于 0")
        if not self.account_file.is_file():
            raise FileNotFoundError(f"今日头条 cookie 不存在，请先运行 `sau toutiao login`: {self.account_file}")
        if not self.content_file.is_file():
            raise FileNotFoundError(f"正文文件不存在: {self.content_file}")

        self.document = load_article(self.content_file, theme=self.theme)
        if not "".join(self.document.text).strip():
            raise ValueError("今日头条文章正文不能为空")

        for img in self.document.images:
            if not img.is_file():
                raise FileNotFoundError(f"正文图片不存在: {img}")
            if img.suffix.lower() not in TOUTIAO_IMAGE_SUFFIXES:
                raise ValueError(f"正文图片格式不支持: {img.suffix}")

        if self.no_cover:
            self.effective_cover = None
        elif self.cover is not None:
            if not self.cover.is_file():
                raise FileNotFoundError(f"封面图片不存在: {self.cover}")
            if self.cover.suffix.lower() not in TOUTIAO_IMAGE_SUFFIXES:
                raise ValueError(f"封面图片格式不支持: {self.cover.suffix}")
            self.effective_cover = self.cover
        elif self.document.images:
            self.effective_cover = self.document.images[0]
        else:
            # 无正文图且未指定封面时，自动选择「无封面」避免卡在必填封面
            self.no_cover = True
            self.effective_cover = None

    async def _upload_via_img_drawer(self, page: Page, image_path: Path, label: str) -> None:
        """通过头条统一的 `.mp-ic-img-drawer` 上传单张图片并点击「确定」（兼容可选裁剪确认弹窗）。"""
        drawer = page.locator(IMG_DRAWER_SELECTOR).first
        await drawer.wait_for(state="visible", timeout=15000)

        file_input = drawer.locator('.btn-upload-handle input[type="file"]').first
        if not await file_input.count():
            file_input = drawer.locator('input[type="file"]').first
        await file_input.wait_for(state="attached", timeout=10000)
        await file_input.set_input_files(str(image_path))
        toutiao_logger.info(_msg("📤", f"正在上传{label}: {image_path.name}"))

        confirm_btn = drawer.locator("button.byte-btn-primary").filter(has_text=re.compile(r"^确定$")).first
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
            raise TimeoutError(f"头条{label}上传超时，确定按钮未就绪: {image_path.name}")

        await confirm_btn.click()
        # 等待抽屉关闭
        hide_deadline = time.monotonic() + 15
        while time.monotonic() < hide_deadline:
            try:
                if not await drawer.is_visible():
                    break
            except Exception:
                break
            await asyncio.sleep(0.4)

        # 若随后弹出封面裁剪弹窗（.byte-modal），自动点确认
        await page.wait_for_timeout(800)
        crop_modal = page.locator(".byte-modal:visible").first
        if await crop_modal.count():
            crop_confirm = crop_modal.locator("button.byte-btn-primary").filter(has_text=re.compile(r"确定|确认|完成")).first
            if await crop_confirm.count() and await crop_confirm.is_visible() and not await crop_confirm.is_disabled():
                await crop_confirm.click()
                await page.wait_for_timeout(1000)

    async def _fill_title(self, page: Page) -> None:
        title_box = page.locator(TITLE_TEXTAREA_SELECTOR).first
        await title_box.wait_for(state="visible", timeout=30000)
        await title_box.click()
        await title_box.fill(self.title)
        await page.wait_for_timeout(400)
        actual = (await title_box.input_value()).strip()
        if actual != self.title:
            raise RuntimeError(f"今日头条标题写入不一致：期望 {self.title!r}，实际 {actual!r}")
        toutiao_logger.info(_msg("🏷️", f"标题已填写: {self.title}"))

    async def _upload_cover(self, page: Page) -> None:
        await _dismiss_editor_popups(page)
        if self.no_cover:
            await _select_byte_radio(page, "无封面")
            toutiao_logger.info(_msg("🖼️", "展示封面已设置为「无封面」"))
            return

        assert self.effective_cover is not None
        await _select_byte_radio(page, "单图")

        cover_add = page.locator(COVER_ADD_SELECTOR).first
        if await cover_add.count() and await cover_add.is_visible():
            await cover_add.scroll_into_view_if_needed()
            await cover_add.click()
            await self._upload_via_img_drawer(page, self.effective_cover, "封面图")
            toutiao_logger.success(_msg("🖼️", f"封面已设置: {self.effective_cover.name}"))
            return

        # 若封面已被正文首图或草稿占用
        cover_wrap = page.locator(".article-cover-images").first
        if self.cover is None and await cover_wrap.locator("img").count():
            toutiao_logger.success(_msg("🖼️", "封面已由正文首图自动填充"))
            return

        replace_btn = cover_wrap.locator('button, span, div').filter(has_text=re.compile(r"替换|更换")).first
        if await replace_btn.count():
            await replace_btn.click(force=True)
            await self._upload_via_img_drawer(page, self.effective_cover, "封面图")
            toutiao_logger.success(_msg("🖼️", f"封面已替换: {self.effective_cover.name}"))
        elif await cover_wrap.locator("img").count():
            toutiao_logger.info(_msg("🖼️", "检测到已有封面预览，沿用当前封面"))
        else:
            raise RuntimeError("未找到头条「展示封面」上传入口")

    async def _fill_body(self, page: Page) -> None:
        assert self.document is not None
        html, insertions = _prepare_body_html_and_markers(self.document.parts)
        await page.context.grant_permissions(
            ["clipboard-read", "clipboard-write"],
            origin="https://mp.toutiao.com",
        )
        await page.evaluate(
            """async html => navigator.clipboard.write([
                new ClipboardItem({'text/html': new Blob([html], {type: 'text/html'})})
            ])""",
            html,
        )

        body = page.locator(BODY_EDITOR_SELECTOR).first
        await body.wait_for(state="visible", timeout=30000)
        await body.click()
        shortcut = "Meta" if sys.platform == "darwin" else "Control"
        await body.press(f"{shortcut}+A")
        await body.press("Backspace")
        await body.press(f"{shortcut}+V")
        await page.wait_for_timeout(2000)

        first_text = next((t.strip() for t in self.document.text if t.strip()), "")
        body_text = (await body.inner_text()).strip()
        if not first_text or first_text[:12] not in body_text:
            raise RuntimeError("今日头条正文粘贴后首段内容未出现在编辑器中，停止提交")
        toutiao_logger.info(_msg("✍️", f"正文富文本已粘贴（约 {len(body_text)} 字），准备插入 {len(insertions)} 张正文图"))

        for idx, (marker, image_path) in enumerate(insertions, 1):
            await _select_marker_in_body(body, marker)
            await body.press("Backspace")
            await page.wait_for_timeout(300)

            before_imgs = await body.locator("img").count()
            img_btn = page.locator(INLINE_IMG_TOOLBAR_SELECTOR).first
            await img_btn.scroll_into_view_if_needed()
            await img_btn.click()
            await self._upload_via_img_drawer(page, image_path, f"正文第 {idx}/{len(insertions)} 张图片")

            img_deadline = time.monotonic() + 20
            while time.monotonic() < img_deadline:
                if await body.locator("img").count() >= before_imgs + 1:
                    break
                await asyncio.sleep(0.5)
            if await body.locator("img").count() < before_imgs + 1:
                raise RuntimeError(f"正文第 {idx} 张图片确认后未出现在编辑区: {image_path.name}")

            if marker in (await body.inner_text()):
                await _select_marker_in_body(body, marker)
                await body.press("Backspace")
            toutiao_logger.success(_msg("🖼️", f"正文图片 {idx}/{len(insertions)} 已插入: {image_path.name}"))

    async def _apply_options(self, page: Page) -> None:
        await _dismiss_editor_popups(page)
        await _select_byte_radio(page, "投放广告赚收益" if self.ads else "不投放广告")
        if self.first_publish:
            ok_fp = await _set_byte_checkbox(page, "头条首发", True)
            if not ok_fp:
                raise RuntimeError("勾选「头条首发」失败（请确认正文不少于 100 字且当前账号支持首发声明）")
            toutiao_logger.info(_msg("🧾", "已勾选「头条首发」"))
        else:
            await _set_byte_checkbox(page, "头条首发", False)
        await _set_byte_checkbox(page, "发布得更多收益", self.weitoutiao)

        for key, label_text in TOUTIAO_DECLARATION_LABELS.items():
            desired = key in self.declarations
            if desired:
                ok = await _set_byte_checkbox(page, label_text, True)
                if not ok:
                    raise RuntimeError(f"未找到头条作品声明复选框: {label_text}")
                toutiao_logger.info(_msg("🧾", f"已勾选作品声明「{label_text}」"))
            else:
                await _set_byte_checkbox(page, label_text, False)

    async def _wait_draft_saved(self, page: Page, timeout: int = 20) -> dict[str, Any]:
        """头条号编辑器自动保存草稿，等待底部状态变为已保存。"""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            body_text = await page.inner_text("body")
            if "草稿已保存" in body_text or "已自动保存" in body_text or re.search(r"已保存\s*\d{2}:\d{2}", body_text):
                toutiao_logger.success(_msg("💾", "头条号草稿已自动保存"))
                return {"status": "draft_saved", "url": page.url}
            await asyncio.sleep(1.0)
        toutiao_logger.info(_msg("💾", "已等待自动草稿同步完成，请通过 `sau toutiao verify --collection draft` 核对"))
        return {"status": "draft_saved", "url": page.url}

    async def _submit_publish(self, page: Page, publish_responses: list[dict], timeout: int = 45) -> dict[str, Any]:
        # 1) 先点击「预览并发布」进入预览确认态
        await _dismiss_editor_popups(page)
        pub_btn = page.locator(PREVIEW_PUBLISH_BTN_SELECTOR).first
        if not await pub_btn.count():
            pub_btn = page.locator('button:has-text("预览并发布")').first
        await pub_btn.scroll_into_view_if_needed()
        await pub_btn.click()
        toutiao_logger.info(_msg("🚀", "已点击「预览并发布」，等待进入确认发布步"))

        confirmed = False
        publish_click_index = len(publish_responses)
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            # 1) 检查是否进入预览页出现「确认发布」按钮
            if not confirmed:
                confirm_btn = page.locator("button.byte-btn-primary").filter(has_text=re.compile(r"^确认发布$")).first
                if not await confirm_btn.count():
                    confirm_btn = page.locator('button:has-text("确认发布")').last
                if await confirm_btn.count():
                    try:
                        if await confirm_btn.is_visible() and not await confirm_btn.is_disabled():
                            publish_click_index = len(publish_responses)
                            await confirm_btn.click()
                            confirmed = True
                            toutiao_logger.info(_msg("🚀", "已点击「确认发布」，等待头条号提交确认"))
                    except Exception:
                        pass

            # 2) 检测验证拦截
            page_txt = ""
            try:
                page_txt = await page.inner_text("body")
            except Exception:
                pass
            if any(k in page_txt for k in ("短信验证", "手机验证", "安全验证", "请完成下列验证")):
                raise RuntimeError("今日头条触发安全/短信验证，需人工处理；切勿自动重发，请先运行 `sau toutiao verify` 核实")

            # 3) 仅校验「确认发布」之后收到的正式发布响应（save=1），避免把自动存草稿（save=0）误判为已发布
            if confirmed:
                for resp in publish_responses[publish_click_index:]:
                    code = resp.get("code")
                    if code == 0 and resp.get("is_final_publish"):
                        await page.wait_for_timeout(1500)
                        gid = resp.get("group_id") or ""
                        toutiao_logger.success(_msg("🥳", f"今日头条文章发布成功 (group_id={gid or 'pending'})"))
                        return {"status": "published", "group_id": gid, "url": page.url}
                    if code == 7050:
                        raise RuntimeError(
                            "今日头条发布接口返回 code=7050（保存失败）；无头模式易触发接口校验失败，请使用 `--headed`（并配置 DISPLAY）重试"
                        )
                    if code not in (None, 0) and resp.get("message"):
                        raise RuntimeError(f"今日头条发布接口返回错误 (code={code}): {resp['message']}")

            # 4) 检测跳转到作品管理页或发布成功页
            url = page.url
            if "/manage/content" in url or "/graphic/publish/success" in url or "publish_success" in url:
                gid = _extract_group_id(publish_responses, url)
                toutiao_logger.success(_msg("🥳", f"今日头条文章发布成功 (group_id={gid or 'pending'})"))
                return {"status": "published", "group_id": gid, "url": url}

            # 5) 检测错误提示
            toast = page.locator(".byte-message-error, .byte-message-warning").first
            if await toast.count():
                try:
                    if await toast.is_visible():
                        err = (await toast.inner_text()).strip()
                        if err:
                            toutiao_logger.warning(_msg("⚠️", f"页面提示: {err}"))
                except Exception:
                    pass
            await asyncio.sleep(1.0)

        raise TimeoutError(
            f"等待今日头条发布确认超时（{timeout}s，当前 URL: {page.url}）。"
            "请先执行 `sau toutiao verify --account <alias>` 核对后台作品管理，切勿盲目重发。"
        )

    async def upload(self, playwright: Playwright) -> dict[str, Any]:
        toutiao_logger.info(_msg("🧍", "先校验今日头条登录态、文章原稿与封面"))
        self.validate_upload_args()
        if not await check_toutiao_account(self.account_file, headless=True):
            raise RuntimeError(f"今日头条 cookie 已失效，请先重新登录: {self.account_file}")

        browser = await playwright.chromium.launch(**build_toutiao_launch_kwargs(headless=self.headless))
        context = await browser.new_context(
            storage_state=str(self.account_file),
            viewport={"width": 1440, "height": 1100},
        )
        publish_responses: list[dict] = []

        try:
            page = await context.new_page()

            async def _on_response(resp):
                url = resp.url
                if "mp.toutiao.com" in url and resp.request.method == "POST" and any(
                    k in url for k in ("/mp/agw/article/publish", "/article/publish", "/graphic/publish")
                ):
                    try:
                        data = await resp.json()
                    except Exception:
                        return
                    if isinstance(data, dict):
                        payload = data.get("data") if isinstance(data.get("data"), dict) else {}
                        gid = str(
                            payload.get("pgc_id")
                            or payload.get("group_id")
                            or payload.get("item_id")
                            or payload.get("id")
                            or ""
                        )
                        post_data = resp.request.post_data or ""
                        # 头条自动保存草稿为 save=0，真正公开发布为 save=1
                        is_final_publish = ("save=1" in post_data) or (
                            data.get("message") == "发布成功"
                        )
                        publish_responses.append({
                            "url": url,
                            "code": data.get("code", data.get("err_no")),
                            "message": data.get("message") or data.get("err_tips") or "",
                            "group_id": gid,
                            "is_publish": True,
                            "is_final_publish": is_final_publish,
                        })

            page.on("response", _on_response)
            await page.goto(TOUTIAO_ARTICLE_EDIT_URL, wait_until="domcontentloaded", timeout=60000)
            await page.locator(TITLE_TEXTAREA_SELECTOR).first.wait_for(state="visible", timeout=35000)
            await page.wait_for_timeout(2000)
            await _dismiss_editor_popups(page)
            toutiao_logger.info(_msg("🧭", "今日头条图文编辑器已加载完毕"))

            await self._fill_title(page)
            if self.cover is not None or self.no_cover:
                # 显式指定封面或无封面时先设置，避免正文插图自动占用封面位。
                await self._upload_cover(page)
                await self._fill_body(page)
            else:
                await self._fill_body(page)
                await self._upload_cover(page)
            await self._apply_options(page)

            base_meta = {
                "title": self.title,
                "cover": str(self.effective_cover) if self.effective_cover else None,
                "no_cover": self.no_cover,
                "inline_images": len(self.document.images) if self.document else 0,
                "declarations": [TOUTIAO_DECLARATION_LABELS[k] for k in self.declarations],
                "first_publish": self.first_publish,
                "weitoutiao": self.weitoutiao,
            }

            if self.prepare_only:
                toutiao_logger.success(_msg("🧪", "prepare-only 模式完成：标题、正文、图片、封面与作品声明均已填好，未发布"))
                result = {"status": "prepared", "url": page.url, **base_meta}
            elif self.draft:
                draft_res = await self._wait_draft_saved(page)
                result = {**draft_res, **base_meta}
            else:
                pub_res = await self._submit_publish(page, publish_responses)
                result = {**pub_res, **base_meta}

            await context.storage_state(path=str(self.account_file))
            return result
        finally:
            await context.close()
            await browser.close()

    async def main(self) -> dict[str, Any]:
        async with async_playwright() as playwright:
            return await self.upload(playwright)


def _extract_group_id(responses: list[dict], url: str) -> str:
    for resp in reversed(responses):
        if resp.get("group_id"):
            return str(resp["group_id"])
    match = re.search(r"(?:group_id|pgc_id|item_id)=(\d+)", url or "")
    return match.group(1) if match else ""


def _format_cst_ts(ts: Any) -> str:
    try:
        val = int(ts)
        if val <= 0:
            return ""
        return datetime.fromtimestamp(val, tz=CST).strftime("%Y-%m-%d %H:%M:%S")
    except Exception:
        return ""


def _summarize_toutiao_cell(raw: dict[str, Any]) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    cell = (raw.get("assembleCell") or {}).get("itemCell") or {}
    base = cell.get("articleBase") or {}
    if not base and not cell:
        return None

    origin_raw = (cell.get("extra") or {}).get("origin_content") or ""
    attr: dict[str, Any] = {}
    if isinstance(origin_raw, str) and origin_raw.strip().startswith("{"):
        try:
            origin_obj = json.loads(origin_raw)
            attr = origin_obj.get("ArticleAttr") or {}
        except Exception:
            attr = {}

    group_id = str(base.get("gidStr") or base.get("groupID") or attr.get("Gid") or "")
    title = str(base.get("title") or attr.get("Title") or "").strip()
    status_label = str(
        attr.get("StatusDesc")
        or (attr.get("ArticleItem") or {}).get("ArticleStatusText")
        or base.get("itemStatus")
        or ""
    ).strip()
    type_desc = str(attr.get("TypeDesc") or "").strip()
    publish_ts = base.get("publishTime") or base.get("createTime") or attr.get("CreateTime") or 0
    share_url = (cell.get("shareInfo") or {}).get("shareURL") or base.get("articleURL") or ""
    if not share_url and group_id:
        share_url = f"https://www.toutiao.com/i{group_id}/"

    if share_url and "preview_article" not in share_url:
        clean_url = share_url.split("?")[0]
    else:
        clean_url = share_url or (f"https://www.toutiao.com/i{group_id}/" if group_id else "")

    return {
        "group_id": group_id,
        "title": title,
        "type": type_desc,
        "status_label": status_label,
        "publish_at": _format_cst_ts(publish_ts),
        "url": clean_url,
    }


def _filter_toutiao_items(
    items: list[dict[str, Any]],
    *,
    content_type: str = "all",
    group_id: str | None = None,
    title: str | None = None,
) -> list[dict[str, Any]]:
    matched = list(items)
    if content_type == "article":
        matched = [it for it in matched if "文章" in (it.get("type") or "") or it.get("type") == "草稿"]
    elif content_type == "weitoutiao":
        matched = [it for it in matched if "微头条" in (it.get("type") or "")]
    elif content_type == "video":
        matched = [it for it in matched if "视频" in (it.get("type") or "")]
    if group_id:
        matched = [it for it in matched if it.get("group_id") == str(group_id)]
    if title:
        matched = [it for it in matched if title in (it.get("title") or "")]
    return matched


async def verify_toutiao_content(
    account_file: str | Path,
    *,
    title: str | None = None,
    group_id: str | None = None,
    content_type: str = "all",
    collection: str = "all",
    headless: bool = True,
) -> dict[str, Any]:
    """只读核验今日头条「作品管理 / 草稿箱」中的文章与视频。"""
    resolved = Path(account_file).expanduser().resolve()
    if not resolved.is_file():
        raise FileNotFoundError(f"今日头条 cookie 不存在，请先运行 `sau toutiao login`: {resolved}")

    # 2026 实测：/profile_v4/manage/content/article 子路由不总触发 mp_provider 列表接口；
    # 统一进入 /profile_v4/manage/content/all 拦截全量作品后再按 content_type 过滤更稳且 ~12s 返回。
    target_url = TOUTIAO_DRAFT_URL if collection == "draft" else TOUTIAO_CONTENT_URL

    captured: dict[str, Any] = {"feed": None, "drafts": None, "account_name": ""}

    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(**build_toutiao_launch_kwargs(headless=headless))
        context = await browser.new_context(
            storage_state=str(resolved),
            viewport={"width": 1440, "height": 1100},
        )
        try:
            page = await context.new_page()

            async def _on_response(resp):
                url = resp.url
                if resp.status != 200:
                    return
                if "/user/profile/auth/info" in url:
                    try:
                        d = await resp.json()
                        name = ((d.get("data") or {}).get("user_name")) or ""
                        if name:
                            captured["account_name"] = name
                    except Exception:
                        pass
                elif "/api/feed/mp_provider/v1/" in url:
                    try:
                        d = await resp.json()
                        if isinstance(d, dict) and isinstance(d.get("data"), list):
                            captured["feed"] = d
                    except Exception:
                        pass
                elif "/mp/agw/creator_center/draft_list" in url:
                    try:
                        d = await resp.json()
                        if isinstance(d, dict):
                            captured["drafts"] = d
                    except Exception:
                        pass

            page.on("response", _on_response)
            await page.goto(target_url, wait_until="domcontentloaded", timeout=60000)

            deadline = time.monotonic() + 25
            while time.monotonic() < deadline:
                if toutiao_is_login_url(page.url):
                    raise RuntimeError("今日头条会话已失效，已跳转登录页；请重新执行 `sau toutiao login`")
                if collection == "draft" and captured["drafts"] is not None:
                    break
                if collection != "draft" and captured["feed"] is not None:
                    break
                await asyncio.sleep(0.5)

            items: list[dict[str, Any]] = []
            total_count = 0
            if collection == "draft":
                if captured["drafts"] is None:
                    raise TimeoutError("等待今日头条草稿箱列表接口超时（25s）")
                raw_drafts = (captured["drafts"].get("data") or {}).get("draft_list") or []
                total_count = len(raw_drafts)
                for dr in raw_drafts:
                    if not isinstance(dr, dict):
                        continue
                    items.append({
                        "group_id": str(dr.get("pgc_id") or dr.get("id") or ""),
                        "title": str(dr.get("title") or "").strip(),
                        "type": "草稿",
                        "status_label": "草稿",
                        "publish_at": _format_cst_ts(dr.get("update_time") or dr.get("create_time")),
                        "url": "",
                    })
            else:
                if captured["feed"] is None:
                    raise TimeoutError("等待今日头条作品管理列表接口超时（25s）")
                feed = captured["feed"]
                total_count = int(feed.get("total_number") or len(feed.get("data") or []))
                for raw in feed.get("data") or []:
                    summary = _summarize_toutiao_cell(raw)
                    if summary:
                        items.append(summary)
                        if not captured["account_name"]:
                            uname = (((raw.get("assembleCell") or {}).get("itemCell") or {}).get("userInfo") or {}).get("name")
                            if uname:
                                captured["account_name"] = uname

            matched = _filter_toutiao_items(
                items,
                content_type=content_type if collection != "draft" else "all",
                group_id=group_id,
                title=title,
            )

            await context.storage_state(path=str(resolved))
            return {
                "platform": "toutiao",
                "account_name": captured["account_name"],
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
