# -*- coding: utf-8 -*-
from __future__ import annotations

import asyncio
import inspect
import json
import os
import re
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from patchright.async_api import Page
from patchright.async_api import Playwright
from patchright.async_api import async_playwright

from conf import DEBUG_MODE, LOCAL_CHROME_HEADLESS, LOCAL_CHROME_PATH
from uploader.base_video import BaseVideoUploader
from utils.base_social_media import set_init_script
from utils.login_qrcode import build_login_qrcode_path
from utils.login_qrcode import decode_qrcode_from_path
from utils.login_qrcode import print_terminal_qrcode
from utils.login_qrcode import remove_qrcode_file
from utils.login_qrcode import save_data_url_image
from utils.log import xiaohongshu_logger

XHS_DEFAULT_CREATOR_BASE_URL = "https://creator.xiaohongshu.com"
XHS_CREATOR_BASE_URL_ENV = "SAU_XHS_CREATOR_BASE_URL"
XHS_PUBLISH_SUCCESS_URL_PATTERN = "**/publish/success?**"
XHS_LOGIN_BOX_SELECTOR = "div[class*='login-box']"
XHS_LOGIN_SWITCH_SELECTOR = "img.css-wemwzq"
XIAOHONGSHU_PUBLISH_STRATEGY_IMMEDIATE = "immediate"
XIAOHONGSHU_PUBLISH_STRATEGY_SCHEDULED = "scheduled"
XHS_DECLARATION_TYPES = ("none", "ai", "fiction", "ad", "self-shot", "repost")
XHS_DECLARATION_LABELS = {
    "ai": "笔记含AI合成内容",
    "fiction": "虚构演绎，仅供娱乐",
    "ad": "内容包含营销广告",
    "self-shot": "自主拍摄",
    "repost": "来源转载",
}
XHS_NOTE_MANAGER_URL_PATH = "/new/note-manager"
XHS_NOTE_POSTED_API_FRAGMENT = "/api/galaxy/v2/creator/note/user/posted"


async def _launch_xhs_browser(playwright: Playwright, *, headless: bool):
    if LOCAL_CHROME_PATH:
        return await playwright.chromium.launch(headless=headless, executable_path=LOCAL_CHROME_PATH)
    return await playwright.chromium.launch(headless=headless, channel="chromium")


def resolve_xhs_profile_dir(account_file: str | Path) -> Path:
    """将小红书 cookie 文件映射到同目录下的持久化浏览器配置目录，用于留存本地 IndexedDB 草稿箱。"""
    p = Path(account_file).expanduser().resolve()
    return p.parent / f"{p.stem}_profile"


async def _sync_cookies_to_context(context, account_file: str | Path) -> None:
    p = Path(account_file).expanduser().resolve()
    if not p.is_file():
        return
    try:
        state = json.loads(p.read_text(encoding="utf-8"))
        cookies = state.get("cookies") if isinstance(state, dict) else None
        if isinstance(cookies, list) and cookies:
            await context.add_cookies(cookies)
    except Exception as exc:
        xiaohongshu_logger.warning(_msg("⚠️", f"向持久化浏览器同步 cookie 时忽略异常: {exc}"))


async def _launch_xhs_persistent_context(
    playwright: Playwright,
    account_file: str | Path,
    *,
    headless: bool,
):
    """启动带持久化 user_data_dir 的 Chrome 上下文，避免关闭后丢失小红书网页版 IndexedDB 草稿箱。"""
    profile_dir = resolve_xhs_profile_dir(account_file)
    profile_dir.mkdir(parents=True, exist_ok=True)
    kwargs: dict[str, Any] = {
        "user_data_dir": str(profile_dir),
        "headless": headless,
        "permissions": ["geolocation"],
        "viewport": {"width": 1440, "height": 1000},
        "args": ["--no-sandbox"],
    }
    if LOCAL_CHROME_PATH:
        kwargs["executable_path"] = LOCAL_CHROME_PATH
    else:
        kwargs["channel"] = "chromium"
    context = await playwright.chromium.launch_persistent_context(**kwargs)
    await _sync_cookies_to_context(context, account_file)
    context = await set_init_script(context)
    return context, profile_dir


async def _read_xhs_draft_count(page: Page) -> int | None:
    try:
        body_txt = await page.inner_text("body")
        match = re.search(r"草稿箱\s*\((\d+)\)", body_txt)
        if match:
            return int(match.group(1))
    except Exception:
        pass
    return None


def _build_xhs_creator_url(path: str) -> str:
    base_url = os.getenv(
        XHS_CREATOR_BASE_URL_ENV,
        XHS_DEFAULT_CREATOR_BASE_URL,
    ).strip().rstrip("/")
    if not base_url:
        base_url = XHS_DEFAULT_CREATOR_BASE_URL
    return f"{base_url}/{path.lstrip('/')}"


def _msg(emoji: str, text: str) -> str:
    return f"{emoji} {text}"


async def _js_click_by_text(page: Page, text: str) -> bool:
    """用 JS 找到文字完全匹配的最内层元素并点击它及其祖先（绕过 span pointer-events:none / 遮罩拦截）。

    小红书很多可点项文字在 <span class="d-text"> 里，pointer-events 常被禁用，
    Playwright 常规 click 会超时。用原生 click 冒泡触发 Vue 事件更可靠。
    """
    return await page.evaluate(
        """(t) => {
            const nodes = [...document.querySelectorAll('*')].filter(
                e => e.children.length === 0 && (e.textContent || '').trim() === t
            );
            if (!nodes.length) return false;
            let el = nodes[nodes.length - 1];
            for (let i = 0; i < 4 && el; i++) { try { el.click(); } catch (e) {} el = el.parentElement; }
            return true;
        }""",
        text,
    )


async def _emit_qrcode_callback(qrcode_callback, payload: dict):
    if not qrcode_callback:
        return

    callback_result = qrcode_callback(payload)
    if inspect.isawaitable(callback_result):
        await callback_result


def _build_login_result(
    success: bool,
    status: str,
    message: str,
    account_file: str,
    qrcode: dict | None = None,
    current_url: str = "",
) -> dict:
    return {
        "success": success,
        "status": status,
        "message": message,
        "account_file": str(account_file),
        "qrcode": qrcode,
        "current_url": current_url,
    }


async def _open_xhs_qrcode_panel(page: Page) -> None:
    login_box = page.locator(XHS_LOGIN_BOX_SELECTOR).first
    await login_box.wait_for(state="visible", timeout=30000)

    scan_text = login_box.locator("div:has-text('扫一扫')").first
    if await scan_text.count():
        return

    switch_img = login_box.locator(XHS_LOGIN_SWITCH_SELECTOR).first
    await switch_img.wait_for(state="visible", timeout=10000)
    await switch_img.click()
    await login_box.locator("div:has-text('扫一扫')").first.wait_for(state="visible", timeout=10000)


async def _find_xhs_qrcode_locator(page: Page):
    await _open_xhs_qrcode_panel(page)

    qrcode_img = page.locator('.login-box-container').get_by_text("APP扫一扫登录").filter(visible=True).locator("xpath=..//following-sibling::div//img").nth(0)

    if await qrcode_img.count():
        return qrcode_img

    raise RuntimeError("未在扫一扫登录区域找到小红书二维码图片")


async def _extract_xhs_qrcode_src(page: Page) -> str:
    qrcode_img = await _find_xhs_qrcode_locator(page)
    await qrcode_img.wait_for(state="visible", timeout=30000)
    qrcode_src = await qrcode_img.get_attribute("src")
    if not qrcode_src:
        raise RuntimeError("未获取到小红书登录二维码地址")
    return qrcode_src


async def _save_xhs_qrcode(
    page: Page,
    account_file: str,
    previous_qrcode_path: Path | None = None,
    qrcode_callback=None,
) -> dict:
    qrcode_src = await _extract_xhs_qrcode_src(page)
    qrcode_path = build_login_qrcode_path(account_file, suffix="xhs_login_qrcode")
    qrcode_img = await _find_xhs_qrcode_locator(page)

    if qrcode_src.startswith("data:image/"):
        save_data_url_image(qrcode_src, qrcode_path)
    else:
        qrcode_path.parent.mkdir(parents=True, exist_ok=True)
        await qrcode_img.screenshot(path=str(qrcode_path))

    if previous_qrcode_path and previous_qrcode_path != qrcode_path:
        if remove_qrcode_file(previous_qrcode_path):
            xiaohongshu_logger.info(_msg("🧹", f"临时二维码文件已清理: {previous_qrcode_path}"))

    xiaohongshu_logger.info(_msg("🖼️", f"二维码已经准备好啦，已保存到: {qrcode_path}"))
    qrcode_content = decode_qrcode_from_path(qrcode_path)
    if qrcode_content:
        print_terminal_qrcode(qrcode_content, qrcode_path, "小红书APP")
    else:
        xiaohongshu_logger.warning(_msg("😵", f"终端没法完整显示二维码，请打开 {qrcode_path} 扫码"))

    qrcode_info = {
        "image_path": str(qrcode_path),
        "image_data_url": qrcode_src,
    }
    await _emit_qrcode_callback(qrcode_callback, qrcode_info)
    return qrcode_info


async def _is_xhs_login_completed(page: Page) -> bool:
    if page.url.startswith(_build_xhs_creator_url("/login")):
        return False

    login_box = page.locator(XHS_LOGIN_BOX_SELECTOR).first
    if not await login_box.count():
        return True

    try:
        return not await login_box.is_visible()
    except Exception:
        return True


async def cookie_auth(account_file):
    if not os.path.exists(account_file):
        return False

    async with async_playwright() as playwright:
        if LOCAL_CHROME_PATH:
            browser = await playwright.chromium.launch(headless=True, executable_path=LOCAL_CHROME_PATH)
        else:
            browser = await playwright.chromium.launch(headless=True, channel="chromium")
        try:
            context = await browser.new_context(storage_state=account_file)
            context = await set_init_script(context)
            page = await context.new_page()
            await page.goto(
                _build_xhs_creator_url(
                    "/publish/publish?from=homepage&target=video"
                )
            )
            await page.wait_for_timeout(3000)

            if page.url.startswith(_build_xhs_creator_url("/login")):
                xiaohongshu_logger.info(_msg("🥹", "cookie 已失效，得重新登录一下"))
                return False

            login_box = page.locator(XHS_LOGIN_BOX_SELECTOR).first
            if await login_box.count():
                try:
                    if await login_box.is_visible():
                        xiaohongshu_logger.info(_msg("🥹", "页面仍然停留在登录二维码页，按 cookie 失效处理"))
                        return False
                except Exception:
                    return False

            xiaohongshu_logger.success(_msg("🥳", "cookie 有效"))
            return True
        except Exception as exc:
            xiaohongshu_logger.warning(_msg("😵", f"cookie 校验时出错，按失效处理: {exc}"))
            return False
        finally:
            await browser.close()


async def open_xiaohongshu_draft_box(
    account_file: str | Path,
    *,
    target: str = "image",
    timeout: int = 600,
) -> dict[str, Any]:
    """用持久化浏览器配置打开小红书网页版创作者中心草稿箱，方便本人直接核对并手动点发布。"""
    account_path = Path(account_file).expanduser().resolve()
    if not account_path.is_file():
        raise RuntimeError(f"cookie文件不存在，请先完成小红书登录: {account_path}")
    if target not in ("image", "video"):
        raise ValueError("target 必须为 image 或 video")

    async with async_playwright() as playwright:
        context, profile_dir = await _launch_xhs_persistent_context(
            playwright, account_path, headless=False
        )
        try:
            page = context.pages[0] if context.pages else await context.new_page()
            publish_url = _build_xhs_creator_url(f"/publish/publish?from=homepage&target={target}")
            await page.goto(publish_url, wait_until="domcontentloaded", timeout=45000)
            await page.wait_for_timeout(3000)

            draft_count = await _read_xhs_draft_count(page)
            xiaohongshu_logger.info(
                _msg("📂", f"已打开小红书持久化草稿箱窗口（草稿箱({draft_count if draft_count is not None else '?'})，目录: {profile_dir}）")
            )
            # 若草稿箱有稿件，自动帮用户点开「草稿箱(N)」列表
            if draft_count and draft_count >= 1:
                try:
                    draft_tab = page.locator("div, span, button, a").filter(
                        has_text=re.compile(r"^草稿箱\s*\(\d+\)$")
                    ).first
                    if await draft_tab.count():
                        await draft_tab.click(force=True)
                        await page.wait_for_timeout(1200)
                        xiaohongshu_logger.info(_msg("👆", "已自动展开草稿箱列表，请在浏览器窗口中点开草稿并手动点击「发布」"))
                except Exception:
                    pass

            published = False
            deadline = time.monotonic() + max(10, int(timeout))
            while time.monotonic() < deadline:
                if page.is_closed():
                    break
                if "/publish/success" in page.url:
                    published = True
                    xiaohongshu_logger.success(_msg("🥳", f"检测到小红书手动发布成功: {page.url}"))
                    await asyncio.sleep(2.0)
                    break
                await asyncio.sleep(1.0)

            try:
                await context.storage_state(path=str(account_path))
            except Exception:
                pass
            return {
                "success": True,
                "published": published,
                "draft_count": draft_count,
                "profile_dir": str(profile_dir),
                "url": "" if page.is_closed() else page.url,
            }
        finally:
            try:
                await context.close()
            except Exception:
                pass


async def xiaohongshu_setup(
    account_file,
    handle=False,
    return_detail=False,
    qrcode_callback=None,
    headless: bool = LOCAL_CHROME_HEADLESS,
):
    if not os.path.exists(account_file) or not await cookie_auth(account_file):
        if not handle:
            result = _build_login_result(False, "cookie_invalid", "cookie文件不存在或已失效", account_file)
            return result if return_detail else False
        xiaohongshu_logger.info(_msg("🥹", "cookie 失效了，准备打开浏览器重新登录"))
        result = await xiaohongshu_cookie_gen(
            account_file,
            qrcode_callback=qrcode_callback,
            headless=headless,
        )
        return result if return_detail else result["success"]

    result = _build_login_result(True, "cookie_valid", "cookie有效", account_file)
    return result if return_detail else True


async def xiaohongshu_cookie_gen(
    account_file,
    qrcode_callback=None,
    poll_interval: int = 3,
    max_checks: int = 100,
    headless: bool = LOCAL_CHROME_HEADLESS,
):
    if headless:
        xiaohongshu_logger.info(_msg("🖼️", "小红书登录将以无头模式运行，小人会输出终端二维码并保存本地二维码图片"))

    account_path = Path(account_file)
    account_path.parent.mkdir(parents=True, exist_ok=True)

    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=headless, channel="chromium")
        context = await browser.new_context()
        context = await set_init_script(context)
        qrcode_path = None
        qrcode_info = None
        result = _build_login_result(False, "failed", "小红书登录失败", account_file)
        try:
            page = await context.new_page()
            await page.goto(_build_xhs_creator_url("/login"))
            qrcode_info = await _save_xhs_qrcode(page, account_file, qrcode_callback=qrcode_callback)
            qrcode_path = Path(qrcode_info["image_path"])
            xiaohongshu_logger.info(_msg("🧍", "请扫码，小人正在耐心等待登录完成"))

            for _ in range(max_checks):
                if await _is_xhs_login_completed(page):
                    await asyncio.sleep(2)
                    await context.storage_state(path=account_file)
                    if await cookie_auth(account_file):
                        xiaohongshu_logger.success(_msg("🥳", "小红书扫码登录成功，小人开心收工"))
                        result = _build_login_result(True, "success", "小红书扫码登录成功", account_file, qrcode_info, page.url)
                    else:
                        result = _build_login_result(
                            False,
                            "cookie_invalid",
                            "小红书扫码流程结束，但 cookie 校验失败",
                            account_file,
                            qrcode_info,
                            page.url,
                        )
                    return result

                await asyncio.sleep(poll_interval)

            result = _build_login_result(
                False,
                "timeout",
                "等待小红书扫码登录超时",
                account_file,
                qrcode_info,
                page.url,
            )
        except Exception as exc:
            result = _build_login_result(False, "failed", str(exc), account_file, current_url=page.url if "page" in locals() else "")
        finally:
            if remove_qrcode_file(qrcode_path):
                xiaohongshu_logger.info(_msg("🧹", f"临时二维码文件已清理: {qrcode_path}"))
            if not result["success"]:
                xiaohongshu_logger.error(_msg("😢", f"登录失败: {result['message']}"))
            await context.close()
            await browser.close()
        return result


class XiaoHongShuBaseUploader(BaseVideoUploader):
    def __init__(
        self,
        publish_date: datetime | int,
        account_file,
        publish_strategy: str = XIAOHONGSHU_PUBLISH_STRATEGY_IMMEDIATE,
        debug: bool = DEBUG_MODE,
        headless: bool = LOCAL_CHROME_HEADLESS,
        original: bool = False,
        declaration: str = "none",
        repost_source: str = "",
        prepare_only: bool = False,
        draft: bool = False,
    ):
        self.publish_date = publish_date
        self.account_file = str(account_file)
        self.publish_strategy = publish_strategy
        self.debug = debug
        self.date_format = "%Y年%m月%d日 %H:%M"
        self.local_executable_path = LOCAL_CHROME_PATH
        self.headless = headless
        self.original = bool(original)
        self.declaration = (declaration or "none").strip()
        self.repost_source = (repost_source or "").strip()
        self.prepare_only = bool(prepare_only)
        self.draft = bool(draft)

    async def validate_base_args(self):
        if not os.path.exists(self.account_file):
            raise RuntimeError(f"cookie文件不存在，请先完成小红书登录: {self.account_file}")
        if not await cookie_auth(self.account_file):
            raise RuntimeError(f"cookie文件已失效，请先完成小红书登录: {self.account_file}")

        if self.publish_strategy not in {
            XIAOHONGSHU_PUBLISH_STRATEGY_IMMEDIATE,
            XIAOHONGSHU_PUBLISH_STRATEGY_SCHEDULED,
        }:
            raise ValueError(f"不支持的发布策略: {self.publish_strategy}")

        if self.declaration not in XHS_DECLARATION_TYPES:
            raise ValueError(f"不支持的内容类型声明: {self.declaration!r}，可选: {', '.join(XHS_DECLARATION_TYPES)}")
        if self.declaration == "repost" and not self.repost_source:
            raise ValueError("选择 --declaration repost 时必须同时提供 --repost-source")
        if self.original and self.declaration == "repost":
            raise ValueError("原创声明（--original）与来源转载（--declaration repost）不能同时开启")
        if self.draft and self.prepare_only:
            raise ValueError("--draft 与 --prepare-only 不能同时开启")
        if self.draft and self.publish_strategy == XIAOHONGSHU_PUBLISH_STRATEGY_SCHEDULED:
            raise ValueError("--draft 存草稿模式不支持与 --schedule 定时发布同时使用")

        if self.publish_strategy == XIAOHONGSHU_PUBLISH_STRATEGY_SCHEDULED:
            self.publish_date = self.validate_publish_date(self.publish_date)
        else:
            self.publish_date = 0

    async def set_schedule_time_xiaohongshu(self, page: Page, publish_date: datetime):
        xiaohongshu_logger.info(_msg("🕒", f"小人准备设置定时发布时间: {publish_date.strftime(self.date_format)}"))
        await page.locator('.custom-switch-card').filter(has_text="定时发布").locator('.d-switch').click()
        await asyncio.sleep(1)
        publish_date_hour = publish_date.strftime("%Y-%m-%d %H:%M")
        time_input = page.locator('.d-datepicker-input-filter input.d-text')
        await time_input.fill(str(publish_date_hour))
        await asyncio.sleep(1)

    async def set_location(self, page: Page, location: str = "青岛市"):
        if not location:
            return True

        xiaohongshu_logger.info(_msg("📍", f"小人准备设置位置: {location}"))
        loc_ele = await page.wait_for_selector('div.d-text.d-select-placeholder.d-text-ellipsis.d-text-nowrap')
        await loc_ele.click()
        await page.wait_for_timeout(1000)
        await page.keyboard.type(location)
        dropdown_selector = 'div.d-popover.d-popover-default.d-dropdown.--size-min-width-large'
        await page.wait_for_timeout(2000)
        try:
            await page.wait_for_selector(dropdown_selector, timeout=3000)
        except Exception:
            xiaohongshu_logger.warning(_msg("😵", "位置下拉列表没按预期出现，小人继续按旧逻辑查找"))
        await page.wait_for_timeout(1000)
        flexible_xpath = (
            f'//div[contains(@class, "d-popover") and contains(@class, "d-dropdown")]'
            f'//div[contains(@class, "d-options-wrapper")]'
            f'//div[contains(@class, "d-grid") and contains(@class, "d-options")]'
            f'//div[contains(@class, "name") and text()="{location}"]'
        )
        await page.wait_for_timeout(3000)
        try:
            location_option = await page.wait_for_selector(
                flexible_xpath,
                timeout=3000
            )

            if not location_option:
                location_option = await page.wait_for_selector(
                    f'//div[contains(@class, "d-popover") and contains(@class, "d-dropdown")]'
                    f'//div[contains(@class, "d-options-wrapper")]'
                    f'//div[contains(@class, "d-grid") and contains(@class, "d-options")]'
                    f'/div[1]//div[contains(@class, "name") and text()="{location}"]',
                    timeout=2000
                )

            await location_option.scroll_into_view_if_needed()
            await location_option.click()
            xiaohongshu_logger.success(_msg("🥳", f"位置已经设置成 {location}"))
            return True
        except Exception as e:
            xiaohongshu_logger.error(_msg("😢", f"设置位置失败: {e}"))
            try:
                all_options = await page.query_selector_all(
                    '//div[contains(@class, "d-popover") and contains(@class, "d-dropdown")]'
                    '//div[contains(@class, "d-options-wrapper")]'
                    '//div[contains(@class, "d-grid") and contains(@class, "d-options")]'
                    '/div'
                )
                xiaohongshu_logger.debug(_msg("🧍", f"位置下拉里一共找到 {len(all_options)} 个选项"))
                for i, option in enumerate(all_options[:3]):
                    option_text = await option.inner_text()
                    xiaohongshu_logger.debug(_msg("🧾", f"候选位置 {i + 1}: {option_text.strip()[:50]}"))
            except Exception as inner_e:
                xiaohongshu_logger.debug(_msg("😵", f"读取位置候选列表失败: {inner_e}"))
            return False

    async def fill_title(self, page: Page) -> None:
        title_container = page.locator('input[placeholder*="填写标题"]')
        await title_container.fill(self.title[:20])

    async def fill_desc(self, page: Page) -> None:
        if not getattr(self, "desc", ""):
            return

        desc = page.locator('p[data-placeholder*="输入正文描述"]')
        await desc.click()
        await page.keyboard.press("Backspace")
        await page.keyboard.press("Control+KeyA")
        await page.keyboard.press("Delete")
        await page.keyboard.type(self.desc)
        await page.keyboard.press("Enter")

    async def fill_tags(self, page: Page) -> None:
        if not getattr(self, "tags", None):
            return

        # 小红书标签上限为 10 个，超过会导致死循环卡住发布
        max_tags = 10
        if len(self.tags) > max_tags:
            xiaohongshu_logger.warning(
                _msg("🏷️", f"标签数量 {len(self.tags)} 超过小红书上限 {max_tags}，只取前 {max_tags} 个: {self.tags[:max_tags]}")
            )
            self.tags = self.tags[:max_tags]

        if not getattr(self, "desc", ""):
            desc = page.locator('p[data-placeholder*="输入正文描述"]')
            await desc.click()

        for tag in self.tags:  # 循环处理所有 tags
            # 话题候选下拉框依赖小红书联想接口实时返回，网络抖动/无匹配时会等不到。
            # 标签是可选增强项：等不到候选框就跳过该标签继续，不让整条发布因此失败。
            try:
                await page.keyboard.type("#" + tag, delay=30)
                await page.locator('#creator-editor-topic-container').wait_for(
                    state="visible",
                    timeout=6000
                )
                first_item = page.locator('#creator-editor-topic-container .item').first
                await first_item.wait_for(state="visible", timeout=4000)
                await first_item.click()
            except Exception as exc:
                xiaohongshu_logger.warning(
                    _msg("🏷️", f"话题『{tag}』未出现候选，跳过该标签继续发布: {exc}")
                )
                # 清掉已键入但未成词的 "#tag" 文本，避免它残留进正文
                for _ in range(len("#" + tag)):
                    await page.keyboard.press("Backspace")
                continue

    async def fill_meta(self, page: Page) -> None:
        await self.fill_title(page)
        await self.fill_desc(page)
        await self.fill_tags(page)

    async def set_original_declaration(self, page: Page) -> None:
        """开启小红书「原创声明」开关并自动勾选协议、点击「声明原创」。"""
        if not self.original:
            return

        wrapper = page.locator(".original-wrapper").first
        await wrapper.wait_for(state="visible", timeout=10000)
        await wrapper.scroll_into_view_if_needed()

        if await wrapper.locator(".d-switch-simulator.checked").count():
            xiaohongshu_logger.info(_msg("🧾", "原创声明已处于开启状态"))
            return

        switch = wrapper.locator(".d-switch").first
        if not await switch.count():
            switch = wrapper.locator("input[type='checkbox']").first
        await switch.click(force=True)

        modal = page.locator(".originalContainer").first
        await modal.wait_for(state="visible", timeout=8000)

        # 精确点击复选框方块，避免点中中间的《原创声明须知》链接导致打开协议页。
        checkbox_sim = modal.locator(".d-checkbox-simulator").first
        if await checkbox_sim.count():
            cls = await checkbox_sim.get_attribute("class") or ""
            if "unchecked" in cls or "checked" not in cls:
                await checkbox_sim.click(force=True)
        else:
            await modal.locator("input[type='checkbox']").first.check(force=True)

        confirm_btn = modal.locator("button").filter(has_text=re.compile(r"^声明原创$")).first
        if not await confirm_btn.count():
            confirm_btn = page.get_by_role("button", name="声明原创").first
        await confirm_btn.wait_for(state="visible", timeout=6000)

        deadline = time.monotonic() + 8.0
        while time.monotonic() < deadline:
            cls = await confirm_btn.get_attribute("class") or ""
            if "disabled" not in cls.split() and not await confirm_btn.is_disabled():
                break
            await asyncio.sleep(0.25)

        await confirm_btn.click()
        await modal.wait_for(state="hidden", timeout=10000)
        if not await wrapper.locator(".d-switch-simulator.checked").count():
            raise RuntimeError("点击「声明原创」后开关仍未开启，请检查小红书账号是否满足原创声明条件")
        xiaohongshu_logger.success(_msg("🧾", "原创声明已自动开启并确认"))

    async def set_content_declaration(self, page: Page) -> None:
        """按 --declaration 自主设置「添加内容类型声明」；默认为 none 时不操作。"""
        if self.declaration == "none":
            return

        label = XHS_DECLARATION_LABELS[self.declaration]
        trigger = page.locator(".declaration-control").first
        if not await trigger.count():
            trigger = page.get_by_text("添加内容类型声明", exact=False).first
        await trigger.scroll_into_view_if_needed()
        await trigger.click(force=True)
        await page.wait_for_timeout(1000)

        if self.declaration in ("self-shot", "repost"):
            parent_item = page.locator(".d-dropdown .d-option").filter(has_text=re.compile(r"^内容来源声明$")).last
            if await parent_item.count():
                try:
                    await parent_item.hover()
                except Exception:
                    pass
                await parent_item.click(force=True)
            else:
                await _js_click_by_text(page, "内容来源声明")
            await page.wait_for_timeout(800)

        option = page.locator(".d-dropdown .d-option").filter(has_text=re.compile(rf"^{re.escape(label)}$")).last
        if await option.count():
            await option.click(force=True)
        else:
            clicked = await _js_click_by_text(page, label)
            if not clicked:
                raise RuntimeError(f"未在内容类型声明下拉菜单中找到选项: {label}")
        await page.wait_for_timeout(1000)

        if self.declaration == "repost":
            source_input = page.get_by_placeholder("请输入媒体名称").first
            await source_input.wait_for(state="visible", timeout=8000)
            await source_input.click()
            await source_input.fill(self.repost_source)
            await page.wait_for_timeout(400)
            confirm = page.get_by_role("button", name="确认").first
            try:
                await confirm.wait_for(state="visible", timeout=5000)
                await confirm.click()
            except Exception:
                await _js_click_by_text(page, "确认")
            await page.wait_for_timeout(800)
            xiaohongshu_logger.success(_msg("🧾", f"内容类型声明已设置：来源转载（{self.repost_source}）"))
        else:
            xiaohongshu_logger.success(_msg("🧾", f"内容类型声明已设置：{label}"))

    async def check_original_declaration(self, page: Page) -> None:
        """统一执行原创声明与内容类型声明（均显式受参数控制，不再硬编码填空白转载来源）。"""
        await self.set_original_declaration(page)
        await self.set_content_declaration(page)

    async def _find_publish_button(self, page: Page, target_label: str):
        """优先命中 2026 版 <xhs-publish-btn> 阴影 DOM 内的提交按钮，避免被页面末尾隐藏按钮干扰。"""
        candidates = [
            page.locator(f'xhs-publish-btn >> button:has-text("{target_label}")').first,
            page.locator("xhs-publish-btn >> button").filter(has_text=re.compile(rf"^{re.escape(target_label)}$")).first,
            page.locator("button:visible").filter(has_text=re.compile(rf"^{re.escape(target_label)}$")).last,
            page.locator(f'button:has-text("{target_label}"):visible').last,
        ]
        for candidate in candidates:
            if await candidate.count():
                try:
                    if await candidate.is_visible():
                        return candidate
                except Exception:
                    continue
        return None

    async def _submit_publish(self, page: Page, *, kind_label: str, timeout: int = 45) -> str:
        """点击真实发布按钮并有界等待成功跳转，避免无上限死循环或命中隐藏按钮。"""
        target_label = "定时发布" if self.publish_strategy == XIAOHONGSHU_PUBLISH_STRATEGY_SCHEDULED else "发布"
        deadline = time.monotonic() + timeout
        clicks = 0

        while time.monotonic() < deadline:
            if "/publish/success" in page.url:
                xiaohongshu_logger.success(_msg("🥳", f"{kind_label}发布成功，小人开心收工"))
                return page.url

            if clicks < 3:
                host = page.locator("xhs-publish-btn").first
                if await host.count():
                    submit_disabled = await host.get_attribute("submit-disabled")
                    if submit_disabled == "true":
                        counter_hint = await page.evaluate(
                            """() => {
                                const bodyLen = (document.querySelector('.tiptap.ProseMirror')?.innerText || '').length;
                                const titleLen = (document.querySelector('input[placeholder*="填写标题"]')?.value || '').length;
                                return `title_len=${titleLen}, editor_len=${bodyLen}`;
                            }"""
                        )
                        raise RuntimeError(f"小红书「{target_label}」按钮处于禁用状态（{counter_hint}），请检查标题/正文长度或必填项")

                btn = await self._find_publish_button(page, target_label)
                if btn is not None and not await btn.is_disabled():
                    await btn.click()
                    clicks += 1
                    xiaohongshu_logger.info(_msg("🏃", f"已点击「{target_label}」（第 {clicks} 次），等待平台确认"))
                else:
                    xiaohongshu_logger.debug(_msg("🧍", f"暂未找到可点击的「{target_label}」按钮，继续等待"))

            try:
                await page.wait_for_url(XHS_PUBLISH_SUCCESS_URL_PATTERN, timeout=8000)
                xiaohongshu_logger.success(_msg("🥳", f"{kind_label}发布成功，小人开心收工"))
                return page.url
            except Exception:
                if "/publish/success" in page.url:
                    xiaohongshu_logger.success(_msg("🥳", f"{kind_label}发布成功，小人开心收工"))
                    return page.url
                toast = page.locator(".d-toast, .toast, [class*='toast']").filter(has_text=re.compile(r"发布成功|定时发布成功")).first
                if await toast.count():
                    try:
                        if await toast.is_visible():
                            xiaohongshu_logger.success(_msg("🥳", f"检测到「发布成功」提示，{kind_label}已提交"))
                            await asyncio.sleep(1.5)
                            return page.url
                    except Exception:
                        pass
                await asyncio.sleep(1.0)

        raise TimeoutError(
            f"等待小红书{kind_label}发布确认超时（当前 URL: {page.url}）。"
            "请先执行 `sau xiaohongshu verify` 核对后台笔记管理，切勿盲目重发。"
        )

    async def _save_draft(self, page: Page, *, kind_label: str, target: str = "image", timeout: int = 25) -> str:
        """点击「暂存离开」将图文/视频保存至持久化本地 IndexedDB 草稿箱，并刷新复核草稿箱计数。"""
        btn = await self._find_publish_button(page, "暂存离开")
        if btn is None:
            fallback = page.locator("button").filter(has_text=re.compile(r"^暂存离开$")).last
            if await fallback.count() and await fallback.is_visible():
                btn = fallback
        if btn is None:
            raise RuntimeError("未找到小红书「暂存离开」草稿按钮，无法保存草稿")
        await btn.scroll_into_view_if_needed()
        await btn.click()
        xiaohongshu_logger.info(_msg("💾", f"已点击「暂存离开」，正在保存{kind_label}草稿"))

        saved_toast_seen = False
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            toast = page.locator(".d-toast, .toast, [class*='toast']").filter(
                has_text=re.compile(r"保存成功|暂存成功|已保存|已存入草稿")
            ).first
            if await toast.count():
                try:
                    if await toast.is_visible():
                        saved_toast_seen = True
                        break
                except Exception:
                    pass
            if "/new/note-manager" in page.url or "/publish/draft" in page.url:
                saved_toast_seen = True
                break
            await asyncio.sleep(0.5)

        # 等待 IndexedDB (draft-database-v1) 落盘并刷新发布页核验草稿箱(N)
        await asyncio.sleep(2.0)
        verify_url = _build_xhs_creator_url(f"/publish/publish?from=homepage&target={target}")
        draft_count: int | None = None
        try:
            await page.goto(verify_url, wait_until="domcontentloaded", timeout=30000)
            await page.wait_for_timeout(3000)
            draft_count = await _read_xhs_draft_count(page)
        except Exception:
            pass

        profile_dir = resolve_xhs_profile_dir(self.account_file)
        if draft_count is not None and draft_count >= 1:
            xiaohongshu_logger.success(
                _msg(
                    "🥳",
                    f"小红书{kind_label}已持久化存入本地草稿箱（草稿箱({draft_count})，目录: {profile_dir}），"
                    "可运行 `sau xiaohongshu open-draft --account <name>` 打开窗口手动点发布",
                )
            )
            return page.url
        if saved_toast_seen:
            xiaohongshu_logger.warning(
                _msg(
                    "⚠️",
                    f"已捕获保存成功提示，但刷新后草稿箱计数为 {draft_count}（目录: {profile_dir}），请执行 `sau xiaohongshu open-draft` 检查",
                )
            )
            return page.url

        raise RuntimeError(
            f"点击「暂存离开」后未检测到保存成功提示且草稿箱计数为 {draft_count}（当前 URL: {page.url}）"
        )


class XiaoHongShuVideo(XiaoHongShuBaseUploader):
    def __init__(
        self,
        title,
        file_path,
        tags,
        publish_date: datetime | int,
        account_file,
        thumbnail_path=None,
        desc: str | None = None,
        publish_strategy: str = XIAOHONGSHU_PUBLISH_STRATEGY_IMMEDIATE,
        debug: bool = DEBUG_MODE,
        headless: bool = LOCAL_CHROME_HEADLESS,
        original: bool = False,
        declaration: str = "none",
        repost_source: str = "",
        prepare_only: bool = False,
        draft: bool = False,
    ):
        super().__init__(
            publish_date=publish_date,
            account_file=account_file,
            publish_strategy=publish_strategy,
            debug=debug,
            headless=headless,
            original=original,
            declaration=declaration,
            repost_source=repost_source,
            prepare_only=prepare_only,
            draft=draft,
        )
        self.title = title
        self.file_path = file_path
        self.tags = tags or []
        self.thumbnail_path = thumbnail_path
        self.desc = desc or ""

    async def validate_upload_args(self):
        await self.validate_base_args()
        if not self.title or not str(self.title).strip():
            raise ValueError("视频模式下，title 是必须的")

        self.file_path = str(self.validate_video_file(self.file_path))
        if self.thumbnail_path:
            self.thumbnail_path = str(self.validate_image_file(self.thumbnail_path))

    async def handle_upload_error(self, page: Page):
        xiaohongshu_logger.warning(_msg("😵", "视频上传摔了一跤，小人马上重新上传"))
        await page.locator('div.progress-div [class^="upload-btn-input"]').set_input_files(self.file_path)

    async def set_thumbnail(self, page: Page, thumbnail_path: str):
        if not thumbnail_path:
            return

        xiaohongshu_logger.info(_msg("🖼️", "小人准备设置封面"))

        # 封面设置为增强步骤：失败时记 warning 跳过、继续发布（用视频首帧兜底）。
        try:
            # 发布页封面区域内嵌，点击 div.upload-cover 打开封面弹窗（d-modal）。
            cover_section = page.locator("text=设置封面").first
            try:
                await cover_section.scroll_into_view_if_needed(timeout=5000)
            except Exception:
                pass
            await page.wait_for_timeout(2000)

            # 1. 点击 div.upload-cover 打开封面弹窗
            upload_cover = page.locator("div.upload-cover").first
            if not await upload_cover.count():
                upload_cover = page.locator("div.cover-plugin-preview div.default.pointer").first
            await upload_cover.click(force=True)
            await page.wait_for_timeout(3000)

            # 2. 切换到「上传封面」tab（默认在「截取封面」）
            upload_tab = page.get_by_text("上传封面", exact=True).first
            await upload_tab.wait_for(state="visible", timeout=10000)
            await upload_tab.click()
            await page.wait_for_timeout(2000)

            # 3. 找到图片 file input（parent class: upload-wrapper）并上传
            file_input = page.locator('div.upload-wrapper input[type="file"][accept*="image"]').first
            if not await file_input.count():
                file_input = page.locator('input[type="file"][accept*="image"]').last
            await file_input.set_input_files(thumbnail_path)
            await page.wait_for_timeout(4000)  # 等图片加载+裁剪渲染

            # 4. 点「确定」按钮
            modal_footer = page.locator("div.d-modal-footer")
            confirm = modal_footer.get_by_text("确定", exact=True).first
            if not await confirm.count():
                confirm = page.get_by_role("button", name="确定").first
            await confirm.wait_for(state="visible", timeout=10000)
            await confirm.click()

            # 5. 等弹窗关闭
            modal = page.locator("div.d-modal")
            try:
                await modal.first.wait_for(state="hidden", timeout=15000)
            except Exception:
                pass
            xiaohongshu_logger.success(_msg("🥳", "封面已经设置完成"))
        except Exception as exc:
            xiaohongshu_logger.warning(_msg("🖼️", f"封面设置失败，跳过该步骤继续发布（用视频首帧）：{exc}"))
            try:
                await page.keyboard.press("Escape")
                await page.wait_for_timeout(500)
            except Exception:
                pass

    async def upload_video_content(self, page: Page) -> None:
        xiaohongshu_logger.info(_msg("🏃", f"小人开始搬运视频: {self.title}.mp4"))
        xiaohongshu_logger.info(_msg("🧭", "小人正在赶往视频发布页"))
        publish_url = _build_xhs_creator_url(
            "/publish/publish?from=homepage&target=video"
        )
        await page.goto(publish_url)
        await page.wait_for_url(publish_url)
        await page.locator("div[class^='upload-content'] input[class='upload-input']").set_input_files(self.file_path)

        while True:
            try:
                upload_input = await page.wait_for_selector('input.upload-input', timeout=3000)
                preview_new = await upload_input.query_selector(
                    'xpath=following-sibling::div[contains(@class, "preview-new")]')
                if preview_new:
                    # 获取整个预览区域的文本，更鲁棒地判断上传状态
                    all_text = await preview_new.inner_text()
                    upload_success = any(keyword in all_text for keyword in ['上传成功', '分辨率', '重新上传', '编辑封面', '已上传', '已选择', '100%'])
                    
                    if not upload_success:
                        # 检查是否有特定的状态码或百分比
                        stage_elements = await preview_new.query_selector_all('div.stage')
                        for stage in stage_elements:
                            text_content = await page.evaluate('(element) => element.textContent', stage)
                            if '上传成功' in text_content or '分辨率' in text_content:
                                upload_success = True
                                break
                    
                    if upload_success:
                        xiaohongshu_logger.success(_msg("🥳", "视频已经传完啦"))
                        break
                    
                    if self.debug:
                        normalized_text = all_text.strip().replace("\n", " ")
                        xiaohongshu_logger.debug(_msg("🧍", f"预览区域内容: {normalized_text}"))
                    xiaohongshu_logger.debug(_msg("🧍", "还没看到上传成功标识，小人继续等一会"))
                else:
                    # 尝试检查标题输入框是否已经出现，如果是，说明已经进入编辑状态
                    title_container = page.locator('input[placeholder*="填写标题"]')
                    if await title_container.count() > 0 and await title_container.is_visible():
                        xiaohongshu_logger.success(_msg("🥳", "虽然没看到预览区，但标题框出来了，小人继续"))
                        break
                    xiaohongshu_logger.debug(_msg("🧍", "还没拿到预览区域，小人继续等一会"))
            except Exception as e:
                xiaohongshu_logger.debug(_msg("😵", f"上传状态还没稳定下来，小人继续观察: {e}"))
            await asyncio.sleep(2)

        xiaohongshu_logger.info(_msg("✍️", "小人开始填标题、描述和话题"))
        await self.fill_meta(page)

        await self.set_thumbnail(page, self.thumbnail_path)

        # await self.set_location(page, "青岛市")

        await self.check_original_declaration(page)

        if self.publish_strategy == XIAOHONGSHU_PUBLISH_STRATEGY_SCHEDULED and self.publish_date != 0:
            await self.set_schedule_time_xiaohongshu(page, self.publish_date)

        if self.prepare_only:
            xiaohongshu_logger.success(_msg("🧪", "prepare-only 模式完成：视频与表单已填写，未点击发布"))
            return

        if self.draft:
            await self._save_draft(page, kind_label="视频", target="video")
            return

        await self._submit_publish(page, kind_label="视频")

    async def upload(self, playwright: Playwright) -> None:
        xiaohongshu_logger.info(_msg("🧍", "小人先检查 cookie、视频文件、封面和发布时间"))
        await self.validate_upload_args()
        xiaohongshu_logger.info(_msg("🥳", "上传前检查通过"))
        if self.draft:
            context, _ = await _launch_xhs_persistent_context(
                playwright, self.account_file, headless=self.headless
            )
            try:
                page = context.pages[0] if context.pages else await context.new_page()
                await self.upload_video_content(page)
                await context.storage_state(path=self.account_file)
                xiaohongshu_logger.success(_msg("🥳", "cookie 与持久化草稿配置已更新"))
            finally:
                await context.close()
            return

        browser = await _launch_xhs_browser(playwright, headless=self.headless)
        context = await browser.new_context(
            permissions=["geolocation"],
            storage_state=self.account_file,
        )
        context = await set_init_script(context)

        try:
            page = await context.new_page()
            await self.upload_video_content(page)
            await context.storage_state(path=self.account_file)
            xiaohongshu_logger.success(_msg("🥳", "cookie 更新完毕"))
        finally:
            await context.close()
            await browser.close()

    async def xiaohongshu_upload_video(self):
        async with async_playwright() as playwright:
            await self.upload(playwright)

    async def main(self):
        await self.xiaohongshu_upload_video()


class XiaoHongShuNote(XiaoHongShuBaseUploader):
    def __init__(
        self,
        image_paths,
        note,
        tags,
        publish_date: datetime | int,
        account_file,
        title: str | None = None,
        desc: str | None = None,
        publish_strategy: str = XIAOHONGSHU_PUBLISH_STRATEGY_IMMEDIATE,
        debug: bool = DEBUG_MODE,
        headless: bool = LOCAL_CHROME_HEADLESS,
        original: bool = False,
        declaration: str = "none",
        repost_source: str = "",
        prepare_only: bool = False,
        draft: bool = False,
    ):
        super().__init__(
            publish_date=publish_date,
            account_file=account_file,
            publish_strategy=publish_strategy,
            debug=debug,
            headless=headless,
            original=original,
            declaration=declaration,
            repost_source=repost_source,
            prepare_only=prepare_only,
            draft=draft,
        )
        self.image_paths = image_paths
        self.note = note or ""
        self.tags = tags or []
        self.desc = desc if desc is not None else self.note
        self.title = title or ((self.desc or self.note)[:20] if (self.desc or self.note) else "")

    async def validate_upload_args(self):
        await self.validate_base_args()
        if not self.image_paths:
            raise ValueError("图文模式下，图片是必须的")
        if not self.title or not str(self.title).strip():
            raise ValueError("图文模式下，title 是必须的")

        if isinstance(self.image_paths, (str, Path)):
            self.image_paths = [self.image_paths]

        normalized_image_paths = []
        for image_path in self.image_paths:
            normalized_image_paths.append(str(self.validate_image_file(image_path)))
        self.image_paths = normalized_image_paths

    async def upload_note_content(self, page: Page) -> None:
        xiaohongshu_logger.info(_msg("🏃", f"小人开始搬运图文，共 {len(self.image_paths)} 张图片"))
        xiaohongshu_logger.info(_msg("🧭", "小人正在赶往图文发布页"))
        publish_url = _build_xhs_creator_url(
            "/publish/publish?from=homepage&target=image"
        )
        await page.goto(publish_url)
        await page.wait_for_url(publish_url)

        upload_input = None
        for selector in (
            "input.upload-input[type='file']",
            "div[class^='upload-content'] input[class='upload-input']",
            'input[type="file"][accept*=".png"]',
            'input[type="file"][accept*="image"]',
            'input[type="file"]',
        ):
            candidate = page.locator(selector).first
            if await candidate.count():
                upload_input = candidate
                break
        if upload_input is None:
            upload_input = page.locator("input.upload-input[type='file']").first

        await upload_input.wait_for(state="attached", timeout=30000)
        xiaohongshu_logger.info(_msg("📤", "小人正在上传图片"))
        await upload_input.set_input_files(self.image_paths)

        title_deadline = time.monotonic() + 60.0
        while time.monotonic() < title_deadline:
            try:
                title_container = page.locator('input[placeholder*="填写标题"]').first
                await title_container.wait_for(state="visible", timeout=3000)
                break
            except Exception:
                xiaohongshu_logger.debug(_msg("🧍", "图文素材还在上传，小人继续等一会"))
                await asyncio.sleep(1)
        else:
            raise TimeoutError("等待小红书图文编辑表单出现超时")

        # 等全部 N 张图片预览加载完成，避免首图刚出就点发布导致后图丢失。
        expected_images = len(self.image_paths)
        img_deadline = time.monotonic() + 60.0
        while time.monotonic() < img_deadline:
            loaded_count = await page.evaluate(
                """() => [...document.querySelectorAll('.img-container img.preview, img.preview')].filter(
                    img => img.complete && img.naturalWidth > 0
                ).length"""
            )
            if loaded_count >= expected_images:
                xiaohongshu_logger.success(_msg("🥳", f"全部 {loaded_count}/{expected_images} 张图文素材已就绪"))
                break
            await asyncio.sleep(1)
        else:
            xiaohongshu_logger.warning(_msg("⚠️", f"等待 {expected_images} 张图片预览超时，继续后续填写"))

        xiaohongshu_logger.info(_msg("✍️", "小人开始填标题、描述和话题"))
        await self.fill_meta(page)

        await self.check_original_declaration(page)

        if self.publish_strategy == XIAOHONGSHU_PUBLISH_STRATEGY_SCHEDULED and self.publish_date != 0:
            await self.set_schedule_time_xiaohongshu(page, self.publish_date)

        if self.prepare_only:
            xiaohongshu_logger.success(_msg("🧪", "prepare-only 模式完成：图片、标题、正文、话题与声明已填写，未点击发布"))
            return

        if self.draft:
            await self._save_draft(page, kind_label="图文", target="image")
            return

        await self._submit_publish(page, kind_label="图文")

    async def upload(self, playwright: Playwright) -> None:
        xiaohongshu_logger.info(_msg("🧍", "小人先检查 cookie、图片和发布时间"))
        await self.validate_upload_args()
        xiaohongshu_logger.info(_msg("🥳", "图文上传前检查通过"))
        if self.draft:
            context, _ = await _launch_xhs_persistent_context(
                playwright, self.account_file, headless=self.headless
            )
            try:
                page = context.pages[0] if context.pages else await context.new_page()
                await self.upload_note_content(page)
                await context.storage_state(path=self.account_file)
                xiaohongshu_logger.success(_msg("🥳", "cookie 与持久化草稿配置已更新"))
            finally:
                await context.close()
            return

        browser = await _launch_xhs_browser(playwright, headless=self.headless)
        context = await browser.new_context(
            permissions=["geolocation"],
            storage_state=self.account_file,
        )
        context = await set_init_script(context)

        try:
            page = await context.new_page()
            await self.upload_note_content(page)
            await context.storage_state(path=self.account_file)
            xiaohongshu_logger.success(_msg("🥳", "cookie 更新完毕"))
        finally:
            await context.close()
            await browser.close()

    async def xiaohongshu_upload_note(self):
        async with async_playwright() as playwright:
            await self.upload(playwright)

    async def main(self):
        await self.xiaohongshu_upload_note()


def _summarize_xhs_note(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(item.get("id") or ""),
        "title": str(item.get("display_title") or item.get("title") or "").strip(),
        "time": str(item.get("time") or "").strip(),
        "type": str(item.get("type") or "").strip(),
        "tab_status": item.get("tab_status"),
        "permission_code": item.get("permission_code"),
        "permission_msg": str(item.get("permission_msg") or "").strip(),
    }


def filter_xhs_notes(
    notes: list[dict[str, Any]],
    *,
    title: str | None = None,
    note_id: str | None = None,
) -> list[dict[str, Any]]:
    needle_title = (title or "").strip().lower()
    needle_id = (note_id or "").strip()
    matches: list[dict[str, Any]] = []
    for raw in notes:
        if not isinstance(raw, dict):
            continue
        summary = _summarize_xhs_note(raw)
        id_ok = (not needle_id) or (summary["id"] == needle_id)
        title_ok = (not needle_title) or (needle_title in summary["title"].lower())
        if id_ok and title_ok:
            matches.append(summary)
    return matches


async def verify_xiaohongshu_note(
    account_file,
    *,
    title: str | None = None,
    note_id: str | None = None,
    headless: bool = True,
) -> dict[str, Any]:
    """只读访问小红书创作服务平台「笔记管理」，核验作品是否已进入后台列表（含审核中/已发布）。"""
    account_path = Path(account_file)
    if not account_path.is_file():
        raise RuntimeError(f"cookie文件不存在，请先完成小红书登录: {account_path}")

    captured_notes: list[dict[str, Any]] = []
    api_total: int | None = None

    async with async_playwright() as playwright:
        browser = await _launch_xhs_browser(playwright, headless=headless)
        try:
            context = await browser.new_context(storage_state=str(account_path))
            context = await set_init_script(context)
            page = await context.new_page()

            async def _on_response(response):
                nonlocal api_total
                if XHS_NOTE_POSTED_API_FRAGMENT not in response.url:
                    return
                try:
                    payload = await response.json()
                    data = payload.get("data") if isinstance(payload, dict) else None
                    if isinstance(data, dict) and isinstance(data.get("notes"), list):
                        captured_notes.extend(data["notes"])
                        if isinstance(data.get("total"), int):
                            api_total = data["total"]
                except Exception:
                    pass

            page.on("response", _on_response)
            await page.goto(
                _build_xhs_creator_url(XHS_NOTE_MANAGER_URL_PATH),
                wait_until="domcontentloaded",
                timeout=45000,
            )

            deadline = time.monotonic() + 15.0
            while time.monotonic() < deadline:
                if page.url.startswith(_build_xhs_creator_url("/login")):
                    raise RuntimeError(f"小红书登录态已失效，请重新登录: {account_path}")
                if captured_notes:
                    break
                await asyncio.sleep(0.5)

            account_name = await page.evaluate(
                """() => {
                    const el = document.querySelector('.user-info, .name-box, .creator-name');
                    return el ? (el.innerText || '').trim().split('\\n')[0] : '';
                }"""
            )
            # 若首页全部列表超过第 1 页且未命中，可继续向下滚动一次加载下一页（只读）。
            matches = filter_xhs_notes(captured_notes, title=title, note_id=note_id)
            if (title or note_id) and not matches and captured_notes:
                await page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
                await page.wait_for_timeout(2500)
                matches = filter_xhs_notes(captured_notes, title=title, note_id=note_id)

            has_query = bool((title or "").strip() or (note_id or "").strip())
            return {
                "success": True,
                "verified": bool(matches) if has_query else bool(captured_notes),
                "platform": "xiaohongshu",
                "account_name": account_name,
                "checked_count": len(captured_notes),
                "total_notes": api_total,
                "matched_count": len(matches),
                "query": {"title": title, "note_id": note_id},
                "matches": matches[:20],
            }
        finally:
            await browser.close()


async def open_xiaohongshu_draft_box(
    account_file: str | Path,
    *,
    target: str = "image",
    timeout: int = 600,
) -> dict[str, Any]:
    """用持久化浏览器配置打开小红书网页版创作者中心草稿箱，方便本人直接核对并手动点发布。"""
    account_path = Path(account_file).expanduser().resolve()
    if not account_path.is_file():
        raise RuntimeError(f"cookie文件不存在，请先完成小红书登录: {account_path}")
    if target not in ("image", "video"):
        raise ValueError("target 必须为 image 或 video")

    async with async_playwright() as playwright:
        context, profile_dir = await _launch_xhs_persistent_context(
            playwright, account_path, headless=False
        )
        try:
            page = context.pages[0] if context.pages else await context.new_page()
            publish_url = _build_xhs_creator_url(f"/publish/publish?from=homepage&target={target}")
            await page.goto(publish_url, wait_until="domcontentloaded", timeout=45000)
            await page.wait_for_timeout(3000)

            draft_count = await _read_xhs_draft_count(page)
            xiaohongshu_logger.info(
                _msg("📂", f"已打开小红书持久化草稿箱窗口（草稿箱({draft_count if draft_count is not None else '?'})，目录: {profile_dir}）")
            )
            # 若草稿箱有稿件，自动帮用户点开「草稿箱(N)」列表
            if draft_count and draft_count >= 1:
                try:
                    draft_tab = page.locator("div, span, button, a").filter(
                        has_text=re.compile(r"^草稿箱\s*\(\d+\)$")
                    ).first
                    if await draft_tab.count():
                        await draft_tab.click(force=True)
                        await page.wait_for_timeout(1200)
                        xiaohongshu_logger.info(_msg("👆", "已自动展开草稿箱列表，请在浏览器窗口中点开草稿并手动点击「发布」"))
                except Exception:
                    pass

            published = False
            deadline = time.monotonic() + max(10, int(timeout))
            while time.monotonic() < deadline:
                if page.is_closed():
                    break
                if "/publish/success" in page.url:
                    published = True
                    xiaohongshu_logger.success(_msg("🥳", f"检测到小红书手动发布成功: {page.url}"))
                    await asyncio.sleep(2.0)
                    break
                await asyncio.sleep(1.0)

            try:
                await context.storage_state(path=str(account_path))
            except Exception:
                pass
            return {
                "success": True,
                "published": published,
                "draft_count": draft_count,
                "profile_dir": str(profile_dir),
                "url": "" if page.is_closed() else page.url,
            }
        finally:
            try:
                await context.close()
            except Exception:
                pass
