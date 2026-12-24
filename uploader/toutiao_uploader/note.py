# -*- coding: utf-8 -*-
"""今日头条（头条号 mp.toutiao.com）微头条多图短图文发布模块。

基于 2026 版头条号微头条发布页（/profile_v4/weitoutiao/publish）实机 DOM：
- 正文：主文档 `.ProseMirror[contenteditable="true"]`（无独立标题框，支持最多 2000 字，可附 #话题#）
- 图片：点击 `.weitoutiao-image-plugin button` 打开 `.mp-ic-img-drawer`，通过
  `.btn-upload-handle input[type="file"]` 上传 1–9 张图片并点「确定」
- 选项：「声明首发（头条首发，多平台严禁误勾）」与「作品声明」多选复选框
- 提交：支持 `--prepare-only`、`--draft`（点「存草稿」）与正式点击 `button.publish-content` 发布
"""
from __future__ import annotations

import asyncio
import json
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from patchright.async_api import Page, Playwright, async_playwright

from uploader.toutiao_uploader.article import (
    BODY_EDITOR_SELECTOR,
    IMG_DRAWER_SELECTOR,
    TOUTIAO_DECLARATION_LABELS,
    TOUTIAO_IMAGE_SUFFIXES,
    _dismiss_editor_popups,
    _extract_group_id,
    _set_byte_checkbox,
    parse_toutiao_declarations,
)
from uploader.toutiao_uploader.session import (
    _msg,
    build_toutiao_launch_kwargs,
    check_toutiao_account,
)
from utils.log import toutiao_logger

TOUTIAO_WEITOUTIAO_URL = "https://mp.toutiao.com/profile_v4/weitoutiao/publish"
TOUTIAO_NOTE_MAX_IMAGES = 18
TOUTIAO_NOTE_CONTENT_MAX = 2000
TOUTIAO_NOTE_MAX_TAGS = 10

WTT_IMG_BTN_SELECTOR = ".weitoutiao-image-plugin button"
WTT_PUBLISH_BTN_SELECTOR = "button.publish-content"
WTT_DRAFT_BTN_SELECTOR = "button.save-draft"


def compose_weitoutiao_body(title: str, note: str, tags: list[str]) -> str:
    """将可选首行钩子标题、正文与 #话题# 拼装为微头条正文。"""
    blocks: list[str] = []
    clean_title = (title or "").strip()
    clean_note = (note or "").strip()
    if clean_title:
        if not clean_note or not clean_note.startswith(clean_title):
            blocks.append(clean_title)
    if clean_note:
        blocks.append(clean_note)
    clean_tags = [str(t).strip().strip("#") for t in (tags or []) if str(t).strip().strip("#")]
    if clean_tags:
        blocks.append(" ".join(f"#{t}#" for t in clean_tags))
    return "\n\n".join(blocks).strip()


class ToutiaoNote:
    """今日头条微头条多图短图文发布器（1–9 张图片 + 短文案 + 话题 + 作品声明）。"""

    def __init__(
        self,
        images: list[str | Path],
        account_file: str | Path,
        *,
        title: str = "",
        note: str = "",
        tags: list[str] | None = None,
        declarations: str | list[str] | None = None,
        first_publish: bool = False,
        draft: bool = False,
        prepare_only: bool = False,
        headless: bool = False,
        debug: bool = False,
        upload_timeout: int = 60,
    ):
        self.images = [Path(p).expanduser().resolve() for p in images]
        self.account_file = Path(account_file).expanduser().resolve()
        self.title = (title or "").strip()
        self.note = (note or "").strip()
        self.tags = [str(t).strip().strip("#") for t in (tags or []) if str(t).strip().strip("#")]
        self.final_body = compose_weitoutiao_body(self.title, self.note, self.tags)
        self.declarations = parse_toutiao_declarations(declarations)
        self.first_publish = bool(first_publish)
        self.draft = bool(draft)
        self.prepare_only = bool(prepare_only)
        self.headless = bool(headless)
        self.debug = bool(debug)
        self.upload_timeout = int(upload_timeout)

    def validate_upload_args(self) -> None:
        if self.draft and self.prepare_only:
            raise ValueError("--draft 与 --prepare-only 不能同时指定")
        if not self.images:
            raise ValueError("今日头条微头条多图发布至少需要 1 张图片")
        if len(self.images) > TOUTIAO_NOTE_MAX_IMAGES:
            raise ValueError(f"今日头条微头条最多支持 {TOUTIAO_NOTE_MAX_IMAGES} 张图片，当前 {len(self.images)} 张")
        for img in self.images:
            if not img.is_file():
                raise FileNotFoundError(f"微头条图片不存在: {img}")
            if img.suffix.lower() not in TOUTIAO_IMAGE_SUFFIXES:
                raise ValueError(f"微头条图片格式不支持: {img.suffix}")
        if not self.final_body:
            raise ValueError("微头条正文不能为空")
        if len(self.final_body) > TOUTIAO_NOTE_CONTENT_MAX:
            raise ValueError(
                f"微头条正文+话题最多 {TOUTIAO_NOTE_CONTENT_MAX} 字，当前 {len(self.final_body)} 字"
            )
        if len(self.tags) > TOUTIAO_NOTE_MAX_TAGS:
            raise ValueError(f"微头条话题最多 {TOUTIAO_NOTE_MAX_TAGS} 个，当前 {len(self.tags)} 个")
        if self.upload_timeout <= 0:
            raise ValueError("--upload-timeout 必须大于 0")
        if not self.account_file.is_file():
            raise FileNotFoundError(f"今日头条 cookie 不存在，请先运行 `sau toutiao login`: {self.account_file}")

    async def _fill_body(self, page: Page) -> None:
        await page.context.grant_permissions(
            ["clipboard-read", "clipboard-write"],
            origin="https://mp.toutiao.com",
        )
        await page.evaluate(
            """async text => navigator.clipboard.write([
                new ClipboardItem({'text/plain': new Blob([text], {type: 'text/plain'})})
            ])""",
            self.final_body,
        )
        body = page.locator(BODY_EDITOR_SELECTOR).first
        await body.wait_for(state="visible", timeout=30000)
        await body.click()
        shortcut = "Meta" if sys.platform == "darwin" else "Control"
        await body.press(f"{shortcut}+A")
        await body.press("Backspace")
        await body.press(f"{shortcut}+V")
        await page.wait_for_timeout(1200)

        body_text = (await body.inner_text()).strip()
        first_line = next((ln.strip() for ln in self.final_body.splitlines() if ln.strip()), "")
        if first_line and first_line[:10] not in body_text:
            raise RuntimeError("微头条正文粘贴后首行内容未出现在编辑器中，停止提交")
        toutiao_logger.info(_msg("✍️", f"微头条正文已填写（约 {len(body_text)} 字）"))

    async def _clear_existing_images(self, page: Page) -> None:
        """若微头条编辑器自动恢复了旧草稿里的残留图片，上传前全部清零，避免叠图重传。"""
        items = page.locator(".img-box-item")
        existing = await items.count()
        if existing <= 0:
            return
        toutiao_logger.info(_msg("🧹", f"检测到微头条旧草稿残留 {existing} 张图片，先自动清空再重新上传"))
        for _ in range(existing + 5):
            if await items.count() <= 0:
                break
            first = items.first
            try:
                await first.hover(timeout=2000)
                rm = first.locator(".image-remove-btn").first
                if await rm.count():
                    await rm.click(force=True, timeout=2000)
                    await page.wait_for_timeout(300)
                    continue
            except Exception:
                pass
            break
        remaining = await items.count()
        if remaining > 0:
            raise RuntimeError(f"未能清空微头条旧草稿残留图片（剩余 {remaining} 张），已中止以防叠图")

    async def _upload_images(self, page: Page) -> None:
        await _dismiss_editor_popups(page)
        await self._clear_existing_images(page)
        img_btn = page.locator(WTT_IMG_BTN_SELECTOR).first
        if not await img_btn.count():
            img_btn = page.locator("button.syl-toolbar-button").filter(has_text="图片").first
        await img_btn.wait_for(state="visible", timeout=15000)
        await img_btn.click()

        drawer = page.locator(IMG_DRAWER_SELECTOR).first
        await drawer.wait_for(state="visible", timeout=15000)
        file_input = drawer.locator('.btn-upload-handle input[type="file"]').first
        if not await file_input.count():
            file_input = drawer.locator('input[type="file"]').first
        await file_input.wait_for(state="attached", timeout=10000)
        await file_input.set_input_files([str(p) for p in self.images])
        toutiao_logger.info(_msg("📤", f"正在批量上传微头条图片（共 {len(self.images)} 张）"))

        confirm_btn = drawer.locator("button.byte-btn-primary").filter(has_text=re.compile(r"^确定")).first
        deadline = time.monotonic() + max(self.upload_timeout, 15 * len(self.images))
        while time.monotonic() < deadline:
            if await confirm_btn.count():
                try:
                    if await confirm_btn.is_visible() and not await confirm_btn.is_disabled():
                        # 若抽屉中存在「上传中」进度条则继续等待全部上传完成
                        uploading = await drawer.locator('[class*="loading"], [class*="progress"]').evaluate_all(
                            "els => els.some(e => !!(e.offsetWidth || e.offsetHeight))"
                        )
                        if not uploading:
                            break
                except Exception:
                    pass
            await asyncio.sleep(0.5)

        if not await confirm_btn.count() or await confirm_btn.is_disabled():
            raise TimeoutError(f"微头条图片上传超时，确定按钮未就绪（共 {len(self.images)} 张）")

        await confirm_btn.click()
        hide_deadline = time.monotonic() + 20
        while time.monotonic() < hide_deadline:
            try:
                if not await drawer.is_visible():
                    break
            except Exception:
                break
            await asyncio.sleep(0.4)
        await page.wait_for_timeout(1200)

        # 确认主页面出现「共 N 张」计数或对应缩略图，避免漏传图片直接发出
        body_text = await page.inner_text("body")
        m = re.search(r"共\s*(\d+)\s*张", body_text)
        if m:
            actual_cnt = int(m.group(1))
            if actual_cnt != len(self.images):
                raise RuntimeError(f"微头条图片上传数量不一致：预期 {len(self.images)} 张，实际 {actual_cnt} 张")
            toutiao_logger.success(_msg("🖼️", f"微头条图片已上传确认（共 {actual_cnt} 张）"))
        else:
            toutiao_logger.success(_msg("🖼️", f"微头条图片抽屉已确认提交（预期 {len(self.images)} 张）"))

    async def _apply_options(self, page: Page) -> None:
        await _dismiss_editor_popups(page)
        if self.first_publish:
            ok_fp = await _set_byte_checkbox(page, "头条首发", True)
            if not ok_fp:
                raise RuntimeError("勾选「头条首发」失败（微头条声明首发要求正文不少于 100 字）")
            toutiao_logger.info(_msg("🧾", "已勾选「头条首发」"))
        else:
            await _set_byte_checkbox(page, "头条首发", False)
        for key, label_text in TOUTIAO_DECLARATION_LABELS.items():
            desired = key in self.declarations
            if desired:
                ok = await _set_byte_checkbox(page, label_text, True)
                if not ok:
                    raise RuntimeError(f"未找到头条作品声明复选框: {label_text}")
                toutiao_logger.info(_msg("🧾", f"已勾选作品声明「{label_text}」"))
            else:
                await _set_byte_checkbox(page, label_text, False)

    async def _submit_publish(self, page: Page, publish_responses: list[dict], timeout: int = 45) -> dict[str, Any]:
        await _dismiss_editor_popups(page)
        pub_btn = page.locator(WTT_PUBLISH_BTN_SELECTOR).first
        if not await pub_btn.count():
            pub_btn = page.locator("button.byte-btn-primary").filter(has_text=re.compile(r"^发布$")).first
        await pub_btn.scroll_into_view_if_needed()
        click_idx = len(publish_responses)
        await pub_btn.click()
        toutiao_logger.info(_msg("🚀", "已点击微头条「发布」，等待平台确认"))

        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            page_txt = ""
            try:
                page_txt = await page.inner_text("body")
            except Exception:
                pass
            if any(k in page_txt for k in ("短信验证", "手机验证", "安全验证", "请完成下列验证")):
                raise RuntimeError("今日头条微头条触发安全/短信验证，需人工处理；切勿自动重发，请先运行 `sau toutiao verify` 核实")

            # 若弹出二次确认窗，自动点击确定/继续发布
            confirm_modal = page.locator(".byte-modal:visible button.byte-btn-primary").filter(
                has_text=re.compile(r"^(确认发布|继续发布|确定|发布)$")
            ).first
            if await confirm_modal.count():
                try:
                    if await confirm_modal.is_visible() and not await confirm_modal.is_disabled():
                        await confirm_modal.click()
                        await page.wait_for_timeout(1000)
                except Exception:
                    pass

            for resp in publish_responses[click_idx:]:
                code = resp.get("code")
                if code == 0:
                    await page.wait_for_timeout(1500)
                    gid = resp.get("group_id") or ""
                    toutiao_logger.success(_msg("🥳", f"今日头条微头条发布成功 (group_id={gid or 'pending'})"))
                    return {"status": "published", "group_id": gid, "url": page.url}
                if code == 7050:
                    raise RuntimeError("今日头条微头条发布接口返回 code=7050；请使用 `--headed`（并配置 DISPLAY）重试")
                if code not in (None, 0) and resp.get("message"):
                    raise RuntimeError(f"今日头条微头条发布接口返回错误 (code={code}): {resp['message']}")

            url = page.url
            if "/manage/content" in url or "publish_success" in url or "/weitoutiao/publish" not in url:
                gid = _extract_group_id(publish_responses, url)
                toutiao_logger.success(_msg("🥳", f"今日头条微头条发布成功 (group_id={gid or 'pending'})"))
                return {"status": "published", "group_id": gid, "url": url}

            await asyncio.sleep(1.0)

        raise TimeoutError(
            f"等待今日头条微头条发布确认超时（{timeout}s，当前 URL: {page.url}）。"
            "请先执行 `sau toutiao verify --account <alias> --type weitoutiao` 核对，切勿盲目重发。"
        )

    async def upload(self, playwright: Playwright) -> dict[str, Any]:
        toutiao_logger.info(_msg("🧍", "先校验今日头条登录态、微头条图片与文案"))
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
                    k in url for k in ("publish", "thread", "weitoutiao", "content/create", "ugcpublish")
                ):
                    if "draft" in url.lower():
                        return
                    try:
                        data = await resp.json()
                    except Exception:
                        return
                    if isinstance(data, dict) and ("code" in data or "err_no" in data):
                        payload = data.get("data") if isinstance(data.get("data"), dict) else {}
                        gid = str(
                            payload.get("thread_id")
                            or payload.get("pgc_id")
                            or payload.get("group_id")
                            or payload.get("item_id")
                            or payload.get("id")
                            or ""
                        )
                        publish_responses.append({
                            "url": url,
                            "code": data.get("code", data.get("err_no")),
                            "message": data.get("message") or data.get("err_tips") or "",
                            "group_id": gid,
                        })

            page.on("response", _on_response)
            await page.goto(TOUTIAO_WEITOUTIAO_URL, wait_until="domcontentloaded", timeout=60000)
            await page.locator(BODY_EDITOR_SELECTOR).first.wait_for(state="visible", timeout=35000)
            await page.wait_for_timeout(1800)
            await _dismiss_editor_popups(page)
            toutiao_logger.info(_msg("🧭", "今日头条微头条发布页已加载完毕"))

            await self._fill_body(page)
            await self._upload_images(page)
            await self._apply_options(page)

            base_meta = {
                "type": "weitoutiao",
                "title": self.title,
                "body_length": len(self.final_body),
                "images": [str(p) for p in self.images],
                "images_count": len(self.images),
                "tags": self.tags,
                "declarations": [TOUTIAO_DECLARATION_LABELS[k] for k in self.declarations],
                "first_publish": self.first_publish,
            }

            if self.debug or self.prepare_only:
                shot_dir = self.account_file.parent / "toutiao_results"
                shot_dir.mkdir(exist_ok=True)
                shot_path = shot_dir / f"{datetime.now():%Y%m%d-%H%M%S}-weitoutiao.png"
                await page.screenshot(path=str(shot_path), full_page=True)
                base_meta["screenshot"] = str(shot_path)

            if self.prepare_only:
                toutiao_logger.success(_msg("🧪", "prepare-only 模式完成：微头条正文、图片与作品声明均已填好，未发布"))
                result = {"status": "prepared", "url": page.url, **base_meta}
            elif self.draft:
                draft_btn = page.locator(WTT_DRAFT_BTN_SELECTOR).first
                if await draft_btn.count():
                    await draft_btn.click()
                    await page.wait_for_timeout(2000)
                result = {"status": "draft_saved", "url": page.url, **base_meta}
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
