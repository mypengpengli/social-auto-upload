# -*- coding: utf-8 -*-
"""企鹅号（腾讯内容开放平台 om.qq.com）登录会话、账号绑定与状态校验。"""
from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from patchright.async_api import Page, async_playwright

from conf import LOCAL_CHROME_PATH
from utils.log import qiehao_logger

QIEHAO_HOME_URL = "https://om.qq.com/main"
QIEHAO_LOGIN_URL = "https://om.qq.com/userAuth/index"
QIEHAO_ARTICLE_EDIT_URL = "https://om.qq.com/main/creation/article"
QIEHAO_CONTENT_URL = "https://om.qq.com/main/management/articleManage"


def _msg(emoji: str, text: str) -> str:
    return f"{emoji} {text}"


def build_qiehao_launch_kwargs(headless: bool) -> dict[str, Any]:
    kwargs: dict[str, Any] = {"headless": headless}
    if LOCAL_CHROME_PATH:
        kwargs["executable_path"] = LOCAL_CHROME_PATH
    return kwargs


def qiehao_is_login_url(url: str) -> bool:
    parsed = urlsplit(url or "")
    host = (parsed.hostname or "").lower()
    if host != "om.qq.com":
        return True
    path = (parsed.path or "").lower()
    if not path or path == "/":
        return True
    return any(
        tok in path
        for tok in ("userauth", "login", "sso", "oauth", "register", "userreg", "auth")
    )


async def _read_qiehao_nickname_once(page: Page) -> str:
    selectors = (
        ".om-header-user-name",
        ".user-name",
        ".header-user-name",
        ".account-name",
        "[class*='userName']",
        "[class*='user-name']",
        "[class*='mediaName']",
        "[class*='account-name']",
        "[class*='nick']",
    )
    for sel in selectors:
        loc = page.locator(sel).first
        try:
            if await loc.count() and await loc.is_visible():
                txt = (await loc.inner_text(timeout=1500)).strip()
                if txt and len(txt) <= 40 and txt not in ("登录", "注册", "选择登录方式"):
                    return txt
        except Exception:
            continue
    try:
        js_name = await page.evaluate(
            """() => {
                const candidates = [
                    window.__INITIAL_STATE__ && window.__INITIAL_STATE__.user && window.__INITIAL_STATE__.user.mediaName,
                    window.__INITIAL_STATE__ && window.__INITIAL_STATE__.user && window.__INITIAL_STATE__.user.name,
                    window.MEDIA_INFO && window.MEDIA_INFO.mediaName,
                    window.USER_INFO && window.USER_INFO.mediaName,
                    window.USER_INFO && window.USER_INFO.name,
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


async def read_qiehao_identity(page: Page, timeout_s: float = 10.0) -> dict[str, str]:
    # 优先走同源官方账号信息接口，精确获取 mediaName 和 mediaId
    try:
        resp = await page.context.request.get(
            "https://om.qq.com/maccountsetting/basicinfo/?relogin=1",
            timeout=10000,
        )
        if resp.ok:
            payload = await resp.json()
            cp = ((payload.get("data") or {}).get("cpInfo")) or {}
            name = str(cp.get("mediaName") or "").strip()
            media_id = str(cp.get("mediaId") or "").strip()
            if name:
                return {"nickname": name, "media_id": media_id}
    except Exception:
        pass

    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        name = await _read_qiehao_nickname_once(page)
        if name:
            return {"nickname": name, "media_id": ""}
        await asyncio.sleep(0.5)
    return {"nickname": "", "media_id": ""}


async def login_qiehao_account(
    account_file: str | Path,
    *,
    headless: bool = False,
    timeout: int = 600,
) -> dict[str, Any]:
    """打开企鹅号登录页，等待微信/QQ/手机登录进入后台并保存 storage_state。"""
    if timeout <= 0:
        raise ValueError("登录等待时间必须大于 0 秒")
    account_path = Path(account_file).expanduser().resolve()
    account_path.parent.mkdir(parents=True, exist_ok=True)

    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(**build_qiehao_launch_kwargs(headless=headless))
        context = await browser.new_context(viewport={"width": 1440, "height": 1000})
        try:
            page = await context.new_page()
            await page.goto(QIEHAO_LOGIN_URL, wait_until="domcontentloaded", timeout=60000)
            qiehao_logger.info(_msg("🧍", "请在打开的浏览器中完成企鹅号登录（微信/QQ/手机号均可，om.qq.com）"))

            active_page = page
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                found_page = None
                for p in context.pages:
                    try:
                        if not qiehao_is_login_url(p.url):
                            found_page = p
                            break
                    except Exception:
                        continue
                if found_page is not None:
                    active_page = found_page
                    qiehao_logger.info(_msg("🥳", f"检测到已进入企鹅号后台: {active_page.url}"))
                    await active_page.wait_for_timeout(4000)
                    # 再确认一次未跳回登录页
                    if not qiehao_is_login_url(active_page.url):
                        break
                await asyncio.sleep(2)
            else:
                return {
                    "success": False,
                    "status": "timeout",
                    "message": f"等待企鹅号登录超时（{timeout}s）",
                    "account_file": str(account_path),
                    "current_url": active_page.url,
                }

            identity = await read_qiehao_identity(active_page, timeout_s=8.0)
            await context.storage_state(path=str(account_path))
            if identity.get("nickname"):
                account_path.with_suffix(".identity.json").write_text(
                    json.dumps(identity, ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )
            qiehao_logger.success(
                _msg("🥳", f"企鹅号 cookie 已保存: {account_path}（账号: {identity.get('nickname') or '已登录'}）")
            )
            return {
                "success": True,
                "status": "success",
                "message": "企鹅号登录成功",
                "account_file": str(account_path),
                "identity": identity,
                "current_url": active_page.url,
            }
        finally:
            await context.close()
            await browser.close()


async def check_qiehao_account(account_file: str | Path, *, headless: bool = True) -> bool:
    """检查企鹅号本地 cookie 是否仍然有效。"""
    account_path = Path(account_file).expanduser().resolve()
    if not account_path.is_file():
        return False

    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(**build_qiehao_launch_kwargs(headless=headless))
        context = await browser.new_context(
            storage_state=str(account_path),
            viewport={"width": 1440, "height": 1000},
        )
        try:
            page = await context.new_page()
            await page.goto(QIEHAO_HOME_URL, wait_until="domcontentloaded", timeout=60000)
            await page.wait_for_timeout(5000)
            if qiehao_is_login_url(page.url):
                qiehao_logger.info(_msg("🥹", f"企鹅号 cookie 已失效，跳转到了: {page.url}"))
                return False
            if await page.locator("text=选择登录方式").count() and await page.locator("text=微信登录").count():
                qiehao_logger.info(_msg("🥹", "企鹅号页面显示登录框，cookie 已失效"))
                return False
            # 顺手落盘刷新后的 omtoken/csrfToken，避免后续调用复用旧 token
            try:
                await context.storage_state(path=str(account_path))
            except Exception:
                pass
            qiehao_logger.success(_msg("🥳", "企鹅号 cookie 有效"))
            return True
        except Exception as exc:
            qiehao_logger.warning(_msg("😵", f"企鹅号 cookie 校验出错，按失效处理: {exc}"))
            return False
        finally:
            await context.close()
            await browser.close()
