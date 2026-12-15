"""微信公众号贴图（图片/文字 · 小绿书，createType=8）发布模块。

支持上传 1–20 张图片（推荐 3:4 竖图）、填写最多 20 字标题与最多 1000 字描述/话题、
自动配置创作来源与群发通知开关（默认支持 --no-broadcast 不群发）；末步管理员微信
扫码验证由账号管理员本人完成，程序在二维码处暂停等待，超时绝不自动重试。
"""
from __future__ import annotations

import asyncio
import json
import re
import time
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from patchright.async_api import Page, async_playwright, expect

from uploader.wechat_uploader.article import (
    ONBOARDING_DISMISS_SELECTORS,
    WechatArticle,
    is_wechat_edit_url,
)
from uploader.wechat_uploader.constants import (
    WECHAT_ARTICLE_PATH,
    WECHAT_CREATION_SOURCE_LABELS,
    WECHAT_CREATION_SOURCES,
    WECHAT_IMAGE_SUFFIXES,
    WECHAT_NOTE_CONTENT_MAX,
    WECHAT_NOTE_MAX_IMAGES,
    WECHAT_NOTE_MAX_TAGS,
    WECHAT_NOTE_TITLE_MAX,
    WECHAT_TIMEZONE,
)
from uploader.wechat_uploader.session import (
    browser_launch_kwargs,
    load_wechat_identity,
    read_wechat_identity,
    read_wechat_token,
)

NOTE_TITLE_EDITOR = '#js_title_main .ProseMirror[contenteditable="true"], .title-editor__input .ProseMirror[contenteditable="true"]'
NOTE_BODY_EDITOR = '#guide_words_main .ProseMirror[contenteditable="true"]'
NOTE_FILE_INPUT = '#js_content_top input[type="file"]'
NOTE_THUMB_ITEMS = '#js_content_top .image-selector__bottom-list-item'


def build_note_url(token: str) -> str:
    """用当前会话 token 构造新建微信公众号「贴图（createType=8）」编辑地址。"""
    return (
        f"https://mp.weixin.qq.com{WECHAT_ARTICLE_PATH}"
        f"?t=media/appmsg_edit_v2&action=edit&isNew=1&type=77"
        f"&createType=8&token={token}&lang=zh_CN"
    )


def compose_note_body(note: str, tags: list[str]) -> str:
    """将纯文本描述与话题标签拼装为最终贴图正文（话题以 #标签 形式附在文末）。"""
    clean_body = (note or "").strip()
    clean_tags = [str(t).strip().lstrip("#") for t in (tags or []) if str(t).strip().lstrip("#")]
    if not clean_tags:
        return clean_body
    tags_line = " ".join(f"#{t}" for t in clean_tags)
    if not clean_body:
        return tags_line
    return f"{clean_body}\n\n{tags_line}"


class WechatNote:
    """微信公众号贴图发布：多图上传、短标题、描述与话题、声明与管理员扫码确认。"""

    def __init__(
        self,
        images: list[str | Path],
        title: str,
        account_file: str | Path,
        note: str = "",
        tags: list[str] | None = None,
        creation_source: str = "none",
        broadcast: bool = True,
        prepare_only: bool = False,
        headless: bool = False,
        debug: bool = False,
        qr_timeout: int = 600,
    ):
        self.images = [Path(p).expanduser().resolve() for p in images]
        self.title = (title or "").strip()
        self.account_file = Path(account_file).resolve()
        self.note = (note or "").strip()
        self.tags = [str(t).strip().lstrip("#") for t in (tags or []) if str(t).strip().lstrip("#")]
        self.creation_source = creation_source
        self.broadcast = broadcast
        self.prepare_only = prepare_only
        self.headless = headless
        self.debug = debug
        self.qr_timeout = qr_timeout
        self.final_body = compose_note_body(self.note, self.tags)

    def validate_upload_args(self) -> None:
        """启动浏览器前校验图片、标题、正文+话题字数、声明与账号会话。"""
        if not self.images:
            raise ValueError("微信公众号贴图至少需要 1 张图片")
        if len(self.images) > WECHAT_NOTE_MAX_IMAGES:
            raise ValueError(f"微信公众号贴图最多支持 {WECHAT_NOTE_MAX_IMAGES} 张图片，当前提供了 {len(self.images)} 张")
        for img in self.images:
            if not img.is_file():
                raise FileNotFoundError(f"贴图图片不存在: {img}")
            if img.suffix.lower() not in WECHAT_IMAGE_SUFFIXES:
                raise ValueError(f"贴图图片格式不支持: {img.suffix}")
        if not self.title or len(self.title) > WECHAT_NOTE_TITLE_MAX:
            raise ValueError(f"微信公众号贴图标题需为 1–{WECHAT_NOTE_TITLE_MAX} 字，当前 {len(self.title)} 字")
        if len(self.tags) > WECHAT_NOTE_MAX_TAGS:
            raise ValueError(f"微信公众号贴图话题最多 {WECHAT_NOTE_MAX_TAGS} 个，当前 {len(self.tags)} 个")
        if len(self.final_body) > WECHAT_NOTE_CONTENT_MAX:
            raise ValueError(
                f"微信公众号贴图正文+话题最多 {WECHAT_NOTE_CONTENT_MAX} 字，当前 {len(self.final_body)} 字"
            )
        if self.creation_source not in WECHAT_CREATION_SOURCES:
            raise ValueError(f"创作来源声明必须为: {', '.join(WECHAT_CREATION_SOURCES)}")
        if self.qr_timeout <= 0:
            raise ValueError("扫码验证期限必须大于 0 秒")
        if not self.account_file.is_file():
            raise FileNotFoundError("请先执行 sau wechat login 保存账号")
        self.identity = load_wechat_identity(self.account_file)

    async def dismiss_editor_popups(self, page: Page) -> None:
        for _ in range(6):
            closed = False
            for selector in ONBOARDING_DISMISS_SELECTORS:
                locator = page.locator(selector)
                if await locator.count() < 1:
                    continue
                try:
                    await locator.first.click(timeout=2000)
                    await page.wait_for_timeout(400)
                    closed = True
                    break
                except Exception:
                    continue
            if not closed:
                break

    async def _wait_uploaded_count(self, page: Page, expected: int, timeout_s: float = 60.0) -> None:
        """等待 #js_content_top 中已有 expected 张图片且全部完成微信图床落盘。"""
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            ready = await page.evaluate(
                """(expected) => {
                    const top = document.querySelector('#js_content_top');
                    if (!top) return false;
                    const thumbs = Array.from(top.querySelectorAll('.image-selector__bottom-list-item'));
                    if (thumbs.length >= expected) {
                        const allLoaded = thumbs.slice(0, expected).every(el => {
                            const style = el.getAttribute('style') || '';
                            const img = el.querySelector('img');
                            const src = img ? (img.getAttribute('src') || '') : '';
                            return style.includes('mmbiz.qpic.cn') || src.includes('mmbiz.qpic.cn');
                        });
                        if (allLoaded) return true;
                    }
                    if (expected === 1) {
                        const mainImg = top.querySelector('img[src*="mmbiz.qpic.cn"]');
                        if (mainImg) return true;
                    }
                    return false;
                }""",
                expected,
            )
            if ready:
                return
            await asyncio.sleep(0.5)
        raise TimeoutError(f"等待微信公众号贴图上传完成超时（目标 {expected} 张）")

    async def upload_images(self, page: Page) -> None:
        """上传全部贴图图片并等待全部落盘至微信图床（利用原生 multiple 一次性按序上传）。"""
        await self.dismiss_editor_popups(page)
        await page.locator("#js_content_top").wait_for(state="visible", timeout=30000)
        file_input = page.locator(NOTE_FILE_INPUT).first
        await expect(file_input).to_have_count(1, timeout=30000)
        await page.wait_for_timeout(800)
        await file_input.set_input_files([str(img) for img in self.images])
        await self._wait_uploaded_count(page, len(self.images), timeout_s=max(60.0, 20.0 * len(self.images)))
        await page.wait_for_timeout(600)
        # 确保预览切回第 1 张（封面图），方便截图核验。
        thumbs = page.locator(NOTE_THUMB_ITEMS)
        if await thumbs.count() >= 1:
            try:
                await thumbs.first.click(timeout=2000)
                await page.wait_for_timeout(300)
            except Exception:
                pass

    async def fill_note_form(self, page: Page) -> None:
        """填写贴图标题（<=20 字）与正文描述/话题（<=1000 字）并核验写入结果。"""
        await self.dismiss_editor_popups(page)
        title_el = page.locator(NOTE_TITLE_EDITOR).first
        if await title_el.count() < 1:
            title_el = page.locator('#title, textarea[name="title"]').first
        await expect(title_el).to_be_visible(timeout=30000)
        await title_el.click()
        await title_el.press("ControlOrMeta+A")
        await title_el.fill(self.title)
        await expect(page.locator('#title, textarea[name="title"], input[name="title"]').first).to_have_value(
            self.title, timeout=15000
        )

        if self.final_body:
            body_el = page.locator(NOTE_BODY_EDITOR).first
            await expect(body_el).to_be_visible(timeout=30000)
            await body_el.click()
            await body_el.press("ControlOrMeta+A")
            # 使用 clipboard 纯文本粘贴保留完整换行与 Emoji，避免逐字模拟丢失空格/标签。
            await page.context.grant_permissions(
                ["clipboard-read", "clipboard-write"], origin="https://mp.weixin.qq.com"
            )
            await page.evaluate(
                """async text => navigator.clipboard.write([
                    new ClipboardItem({'text/plain': new Blob([text], {type: 'text/plain'})})
                ])""",
                self.final_body,
            )
            await body_el.press("ControlOrMeta+V")
            await page.wait_for_timeout(800)

        await self.verify_form(page)

    async def verify_form(self, page: Page) -> None:
        """提交前校验标题、正文首句、图片张数与账号绑定。"""
        actual_title = await page.locator('#title, textarea[name="title"], input[name="title"]').first.input_value()
        if actual_title.strip() != self.title:
            raise RuntimeError(f"微信公众号贴图标题不一致（期望={self.title!r}, 实际={actual_title!r}），停止提交")
        if self.final_body:
            body_text = (await page.locator(NOTE_BODY_EDITOR).first.inner_text()).strip()
            first_line = next((ln.strip() for ln in self.final_body.splitlines() if ln.strip()), "")
            probe = first_line[:12]
            if probe and probe not in body_text:
                raise RuntimeError("微信公众号贴图正文首句未正确写入，停止提交")
        if len(self.images) > 1:
            thumb_cnt = await page.locator(NOTE_THUMB_ITEMS).count()
            if thumb_cnt != len(self.images):
                raise RuntimeError(f"微信公众号贴图已上传张数不符（期望 {len(self.images)}，实际 {thumb_cnt}）")
        if await read_wechat_identity(page) != self.identity:
            raise RuntimeError("微信公众号贴图填写期间账号发生变化，已中止")

    async def _fill_creation_source_dialog(self, page: Page) -> bool:
        dialog = page.locator(".weui-desktop-dialog:visible").filter(has_text="创作来源").first
        if await dialog.count() < 1 or not await dialog.is_visible():
            return False
        target_label = WECHAT_CREATION_SOURCE_LABELS[self.creation_source]
        option = dialog.locator("label").filter(has_text=target_label).first
        await expect(option).to_be_visible(timeout=5000)
        await option.click()
        confirm = dialog.locator(
            "button.weui-desktop-btn_primary:not(.weui-desktop-btn_disabled):visible"
        ).filter(has_text=re.compile(r"^(确认|确定)$")).first
        await expect(confirm).to_be_visible(timeout=5000)
        await confirm.click()
        await page.wait_for_timeout(600)
        return True

    async def configure_note_settings(self, page: Page) -> None:
        """显式设置创作来源声明（平台推荐保持默认开启），避免发表弹窗中途阻塞。"""
        await self.dismiss_editor_popups(page)
        claim_trigger = page.locator("#js_claim_source_area .js_claim_source_desc").first
        if await claim_trigger.count() and await claim_trigger.is_visible():
            await claim_trigger.scroll_into_view_if_needed()
            await claim_trigger.click()
            await page.wait_for_timeout(600)
            await self._fill_creation_source_dialog(page)

    async def _publish_and_wait(self, page: Page, result: dict, result_file: Path) -> None:
        """复用与长文一致的安全发表与管理员扫码状态机（群发开关严格对齐 self.broadcast）。"""
        helper = WechatArticle.__new__(WechatArticle)
        helper.creation_source = self.creation_source
        helper.broadcast = self.broadcast
        helper.qr_timeout = self.qr_timeout
        await helper._publish_and_wait(page, result, result_file)

    async def main(self) -> dict:
        self.validate_upload_args()
        results_dir = self.account_file.parent / "wechat_results"
        results_dir.mkdir(exist_ok=True)
        result_file = results_dir / f"{datetime.now(WECHAT_TIMEZONE):%Y%m%d-%H%M%S}-{uuid4().hex[:8]}-note.json"
        result = {
            "success": False,
            "status": "preparing",
            "type": "note",
            "title": self.title,
            "images": [str(p) for p in self.images],
            "images_count": len(self.images),
            "tags": self.tags,
            "body_length": len(self.final_body),
            "creation_source": self.creation_source,
            "broadcast": self.broadcast,
            "identity": self.identity,
            "result_file": str(result_file),
        }

        async with async_playwright() as playwright:
            browser = await playwright.chromium.launch(**browser_launch_kwargs(self.headless))
            page = None
            submitted = False
            try:
                context = await browser.new_context(
                    storage_state=str(self.account_file),
                    timezone_id="Asia/Shanghai",
                    viewport={"width": 1440, "height": 1000},
                )
                page = await context.new_page()
                token = await read_wechat_token(page)
                result["token_prefix"] = token[:4] + "***"
                note_url = build_note_url(token)
                response = await page.goto(note_url, wait_until="domcontentloaded", timeout=45000)
                if response is not None and response.status >= 400:
                    raise RuntimeError(f"微信公众号贴图编辑器访问失败，HTTP {response.status}")
                if await read_wechat_identity(page) != self.identity:
                    raise RuntimeError("微信公众号编辑器账号与本地绑定不一致")

                await self.upload_images(page)
                await self.fill_note_form(page)
                await self.configure_note_settings(page)
                result["editor_url"] = page.url
                result["status"] = "prepared"
                result_file.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
                screenshot = result_file.with_suffix(".png")
                await page.screenshot(path=str(screenshot), full_page=True)
                result["screenshot"] = str(screenshot)
                if self.prepare_only:
                    result["success"] = True
                    return result

                submitted = True
                await self._publish_and_wait(page, result, result_file)

                await page.wait_for_timeout(2000)
                result["status"] = "submitted"
                result["final_url"] = page.url
                result["message"] = "已完成贴图发表提交并离开编辑页；请到公众号后台「发表记录」做最终核实"
                result["success"] = True
                await page.screenshot(path=str(result_file.with_suffix(".submitted.png")), full_page=True)
                return result
            except Exception as exc:
                result["error"] = str(exc)
                if submitted:
                    result["status"] = "submission_unknown"
                elif result["status"] == "preparing":
                    result["status"] = "failed_before_submit"
                if self.debug and page is not None:
                    screenshot = result_file.with_suffix(".error.png")
                    await page.screenshot(path=str(screenshot), full_page=True)
                    result["screenshot"] = str(screenshot)
                raise RuntimeError(f"微信公众号贴图阶段={result['status']}，结果文件={result_file}: {exc}") from exc
            finally:
                result_file.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
                await browser.close()
