"""微信公众号图文发布：标题、摘要、正文、封面与多步发表确认。

微信公众号正文编辑器（UEditor / ProseMirror）会过滤外部样式，且发表前需要连过
创作来源声明、发表方式、群发确认和管理员扫码验证。扫码验证只能由账号管理员
本人完成，本模块在检测到验证二维码后暂停并明确提示，不代劳、不绕过。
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

from utils.article_render import load_article
from uploader.wechat_uploader.constants import (
    WECHAT_ARTICLE_PATH, WECHAT_ARTICLE_TITLE_MAX, WECHAT_AUTHOR_MAX,
    WECHAT_CREATION_SOURCE_LABELS, WECHAT_CREATION_SOURCES,
    WECHAT_DIGEST_MAX, WECHAT_IMAGE_SUFFIXES, WECHAT_TIMEZONE, WECHAT_ORIGINALITY,
)
from uploader.wechat_uploader.session import (
    browser_launch_kwargs, load_wechat_identity, read_wechat_identity, read_wechat_token,
)


TITLE_EDITOR = '.title-editor__input .ProseMirror[contenteditable="true"], #title-editor .ProseMirror[contenteditable="true"]'
BODY_EDITOR = '#ueditor_0 .ProseMirror[contenteditable="true"]'
DIGEST_INPUT = '#js_description'

# 编辑器首次打开或功能上新时可能弹出新手引导/合规提示，遮挡正文与封面操作。
ONBOARDING_DISMISS_SELECTORS = (
    ".education-dialog:visible .weui-desktop-dialog__close-btn",
    ".education-dialog:visible button:has-text('我知道了')",
    ".weui-desktop-dialog:visible button:has-text('我知道了')",
    ".chat_tips_popover:visible button",
    ".chat_tips_popover:visible a",
)


def build_article_url(token: str) -> str:
    """用当前会话 token 构造新建图文地址。"""
    return (f"https://mp.weixin.qq.com{WECHAT_ARTICLE_PATH}"
            f"?t=media/appmsg_edit_v2&action=edit&isNew=1&type=77"
            f"&createType=0&token={token}&lang=zh_CN")


def is_wechat_edit_url(url: str) -> bool:
    """判断当前是否仍停留在图文编辑页，避免把编辑页 URL 误判为发表完成跳转。"""
    lowered = (url or "").lower()
    return "action=edit" in lowered or "appmsg_edit" in lowered


def _is_transient_locator_error(exc: Exception) -> bool:
    """识别页面跳转或弹窗重绘瞬间 Patchright/Playwright 抛出的短暂元素查询竞态异常。"""
    msg = str(exc)
    return any(
        token in msg
        for token in (
            "expected integer",
            "Execution context was destroyed",
            "Cannot find context with specified id",
        )
    )


class WechatArticle:
    """按原稿填写图文并核对；发表只触发一次，扫码验证交给管理员。"""

    def __init__(self, title, content_file, account_file, digest=None, author=None,
                 cover=None, originality="none", creation_source="none", origin_url=None,
                 broadcast=True, prepare_only=False, headless=False, debug=False, qr_timeout=600):
        self.title = title
        self.content_file = Path(content_file).expanduser().resolve()
        self.account_file = Path(account_file).resolve()
        self.digest = digest
        self.author = author
        self.cover = Path(cover).expanduser().resolve() if cover else None
        self.originality = originality
        self.creation_source = creation_source
        self.origin_url = origin_url.strip() if isinstance(origin_url, str) and origin_url.strip() else None
        self.broadcast = broadcast
        self.prepare_only = prepare_only
        self.headless = headless
        self.debug = debug
        self.qr_timeout = qr_timeout

    def validate_upload_args(self) -> None:
        """启动浏览器前检查标题、正文、封面、账号与选项。"""
        if not self.title.strip() or len(self.title) > WECHAT_ARTICLE_TITLE_MAX:
            raise ValueError(f"微信公众号文章标题需为 1–{WECHAT_ARTICLE_TITLE_MAX} 字")
        if self.digest is not None and len(self.digest) > WECHAT_DIGEST_MAX:
            raise ValueError(f"微信公众号摘要最多 {WECHAT_DIGEST_MAX} 字")
        if self.author is not None and len(self.author) > WECHAT_AUTHOR_MAX:
            raise ValueError(f"微信公众号作者最多 {WECHAT_AUTHOR_MAX} 字")
        if self.originality not in WECHAT_ORIGINALITY:
            raise ValueError(f"原创声明必须为: {', '.join(WECHAT_ORIGINALITY)}")
        if self.creation_source not in WECHAT_CREATION_SOURCES:
            raise ValueError(f"创作来源声明必须为: {', '.join(WECHAT_CREATION_SOURCES)}")
        if self.origin_url is not None and not self.origin_url.startswith(("http://", "https://")):
            raise ValueError("原文链接必须以 http:// 或 https:// 开头")
        if self.qr_timeout <= 0:
            raise ValueError("扫码验证期限必须大于 0 秒")
        self.document = load_article(self.content_file)
        if not "".join(self.document.text).strip():
            raise ValueError("微信公众号文章正文不能为空")
        if not self.account_file.is_file():
            raise FileNotFoundError("请先执行 sau wechat login 保存账号")
        self.identity = load_wechat_identity(self.account_file)
        if self.cover is not None:
            if not self.cover.is_file():
                raise FileNotFoundError(f"封面图片不存在: {self.cover}")
            if self.cover.suffix.lower() not in WECHAT_IMAGE_SUFFIXES:
                raise ValueError(f"封面图片格式不支持: {self.cover.suffix}")
        for image in self.document.images:
            if not image.is_file():
                raise FileNotFoundError(f"正文图片不存在: {image}")
            if image.suffix.lower() not in WECHAT_IMAGE_SUFFIXES:
                raise ValueError(f"正文图片格式不支持: {image.suffix}")

    async def dismiss_editor_popups(self, page: Page) -> None:
        """关闭遮挡编辑区的新手引导弹窗与提示气泡，避免拦截点击。"""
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

    async def _confirm_content_structure_dialog(
        self, page: Page, button_pattern: str = r"^(继续插入|继续发表)$"
    ) -> bool:
        """微信新版编辑器在粘贴或发表含表格/特殊宽度排版时可能弹出「内容结构检测」，自动点击继续按钮。"""
        for root_sel in (".weui-desktop-dialog:visible", "#js_vue_dialog"):
            dialog = page.locator(root_sel).filter(has_text="内容结构检测").first
            try:
                if await dialog.count() < 1 or not await dialog.is_visible():
                    continue
                btn = dialog.locator("button:visible").filter(
                    has_text=re.compile(button_pattern)
                ).first
                if await btn.count() and await btn.is_visible():
                    await btn.click()
                    await page.wait_for_timeout(800)
                    return True
            except Exception as exc:
                if _is_transient_locator_error(exc):
                    continue
                raise
        return False

    async def fill_article_form(self, page: Page) -> None:
        """填写标题、摘要与正文；图片按原稿位置逐个上传。"""
        await self.dismiss_editor_popups(page)
        title = page.locator(TITLE_EDITOR).first
        if await title.count() < 1:
            title = page.locator('#title, input[name="title"]').first
        await expect(title).to_be_visible(timeout=30000)
        await title.click()
        await title.press("ControlOrMeta+A")
        await title.fill(self.title)
        await expect(page.locator('#title, input[name="title"]').first).to_have_value(
            self.title, timeout=15000)

        if self.digest:
            digest = page.locator(DIGEST_INPUT)
            await expect(digest).to_have_count(1)
            await digest.fill(self.digest)
            await digest.dispatch_event("keyup")
            await expect(digest).to_have_value(self.digest)
        if self.author:
            author = page.locator('#author')
            if await author.count():
                await author.fill(self.author)

        body = page.locator(BODY_EDITOR).first
        if await body.count() < 1:
            body = page.locator('.ProseMirror[contenteditable="true"]').last
        await expect(body).to_be_visible(timeout=30000)
        await body.click()
        await body.press("ControlOrMeta+A")
        # clipboard HTML 粘贴让编辑器自行建模，保留标题、加粗、链接与图片位置。
        parts, insertions = [], []
        for part in self.document.parts:
            if isinstance(part, Path):
                marker = f"SAU_WX_IMAGE_{uuid4().hex}"
                parts.append(marker)
                insertions.append((marker, part))
            else:
                parts.append(part)
        await page.context.grant_permissions(
            ["clipboard-read", "clipboard-write"], origin="https://mp.weixin.qq.com")
        await page.evaluate("""async html => navigator.clipboard.write([
            new ClipboardItem({'text/html': new Blob([html], {type: 'text/html'})})
        ])""", "".join(parts))
        await body.press("ControlOrMeta+V")
        # 新版微信编辑器粘贴含表格或宽度样式的富文本时，可能弹出「内容结构检测」拦截插入，需点击「继续插入」。
        for _ in range(15):
            if await self._confirm_content_structure_dialog(page, r"^(继续插入)$"):
                await page.wait_for_timeout(500)
                break
            current_text = (await body.inner_text()).strip()
            if current_text and current_text != "从这里开始写正文":
                break
            await page.wait_for_timeout(300)

        self.uploaded_images = []
        for index, (marker, image) in enumerate(insertions, 1):
            await expect(body).to_contain_text(marker, timeout=15000)
            await body.evaluate("""(body, marker) => {
                body.focus(); const walker = document.createTreeWalker(body, NodeFilter.SHOW_TEXT);
                let node;
                while (node = walker.nextNode()) {
                    const offset = node.textContent.indexOf(marker);
                    if (offset < 0) continue;
                    const range = document.createRange();
                    range.setStart(node, offset);
                    range.setEnd(node, offset + marker.length);
                    const selection = getSelection();
                    selection.removeAllRanges();
                    selection.addRange(range);
                    return;
                }
                throw Error('找不到原稿图片位置标记');
            }""", marker)
            if image.suffix.lower() == ".png":
                import base64
                await page.evaluate("""async encoded => {
                    const bytes = Uint8Array.from(atob(encoded), c => c.charCodeAt(0));
                    await navigator.clipboard.write([
                        new ClipboardItem({'image/png': new Blob([bytes], {type: 'image/png'})})
                    ]);
                }""", base64.b64encode(image.read_bytes()).decode("ascii"))
                await body.press("ControlOrMeta+A")
                # 撤销全选对正文的影响：重新把光标放回标记处再粘贴。
                await body.evaluate("""(body, marker) => {
                    const walker = document.createTreeWalker(body, NodeFilter.SHOW_TEXT);
                    let node;
                    while (node = walker.nextNode()) {
                        const offset = node.textContent.indexOf(marker);
                        if (offset < 0) continue;
                        const range = document.createRange();
                        range.setStart(node, offset);
                        range.setEnd(node, offset + marker.length);
                        const selection = getSelection();
                        selection.removeAllRanges();
                        selection.addRange(range);
                        return;
                    }
                }""", marker)
                await body.press("Backspace")
                await body.press("ControlOrMeta+V")
            else:
                image_input = page.locator('input[type="file"][accept*="image"]').last
                await image_input.set_input_files(str(image))
            await expect(body).not_to_contain_text(marker, timeout=30000)
            self.uploaded_images.append(str(image))

        await self.verify_form(page, title, body)

    async def verify_form(self, page: Page, title, body) -> None:
        """提交前核对标题、摘要和正文首段，防止粘贴丢失或串位。"""
        actual_title = await page.locator('#title, input[name="title"]').first.input_value()
        if actual_title.strip() != self.title:
            raise RuntimeError("微信公众号标题与本地稿不一致，停止提交")
        body_text = (await body.inner_text()).strip()
        first_text = next((text.strip() for text in self.document.text if text.strip()), "")
        if not first_text or first_text[:12] not in body_text:
            raise RuntimeError("微信公众号正文首段未正确写入，停止提交")
        if self.digest:
            actual_digest = await page.locator(DIGEST_INPUT).input_value()
            if actual_digest.strip() != self.digest.strip():
                raise RuntimeError("微信公众号摘要与本地稿不一致，停止提交")
        if await read_wechat_identity(page) != self.identity:
            raise RuntimeError("微信公众号填写期间账号发生变化，已中止")

    async def upload_cover(self, page: Page) -> None:
        """通过图片库上传独立封面；封面为可选项，失败时明确报错。"""
        if self.cover is None:
            return
        await self.dismiss_editor_popups(page)
        # 悬停或点击封面区才会弹出选图菜单；不同版本 DOM 结构略有差异。
        cover_box = page.locator(
            '#js_cover_area .select-cover__btn, .appmsg_cover, .cover, #js_cover_area'
        ).first
        await cover_box.scroll_into_view_if_needed()
        await cover_box.hover()
        pick_library = page.locator(
            '#js_cover_null a.js_imagedialog, #js_cover_area a.js_imagedialog:visible'
        ).first
        if not await pick_library.is_visible():
            await cover_box.click()
        await expect(pick_library).to_be_visible(timeout=10000)
        await pick_library.click()
        file_input = page.locator('.js_upload_btn_container input[type="file"]').first
        await expect(file_input).to_have_count(1, timeout=15000)
        await file_input.set_input_files(str(self.cover))
        await page.get_by_text(self.cover.name, exact=False).first.wait_for(state="visible", timeout=30000)
        # 图片库弹窗中按钮禁用态由 weui-desktop-btn_disabled 控制，需等上传完成并自动选中后生效。
        step_btn = page.locator(
            'button.weui-desktop-btn_primary:not(.weui-desktop-btn_disabled):visible'
        ).filter(has_text=re.compile(r"^(下一步|确定)$")).first
        await expect(step_btn).to_be_visible(timeout=30000)
        step_label = (await step_btn.inner_text()).strip()
        await step_btn.click()
        # 新版图片库选完封面点击「下一步」后会进入裁剪确认弹窗，待裁剪预览就绪后点击「确认/完成」。
        if step_label == "下一步":
            confirm = page.locator(
                'button.weui-desktop-btn_primary:not(.weui-desktop-btn_disabled):visible'
            ).filter(has_text=re.compile(r"^(确认|完成|确定)$")).first
            await expect(confirm).to_be_visible(timeout=15000)
            await confirm.click()
        else:
            try:
                confirm = page.locator(
                    'button.weui-desktop-btn_primary:not(.weui-desktop-btn_disabled):visible'
                ).filter(has_text=re.compile(r"^(确认|完成)$")).first
                if await confirm.count() and await confirm.is_visible():
                    await confirm.click()
            except Exception:
                pass
        # 等待封面预览生效或弹窗关闭，避免封面尚未落盘就截图或提交。
        cover_preview = page.locator('#js_cover_area .js_cover_preview_new').first
        if await cover_preview.count():
            await expect(cover_preview).to_be_visible(timeout=15000)

    async def _fill_creation_source_dialog(self, page: Page) -> bool:
        """在已弹出的「创作来源」对话框中自动勾选目标单选并点击确认。"""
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

    async def configure_article_settings(self, page: Page) -> None:
        """在点击发表前自动完成原文链接、原创声明与创作来源声明，避免发表时卡在人工弹窗。"""
        await self.dismiss_editor_popups(page)

        # 1) 原文链接（可选，如 https://jiazhuangai.com/）
        if self.origin_url:
            url_trigger = page.locator("#article_setting_area2 .js_article_url_allow_click").first
            await expect(url_trigger).to_be_visible(timeout=10000)
            await url_trigger.scroll_into_view_if_needed()
            await url_trigger.click()
            url_input = page.locator('input[placeholder*="原文链接"]:visible').first
            await expect(url_input).to_be_visible(timeout=10000)
            await url_input.fill(self.origin_url)
            ok_btn = page.locator("a.jsPopoverBt:visible").filter(has_text="确定").first
            if await ok_btn.count() < 1:
                ok_btn = page.locator("button.weui-desktop-btn_primary:visible").filter(
                    has_text=re.compile(r"^(确定|确认)$")
                ).last
            await expect(ok_btn).to_be_visible(timeout=5000)
            await ok_btn.click()
            await page.wait_for_timeout(500)

        # 2) 原创声明（--originality original 时自动声明文字原创并勾选协议）
        if self.originality == "original":
            orig_trigger = page.locator("#js_original .js_original_apply, #js_original .js_edit_ori").first
            await expect(orig_trigger).to_be_visible(timeout=10000)
            await orig_trigger.scroll_into_view_if_needed()
            await orig_trigger.click()
            orig_dialog = page.locator(".weui-desktop-dialog:visible").filter(has_text="声明类型").first
            await expect(orig_dialog).to_be_visible(timeout=10000)
            text_orig = orig_dialog.locator("label").filter(has_text="文字原创").first
            if await text_orig.count() and await text_orig.is_visible():
                await text_orig.click()
            agree_box = orig_dialog.locator(".weui-desktop-dialog__ft input.weui-desktop-form__checkbox").first
            if await agree_box.count() and not await agree_box.is_checked():
                # 不能直接点 label 中心，否则会点中《原创声明使用协议》外链；优先勾选复选框或点击左侧方框。
                agree_icon = orig_dialog.locator(".weui-desktop-dialog__ft .weui-desktop-icon-checkbox").first
                if await agree_icon.count() and await agree_icon.is_visible():
                    await agree_icon.click()
                if not await agree_box.is_checked():
                    await agree_box.check(force=True)
                if not await agree_box.is_checked():
                    agree_label = orig_dialog.locator(".weui-desktop-dialog__ft label").first
                    await agree_label.click(position={"x": 8, "y": 10})
            ok_btn = orig_dialog.locator(
                "button.weui-desktop-btn_primary:not(.weui-desktop-btn_disabled):visible"
            ).filter(has_text=re.compile(r"^(确定|确认)$")).first
            await expect(ok_btn).to_be_visible(timeout=5000)
            await ok_btn.click()
            await expect(orig_dialog).to_be_hidden(timeout=10000)
            await page.wait_for_timeout(400)

        # 3) 创作来源声明（始终显式设置，避免点击发表后临时弹窗打断流程）
        claim_trigger = page.locator("#js_claim_source_area .js_claim_source_desc").first
        if await claim_trigger.count() and await claim_trigger.is_visible():
            await claim_trigger.scroll_into_view_if_needed()
            await claim_trigger.click()
            await page.wait_for_timeout(600)
            await self._fill_creation_source_dialog(page)

    async def _set_broadcast_switch(self, page: Page, dialog) -> None:
        """把「群发通知」开关精确对齐到 self.broadcast，并严格复核开关状态避免误群发。"""
        checkbox = dialog.locator("input.weui-desktop-switch__input, input[type='checkbox']").first
        if await checkbox.count() < 1:
            return
        is_on = await checkbox.is_checked()
        if is_on == self.broadcast:
            return
        # WeUI 开关的 input 通常由外层 label/switch__box 控制，优先点可见外层，再回退强制点击。
        for target in (
            checkbox.locator("xpath=ancestor::label[1]"),
            dialog.locator(".weui-desktop-switch__box, .weui-desktop-switch").first,
            checkbox,
        ):
            try:
                if await target.count() < 1:
                    continue
                await target.click(force=True)
                await page.wait_for_timeout(400)
                if await checkbox.is_checked() == self.broadcast:
                    return
            except Exception:
                continue
        raise RuntimeError(
            f"未能将微信公众号「群发通知」开关切换为 {'开启' if self.broadcast else '关闭'}，已中止发表以防误操作"
        )

    async def _is_publish_completed(self, page: Page) -> bool:
        """判断是否已离开编辑页或页面明确出现发表成功提示。"""
        if not is_wechat_edit_url(page.url):
            return True
        success_loc = page.get_by_text(re.compile(r"发表成功|群发成功|已发表|已进入发表队列"))
        try:
            if await success_loc.count() and await success_loc.first.is_visible():
                return True
        except Exception:
            pass
        return False

    async def _publish_and_wait(self, page: Page, result: dict, result_file: Path) -> None:
        """点击发表后等待异步草稿保存完成、自动处理全套发表弹窗，仅在管理员扫码处暂停等待。"""
        publish = page.locator("button.mass_send:visible").first
        if await publish.count() < 1:
            publish = page.get_by_role("button", name="发表", exact=True).last
        await expect(publish).to_be_enabled(timeout=30000)
        result["status"] = "submission_unknown"
        result_file.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        await publish.click()

        # 点击发表后微信会先异步保存草稿（约 2–5 秒提示「保存成功」），再依次弹出后续弹窗。
        handled_broadcast = False
        modal_deadline = time.monotonic() + 25.0
        while time.monotonic() < modal_deadline:
            if await self._is_publish_completed(page):
                break

            try:
                # 仅在已处理完发表方式弹窗后，才检查可见对话框内是否出现管理员扫码验证，避免被编辑器文字误触发。
                if handled_broadcast:
                    qr_dialog = page.locator(".weui-desktop-dialog:visible").filter(
                        has_text=re.compile(r"微信验证|扫码.*验证|管理员.*验证|微信扫一扫|安全验证|扫描二维码")
                    ).first
                    if await qr_dialog.count() and await qr_dialog.is_visible():
                        break

                # 0) 新版「内容结构检测」提醒弹窗（「继续发表」常为 btn_default 次按钮），自动点击继续
                if await self._confirm_content_structure_dialog(page, r"^(继续发表|继续插入)$"):
                    modal_deadline = max(modal_deadline, time.monotonic() + 15.0)
                    continue

                # 1) 如仍有创作来源声明弹窗，自动按配置选择并确认
                if await self._fill_creation_source_dialog(page):
                    modal_deadline = max(modal_deadline, time.monotonic() + 15.0)
                    continue

                # 2) 「发表 / 群发通知」弹窗
                pub_dialog = page.locator(".weui-desktop-dialog:visible").filter(has_text="群发通知").first
                if not handled_broadcast and await pub_dialog.count() and await pub_dialog.is_visible():
                    await self._set_broadcast_switch(page, pub_dialog)
                    handled_broadcast = True
                    modal_publish = pub_dialog.locator(
                        "button.weui-desktop-btn_primary:not(.weui-desktop-btn_disabled):visible"
                    ).filter(has_text=re.compile(r"^(发表|确认发表|继续发表)$")).first
                    await expect(modal_publish).to_be_visible(timeout=5000)
                    await modal_publish.click()
                    modal_deadline = max(modal_deadline, time.monotonic() + 15.0)
                    await page.wait_for_timeout(1200)
                    continue

                # 3) 二次确认弹窗（仅在点击过发表方式弹窗后处理继续发表 / 确认发表 / 继续群发 / 确定）
                if handled_broadcast:
                    continue_btn = page.locator(
                        ".weui-desktop-dialog:visible button.weui-desktop-btn_primary:visible"
                    ).filter(has_text=re.compile(r"^(继续发表|确认发表|继续群发|确定|确认)$")).first
                    if await continue_btn.count() and await continue_btn.is_visible():
                        await continue_btn.click()
                        modal_deadline = max(modal_deadline, time.monotonic() + 15.0)
                        await page.wait_for_timeout(1200)
                        continue
            except Exception as exc:
                if _is_transient_locator_error(exc):
                    await page.wait_for_timeout(600)
                    if await self._is_publish_completed(page):
                        break
                    continue
                raise

            await page.wait_for_timeout(600)

        # 如仍停留在编辑页，等待管理员扫码或确认发表完成（绝不误把编辑页 URL 当成已完成）。
        if not await self._is_publish_completed(page):
            qr_shot = result_file.with_suffix(".qr.png")
            try:
                await page.screenshot(path=str(qr_shot), full_page=False)
                result["qr_screenshot"] = str(qr_shot)
            except Exception:
                pass
            result["status"] = "awaiting_admin_qr"
            result["message"] = "已自动完成全部声明与发表设置；请在打开的 Chrome 中用管理员微信扫码完成最终验证"
            result_file.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
            print(f"已自动完成声明与发表设置，请用管理员微信扫描页面二维码完成最终验证（截图：{qr_shot}）；程序正在等待...", flush=True)
            deadline = time.monotonic() + self.qr_timeout
            while time.monotonic() < deadline:
                if await self._is_publish_completed(page):
                    break
                await asyncio.sleep(1.0)
            else:
                raise TimeoutError(
                    f"等待管理员扫码/发表完成超时（{self.qr_timeout}s）；"
                    "禁止自动重试，请先到公众号后台「发表记录」核实"
                )

    async def main(self) -> dict:
        """填写并可发表；扫码验证由管理员完成，程序在二维码处暂停等待。"""
        self.validate_upload_args()
        results_dir = self.account_file.parent / "wechat_results"
        results_dir.mkdir(exist_ok=True)
        result_file = results_dir / f"{datetime.now(WECHAT_TIMEZONE):%Y%m%d-%H%M%S}-{uuid4().hex[:8]}.json"
        result = {
            "success": False, "status": "preparing", "type": "article",
            "title": self.title, "content_file": str(self.content_file),
            "digest": self.digest, "author": self.author,
            "cover": str(self.cover) if self.cover else None,
            "originality": self.originality, "creation_source": self.creation_source,
            "origin_url": self.origin_url, "broadcast": self.broadcast,
            "identity": self.identity, "result_file": str(result_file),
        }

        async with async_playwright() as playwright:
            browser = await playwright.chromium.launch(**browser_launch_kwargs(self.headless))
            page = None
            submitted = False
            try:
                context = await browser.new_context(
                    storage_state=str(self.account_file), timezone_id="Asia/Shanghai")
                page = await context.new_page()
                token = await read_wechat_token(page)
                result["token_prefix"] = token[:4] + "***"
                article_url = build_article_url(token)
                response = await page.goto(article_url, wait_until="domcontentloaded", timeout=45000)
                if response is not None and response.status >= 400:
                    raise RuntimeError(f"微信公众号图文编辑器访问失败，HTTP {response.status}")
                if await read_wechat_identity(page) != self.identity:
                    raise RuntimeError("微信公众号编辑器账号与本地绑定不一致")

                await self.fill_article_form(page)
                await self.upload_cover(page)
                await self.configure_article_settings(page)
                result.update(images=self.uploaded_images, manifest=self.document.manifest,
                              editor_url=page.url)
                result["status"] = "prepared"
                result_file.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
                screenshot = result_file.with_suffix(".png")
                await page.screenshot(path=str(screenshot), full_page=True)
                result["screenshot"] = str(screenshot)
                if self.prepare_only:
                    return result

                submitted = True
                await self._publish_and_wait(page, result, result_file)

                await page.wait_for_timeout(2000)
                result["status"] = "submitted"
                result["final_url"] = page.url
                result["message"] = ("已完成发表提交并离开编辑页；请到公众号后台「发表记录」做最终核实")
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
                raise RuntimeError(f"微信公众号阶段={result['status']}，结果文件={result_file}: {exc}") from exc
            finally:
                result_file.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
                await browser.close()
