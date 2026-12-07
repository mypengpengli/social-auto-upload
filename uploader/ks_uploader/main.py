# -*- coding: utf-8 -*-
from __future__ import annotations

import asyncio
import inspect
import json
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from patchright.async_api import Page
from patchright.async_api import Playwright
from patchright.async_api import async_playwright

from conf import DEBUG_MODE, LOCAL_CHROME_HEADLESS, LOCAL_CHROME_PATH
from uploader.base_video import BaseVideoUploader
from utils.base_social_media import set_init_script
from utils.files_times import get_absolute_path
from utils.login_qrcode import build_login_qrcode_path
from utils.login_qrcode import decode_qrcode_from_path
from utils.login_qrcode import print_terminal_qrcode
from utils.login_qrcode import remove_qrcode_file
from utils.login_qrcode import save_data_url_image
from utils.log import kuaishou_logger

KUAISHOU_UPLOAD_URL = "https://cp.kuaishou.com/article/publish/video"
KUAISHOU_MANAGE_LIST_URL = "https://cp.kuaishou.com/article/manage/video"
KUAISHOU_MANAGE_URL = "https://cp.kuaishou.com/article/manage/video?status=2&from=publish"
KUAISHOU_LOGIN_URL = "https://passport.kuaishou.com/pc/account/login/?sid=kuaishou.web.cp.api&callback=https%3A%2F%2Fcp.kuaishou.com%2Frest%2Finfra%2Fsts%3FfollowUrl%3Dhttps%253A%252F%252Fcp.kuaishou.com%252Farticle%252Fpublish%252Fvideo%26setRootDomain%3Dtrue"
KUAISHOU_UPLOAD_URL_PATTERN = "**/article/publish/video**"
KUAISHOU_MANAGE_URL_PATTERN = "**/article/manage/video?status=2&from=publish**"
KUAISHOU_COOKIE_INVALID_SELECTOR = "div.names div.container div.name:text('机构服务')"
KUAISHOU_PUBLISH_STRATEGY_IMMEDIATE = "immediate"
KUAISHOU_PUBLISH_STRATEGY_SCHEDULED = "scheduled"
KUAISHOU_UPLOAD_TIMEOUT_SECONDS = 480
KUAISHOU_PUBLISH_ATTEMPTS = 3
KUAISHOU_NOTE_MAX_IMAGES = 31
KUAISHOU_NOTE_MAX_CHARS = 500
KUAISHOU_NOTE_PUBLISH_WAIT_SECONDS = 45
KUAISHOU_BEIJING_TZ = timezone(timedelta(hours=8))

KUAISHOU_DECLARATION_LABELS = {
    "ai": "内容为AI生成",
    "entertainment": "演绎情节，仅供娱乐",
    "personal": "个人观点，仅供参考",
    "network": "素材来源于网络",
}
KUAISHOU_DECLARATION_ALIASES = {
    "": None,
    "none": None,
    "ai": "内容为AI生成",
    "entertainment": "演绎情节，仅供娱乐",
    "fiction": "演绎情节，仅供娱乐",
    "personal": "个人观点，仅供参考",
    "opinion": "个人观点，仅供参考",
    "network": "素材来源于网络",
    "internet": "素材来源于网络",
    "web": "素材来源于网络",
}
KUAISHOU_VISIBILITY_LABELS = {
    "public": "所有人可见",
    "friends": "好友可见",
    "private": "仅自己可见",
}
KUAISHOU_MANAGE_STATUS_TABS = {
    "all": "全部作品",
    "published": "已发布",
    "pending": "待发布",
    "rejected": "未通过",
}
KUAISHOU_SECURITY_KEYWORDS = (
    "安全验证",
    "滑块验证",
    "滑动拼图",
    "向右拖动滑块",
    "手机验证",
    "短信验证码",
    "身份验证",
    "请完成验证",
)


def normalize_kuaishou_declaration(value: str | None) -> str | None:
    """将快手作者声明别名或中文原文规范化为下拉框完整标签；空值或 none 返回 None。"""
    if value is None:
        return None
    raw = str(value).strip()
    if not raw:
        return None
    lowered = raw.lower()
    if lowered in KUAISHOU_DECLARATION_ALIASES:
        return KUAISHOU_DECLARATION_ALIASES[lowered]
    if raw in KUAISHOU_DECLARATION_LABELS.values():
        return raw
    allowed = ", ".join(
        [f"{k}({v})" for k, v in KUAISHOU_DECLARATION_LABELS.items()] + ["none"]
    )
    raise ValueError(f"不支持的快手作者声明: {value!r}，可选: {allowed}")


def normalize_kuaishou_visibility(value: str | None) -> str:
    """将快手查看权限规范化为 public / friends / private。"""
    if value is None or not str(value).strip():
        return "public"
    raw = str(value).strip()
    lowered = raw.lower()
    if lowered in KUAISHOU_VISIBILITY_LABELS:
        return lowered
    for key, label in KUAISHOU_VISIBILITY_LABELS.items():
        if raw == label:
            return key
    allowed = ", ".join(f"{k}({v})" for k, v in KUAISHOU_VISIBILITY_LABELS.items())
    raise ValueError(f"不支持的快手查看权限: {value!r}，可选: {allowed}")


def compose_kuaishou_note_text(
    note: str | None,
    title: str | None,
    tags: list[str] | None,
) -> tuple[str, list[str], int]:
    """拼装快手图文作品描述正文与话题（快手图文无独立标题框，上限 500 字）。"""
    body = (note or "").strip() or (title or "").strip()
    clean_tags: list[str] = []
    for raw_tag in tags or []:
        cleaned = str(raw_tag).strip().lstrip("#").strip()
        if cleaned and cleaned not in clean_tags:
            clean_tags.append(cleaned)
        if len(clean_tags) >= 3:
            break
    tag_suffix = "".join(f"#{tag} " for tag in clean_tags)
    if body and tag_suffix:
        total_len = len(body) + 1 + len(tag_suffix)
    elif body:
        total_len = len(body)
    else:
        total_len = len(tag_suffix)
    return body, clean_tags, total_len


def _format_ks_timestamp(raw_ts) -> str:
    """把快手接口返回的毫秒/秒时间戳格式化为北京时间字符串。"""
    if raw_ts is None or raw_ts == "":
        return ""
    if isinstance(raw_ts, str):
        text = raw_ts.strip()
        if not text:
            return ""
        if not text.isdigit():
            return text
        raw_ts = int(text)
    if isinstance(raw_ts, (int, float)):
        ts = float(raw_ts)
        if ts <= 0:
            return ""
        if ts > 1e12:
            ts /= 1000.0
        return datetime.fromtimestamp(ts, tz=KUAISHOU_BEIJING_TZ).strftime("%Y-%m-%d %H:%M:%S")
    return str(raw_ts)


def _normalize_kuaishou_work_item(raw: dict) -> dict:
    """标准化快手后台 photo/list 返回的单条作品字段。"""
    photo_id = str(
        raw.get("photoIdStr")
        or raw.get("photoId")
        or raw.get("workId")
        or raw.get("id")
        or ""
    )
    caption = str(
        raw.get("caption")
        or raw.get("title")
        or raw.get("desc")
        or raw.get("workTitle")
        or ""
    ).strip()

    status_text = str(
        raw.get("statusText")
        or raw.get("auditStatusText")
        or raw.get("workStatusText")
        or raw.get("statusDesc")
        or ""
    ).strip()
    status_code = raw.get("publishStatus")
    if status_code is None:
        status_code = raw.get("status")
    if status_code is None:
        status_code = raw.get("auditStatus")
    if not status_text and status_code is not None:
        status_map = {
            1: "已发布" if raw.get("publishStatus") is None else "待发布/审核中",
            2: "待发布/审核中",
            3: "未通过",
            4: "已发布",
        }
        status_text = status_map.get(status_code, str(status_code))

    media_type_raw = raw.get("photoType") or raw.get("mediaType") or raw.get("workType")
    is_atlas = bool(
        raw.get("showAtlasIcon")
        or raw.get("isAtlas")
        or raw.get("atlas")
        or raw.get("picCount")
        or raw.get("imageCount")
        or str(media_type_raw).lower() in {"atlas", "image", "note", "pic", "picture", "2", "3"}
    )
    media_type = "note" if is_atlas else "video"

    create_time = _format_ks_timestamp(
        raw.get("createTime")
        or raw.get("uploadTime")
        or raw.get("publishTime")
        or raw.get("timestamp")
    )
    cover_url = str(
        raw.get("publishCoverUrl")
        or raw.get("coverUrl")
        or raw.get("cover")
        or raw.get("thumbnailUrl")
        or ""
    )

    return {
        "photo_id": photo_id,
        "caption": caption,
        "status": status_text,
        "status_code": status_code,
        "media_type": media_type,
        "create_time": create_time,
        "cover_url": cover_url,
        "view_count": raw.get("viewCount") if raw.get("viewCount") is not None else raw.get("playCount"),
        "like_count": raw.get("likeCount"),
        "comment_count": raw.get("commentCount"),
    }


def _filter_kuaishou_works(
    items: list[dict],
    *,
    title_query: str | None = None,
    photo_id: str | None = None,
) -> list[dict]:
    """按 photo_id 精确匹配和/或标题/正文子串过滤快手作品列表。"""
    matched = list(items)
    if photo_id:
        pid = str(photo_id).strip()
        matched = [item for item in matched if item.get("photo_id") == pid]
    if title_query:
        needle = str(title_query).strip().lower()
        matched = [
            item
            for item in matched
            if needle in (item.get("caption") or "").lower()
        ]
    return matched


def _msg(emoji: str, text: str) -> str:
    return f"{emoji} {text}"


async def _dump_page_debug(page, tag: str) -> str:
    """出错时保存整页截图 + 当前 HTML，返回保存目录，便于对照新 DOM 修选择器。"""
    import time
    base = Path("ks_debug")
    base.mkdir(parents=True, exist_ok=True)
    ts = time.strftime("%Y%m%d_%H%M%S")
    try:
        await page.screenshot(path=str(base / f"{tag}_{ts}.png"), full_page=True)
    except Exception:
        pass
    try:
        (base / f"{tag}_{ts}.html").write_text(await page.content(), encoding="utf-8")
    except Exception:
        pass
    return str(base.resolve())


async def _focus_desc_editor(page) -> None:
    """定位并聚焦快手发布页的『描述』编辑区。

    快手创作者中心 DOM 时有改版，旧的
        get_by_text("描述").locator("xpath=following-sibling::div")
    一旦结构变化就会干等 30s 超时。这里按多种策略依次尝试（都锚定在「描述」
    标签附近，避免误点到标题框），每种短超时快速失败；全部失败则保存截图/HTML
    供排查后抛出明确错误，而不是无脑超时。
    """
    label = page.get_by_text("描述")  # 默认子串匹配，"作品描述" 等也能命中
    strategies = [
        # 2026 实测新版精确 ID（图文与视频发布页共用）
        lambda: page.locator("#work-description-edit"),
        # 旧结构：『描述』相邻 div
        lambda: label.locator("xpath=following-sibling::div"),
        # 新版描述区通常是紧随其后的富文本可编辑区
        lambda: label.locator("xpath=following::div[@contenteditable='true'][1]"),
        # 同容器内的可编辑区
        lambda: label.locator("xpath=ancestor::*[1]//div[@contenteditable='true'][1]"),
        # 兜底：其后第一个任意可编辑元素
        lambda: label.locator("xpath=following::*[@contenteditable='true'][1]"),
    ]
    last_err = None
    for i, make in enumerate(strategies):
        try:
            loc = make().first
            await loc.wait_for(state="visible", timeout=8000)
            await loc.click(force=True)
            if i > 0:
                kuaishou_logger.warning(_msg(
                    "⚠️", f"描述区改用回退策略#{i}定位成功（快手可能已改版，建议核对选择器）"))
            return
        except Exception as e:  # noqa: BLE001
            last_err = e
    dbg = await _dump_page_debug(page, "desc_not_found")
    raise RuntimeError(
        f"未能定位快手『描述』编辑区（疑似发布页改版）。已保存截图/HTML 到 {dbg}，"
        f"请据此更新选择器。最后错误: {last_err}")


async def _click_visible_publish_confirm(page: Page) -> bool:
    """Confirm an already-open Ant Design publish dialog before touching the page behind it."""
    modal = page.locator("div.ant-modal-confirm-centered:visible").first
    if not await modal.count():
        return False

    primary_button = modal.locator("button.ant-btn-primary:visible").first
    if not await primary_button.count():
        raise RuntimeError("快手发布确认弹窗已显示，但未找到可点击的主按钮")

    await primary_button.click(timeout=8000)
    return True


def _print_ks_qrcode(qrcode_content: str, qrcode_path: Path) -> None:
    try:
        print_terminal_qrcode(qrcode_content, qrcode_path, "快手APP", compact=False, border=2)
    except TypeError as exc:
        if "unexpected keyword argument 'compact'" not in str(exc):
            raise
        kuaishou_logger.warning(_msg("😵", "检测到旧版二维码打印函数，小人切回兼容模式继续登录"))
        print_terminal_qrcode(qrcode_content, qrcode_path, "快手APP")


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


async def _is_ks_cookie_invalid(page: Page, timeout: int = 5000) -> bool:
    try:
        await page.wait_for_selector(KUAISHOU_COOKIE_INVALID_SELECTOR, timeout=timeout)
        return True
    except Exception:
        return False


async def _extract_ks_qrcode_src(page: Page) -> str:
    login_form = page.locator("main#login-form").first
    await login_form.wait_for(state="visible", timeout=30000)

    qrcode_img = login_form.locator('div.qr-login img[alt="qrcode"]').first
    try:
        if not await qrcode_img.count() or not await qrcode_img.is_visible():
            platform_switch = login_form.locator("div.platform-switch").first
            await platform_switch.wait_for(state="visible", timeout=10000)
            await platform_switch.click()
            await asyncio.sleep(1)
    except Exception:
        platform_switch = login_form.locator("div.platform-switch").first
        await platform_switch.wait_for(state="visible", timeout=10000)
        await platform_switch.click()
        await asyncio.sleep(1)

    await qrcode_img.wait_for(state="visible", timeout=15000)

    qrcode_src = await qrcode_img.get_attribute("src")
    if not qrcode_src:
        raise RuntimeError("未获取到快手登录二维码地址")

    return qrcode_src


async def _save_ks_qrcode(page: Page, account_file: str, previous_qrcode_path: Path | None = None, qrcode_callback=None) -> dict:
    qrcode_src = await _extract_ks_qrcode_src(page)
    qrcode_path = save_data_url_image(qrcode_src, build_login_qrcode_path(account_file, suffix="ks_login_qrcode"))

    if previous_qrcode_path and previous_qrcode_path != qrcode_path:
        if remove_qrcode_file(previous_qrcode_path):
            kuaishou_logger.info(_msg("🧹", f"临时二维码文件已清理: {previous_qrcode_path}"))

    kuaishou_logger.info(_msg("🖼️", f"二维码已经准备好啦，已保存到: {qrcode_path}"))
    qrcode_content = decode_qrcode_from_path(qrcode_path)
    if qrcode_content:
        _print_ks_qrcode(qrcode_content, qrcode_path)
    else:
        kuaishou_logger.warning(_msg("😵", f"终端没法完整显示二维码，请打开 {qrcode_path} 扫码"))

    qrcode_info = {
        "image_path": str(qrcode_path),
        "image_data_url": qrcode_src,
    }
    await _emit_qrcode_callback(qrcode_callback, qrcode_info)
    return qrcode_info


async def _is_ks_qrcode_expired(page: Page) -> bool:
    expired_box = page.locator("div.qrcode-status.qrcode-status-timeout").first
    try:
        if not await expired_box.count():
            return False
        return await expired_box.is_visible()
    except Exception:
        return False


async def _is_ks_login_page_gone(page: Page) -> bool:
    try:
        login_form = page.locator("main#login-form").first
        if not await login_form.count():
            return True
        return not await login_form.is_visible()
    except Exception:
        return True


async def cookie_auth(account_file):
    async with async_playwright() as playwright:
        if LOCAL_CHROME_PATH:
            browser = await playwright.chromium.launch(headless=True, executable_path=LOCAL_CHROME_PATH)
        else:
            browser = await playwright.chromium.launch(headless=True, channel="chromium")
        try:
            context = await browser.new_context(storage_state=account_file)
            context = await set_init_script(context)
            page = await context.new_page()
            await page.goto(KUAISHOU_UPLOAD_URL)
            await page.wait_for_timeout(3000)

            # 检查是否被重定向到登录页
            if "passport.kuaishou.com" in page.url:
                kuaishou_logger.info(_msg("🥹", "cookie 已失效（跳到登录页）"))
                return False

            # 检查是否停留在介绍页（未登录状态显示"立即登录"按钮）
            login_btn = page.get_by_text("立即登录")
            if await login_btn.count() > 0:
                kuaishou_logger.info(_msg("🥹", "cookie 已失效（介绍页）"))
                return False

            # 正向证明：上传按钮存在 = 真正已登录
            try:
                upload_btn = page.locator("button[class^='_upload-btn']")
                await upload_btn.wait_for(state="visible", timeout=15000)
                kuaishou_logger.success(_msg("🥳", "cookie 有效"))
                return True
            except Exception:
                # 兜底：旧版检测（"机构服务"元素出现在未登录介绍页）
                if await _is_ks_cookie_invalid(page):
                    kuaishou_logger.info(_msg("🥹", "cookie 已失效（机构服务页）"))
                    return False
                # 都没命中：保守判定为失效，避免假阳性
                kuaishou_logger.warning(_msg("😵", "无法确认 cookie 有效性，按失效处理"))
                return False
        except Exception as exc:
            kuaishou_logger.warning(_msg("😵", f"cookie 校验时出错，按失效处理: {exc}"))
            return False
        finally:
            await browser.close()


async def ks_setup(account_file, handle=False, return_detail=False, qrcode_callback=None, headless: bool = LOCAL_CHROME_HEADLESS, cdp_url: str | None = None):
    account_file = get_absolute_path(account_file, "ks_uploader")
    if not os.path.exists(account_file) or not await cookie_auth(account_file):
        if not handle:
            result = _build_login_result(False, "cookie_invalid", "cookie文件不存在或已失效", account_file)
            return result if return_detail else False
        kuaishou_logger.info(_msg("🥹", "cookie 失效了，准备重新登录快手创作者平台"))
        result = await get_ks_cookie(account_file, qrcode_callback=qrcode_callback, headless=headless, cdp_url=cdp_url)
        return result if return_detail else result["success"]

    result = _build_login_result(True, "cookie_valid", "cookie有效", account_file)
    return result if return_detail else True


async def get_ks_cookie(
    account_file,
    qrcode_callback=None,
    headless: bool = LOCAL_CHROME_HEADLESS,
    poll_interval: int = 3,
    max_checks: int = 200,
    cdp_url: str | None = None,
):
    if headless:
        kuaishou_logger.info(_msg("🖼️", "快手登录将以无头模式运行，小人会输出终端二维码并保存本地二维码图片"))

    async with async_playwright() as playwright:
        if cdp_url:
            browser = await playwright.chromium.connect_over_cdp(cdp_url)
            context = browser.contexts[0] if browser.contexts else await browser.new_context()
            should_close_context = False
        else:
            if LOCAL_CHROME_PATH:
                browser = await playwright.chromium.launch(headless=headless, executable_path=LOCAL_CHROME_PATH)
            else:
                browser = await playwright.chromium.launch(headless=headless, channel="chromium")
            context = await browser.new_context()
            should_close_context = True
        context = await set_init_script(context)
        qrcode_path = None
        qrcode_info = None
        result = _build_login_result(False, "failed", "快手登录失败", account_file)
        try:
            page = await context.new_page()
            await page.goto(KUAISHOU_LOGIN_URL)
            kuaishou_logger.info(_msg("🧍", "请在浏览器里扫码登录快手，小人正在耐心等待"))

            qrcode_info = await _save_ks_qrcode(page, account_file, qrcode_callback=qrcode_callback)
            qrcode_path = Path(qrcode_info["image_path"])

            for _ in range(max_checks):
                if page.url.startswith(KUAISHOU_UPLOAD_URL) or await _is_ks_login_page_gone(page):
                    await context.storage_state(path=account_file)
                    if await cookie_auth(account_file):
                        kuaishou_logger.success(_msg("🥳", "快手扫码登录成功，小人开心收工"))
                        result = _build_login_result(True, "success", "快手扫码登录成功", account_file, qrcode_info, page.url)
                    else:
                        kuaishou_logger.error(_msg("😢", "快手扫码完成了，但 cookie 校验失败"))
                        result = _build_login_result(
                            False,
                            "cookie_invalid",
                            "快手扫码流程结束，但 cookie 校验失败",
                            account_file,
                            qrcode_info,
                            page.url,
                        )
                    return result

                if qrcode_info and await _is_ks_qrcode_expired(page):
                    kuaishou_logger.warning(_msg("😵", "二维码失效了，小人马上去刷新"))
                    refresh_button = page.locator("p.qrcode-refresh").first
                    if await refresh_button.count():
                        await refresh_button.click()
                        await asyncio.sleep(1)
                    qrcode_info = await _save_ks_qrcode(
                        page,
                        account_file,
                        qrcode_path,
                        qrcode_callback=qrcode_callback,
                    )
                    qrcode_path = Path(qrcode_info["image_path"])

                await asyncio.sleep(poll_interval)

            result = _build_login_result(
                False,
                "timeout",
                "等待快手扫码登录超时",
                account_file,
                qrcode_info,
                page.url,
            )
        except Exception as exc:
            result = _build_login_result(False, "failed", str(exc), account_file, current_url=page.url if "page" in locals() else "")
        finally:
            if remove_qrcode_file(qrcode_path):
                kuaishou_logger.info(_msg("🧹", f"临时二维码文件已清理: {qrcode_path}"))
            if not result["success"]:
                kuaishou_logger.error(_msg("😢", f"登录失败: {result['message']}"))
            if should_close_context:
                await context.close()
            await browser.close()

    return result


class KSBaseUploader(BaseVideoUploader):
    def __init__(
        self,
        publish_date: datetime | int,
        account_file,
        publish_strategy: str | None = None,
        debug: bool = DEBUG_MODE,
        headless: bool = LOCAL_CHROME_HEADLESS,
        skip_cookie_check: bool = False,
    ):
        self.publish_date = publish_date
        self.account_file = str(account_file)
        self.publish_strategy = publish_strategy
        self.debug = debug
        self.headless = headless
        self.skip_cookie_check = bool(skip_cookie_check)
        self.local_executable_path = LOCAL_CHROME_PATH
        self.date_format = "%Y-%m-%d %H:%M"

    async def validate_base_args(self):
        if not os.path.exists(self.account_file):
            raise RuntimeError(f"cookie文件不存在，请先完成快手登录: {self.account_file}")
        if not self.skip_cookie_check and not await cookie_auth(self.account_file):
            raise RuntimeError(f"cookie文件已失效，请先完成快手登录: {self.account_file}")

        if self.publish_strategy is None:
            self.publish_strategy = (
                KUAISHOU_PUBLISH_STRATEGY_SCHEDULED
                if self.publish_date != 0
                else KUAISHOU_PUBLISH_STRATEGY_IMMEDIATE
            )

        if self.publish_strategy not in {
            KUAISHOU_PUBLISH_STRATEGY_IMMEDIATE,
            KUAISHOU_PUBLISH_STRATEGY_SCHEDULED,
        }:
            raise ValueError(f"不支持的发布策略: {self.publish_strategy}")

        if self.publish_strategy == KUAISHOU_PUBLISH_STRATEGY_SCHEDULED:
            self.publish_date = self.validate_publish_date(self.publish_date)
        else:
            self.publish_date = 0

    async def set_schedule_time(self, page: Page, publish_date: datetime):
        kuaishou_logger.info(_msg("🕒", "小人准备设置定时发布时间"))
        publish_date_str = publish_date.strftime("%Y-%m-%d %H:%M:%S")

        # 1. 切换到"定时发布"radio (用文本匹配更稳)
        await page.locator('label.ant-radio-wrapper').filter(has_text="定时发布").click()
        await asyncio.sleep(2)

        # 2. 点击 picker 打开下拉面板
        await page.locator('input[placeholder="选择日期时间"]').click()
        await asyncio.sleep(1)

        # 3. 用 React 兼容的方式直接设置 input 的 value
        #    (ant-design DatePicker 是 controlled component, 必须用 native setter + bubbling event)
        js_code = """
        (newValue) => {
            const input = document.querySelector('input[placeholder="选择日期时间"]');
            if (!input) return false;
            const nativeSetter = Object.getOwnPropertyDescriptor(
                window.HTMLInputElement.prototype, 'value'
            ).set;
            nativeSetter.call(input, newValue);
            input.dispatchEvent(new Event('input', { bubbles: true }));
            input.dispatchEvent(new Event('change', { bubbles: true }));
            return true;
        }
        """
        ok = await page.evaluate(js_code, publish_date_str)
        if not ok:
            kuaishou_logger.error("❌ 找不到时间选择器输入框")
            return

        await asyncio.sleep(1)
        # 4. 按 Enter 确认
        await page.keyboard.press("Enter")
        await asyncio.sleep(2)
        kuaishou_logger.info(f"✅ 定时发布时间已设置为 {publish_date_str}")

    async def close_guide_overlay(self, page: Page) -> bool:
        """关闭快手创作者平台的 Joyride 引导遮罩。

        Joyride 有两个关键元素：
        1. tooltip (alertdialog) — 引导提示框，有关闭按钮
        2. spotlight (react-joyride__spotlight) — 聚光灯遮罩层，拦截点击事件
        两者可能独立存在。必须都关掉才能正常操作页面。
        """
        closed = False

        # 方式1：点击 tooltip 的关闭/跳过按钮
        joyride_tooltip = page.locator('div[id^="react-joyride-step"] div[role="alertdialog"]')
        if await joyride_tooltip.count() > 0 and await joyride_tooltip.first.is_visible():
            print("检测到 Joyride 引导遮罩，正在关闭...")
            # 尝试多种关闭按钮 selector
            close_selectors = [
                '[aria-label="Skip"], [data-action="skip"], button[title="Skip"]',
                'button:text("跳过")',
                'button:text("我知道了")',
                'button:text("关闭")',
                'button:text("下一步")',  # 有时需要多步跳过
            ]
            for sel in close_selectors:
                btn = page.locator('div[role="alertdialog"]').locator(sel)
                if await btn.count() > 0:
                    await btn.first.click(force=True)
                    await asyncio.sleep(0.5)
                    break
            closed = True

        # 方式2：直接移除 Joyride portal（兜底，确保 spotlight 不再拦截）
        joyride_portal = page.locator('div#react-joyride-portal')
        if await joyride_portal.count() > 0:
            try:
                await page.evaluate("document.getElementById('react-joyride-portal')?.remove()")
                print("✅ 已移除 Joyride portal 遮罩")
                closed = True
            except Exception:
                pass

        # 方式3：移除 spotlight 元素
        spotlight = page.locator('div.react-joyride__spotlight')
        if await spotlight.count() > 0:
            try:
                await page.evaluate("document.querySelectorAll('.react-joyride__spotlight').forEach(e => e.remove())")
                print("✅ 已移除 Joyride spotlight")
                closed = True
            except Exception:
                pass

        if not closed:
            print("未检测到 Joyride 遮罩，继续执行")
        else:
            await asyncio.sleep(0.5)
        return closed

    async def apply_declaration(self, page: Page, declaration: str | None) -> str | None:
        """在快手发布表单中选择『作者声明』下拉框（为作品添加补充说明）。"""
        label = normalize_kuaishou_declaration(declaration)
        if not label:
            return None

        # 先失焦描述编辑区，避免编辑器弹层或焦点抢占导致下拉无法展开
        try:
            await page.evaluate("() => { if (document.activeElement && document.activeElement.blur) document.activeElement.blur(); }")
        except Exception:
            pass

        decl_select = page.locator(
            'label:text-is("作者声明")'
        ).locator("xpath=following-sibling::div[contains(@class,'ant-select')]").first
        if await decl_select.count() == 0:
            decl_select = page.locator(".ant-select").filter(has_text="为作品添加补充说明").first
        if await decl_select.count() == 0:
            raise RuntimeError("未找到快手『作者声明』下拉框，页面可能已改版")

        await decl_select.evaluate("el => el.scrollIntoView({block: 'center', inline: 'nearest'})")
        await page.wait_for_timeout(300)

        option_locator = page.locator(
            f'.ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option[label="{label}"]'
        ).first
        fallback_option_locator = page.locator(
            ".ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option"
        ).filter(has_text=label).first

        opened = False
        for attempt in range(3):
            if attempt == 0:
                await decl_select.locator(".ant-select-selector").click(timeout=8000)
            elif attempt == 1:
                search_input = decl_select.locator("input.ant-select-selection-search-input").first
                if await search_input.count():
                    await search_input.click(force=True, timeout=5000)
                    await page.keyboard.press("ArrowDown")
                else:
                    await decl_select.locator(".ant-select-selector").click(force=True, timeout=8000)
            else:
                await decl_select.locator(".ant-select-selector").evaluate("el => el.click()")

            await page.wait_for_timeout(600)
            if await option_locator.count() and await option_locator.is_visible():
                opened = True
                break
            if await fallback_option_locator.count() and await fallback_option_locator.is_visible():
                opened = True
                break

        if not opened:
            dbg = await _dump_page_debug(page, "decl_dropdown_not_opened")
            raise RuntimeError(f"点击快手『作者声明』后未能展开选项列表「{label}」（现场已保存到 {dbg}）")

        target = option_locator if (await option_locator.count() and await option_locator.is_visible()) else fallback_option_locator
        await target.click(timeout=8000)
        await page.wait_for_timeout(400)
        kuaishou_logger.success(_msg("🏷️", f"已设置作者声明：{label}"))
        return label

    async def apply_visibility(self, page: Page, visibility: str = "public") -> str:
        """设置快手发布页『查看权限』单选框。"""
        normalized = normalize_kuaishou_visibility(visibility)
        label = KUAISHOU_VISIBILITY_LABELS[normalized]
        radio = page.locator("label.ant-radio-wrapper").filter(has_text=label).first
        if await radio.count() == 0:
            if normalized == "public":
                return normalized
            raise RuntimeError(f"未找到快手查看权限选项: {label}")

        cls = await radio.get_attribute("class") or ""
        if "ant-radio-wrapper-checked" not in cls:
            await radio.scroll_into_view_if_needed()
            await radio.click(timeout=8000)
            await page.wait_for_timeout(300)
            kuaishou_logger.info(_msg("🔒", f"已设置查看权限：{label}"))
        return normalized

    async def _detect_blocking_issue(self, page: Page) -> str | None:
        """检测页面是否弹出验证码/短信风控或错误提示条。"""
        try:
            body_text = await page.evaluate(
                "() => (document.body && document.body.innerText) ? document.body.innerText : ''"
            )
            for kw in KUAISHOU_SECURITY_KEYWORDS:
                if kw in body_text:
                    return f"检测到平台安全验证拦截（{kw}），请人工在浏览器处理或稍后再试"
        except Exception:
            pass

        for sel in (
            ".ant-message-error",
            ".ant-notification-notice-error",
        ):
            try:
                loc = page.locator(sel).first
                if await loc.count() and await loc.is_visible():
                    text = (await loc.inner_text()).strip()
                    if text and "字体加载失败" not in text:
                        return f"快手页面提示错误: {text}"
            except Exception:
                pass
        return None


class KSVideo(KSBaseUploader):
    def __init__(
        self,
        title,
        file_path,
        tags,
        publish_date: datetime | int,
        account_file,
        publish_strategy: str | None = None,
        debug: bool = DEBUG_MODE,
        headless: bool = LOCAL_CHROME_HEADLESS,
        thumbnail_path=None,
        desc: str | None = None,
        collection_name: str | None = None,
    ):
        super().__init__(
            publish_date=publish_date,
            account_file=account_file,
            publish_strategy=publish_strategy,
            debug=debug,
            headless=headless,
        )
        self.title = title
        self.file_path = file_path
        self.tags = tags or []
        self.thumbnail_path = thumbnail_path
        self.desc = desc or ""
        self.collection_name = collection_name

    async def apply_collection(self, page: Page) -> None:
        """在发布表单页选择"加入合集"下拉框（Ant Design Select，label 属性=合集名）。

        锚点用 label 文字"加入合集"精确定位紧邻的 ant-select 容器，避免误选页面上
        其它下拉框（服务类型/关联热点/作者声明/添加地点，同页面还有好几个 ant-select）。
        找不到匹配名字的合集选项时按 Escape 收起下拉，保持未选状态直接发布（界面允许留空，
        不阻断主发布流程）。
        """
        if not self.collection_name:
            return
        try:
            trigger = page.locator(
                'label:text-is("加入合集")'
            ).locator("xpath=following-sibling::div[contains(@class,'ant-select')]").first
            if await trigger.count() == 0:
                kuaishou_logger.warning(_msg("😵", "未找到\"加入合集\"下拉框，跳过归集"))
                return
            await trigger.locator(".ant-select-selector").click(timeout=8000)
            await page.wait_for_timeout(800)

            option = page.locator(f'div.ant-select-item-option[label="{self.collection_name}"]')
            if await option.count() == 0:
                kuaishou_logger.warning(
                    _msg("😵", f"合集下拉框未找到「{self.collection_name}」，跳过归集，保持未选状态")
                )
                await page.keyboard.press("Escape")
                await page.wait_for_timeout(300)
                return

            await option.first.click(timeout=8000)
            await page.wait_for_timeout(500)
            kuaishou_logger.success(_msg("🥳", f"已选择合集：{self.collection_name}"))
        except Exception as exc:
            kuaishou_logger.warning(_msg("😵", f"选择合集失败，跳过归集继续发布: {exc}"))
            try:
                await page.keyboard.press("Escape")
            except Exception:
                pass

    async def validate_upload_args(self):
        await self.validate_base_args()
        if not self.title or not str(self.title).strip():
            raise ValueError("快手视频上传时，title 是必须的")
        self.file_path = str(self.validate_video_file(self.file_path))
        if self.thumbnail_path:
            self.thumbnail_path = str(self.validate_image_file(self.thumbnail_path))

    async def handle_upload_error(self, page: Page):
        kuaishou_logger.warning(_msg("😵", "视频上传摔了一跤，小人马上重新上传"))
        await page.locator('div.progress-div [class^="upload-btn-input"]').set_input_files(self.file_path)

    async def set_thumbnail(self, page: Page):
        if not self.thumbnail_path:
            return

        kuaishou_logger.info(_msg("🖼️", "小人准备设置封面"))

        cover_label = page.locator("span").filter(has_text="封面设置")
        await cover_label.wait_for(state="visible", timeout=30000)
        await cover_label.locator("xpath=../following-sibling::div[1]").locator('div').nth(0).click()

        modal = page.locator('div[role="document"].ant-modal')
        await modal.wait_for(state="visible", timeout=30000)

        upload_cover_tab = modal.get_by_text("上传封面", exact=True)
        await upload_cover_tab.wait_for(state="visible", timeout=10000)
        await upload_cover_tab.click()

        file_input = modal.locator('input[type="file"]')
        await file_input.wait_for(state="attached", timeout=30000)
        await file_input.set_input_files(self.thumbnail_path)
        await asyncio.sleep(1)

        confirm_button = modal.get_by_role("button", name="确认", exact=True)
        await confirm_button.wait_for(state="visible", timeout=10000)
        await confirm_button.click()

        await modal.wait_for(state="hidden", timeout=30000)
        kuaishou_logger.success(_msg("🥳", "封面已经设置完成"))

    async def upload(self, playwright: Playwright) -> None:
        kuaishou_logger.info(_msg("🧍", "小人先检查 cookie、视频文件、封面和发布时间"))
        await self.validate_upload_args()
        kuaishou_logger.info(_msg("🥳", "上传前检查通过"))

        if self.local_executable_path:
            browser = await playwright.chromium.launch(
                headless=self.headless,
                executable_path=self.local_executable_path,
            )
        else:
            browser = await playwright.chromium.launch(
                headless=self.headless,
                channel="chromium",
            )
        context = await browser.new_context(storage_state=self.account_file)
        context = await set_init_script(context)

        upload_success = False
        try:
            page = await context.new_page()
            await page.goto(KUAISHOU_UPLOAD_URL)
            kuaishou_logger.info(_msg("🏃", f"小人开始搬运视频: {self.title}.mp4"))
            kuaishou_logger.info(_msg("🧭", "小人正在赶往快手上传主页"))
            await page.wait_for_url(KUAISHOU_UPLOAD_URL_PATTERN)

            upload_button = page.locator("button[class^='_upload-btn']")
            await upload_button.wait_for(state="visible", timeout=10000)

            async with page.expect_file_chooser() as fc_info:
                await upload_button.click()
            file_chooser = await fc_info.value
            await file_chooser.set_files(self.file_path)

            await asyncio.sleep(2)

            know_button = page.locator('button[type="button"] span:text("我知道了")').first
            try:
                if await know_button.count() and await know_button.is_visible():
                    await know_button.click()
            except Exception:
                pass

            await self.close_guide_overlay(page)

            kuaishou_logger.info(_msg("✍️", "小人开始填描述和话题"))
            # 再次检查并关闭 Joyride（可能在文件上传后才弹出）
            await self.close_guide_overlay(page)
            await _focus_desc_editor(page)
            await page.keyboard.press("Backspace")
            await page.keyboard.press("Control+KeyA")
            await page.keyboard.press("Delete")
            await page.keyboard.type(self.desc or self.title)
            await page.keyboard.press("Enter")

            for index, tag in enumerate(self.tags[:3], start=1):
                kuaishou_logger.info(_msg("🏷️", f"小人正在添加第 {index} 个话题: #{tag}"))
                await page.keyboard.type(f"#{tag} ")
                await asyncio.sleep(2)

            loop = asyncio.get_running_loop()
            upload_deadline = loop.time() + KUAISHOU_UPLOAD_TIMEOUT_SECONDS
            retry_count = 0
            while loop.time() < upload_deadline:
                try:
                    number = await page.locator("text=上传中").count()
                    if number == 0:
                        kuaishou_logger.success(_msg("🥳", "视频已经传完啦"))
                        break

                    if retry_count % 5 == 0:
                        kuaishou_logger.info(_msg("🏃", "小人正在努力上传视频"))

                    if await page.locator("text=上传失败").count():
                        await self.handle_upload_error(page)

                    await asyncio.sleep(2)
                except Exception as exc:
                    kuaishou_logger.warning(_msg("😵", f"检查上传状态时出错，小人继续重试: {exc}"))
                    await asyncio.sleep(2)
                retry_count += 1
            else:
                raise TimeoutError(
                    f"等待快手视频上传完成超时（>{KUAISHOU_UPLOAD_TIMEOUT_SECONDS}秒），已停止发布"
                )

            await self.set_thumbnail(page)

            await self.apply_collection(page)

            if self.publish_strategy == KUAISHOU_PUBLISH_STRATEGY_SCHEDULED and self.publish_date != 0:
                await self.set_schedule_time(page, self.publish_date)

            last_publish_error = None
            for attempt in range(1, KUAISHOU_PUBLISH_ATTEMPTS + 1):
                try:
                    confirmed = await _click_visible_publish_confirm(page)
                    if not confirmed:
                        publish_button = page.get_by_text("发布", exact=True)
                        if await publish_button.count() == 0:
                            raise RuntimeError("未找到快手发布按钮")
                        await publish_button.click()

                    await asyncio.sleep(1)
                    await _click_visible_publish_confirm(page)

                    await page.wait_for_url(KUAISHOU_MANAGE_URL_PATTERN, timeout=5000)
                    kuaishou_logger.success(_msg("🥳", "视频发布成功，小人开心收工"))
                    break
                except Exception as exc:
                    last_publish_error = exc
                    kuaishou_logger.info(_msg(
                        "🏃", f"小人正在冲刺发布视频（{attempt}/{KUAISHOU_PUBLISH_ATTEMPTS}）: {exc}"
                    ))
                    if self.debug:
                        await page.screenshot(full_page=True)
                    await asyncio.sleep(1)
            else:
                raise RuntimeError(
                    f"快手发布连续失败 {KUAISHOU_PUBLISH_ATTEMPTS} 次，已停止重试: {last_publish_error}"
                )

            upload_success = True
        finally:
            if upload_success:
                await context.storage_state(path=self.account_file)
                kuaishou_logger.success(_msg("🥳", "cookie 更新完毕"))
                await asyncio.sleep(2)
            await context.close()
            await browser.close()

    async def main(self):
        async with async_playwright() as playwright:
            await self.upload(playwright)


class KSNote(KSBaseUploader):
    def __init__(
        self,
        image_paths,
        note,
        tags,
        publish_date: datetime | int,
        account_file,
        title: str | None = None,
        publish_strategy: str | None = None,
        debug: bool = DEBUG_MODE,
        headless: bool = LOCAL_CHROME_HEADLESS,
        declaration: str | None = None,
        visibility: str = "public",
        prepare_only: bool = False,
        skip_cookie_check: bool = False,
    ):
        super().__init__(
            publish_date=publish_date,
            account_file=account_file,
            publish_strategy=publish_strategy,
            debug=debug,
            headless=headless,
            skip_cookie_check=skip_cookie_check,
        )
        self.image_paths = image_paths
        self.note = note or ""
        self.title = title or (self.note[:20] if self.note else "")
        self.tags = tags or []
        self.declaration = declaration
        self.visibility = visibility or "public"
        self.prepare_only = bool(prepare_only)
        self.last_result: dict = {}

    async def validate_upload_args(self):
        await self.validate_base_args()
        body, clean_tags, total_len = compose_kuaishou_note_text(self.note, self.title, self.tags)
        if not body:
            raise ValueError("快手图文上传时，note 或 title 至少需要提供一个非空文本")
        if total_len > KUAISHOU_NOTE_MAX_CHARS:
            raise ValueError(
                f"快手图文作品描述（含话题）共 {total_len} 字，超出平台上限 {KUAISHOU_NOTE_MAX_CHARS} 字，请精简文案"
            )
        if not self.image_paths:
            raise ValueError("快手图文上传时，图片是必须的")

        if isinstance(self.image_paths, (str, Path)):
            self.image_paths = [self.image_paths]

        if len(self.image_paths) > KUAISHOU_NOTE_MAX_IMAGES:
            raise ValueError(
                f"快手图文最多支持 {KUAISHOU_NOTE_MAX_IMAGES} 张图片，当前传入 {len(self.image_paths)} 张"
            )

        normalized_image_paths = []
        for image_path in self.image_paths:
            normalized_image_paths.append(str(self.validate_image_file(image_path)))
        self.image_paths = normalized_image_paths
        self.declaration = normalize_kuaishou_declaration(self.declaration)
        self.visibility = normalize_kuaishou_visibility(self.visibility)
        self._composed_body = body
        self._composed_tags = clean_tags
        self._composed_len = total_len

    async def _wait_for_images_uploaded(self, page: Page, expected_count: int) -> None:
        """等待快手图文编辑器出现且全部图片上传完成（校验 N/31 计数与无上传中状态）。"""
        loop = asyncio.get_running_loop()
        deadline = loop.time() + min(KUAISHOU_UPLOAD_TIMEOUT_SECONDS, 240)
        expected_counter = f"{expected_count}/{KUAISHOU_NOTE_MAX_IMAGES}"
        retry_count = 0

        while loop.time() < deadline:
            if await page.locator("text=上传失败").count():
                raise RuntimeError("快手图文素材提示『上传失败』，请检查图片大小（单张≤15MB）或格式后重试")

            editor_visible = False
            try:
                ed = page.locator("#work-description-edit").first
                editor_visible = bool(await ed.count() and await ed.is_visible())
            except Exception:
                editor_visible = False

            uploading_count = await page.locator("text=上传中").count()
            counter_ready = False
            if editor_visible and uploading_count == 0:
                try:
                    counter_ready = await page.evaluate(
                        """(expected) => {
                            const txt = (document.body && document.body.innerText) || '';
                            return txt.includes(expected);
                        }""",
                        expected_counter,
                    )
                except Exception:
                    counter_ready = False

                if counter_ready:
                    kuaishou_logger.success(
                        _msg("🥳", f"图文素材已全部上传完成（{expected_counter}）")
                    )
                    return

            if retry_count % 5 == 0:
                kuaishou_logger.info(
                    _msg("🏃", f"小人正在等待图文上传就绪（目标 {expected_counter}）")
                )
            await asyncio.sleep(1.5)
            retry_count += 1

        dbg = await _dump_page_debug(page, "note_upload_timeout")
        raise TimeoutError(
            f"等待快手图文 {expected_count} 张图片上传完成超时，已保存现场到 {dbg}"
        )

    async def _find_publish_button(self, page: Page):
        """定位快手图文底部红色『发布』按钮（2026 实测为 _button-primary div）。"""
        primary_div = page.locator('div[class*="_button-primary"]').filter(has_text="发布").first
        if await primary_div.count() and await primary_div.is_visible():
            return primary_div
        exact_btn = page.get_by_text("发布", exact=True).last
        if await exact_btn.count() and await exact_btn.is_visible():
            return exact_btn
        raise RuntimeError("未找到快手图文『发布』按钮，页面可能已改版")

    async def upload_note_content(self, page: Page) -> dict:
        kuaishou_logger.info(_msg("🏃", f"小人开始搬运图文，共 {len(self.image_paths)} 张图片"))
        kuaishou_logger.info(_msg("🔀", "小人正在等待并切换到图文发布"))
        note_tab = page.locator('div[role="tablist"] div[role="tab"]:has-text("图文")').first
        await note_tab.wait_for(state="visible", timeout=30000)
        await note_tab.click()
        await page.wait_for_timeout(1200)

        kuaishou_logger.info(_msg("📤", "小人正在上传图片"))
        upload_button = page.locator("button[class^='_upload-btn']").filter(has_text="上传图片").first
        await upload_button.wait_for(state="visible", timeout=15000)

        async with page.expect_file_chooser(timeout=15000) as fc_info:
            await upload_button.click()
        file_chooser = await fc_info.value
        await file_chooser.set_files(self.image_paths)

        await self._wait_for_images_uploaded(page, len(self.image_paths))

        know_button = page.locator('button[type="button"] span:text("我知道了")').first
        try:
            if await know_button.count() and await know_button.is_visible():
                await know_button.click()
        except Exception:
            pass

        await self.close_guide_overlay(page)

        body = getattr(self, "_composed_body", None)
        clean_tags = getattr(self, "_composed_tags", None)
        if body is None or clean_tags is None:
            body, clean_tags, _ = compose_kuaishou_note_text(self.note, self.title, self.tags)

        kuaishou_logger.info(_msg("✍️", "小人开始填写图文作品描述和话题"))
        await _focus_desc_editor(page)
        await page.keyboard.press("Control+KeyA")
        await page.keyboard.press("Backspace")
        await page.keyboard.insert_text(body)
        if clean_tags:
            await page.keyboard.press("Enter")
            for index, tag in enumerate(clean_tags, start=1):
                kuaishou_logger.info(_msg("🏷️", f"小人正在添加第 {index} 个话题: #{tag}"))
                await page.keyboard.type(f"#{tag}")
                await page.keyboard.press("Space")
                await asyncio.sleep(0.4)

        await page.wait_for_timeout(500)
        editor_state = await page.evaluate(
            """() => {
                const ed = document.querySelector('#work-description-edit');
                const counter = [...document.querySelectorAll('*')].find(
                    el => /^\\d+\\/500$/.test((el.textContent || '').trim())
                );
                return {
                    text: ed ? (ed.innerText || '').trim() : '',
                    counter: counter ? counter.textContent.trim() : '',
                };
            }"""
        )
        kuaishou_logger.info(
            _msg("📝", f"描述区已填入（计数 {editor_state.get('counter') or 'unknown'}，前40字: {editor_state.get('text', '')[:40]}）")
        )

        applied_declaration = await self.apply_declaration(page, self.declaration)
        applied_visibility = await self.apply_visibility(page, self.visibility)

        if self.publish_strategy == KUAISHOU_PUBLISH_STRATEGY_SCHEDULED and self.publish_date != 0:
            await self.set_schedule_time(page, self.publish_date)

        summary = {
            "status": "prepared" if self.prepare_only else "submitting",
            "images_count": len(self.image_paths),
            "char_counter": editor_state.get("counter", ""),
            "declaration": applied_declaration,
            "visibility": applied_visibility,
            "tags": clean_tags,
            "publish_strategy": self.publish_strategy,
        }

        if self.prepare_only:
            if self.debug:
                dbg = await _dump_page_debug(page, "note_prepared")
                summary["debug_dir"] = dbg
            kuaishou_logger.success(_msg("🧪", f"prepare-only 完成，未点击发布: {json.dumps(summary, ensure_ascii=False)}"))
            self.last_result = summary
            return summary

        publish_api_events: list[dict] = []

        async def _on_response(response):
            url = response.url
            if "cp.kuaishou.com/rest/cp/works/" not in url:
                return
            if response.request.method != "POST":
                return
            lower_url = url.lower()
            if any(skip in lower_url for skip in ("kconf", "tips", "tab", "list", "current/user", "snapshot")):
                return
            try:
                text = await response.text()
                payload = json.loads(text)
            except Exception:
                return
            publish_api_events.append({
                "url": url.split("?", 1)[0],
                "status": response.status,
                "payload": payload,
            })

        page.on("response", _on_response)
        try:
            publish_button = await self._find_publish_button(page)
            await publish_button.scroll_into_view_if_needed()
            kuaishou_logger.info(_msg("🚀", "小人点击快手图文『发布』按钮"))
            await publish_button.click(timeout=10000)

            confirm_clicked = False
            loop = asyncio.get_running_loop()
            deadline = loop.time() + KUAISHOU_NOTE_PUBLISH_WAIT_SECONDS
            api_ok_at: float | None = None
            api_ok_payload: dict | None = None
            api_ok_url: str = ""

            while loop.time() < deadline:
                if not confirm_clicked:
                    try:
                        if await _click_visible_publish_confirm(page):
                            confirm_clicked = True
                            kuaishou_logger.info(_msg("✅", "已点击发布二次确认弹窗"))
                        else:
                            confirm_btn = page.get_by_text("确认发布", exact=True).first
                            if await confirm_btn.count() and await confirm_btn.is_visible():
                                await confirm_btn.click(timeout=5000)
                                confirm_clicked = True
                                kuaishou_logger.info(_msg("✅", "已点击『确认发布』"))
                    except Exception:
                        pass

                blocking = await self._detect_blocking_issue(page)
                if blocking:
                    dbg = await _dump_page_debug(page, "note_publish_blocked")
                    raise RuntimeError(f"{blocking}（现场已保存到 {dbg}）")

                for evt in publish_api_events:
                    payload = evt.get("payload") or {}
                    res_code = payload.get("result")
                    if res_code is not None and res_code != 1:
                        dbg = await _dump_page_debug(page, "note_publish_api_error")
                        raise RuntimeError(
                            f"快手图文发布接口返回错误（{evt['url']}）: result={res_code}, "
                            f"message={payload.get('message') or payload.get('error_msg') or payload}（现场: {dbg}）"
                        )
                    if res_code == 1 and api_ok_at is None:
                        api_ok_at = loop.time()
                        api_ok_payload = payload
                        api_ok_url = evt["url"]

                if "/article/manage/" in page.url:
                    data = (api_ok_payload or {}).get("data") or {}
                    photo_id = str(
                        data.get("photoIdStr")
                        or data.get("photoId")
                        or data.get("workId")
                        or ""
                    )
                    summary.update({
                        "status": "published",
                        "manage_url": page.url,
                        "photo_id": photo_id,
                        "publish_api_url": api_ok_url,
                    })
                    kuaishou_logger.success(
                        _msg("🥳", f"图文发布成功，已跳转作品管理页: {page.url}" + (f" (photo_id={photo_id})" if photo_id else ""))
                    )
                    self.last_result = summary
                    return summary

                if api_ok_at is not None and (loop.time() - api_ok_at) >= 3.0:
                    data = (api_ok_payload or {}).get("data") or {}
                    photo_id = str(
                        data.get("photoIdStr")
                        or data.get("photoId")
                        or data.get("workId")
                        or ""
                    )
                    summary.update({
                        "status": "published",
                        "manage_url": page.url,
                        "photo_id": photo_id,
                        "publish_api_url": api_ok_url,
                    })
                    kuaishou_logger.success(
                        _msg("🥳", f"快手图文发布接口返回成功（{api_ok_url}）" + (f" photo_id={photo_id}" if photo_id else ""))
                    )
                    self.last_result = summary
                    return summary

                await asyncio.sleep(1.0)

            dbg = await _dump_page_debug(page, "note_publish_timeout")
            raise TimeoutError(
                f"快手图文发布在 {KUAISHOU_NOTE_PUBLISH_WAIT_SECONDS} 秒内未收到跳转或成功确认，"
                f"为防止重复发布已停止重试；请先执行 `sau kuaishou verify --account <name>` 核实后台作品列表（现场: {dbg}）。"
            )
        finally:
            try:
                page.remove_listener("response", _on_response)
            except Exception:
                pass

    async def upload(self, playwright: Playwright) -> dict:
        kuaishou_logger.info(_msg("🧍", "小人先检查 cookie、图片、文案与声明参数"))
        await self.validate_upload_args()
        kuaishou_logger.info(_msg("🥳", "图文上传前检查通过"))

        if self.local_executable_path:
            browser = await playwright.chromium.launch(
                headless=self.headless,
                executable_path=self.local_executable_path,
            )
        else:
            browser = await playwright.chromium.launch(
                headless=self.headless,
                channel="chromium",
            )
        context = await browser.new_context(
            storage_state=self.account_file,
            viewport={"width": 1440, "height": 1100},
        )
        context = await set_init_script(context)

        upload_success = False
        result: dict = {}
        try:
            page = await context.new_page()
            await page.goto(KUAISHOU_UPLOAD_URL, wait_until="domcontentloaded", timeout=60000)
            kuaishou_logger.info(_msg("🧭", "小人正在赶往快手图文发布页"))
            await page.wait_for_url(KUAISHOU_UPLOAD_URL_PATTERN, timeout=30000)

            result = await self.upload_note_content(page)
            upload_success = True
            return result
        finally:
            if upload_success and not self.prepare_only:
                await context.storage_state(path=self.account_file)
                kuaishou_logger.success(_msg("🥳", "cookie 更新完毕"))
                await asyncio.sleep(1)
            await context.close()
            await browser.close()

    async def main(self) -> dict:
        async with async_playwright() as playwright:
            return await self.upload(playwright)


async def verify_kuaishou_works(
    account_file: str,
    *,
    title_query: str | None = None,
    photo_id: str | None = None,
    status_tab: str = "all",
    limit: int = 20,
    headless: bool = True,
) -> dict:
    """只读访问快手创作者平台『作品管理』，拦截官方签名列表接口核验已发布/审核中作品。"""
    account_file = get_absolute_path(account_file, "ks_uploader")
    if not os.path.exists(account_file):
        return {
            "ok": False,
            "reason": "cookie_missing",
            "message": f"快手 cookie 文件不存在: {account_file}",
        }
    if status_tab not in KUAISHOU_MANAGE_STATUS_TABS:
        raise ValueError(
            f"不支持的 status_tab: {status_tab!r}，可选: {', '.join(KUAISHOU_MANAGE_STATUS_TABS.keys())}"
        )

    account_info: dict = {}
    list_responses: list[dict] = []

    async with async_playwright() as playwright:
        if LOCAL_CHROME_PATH:
            browser = await playwright.chromium.launch(
                headless=headless,
                executable_path=LOCAL_CHROME_PATH,
            )
        else:
            browser = await playwright.chromium.launch(headless=headless, channel="chromium")
        context = await browser.new_context(
            storage_state=account_file,
            viewport={"width": 1440, "height": 1000},
        )
        context = await set_init_script(context)
        try:
            page = await context.new_page()

            async def _on_response(response):
                url = response.url
                if "cp.kuaishou.com/rest/cp/" not in url:
                    return
                try:
                    text = await response.text()
                    payload = json.loads(text)
                except Exception:
                    return
                if "/creator/pc/home/infoV2" in url and payload.get("result") == 1:
                    data = payload.get("data") or {}
                    account_info["account_name"] = data.get("userName") or ""
                    account_info["user_id"] = data.get("userId")
                    account_info["fans_count"] = data.get("fansCnt")
                elif "/works/v2/video/pc/photo/list" in url and payload.get("result") == 1:
                    data = payload.get("data") or {}
                    list_responses.append({
                        "url": url.split("?", 1)[0],
                        "total": data.get("total", 0),
                        "next_cursor": data.get("nextCursor"),
                        "list": data.get("list") or [],
                    })

            page.on("response", _on_response)
            await page.goto(KUAISHOU_MANAGE_LIST_URL, wait_until="domcontentloaded", timeout=60000)

            loop = asyncio.get_running_loop()
            deadline = loop.time() + 20.0
            while loop.time() < deadline:
                if "passport.kuaishou.com" in page.url:
                    return {
                        "ok": False,
                        "reason": "not_logged_in",
                        "message": "快手登录态已失效（已重定向到登录页）",
                        "url": page.url,
                    }
                if list_responses and account_info.get("account_name"):
                    break
                if list_responses and (deadline - loop.time()) < 16.0:
                    # 列表已就绪，最多再额外等待一小会儿等 infoV2 返回
                    await asyncio.sleep(0.5)
                    break
                await asyncio.sleep(0.5)

            if status_tab != "all":
                tab_label = KUAISHOU_MANAGE_STATUS_TABS[status_tab]
                prev_count = len(list_responses)
                tab_el = page.get_by_text(tab_label, exact=True).first
                if await tab_el.count() and await tab_el.is_visible():
                    await tab_el.click(timeout=8000)
                    tab_deadline = loop.time() + 10.0
                    while loop.time() < tab_deadline and len(list_responses) == prev_count:
                        await asyncio.sleep(0.4)

            if not list_responses:
                return {
                    "ok": False,
                    "reason": "list_api_timeout",
                    "message": "未能拦截到快手作品列表接口响应，请确认登录态有效或稍后重试",
                    "url": page.url,
                    "account_name": account_info.get("account_name", ""),
                }

            latest = list_responses[-1]
            if not account_info.get("account_name") and latest["list"]:
                first_raw = latest["list"][0]
                account_info["account_name"] = first_raw.get("userName") or ""
                if account_info.get("user_id") is None:
                    account_info["user_id"] = first_raw.get("userId")
            normalized = [_normalize_kuaishou_work_item(item) for item in latest["list"]]
            matched = _filter_kuaishou_works(
                normalized,
                title_query=title_query,
                photo_id=photo_id,
            )
            return {
                "ok": True,
                "account_name": account_info.get("account_name", ""),
                "user_id": account_info.get("user_id"),
                "status_tab": status_tab,
                "total_count": latest.get("total", len(normalized)),
                "fetched_count": len(normalized),
                "matched_count": len(matched),
                "items": matched[: max(1, int(limit))],
            }
        finally:
            await context.close()
            await browser.close()
