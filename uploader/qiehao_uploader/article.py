# -*- coding: utf-8 -*-
"""企鹅号（腾讯内容开放平台 om.qq.com）图文文章发布与只读后台核验。

基于 2026 版企鹅号图文编辑器实机 DOM：
- 发布页：`https://om.qq.com/main/creation/article`
- 标题：`<span contenteditable="true" class="omui-inputautogrowing__inner" placeholder="请输入标题（5-64个字）">`
- 正文：`.ProseMirror.ExEditor-basic[contenteditable="true"]`（支持 HTML/Markdown/TXT 剪贴板粘贴与段间插图）
- 插图按钮：`exeditor-toolbar-button[data-toolbar-item-of="imagePlugin"]`
- 封面：`#articlePublish-coverinfo button.omui-button--add`（单图，弹窗含「文内图片 / 本地上传 / 我的图片素材」）
- 分类：`#articlePublish-category_id`（`omui-suggestion` 下拉）
- 标签：`#articlePublish-tag`（最多 9 个，每个 ≤ 8 字）
- 自主声明：`button:has-text("添加内容自主声明")` → `.omui-dialog` 内 10 项官方单选
- 提交：支持 `--prepare-only`、`--draft`（点击「存草稿」）与正式「发布」
- 核验：只读请求/拦截 `/marticle/article/list` 与 `/maccountsetting/basicinfo/`
"""
from __future__ import annotations

import asyncio
import json
import re
import sys
import time
from pathlib import Path
from typing import Any
from uuid import uuid4

from patchright.async_api import Locator, Page, Playwright, async_playwright

from conf import LOCAL_CHROME_HEADLESS
from uploader.qiehao_uploader.session import (
    QIEHAO_ARTICLE_EDIT_URL,
    QIEHAO_CONTENT_URL,
    QIEHAO_HOME_URL,
    _msg,
    build_qiehao_launch_kwargs,
    check_qiehao_account,
    qiehao_is_login_url,
    read_qiehao_identity,
)
from utils.article_render import ARTICLE_THEMES, load_article
from utils.log import qiehao_logger

QIEHAO_TITLE_MIN = 5
QIEHAO_TITLE_MAX = 64
QIEHAO_MAX_TAGS = 9
QIEHAO_MAX_TAG_LEN = 8
QIEHAO_IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp", ".gif"}

QIEHAO_DECLARATION_LABELS = {
    "none": "无需标注",
    "ai": "该文章由AI生成",
    "ai-assist": "该文章由AI辅助创作",
    "personal": "个人观点，仅供参考",
    "fiction": "虚构演绎，仅供娱乐",
    "repost": "内容为转载",
    "ad": "内容包含营销广告信息",
    "medical": "健康医疗分享，仅供参考",
    "danger": "危险行为，请勿模仿",
    "verifiable": "事件时间地点可考证",
}

QIEHAO_SECURITY_KEYWORDS = (
    "安全验证",
    "滑块验证",
    "滑动拼图",
    "短信验证",
    "手机验证",
    "微信扫码验证",
    "身份验证",
)

TITLE_SELECTOR = (
    'span.omui-inputautogrowing__inner[data-placeholder*="请输入标题"], '
    'span.omui-inputautogrowing__inner[placeholder*="请输入标题"], '
    'span.omui-inputautogrowing__inner[contenteditable="true"]'
)
BODY_EDITOR_SELECTOR = '.ProseMirror.ExEditor-basic[contenteditable="true"]'
INLINE_IMG_BTN_SELECTOR = 'exeditor-toolbar-button[data-toolbar-item-of="imagePlugin"]'


def validate_qiehao_title(title: str) -> str:
    cleaned = (title or "").strip()
    if not (QIEHAO_TITLE_MIN <= len(cleaned) <= QIEHAO_TITLE_MAX):
        raise ValueError(
            f"企鹅号文章标题需为 {QIEHAO_TITLE_MIN}–{QIEHAO_TITLE_MAX} 字，当前为 {len(cleaned)} 字"
        )
    return cleaned


def normalize_qiehao_declaration(value: str | None) -> str | None:
    """将企鹅号自主声明别名或完整中文规范化；空值或 none 返回 None（保持默认无需标注）。"""
    if value is None:
        return None
    raw = str(value).strip()
    if not raw or raw.lower() == "none" or raw == "无需标注":
        return None
    lowered = raw.lower()
    if lowered in QIEHAO_DECLARATION_LABELS:
        return QIEHAO_DECLARATION_LABELS[lowered]
    if raw in QIEHAO_DECLARATION_LABELS.values():
        return raw
    allowed = ", ".join(f"{k}({v})" for k, v in QIEHAO_DECLARATION_LABELS.items())
    raise ValueError(f"不支持的企鹅号自主声明: {value!r}，可选: {allowed}")


def normalize_qiehao_tags(tags: str | list[str] | None) -> list[str]:
    if not tags:
        return []
    raw_list = tags.split(",") if isinstance(tags, str) else list(tags)
    result: list[str] = []
    for item in raw_list:
        cleaned = str(item).strip().lstrip("#").strip()
        if not cleaned:
            continue
        if len(cleaned) > QIEHAO_MAX_TAG_LEN:
            raise ValueError(
                f"企鹅号单个标签最多 {QIEHAO_MAX_TAG_LEN} 字，当前标签过长: {cleaned!r}（{len(cleaned)} 字）"
            )
        if cleaned not in result:
            result.append(cleaned)
        if len(result) >= QIEHAO_MAX_TAGS:
            break
    return result


def _prepare_body_html_and_markers(parts: list[str | Path]) -> tuple[str, list[tuple[str, Path]]]:
    html_chunks: list[str] = []
    insertions: list[tuple[str, Path]] = []
    for part in parts:
        if isinstance(part, Path):
            marker = f"SAU_QH_IMG_{uuid4().hex}"
            html_chunks.append(f"<p>{marker}</p>")
            insertions.append((marker, part))
        else:
            html_chunks.append(part)
    html = re.sub(r"<(\/?)(?:section|figure)(?=[\s>])", r"<\1div", "".join(html_chunks), flags=re.I)
    return html, insertions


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


def _normalize_qiehao_work_item(raw: dict) -> dict[str, Any]:
    article_id = str(raw.get("article_id") or raw.get("id") or "")
    title = str(raw.get("title") or "").strip()
    raw_type = str(raw.get("type") or "")
    # 实测：56 为视频，0/1/91 等为图文文章
    media_type = "video" if (raw_type == "56" or raw.get("vid") or raw.get("video")) else "article"

    raw_status = str(raw.get("status") if raw.get("status") is not None else "")
    status_map = {
        "1": "已发布",
        "0": "草稿/待发布",
        "2": "审核中",
        "3": "未通过",
        "4": "审核中",
        "5": "已发布",
    }
    status_text = str(raw.get("status_text") or status_map.get(raw_status, raw_status))

    cover_pics = raw.get("cover_pics") or []
    cover_url = str(cover_pics[0]) if cover_pics else str(raw.get("imgurl") or "")

    return {
        "article_id": article_id,
        "title": title,
        "media_type": media_type,
        "type_code": raw_type,
        "status": status_text,
        "status_code": raw_status,
        "pub_time": str(raw.get("pub_time") or raw.get("date") or raw.get("alt_time") or ""),
        "url": str(raw.get("url") or ""),
        "cover_url": cover_url,
        "read_count": raw.get("read"),
        "like_count": raw.get("like_count"),
        "comment_count": raw.get("commentnum"),
    }


def _filter_qiehao_works(
    items: list[dict[str, Any]],
    *,
    title_query: str | None = None,
    article_id: str | None = None,
    media_type: str | None = None,
) -> list[dict[str, Any]]:
    matched = list(items)
    if media_type and media_type != "all":
        matched = [item for item in matched if item.get("media_type") == media_type]
    if article_id:
        aid = str(article_id).strip()
        matched = [item for item in matched if item.get("article_id") == aid]
    if title_query:
        needle = str(title_query).strip().lower()
        matched = [item for item in matched if needle in (item.get("title") or "").lower()]
    return matched


class QiehaoArticle:
    """企鹅号图文文章发布器（HTML/Markdown/TXT、段间插图、单图封面、分类、标签、自主声明、草稿与发布）。"""

    def __init__(
        self,
        title: str,
        content_file: str | Path,
        account_file: str | Path,
        *,
        cover: str | Path | None = None,
        no_cover: bool = False,
        theme: str | None = None,
        category: str | None = None,
        tags: str | list[str] | None = None,
        declaration: str | None = None,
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
        self.category = (category or "").strip() or None
        self.tags = normalize_qiehao_tags(tags)
        self.declaration = normalize_qiehao_declaration(declaration)
        self.draft = bool(draft)
        self.prepare_only = bool(prepare_only)
        self.headless = bool(headless)
        self.debug = bool(debug)
        self.upload_timeout = int(upload_timeout)
        self.document = None
        self.effective_cover: Path | None = None

    def validate_upload_args(self) -> None:
        self.title = validate_qiehao_title(self.title)
        if self.draft and self.prepare_only:
            raise ValueError("--draft 与 --prepare-only 不能同时指定")
        if self.cover is not None and self.no_cover:
            raise ValueError("--cover 与 --no-cover 不能同时指定")
        if self.theme is not None and self.theme not in ARTICLE_THEMES:
            raise ValueError(f"--theme 必须为: {', '.join(ARTICLE_THEMES)}")
        if self.upload_timeout <= 0:
            raise ValueError("--upload-timeout 必须大于 0")
        if not self.account_file.is_file():
            raise FileNotFoundError(f"企鹅号 cookie 不存在，请先运行 `sau qiehao login`: {self.account_file}")
        if not self.content_file.is_file():
            raise FileNotFoundError(f"正文文件不存在: {self.content_file}")

        self.document = load_article(self.content_file, theme=self.theme)
        if not "".join(self.document.text).strip():
            raise ValueError("企鹅号文章正文不能为空")

        for img in self.document.images:
            if not img.is_file():
                raise FileNotFoundError(f"正文图片不存在: {img}")
            if img.suffix.lower() not in QIEHAO_IMAGE_SUFFIXES:
                raise ValueError(f"正文图片格式不支持: {img.suffix}")

        if self.no_cover:
            self.effective_cover = None
        elif self.cover is not None:
            if not self.cover.is_file():
                raise FileNotFoundError(f"封面图片不存在: {self.cover}")
            if self.cover.suffix.lower() not in QIEHAO_IMAGE_SUFFIXES:
                raise ValueError(f"封面图片格式不支持: {self.cover.suffix}")
            self.effective_cover = self.cover
        elif self.document.images:
            self.effective_cover = self.document.images[0]
        else:
            self.effective_cover = None

    async def _save_debug_screenshot(self, page: Page, tag: str) -> str:
        out_dir = self.account_file.parent / "qiehao_debug"
        out_dir.mkdir(parents=True, exist_ok=True)
        path = out_dir / f"{tag}_{time.strftime('%Y%m%d_%H%M%S')}.png"
        try:
            await page.screenshot(path=str(path), full_page=True)
        except Exception:
            pass
        return str(path)

    async def _fill_title(self, page: Page) -> None:
        title_box = page.locator(TITLE_SELECTOR).first
        await title_box.wait_for(state="visible", timeout=30000)
        await title_box.click()
        shortcut = "Meta" if sys.platform == "darwin" else "Control"
        await page.keyboard.press(f"{shortcut}+KeyA")
        await page.keyboard.press("Backspace")
        await page.keyboard.insert_text(self.title)
        await page.wait_for_timeout(400)
        actual = (await title_box.inner_text()).strip()
        if actual != self.title:
            raise RuntimeError(f"企鹅号标题写入不一致：期望 {self.title!r}，实际 {actual!r}")
        qiehao_logger.info(_msg("🏷️", f"标题已填写: {self.title}"))

    async def _get_open_dialog(self, page: Page, timeout_ms: int = 15000) -> Locator:
        """定位当前可见的企鹅号弹窗内容容器（避开隐藏的辅助 dialog wrapper）。"""
        deadline = time.monotonic() + (timeout_ms / 1000.0)
        while time.monotonic() < deadline:
            candidates = page.locator(".omui-dialog-wrapper.open .omui-dialog-content, .omui-dialog-content")
            count = await candidates.count()
            for idx in range(count - 1, -1, -1):
                cand = candidates.nth(idx)
                try:
                    if await cand.is_visible():
                        box = await cand.bounding_box()
                        if box and box["width"] > 100 and box["height"] > 80:
                            return cand
                except Exception:
                    continue
            await asyncio.sleep(0.3)
        raise TimeoutError("等待企鹅号弹窗 (.omui-dialog-content) 展开超时")

    async def _has_open_dialog(self, page: Page) -> bool:
        candidates = page.locator(".omui-dialog-wrapper.open .omui-dialog-content, .omui-dialog-content")
        count = await candidates.count()
        for idx in range(count - 1, -1, -1):
            cand = candidates.nth(idx)
            try:
                if await cand.is_visible():
                    box = await cand.bounding_box()
                    if box and box["width"] > 100 and box["height"] > 80:
                        return True
            except Exception:
                continue
        return False

    async def _upload_image_in_dialog(self, page: Page, image_path: Path, label: str) -> None:
        """在企鹅号统一图片弹窗中切到「本地上传」上传图片并点确认。"""
        dialog = await self._get_open_dialog(page, timeout_ms=15000)

        local_tab = dialog.get_by_text("本地上传", exact=True).first
        if await local_tab.count() and await local_tab.is_visible():
            await local_tab.click()
            await page.wait_for_timeout(600)

        file_input = dialog.locator('.omui-upload-image-trigger input[type="file"], input[type="file"]').first
        if not await file_input.count():
            upload_trigger = dialog.locator(
                '.omui-upload-image-trigger, button:has-text("上传"), button:has-text("选择图片"), [class*="upload"]'
            ).first
            if await upload_trigger.count() and await upload_trigger.is_visible():
                async with page.expect_file_chooser(timeout=10000) as fc_info:
                    await upload_trigger.click()
                fc = await fc_info.value
                await fc.set_files(str(image_path))
            else:
                file_input = page.locator('input[type="file"]').last
                await file_input.wait_for(state="attached", timeout=10000)
                await file_input.set_input_files(str(image_path))
        else:
            await file_input.set_input_files(str(image_path))

        qiehao_logger.info(_msg("📤", f"正在上传{label}: {image_path.name}"))

        # 有的弹窗（如正文插图）上传完成后自动关闭插入，有的（如封面）会启用「确认/下一步」按钮
        deadline = time.monotonic() + self.upload_timeout
        clicked_confirm = False
        while time.monotonic() < deadline:
            if not await self._has_open_dialog(page):
                return
            confirm_btn = dialog.locator("button.omui-button--primary").filter(
                has_text=re.compile(r"确认|确定|下一步|插入|完成|保存")
            ).first
            if await confirm_btn.count():
                try:
                    cls = (await confirm_btn.get_attribute("class")) or ""
                    if await confirm_btn.is_visible() and not await confirm_btn.is_disabled() and "is--disabled" not in cls:
                        await confirm_btn.click()
                        clicked_confirm = True
                        await page.wait_for_timeout(1000)
                        break
                except Exception:
                    pass
            await asyncio.sleep(0.5)

        if not clicked_confirm and await self._has_open_dialog(page):
            raise TimeoutError(f"企鹅号{label}上传超时，弹窗未自动关闭且确认按钮未就绪: {image_path.name}")

        # 兼容两步裁剪确认（第一步「下一步」，第二步「确认」/「完成」）
        for _ in range(3):
            if not await self._has_open_dialog(page):
                break
            open_dlg = await self._get_open_dialog(page, timeout_ms=3000)
            next_btn = open_dlg.locator("button.omui-button--primary").filter(
                has_text=re.compile(r"确认|确定|完成|保存")
            ).first
            if await next_btn.count() and await next_btn.is_visible():
                cls2 = (await next_btn.get_attribute("class")) or ""
                if not await next_btn.is_disabled() and "is--disabled" not in cls2:
                    await next_btn.click()
                    await page.wait_for_timeout(1000)
                    continue
            break

        hide_deadline = time.monotonic() + 15
        while time.monotonic() < hide_deadline:
            if not await self._has_open_dialog(page):
                break
            await asyncio.sleep(0.4)

    async def _fill_body(self, page: Page) -> None:
        assert self.document is not None
        html, insertions = _prepare_body_html_and_markers(self.document.parts)

        await page.context.grant_permissions(["clipboard-read", "clipboard-write"], origin="https://om.qq.com")
        body = page.locator(BODY_EDITOR_SELECTOR).first
        await body.wait_for(state="visible", timeout=30000)
        await body.click()

        shortcut = "Meta" if sys.platform == "darwin" else "Control"
        await page.keyboard.press(f"{shortcut}+KeyA")
        await page.keyboard.press("Backspace")
        await page.evaluate(
            """async html => {
                await navigator.clipboard.write([
                    new ClipboardItem({ 'text/html': new Blob([html], { type: 'text/html' }) })
                ]);
            }""",
            html,
        )
        await page.keyboard.press(f"{shortcut}+KeyV")
        await page.wait_for_timeout(2000)

        body_text = (await body.inner_text()).strip()
        if not body_text:
            raise RuntimeError("企鹅号正文粘贴后内容为空")
        qiehao_logger.info(_msg("✍️", f"正文已粘贴（约 {len(body_text)} 字），待插入图片 {len(insertions)} 张"))

        for idx, (marker, img_path) in enumerate(insertions, start=1):
            before_imgs = await body.locator("img").count()
            await _select_marker_in_body(body, marker)
            await page.keyboard.press("Backspace")
            await page.wait_for_timeout(300)

            img_btn = page.locator(INLINE_IMG_BTN_SELECTOR).first
            await img_btn.wait_for(state="visible", timeout=10000)
            # 先尝试正常点击；若工具栏按钮因焦点/粘性定位未触发弹窗，则聚焦编辑区后再触发其内部节点
            for click_try in range(3):
                if click_try == 0:
                    await img_btn.click(timeout=8000)
                elif click_try == 1:
                    await body.focus()
                    await img_btn.locator("div, button, svg").first.click(force=True, timeout=5000)
                else:
                    await img_btn.evaluate("el => el.click()")
                await page.wait_for_timeout(1200)
                if await self._has_open_dialog(page):
                    break
            await self._upload_image_in_dialog(page, img_path, f"正文图 {idx}/{len(insertions)}")

            deadline = time.monotonic() + self.upload_timeout
            while time.monotonic() < deadline:
                if await body.locator("img").count() > before_imgs:
                    break
                await asyncio.sleep(0.5)
            if await body.locator("img").count() <= before_imgs:
                raise TimeoutError(f"企鹅号正文第 {idx} 张图片未成功插入: {img_path.name}")
            qiehao_logger.success(_msg("🖼️", f"正文图 {idx}/{len(insertions)} 已插入: {img_path.name}"))
            await page.wait_for_timeout(800)

    async def _upload_cover(self, page: Page) -> None:
        if not self.effective_cover:
            return
        cover_section = page.locator("#articlePublish-coverinfo").first
        await cover_section.evaluate("el => el.scrollIntoView({block: 'center'})")
        await page.wait_for_timeout(400)

        # 确保选中「单图」
        single_radio = cover_section.locator("label.omui-radio").filter(has_text="单图").first
        if await single_radio.count():
            await single_radio.click()
            await page.wait_for_timeout(300)

        existing_img = cover_section.locator("img").first
        has_existing = bool(await existing_img.count())
        same_as_first_inline = bool(
            self.document
            and self.document.images
            and self.effective_cover.resolve() == self.document.images[0].resolve()
        )
        if has_existing and same_as_first_inline:
            qiehao_logger.success(_msg("🖼️", f"封面已由正文首图自动填充，无需重复上传: {self.effective_cover.name}"))
            return

        add_btn = cover_section.locator("button.omui-button--add").first
        if await add_btn.count() and await add_btn.is_visible():
            await add_btn.click()
        elif has_existing:
            replace_btn = cover_section.get_by_text("更换", exact=True).first
            if await replace_btn.count():
                await replace_btn.click(force=True)
            else:
                await existing_img.click(force=True)
        else:
            await add_btn.wait_for(state="visible", timeout=10000)
            await add_btn.click()

        await self._upload_image_in_dialog(page, self.effective_cover, "单图封面")

        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            if await cover_section.locator("img").count() > 0:
                break
            await asyncio.sleep(0.4)
        qiehao_logger.success(_msg("🖼️", f"封面已设置: {self.effective_cover.name}"))

    async def _apply_category(self, page: Page) -> None:
        if not self.category:
            return
        cat_group = page.locator("#articlePublish-category_id").first
        await cat_group.evaluate("el => el.scrollIntoView({block: 'center'})")
        await page.wait_for_timeout(300)

        control = cat_group.locator(".omui-suggestion__control").first
        await control.click(timeout=8000)
        await page.wait_for_timeout(400)

        inp = cat_group.locator("input.omui-suggestion__value").first
        await inp.fill(self.category)
        await page.wait_for_timeout(600)

        option = cat_group.locator(".omui-suggestion__option").filter(
            has_text=re.compile(rf"^{re.escape(self.category)}$")
        ).first
        if not await option.count():
            option = cat_group.locator(".omui-suggestion__option").filter(has_text=self.category).first
        if not await option.count():
            raise RuntimeError(f"企鹅号分类下拉框中未找到分类: {self.category}")
        await option.click(timeout=8000)
        await page.wait_for_timeout(400)
        qiehao_logger.info(_msg("📂", f"已设置分类: {self.category}"))

    async def _apply_tags(self, page: Page) -> None:
        if not self.tags:
            return
        tag_group = page.locator("#articlePublish-tag").first
        await tag_group.evaluate("el => el.scrollIntoView({block: 'center'})")
        await page.wait_for_timeout(300)

        # 若自动草稿恢复了旧标签，先逐个清理已有标签芯片，避免叠加重复
        for _ in range(12):
            close_icon = tag_group.locator(".omui-suggestion__control [class*='close'], .omui-suggestion__control svg").first
            if not await close_icon.count() or not await close_icon.is_visible():
                break
            try:
                await close_icon.click(force=True, timeout=2000)
                await page.wait_for_timeout(150)
            except Exception:
                break

        control = tag_group.locator(".omui-suggestion__control").first
        await control.click(timeout=8000)
        await page.wait_for_timeout(300)

        inp = tag_group.locator("input.omui-suggestion__value").first
        for tag in self.tags:
            await inp.focus()
            await inp.fill(tag)
            await page.keyboard.press("Enter")
            await page.wait_for_timeout(300)
        qiehao_logger.info(_msg("🏷️", f"已添加标签: {', '.join(self.tags)}"))

    async def _apply_declaration(self, page: Page) -> None:
        if not self.declaration:
            return
        # 若自动草稿已恢复相同的「作者声明：xxx」，直接复用，无需重复点击
        existing_exact = page.locator(f'text="作者声明：{self.declaration}"').first
        if await existing_exact.count() and await existing_exact.is_visible():
            qiehao_logger.success(_msg("🏷️", f"自主声明已就绪（复用已填值）: {self.declaration}"))
            return

        # 若已恢复了其他声明，先点关闭按钮使「添加内容自主声明」按钮重新显示
        decl_btn = page.locator('button:has-text("添加内容自主声明")').first
        if not await decl_btn.count():
            existing_any = page.locator('text=/^作者声明：/').first
            if await existing_any.count():
                close_icon = existing_any.locator('xpath=ancestor::*[1]//*[contains(@class,"close") or self::svg]').last
                if await close_icon.count():
                    await close_icon.click(force=True, timeout=5000)
                    await page.wait_for_timeout(400)

        await decl_btn.wait_for(state="visible", timeout=10000)
        await decl_btn.evaluate("el => el.scrollIntoView({block: 'center'})")
        await page.wait_for_timeout(300)
        await decl_btn.click(timeout=8000)

        dialog = page.locator(".omui-dialog-content").filter(has_text="发布内容自主声明").first
        await dialog.wait_for(state="visible", timeout=10000)

        radio_label = dialog.get_by_text(self.declaration, exact=True).first
        await radio_label.wait_for(state="visible", timeout=8000)
        # omui-radio 将透明 <input type="radio" class="omui-radio__input"> 覆盖在文字上方，直接强制点击即可精准选中
        radio_input = radio_label.locator('xpath=ancestor::*[contains(@class,"omui-radio")][1]//input[@type="radio"]').first
        if await radio_input.count():
            await radio_input.click(force=True, timeout=8000)
        else:
            await radio_label.click(force=True, timeout=8000)
        await page.wait_for_timeout(400)

        confirm_btn = dialog.locator("button.omui-button--primary").filter(has_text=re.compile(r"^确认$")).first
        await confirm_btn.click(timeout=8000)
        await page.wait_for_timeout(600)
        qiehao_logger.success(_msg("🏷️", f"已设置自主声明: {self.declaration}"))

    async def _save_draft(self, page: Page) -> dict[str, Any]:
        draft_responses: list[dict] = []

        async def _on_resp(resp):
            if "om.qq.com" in resp.url and resp.request.method == "POST" and any(
                k in resp.url.lower() for k in ("draft", "save", "article")
            ):
                try:
                    data = await resp.json()
                    draft_responses.append({"url": resp.url.split("?")[0], "data": data})
                except Exception:
                    pass

        page.on("response", _on_resp)
        try:
            draft_btn = page.locator("button.omui-button--background-grey").filter(has_text=re.compile(r"^存草稿$")).first
            await draft_btn.click(timeout=10000)
            deadline = time.monotonic() + 20
            while time.monotonic() < deadline:
                for item in draft_responses:
                    d = item["data"]
                    resp_obj = d.get("response") if isinstance(d, dict) else None
                    code = resp_obj.get("code") if isinstance(resp_obj, dict) else (d.get("code") if isinstance(d, dict) else None)
                    if str(code) == "0":
                        payload = d.get("data") if isinstance(d.get("data"), dict) else {}
                        aid = str(payload.get("article_id") or payload.get("id") or "")
                        qiehao_logger.success(_msg("💾", f"企鹅号草稿已保存 (article_id={aid or 'ok'})"))
                        return {"status": "draft_saved", "article_id": aid, "api_url": item["url"]}
                await asyncio.sleep(0.5)
            raise TimeoutError("点击「存草稿」后未在 20 秒内收到保存成功确认")
        finally:
            try:
                page.remove_listener("response", _on_resp)
            except Exception:
                pass

    async def _submit_publish(self, page: Page) -> dict[str, Any]:
        publish_responses: list[dict] = []

        async def _on_resp(resp):
            if "om.qq.com" not in resp.url or resp.request.method != "POST":
                return
            lower = resp.url.lower()
            if any(skip in lower for skip in ("gettoggle", "reddot", "newbie", "editorcache", "diagnose", "check")):
                return
            if any(k in lower for k in ("publish", "submit", "article", "create", "save")):
                try:
                    data = await resp.json()
                    publish_responses.append({"url": resp.url.split("?")[0], "data": data})
                except Exception:
                    pass

        page.on("response", _on_resp)
        try:
            pub_btn = page.locator("button.omui-button--primary").filter(has_text=re.compile(r"^发布$")).first
            await pub_btn.wait_for(state="visible", timeout=10000)
            await pub_btn.click(timeout=10000)
            qiehao_logger.info(_msg("🚀", "已点击企鹅号「发布」按钮，等待提交确认"))

            ai_material_submitted = False
            confirm_clicked = False
            publish_reclicked = False
            deadline = time.monotonic() + 45
            while time.monotonic() < deadline:
                # 1) 2026 企鹅号新规：点击「发布」时若含图片素材，会弹出「AI生成声明」弹窗要求点「提交」
                if not ai_material_submitted:
                    ai_dlg = page.locator(".omui-dialog-content").filter(has_text="AI生成声明").first
                    if await ai_dlg.count() and await ai_dlg.is_visible():
                        submit_btn = ai_dlg.locator("button.omui-button--primary").filter(
                            has_text=re.compile(r"提交|确认|确定")
                        ).first
                        if await submit_btn.count() and await submit_btn.is_visible() and not await submit_btn.is_disabled():
                            await submit_btn.click()
                            ai_material_submitted = True
                            qiehao_logger.info(_msg("✅", "已提交企鹅号「AI生成声明」素材确认弹窗"))
                            await page.wait_for_timeout(2000)
                            # 若提交素材声明后弹窗关闭但未自动触发发布，则补点一次「发布」
                            if not publish_responses and not any(
                                k in page.url for k in ("/management/articleManage", "publishSuccess", "/success")
                            ):
                                if await pub_btn.is_visible() and not await pub_btn.is_disabled() and not publish_reclicked:
                                    await pub_btn.click(timeout=10000)
                                    publish_reclicked = True
                                    qiehao_logger.info(_msg("🚀", "素材声明已确认，再次点击「发布」提交文章"))
                            continue

                # 2) 若弹出其他二次确认弹窗（如诊断提醒/确认发布）
                if not confirm_clicked:
                    if await self._has_open_dialog(page):
                        dialog = await self._get_open_dialog(page, timeout_ms=3000)
                        confirm_btn = dialog.locator("button.omui-button--primary").filter(
                            has_text=re.compile(r"确认发布|继续发布|确定发布|提交|确认|确定")
                        ).first
                        if await confirm_btn.count() and await confirm_btn.is_visible() and not await confirm_btn.is_disabled():
                            await confirm_btn.click()
                            confirm_clicked = True
                            qiehao_logger.info(_msg("✅", "已点击企鹅号发布二次确认按钮"))

                # 检测安全验证拦截
                try:
                    body_txt = await page.inner_text("body")
                    for kw in QIEHAO_SECURITY_KEYWORDS:
                        if kw in body_txt:
                            dbg = await self._save_debug_screenshot(page, "publish_security_blocked")
                            raise RuntimeError(
                                f"企鹅号触发安全验证拦截（{kw}），请人工处理；切勿自动重发，请先运行 `sau qiehao verify` 核实（截图: {dbg}）"
                            )
                except RuntimeError:
                    raise
                except Exception:
                    pass

                # 检查发布接口响应
                for item in publish_responses:
                    d = item["data"]
                    if not isinstance(d, dict):
                        continue
                    resp_obj = d.get("response") if isinstance(d.get("response"), dict) else {}
                    code = resp_obj.get("code", d.get("code"))
                    msg = resp_obj.get("msg") or d.get("msg") or ""
                    if code is not None and str(code) != "0":
                        dbg = await self._save_debug_screenshot(page, "publish_api_error")
                        raise RuntimeError(
                            f"企鹅号发布接口返回错误（{item['url']}）: code={code}, msg={msg}（截图: {dbg}）"
                        )
                    if str(code) == "0" and any(k in item["url"].lower() for k in ("publish", "submit")):
                        payload = d.get("data") if isinstance(d.get("data"), dict) else {}
                        aid = str(payload.get("article_id") or payload.get("id") or "")
                        await page.wait_for_timeout(1500)
                        qiehao_logger.success(_msg("🥳", f"企鹅号文章发布成功 (article_id={aid or 'pending'})"))
                        return {
                            "status": "published",
                            "article_id": aid,
                            "api_url": item["url"],
                            "url": page.url,
                        }

                # 检查跳转到内容管理页或发布成功页
                if any(k in page.url for k in ("/management/articleManage", "publishSuccess", "/success")):
                    aid = ""
                    for item in reversed(publish_responses):
                        payload = item["data"].get("data") if isinstance(item["data"], dict) else None
                        if isinstance(payload, dict):
                            aid = str(payload.get("article_id") or payload.get("id") or "")
                            if aid:
                                break
                    qiehao_logger.success(_msg("🥳", f"企鹅号文章发布成功，已跳转: {page.url}"))
                    return {"status": "published", "article_id": aid, "url": page.url}

                await asyncio.sleep(1.0)

            dbg = await self._save_debug_screenshot(page, "publish_timeout")
            raise TimeoutError(
                f"企鹅号发布在 45 秒内未收到成功确认（当前 URL: {page.url}，截图: {dbg}）。"
                "请先执行 `sau qiehao verify --account <name>` 核实内容管理，切勿盲目重发。"
            )
        finally:
            try:
                page.remove_listener("response", _on_resp)
            except Exception:
                pass

    async def upload(self, playwright: Playwright) -> dict[str, Any]:
        qiehao_logger.info(_msg("🧍", "先校验企鹅号文章原稿、封面与声明参数"))
        self.validate_upload_args()

        browser = await playwright.chromium.launch(**build_qiehao_launch_kwargs(headless=self.headless))
        context = await browser.new_context(
            storage_state=str(self.account_file),
            viewport={"width": 1440, "height": 1100},
        )
        logged_in = False
        try:
            page = await context.new_page()
            # 单次会话内先访问 /main 校验并刷新 omtoken，再跳转编辑页，避免多浏览器并发导致 token 失效
            await page.goto(QIEHAO_HOME_URL, wait_until="domcontentloaded", timeout=60000)
            await page.wait_for_timeout(3500)
            if qiehao_is_login_url(page.url) or (
                await page.locator("text=选择登录方式").count() and await page.locator("text=微信登录").count()
            ):
                raise RuntimeError(f"企鹅号 cookie 已失效，请先重新登录: {self.account_file}")
            logged_in = True
            await context.storage_state(path=str(self.account_file))

            await page.goto(QIEHAO_ARTICLE_EDIT_URL, wait_until="domcontentloaded", timeout=60000)
            await page.locator(TITLE_SELECTOR).first.wait_for(state="visible", timeout=35000)
            await page.wait_for_timeout(1500)
            qiehao_logger.info(_msg("🧭", "企鹅号图文编辑器已加载完毕"))

            await self._fill_title(page)
            await self._fill_body(page)
            await self._upload_cover(page)
            await self._apply_category(page)
            await self._apply_tags(page)
            await self._apply_declaration(page)

            base_meta = {
                "title": self.title,
                "cover": str(self.effective_cover) if self.effective_cover else None,
                "inline_images": len(self.document.images) if self.document else 0,
                "category": self.category,
                "tags": self.tags,
                "declaration": self.declaration or "无需标注",
            }

            if self.prepare_only:
                shot = await self._save_debug_screenshot(page, "prepared") if self.debug else None
                qiehao_logger.success(_msg("🧪", "prepare-only 模式完成：标题、正文、图片、封面、分类、标签与自主声明均已填好，未发布"))
                result = {"status": "prepared", "url": page.url, "screenshot": shot, **base_meta}
            elif self.draft:
                draft_res = await self._save_draft(page)
                result = {**draft_res, **base_meta}
            else:
                pub_res = await self._submit_publish(page)
                result = {**pub_res, **base_meta}

            # 每次成功进入后台都落盘最新 omtoken/csrfToken，避免企鹅号服务端轮转导致旧 cookie 失效
            await context.storage_state(path=str(self.account_file))
            return result
        except Exception:
            if self.debug:
                shot = await self._save_debug_screenshot(page, "error")
                qiehao_logger.warning(_msg("📸", f"出错现场截图已保存: {shot}"))
            raise
        finally:
            if logged_in:
                try:
                    await context.storage_state(path=str(self.account_file))
                except Exception:
                    pass
            await context.close()
            await browser.close()

    async def main(self) -> dict[str, Any]:
        async with async_playwright() as playwright:
            return await self.upload(playwright)


async def verify_qiehao_works(
    account_file: str | Path,
    *,
    title_query: str | None = None,
    article_id: str | None = None,
    media_type: str = "all",
    limit: int = 20,
    headless: bool = True,
) -> dict[str, Any]:
    """只读访问企鹅号内容管理接口核验已发布/审核中/草稿作品。"""
    account_path = Path(account_file).expanduser().resolve()
    if not account_path.is_file():
        return {
            "ok": False,
            "reason": "cookie_missing",
            "message": f"企鹅号 cookie 不存在: {account_path}",
        }

    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(**build_qiehao_launch_kwargs(headless=headless))
        context = await browser.new_context(
            storage_state=str(account_path),
            viewport={"width": 1440, "height": 1000},
        )
        try:
            page = await context.new_page()
            captured_articles: list[dict] = []

            async def _on_resp(resp):
                if "om.qq.com/marticle/article/list" in resp.url:
                    try:
                        payload = await resp.json()
                        arts = ((payload.get("data") or {}).get("articles")) or []
                        if isinstance(arts, list):
                            captured_articles.extend(arts)
                    except Exception:
                        pass

            page.on("response", _on_resp)
            await page.goto(QIEHAO_CONTENT_URL, wait_until="domcontentloaded", timeout=60000)

            deadline = time.monotonic() + 20
            while time.monotonic() < deadline:
                if qiehao_is_login_url(page.url):
                    return {
                        "ok": False,
                        "reason": "not_logged_in",
                        "message": "企鹅号登录态已失效，已跳转登录页",
                        "url": page.url,
                    }
                if captured_articles:
                    break
                await asyncio.sleep(0.5)

            identity = await read_qiehao_identity(page, timeout_s=5.0)
            try:
                await context.storage_state(path=str(account_path))
            except Exception:
                pass
            if not captured_articles:
                # 兜底主动请求同源列表接口（兼容空列表或首次未捕获）
                resp = await context.request.get(
                    "https://om.qq.com/marticle/article/list",
                    params={
                        "index": 1,
                        "num": max(20, int(limit)),
                        "category": "",
                        "ftype": "",
                        "search": "",
                        "source": "",
                        "startDate": "",
                        "endDate": "",
                        "readChannel": "all",
                        "dstChannel": "",
                        "isPartDst": 0,
                        "ignoreTotal": 1,
                        "relogin": 1,
                    },
                    timeout=15000,
                )
                if resp.ok:
                    payload = await resp.json()
                    if str(((payload.get("response") or {}).get("code"))) == "0":
                        captured_articles = ((payload.get("data") or {}).get("articles")) or []

            # 去重保持顺序
            seen: set[str] = set()
            unique_raw: list[dict] = []
            for item in captured_articles:
                aid = str(item.get("article_id") or "")
                if aid and aid in seen:
                    continue
                if aid:
                    seen.add(aid)
                unique_raw.append(item)

            normalized = [_normalize_qiehao_work_item(x) for x in unique_raw]
            matched = _filter_qiehao_works(
                normalized,
                title_query=title_query,
                article_id=article_id,
                media_type=media_type,
            )
            return {
                "ok": True,
                "account_name": identity.get("nickname", ""),
                "media_id": identity.get("media_id", ""),
                "fetched_count": len(normalized),
                "matched_count": len(matched),
                "items": matched[: max(1, int(limit))],
            }
        finally:
            await context.close()
            await browser.close()
