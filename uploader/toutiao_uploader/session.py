# -*- coding: utf-8 -*-
"""今日头条（头条号 mp.toutiao.com）登录会话、账号绑定与状态校验。"""
from __future__ import annotations

import asyncio
import json
import os
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from patchright.async_api import Page, async_playwright

from conf import LOCAL_CHROME_HEADLESS, LOCAL_CHROME_PATH
from utils.log import toutiao_logger

TOUTIAO_HOME_URL = "https://mp.toutiao.com/profile_v4/index"
TOUTIAO_LOGIN_URL = "https://mp.toutiao.com/auth/page/login"
TOUTIAO_ARTICLE_EDIT_URL = "https://mp.toutiao.com/profile_v4/graphic/publish"
TOUTIAO_CONTENT_URL = "https://mp.toutiao.com/profile_v4/manage/content/all"


def _msg(emoji: str, text: str) -> str:
    return f"{emoji} {text}"


def build_toutiao_launch_kwargs(headless: bool) -> dict[str, Any]:
    kwargs: dict[str, Any] = {"headless": headless}
    if LOCAL_CHROME_PATH:
        kwargs["executable_path"] = LOCAL_CHROME_PATH
    return kwargs


def toutiao_is_login_url(url: str) -> bool:
    parsed = urlsplit(url or "")
    path = (parsed.path or "").lower()
    if not path or path == "/":
        return True
    return any(tok in path for tok in ("/auth/", "login", "sso"))


async def _read_toutiao_nickname_once(page: Page) -> str:
    selectors = (
        ".auth-avator-name",
        ".user-name",
        ".header-user-name",
        "[class*='userName']",
        "[class*='user-name']",
        "[class*='author-name']",
        "[class*='nick']",
    )
    for sel in selectors:
        loc = page.locator(sel).first
        try:
            if await loc.count() and await loc.is_visible():
                txt = (await loc.inner_text(timeout=1500)).strip()
                if txt and len(txt) <= 40:
                    return txt
        except Exception:
            continue
    try:
        js_name = await page.evaluate(
            """() => {
                const candidates = [
                    window.__INITIAL_STATE__ && window.__INITIAL_STATE__.user && window.__INITIAL_STATE__.user.name,
                    window._userInfo && window._userInfo.name,
                    window.pgcUserInfo && window.pgcUserInfo.name,
                ];
                for (const v of candidates) {
                    if (typeof v === 'string' && v.trim()) return v.trim();
                }
                return '';
            }"""
        )
        if isinstance(js_name, str) and js_name.strip():
            return js_name.strip()
    except Exception:
        pass
    return ""


async def read_toutiao_identity(page: Page, timeout_s: float = 10.0) -> dict[str, str]:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        name = await _read_toutiao_nickname_once(page)
        if name:
            return {"nickname": name}
        await asyncio.sleep(0.5)
    return {"nickname": ""}


async def login_toutiao_account(
    account_file: str | Path,
    *,
    headless: bool = False,
    timeout: int = 600,
) -> dict[str, Any]:
    """打开头条号登录页，等待扫码/短信登录完成并保存 storage_state。"""
    if timeout <= 0:
        raise ValueError("登录等待时间必须大于 0 秒")
    account_path = Path(account_file).expanduser().resolve()
    account_path.parent.mkdir(parents=True, exist_ok=True)

    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(**build_toutiao_launch_kwargs(headless=headless))
        context = await browser.new_context(viewport={"width": 1440, "height": 1000})
        try:
            page = await context.new_page()
            await page.goto(TOUTIAO_LOGIN_URL, wait_until="domcontentloaded", timeout=60000)
            toutiao_logger.info(_msg("🧍", "请在打开的浏览器中扫码或验证码登录今日头条创作者平台（mp.toutiao.com）"))

            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                if not toutiao_is_login_url(page.url) and "mp.toutiao.com" in page.url:
                    toutiao_logger.info(_msg("🥳", f"检测到已进入头条号后台: {page.url}"))
                    await page.wait_for_timeout(3000)
                    break
                await asyncio.sleep(2)
            else:
                return {
                    "success": False,
                    "status": "timeout",
                    "message": f"等待今日头条登录超时（{timeout}s）",
                    "account_file": str(account_path),
                    "current_url": page.url,
                }

            identity = await read_toutiao_identity(page, timeout_s=8.0)
            await context.storage_state(path=str(account_path))
            if identity.get("nickname"):
                account_path.with_suffix(".identity.json").write_text(
                    json.dumps(identity, ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )
            toutiao_logger.success(_msg("🥳", f"头条号 cookie 已保存: {account_path}（账号: {identity.get('nickname') or '已登录'}）"))
            return {
                "success": True,
                "status": "success",
                "message": "今日头条登录成功",
                "account_file": str(account_path),
                "identity": identity,
                "current_url": page.url,
            }
        finally:
            await context.close()
            await browser.close()


async def check_toutiao_account(account_file: str | Path, *, headless: bool = True) -> bool:
    """检查今日头条本地 cookie 是否仍然有效。"""
    account_path = Path(account_file).expanduser().resolve()
    if not account_path.is_file():
        return False

    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(**build_toutiao_launch_kwargs(headless=headless))
        context = await browser.new_context(
            storage_state=str(account_path),
            viewport={"width": 1440, "height": 1000},
        )
        try:
            page = await context.new_page()
            await page.goto(TOUTIAO_HOME_URL, wait_until="domcontentloaded", timeout=60000)
            await page.wait_for_timeout(5000)
            if toutiao_is_login_url(page.url):
                toutiao_logger.info(_msg("🥹", f"头条号 cookie 已失效，跳转到了: {page.url}"))
                return False
            # 确认未弹出未登录拦截页
            if await page.locator("text=扫码登录").count() and await page.locator("text=手机号登录").count():
                toutiao_logger.info(_msg("🥹", "头条号页面显示登录框，cookie 已失效"))
                return False
            toutiao_logger.success(_msg("🥳", "头条号 cookie 有效"))
            return True
        except Exception as exc:
            toutiao_logger.warning(_msg("😵", f"头条号 cookie 校验出错，按失效处理: {exc}"))
            return False
        finally:
            await context.close()
            await browser.close()
