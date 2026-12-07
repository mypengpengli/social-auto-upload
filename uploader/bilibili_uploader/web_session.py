# -*- coding: utf-8 -*-
"""Bilibili 网页端（创作中心 member.bilibili.com）浏览器登录会话与校验。

与现有 `biliup` 视频上传的 cookies/bilibili_<account>.json 隔离，
浏览器会话独立保存为 `cookies/bilibili_<account>_web.json`，用于图文/专栏发布与只读后台核验。
"""
from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from patchright.async_api import Page, async_playwright

from conf import LOCAL_CHROME_PATH
from utils.log import bilibili_logger

BILIBILI_LOGIN_URL = "https://passport.bilibili.com/login?gourl=https%3A%2F%2Fmember.bilibili.com%2Fplatform%2Fhome"
BILIBILI_MEMBER_HOME_URL = "https://member.bilibili.com/platform/home"
BILIBILI_ARTICLE_EDIT_URL = "https://member.bilibili.com/platform/upload/text/new-edit"
BILIBILI_ARTICLE_MANAGE_URL = "https://member.bilibili.com/platform/upload-manager/article"
BILIBILI_DYNAMIC_URL = "https://t.bilibili.com/"
BILIBILI_NAV_API = "https://api.bilibili.com/x/web-interface/nav"


def _msg(emoji: str, text: str) -> str:
    return f"{emoji} {text}"


def build_bilibili_launch_kwargs(headless: bool) -> dict[str, Any]:
    kwargs: dict[str, Any] = {"headless": headless}
    if LOCAL_CHROME_PATH:
        kwargs["executable_path"] = LOCAL_CHROME_PATH
    return kwargs


def resolve_bilibili_web_account_file(account_file: str | Path) -> Path:
    """将通用 bilibili_<account>.json 映射为独立的浏览器会话文件 bilibili_<account>_web.json。"""
    p = Path(account_file).expanduser().resolve()
    if p.stem.endswith("_web"):
        return p
    return p.with_name(f"{p.stem}_web{p.suffix}")


def bilibili_is_login_url(url: str) -> bool:
    parsed = urlsplit(url or "")
    host = (parsed.hostname or "").lower()
    path = (parsed.path or "").lower()
    if "passport.bilibili.com" in host:
        return True
    return "/login" in path


async def read_bilibili_identity(page: Page) -> dict[str, Any]:
    """通过 B站官方 /x/web-interface/nav 接口读取当前登录用户的 uname 与 mid。"""
    try:
        resp = await page.context.request.get(
            BILIBILI_NAV_API,
            headers={"Referer": "https://www.bilibili.com/"},
            timeout=10000,
        )
        if resp.ok:
            payload = await resp.json()
            data = payload.get("data") or {}
            if payload.get("code") == 0 and data.get("isLogin"):
                return {
                    "is_login": True,
                    "uname": str(data.get("uname") or "").strip(),
                    "mid": data.get("mid"),
                    "level": (data.get("level_info") or {}).get("current_level"),
                }
    except Exception:
        pass
    return {"is_login": False, "uname": "", "mid": None}


async def login_bilibili_web_account(
    account_file: str | Path,
    *,
    headless: bool = False,
    timeout: int = 600,
) -> dict[str, Any]:
    """打开 B站登录页，等待用户用哔哩哔哩 App 扫码/验证码登录并保存浏览器 storage_state。"""
    if timeout <= 0:
        raise ValueError("登录等待时间必须大于 0 秒")
    web_account_path = resolve_bilibili_web_account_file(account_file)
    web_account_path.parent.mkdir(parents=True, exist_ok=True)

    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(**build_bilibili_launch_kwargs(headless=headless))
        context = await browser.new_context(viewport={"width": 1440, "height": 1000}, locale="zh-CN")
        try:
            page = await context.new_page()
            await page.goto(BILIBILI_LOGIN_URL, wait_until="domcontentloaded", timeout=60000)
            bilibili_logger.info(_msg("🧍", "请在打开的浏览器中用哔哩哔哩 App 扫码或验证码登录 B站创作中心"))

            deadline = time.monotonic() + timeout
            identity: dict[str, Any] = {"is_login": False}
            while time.monotonic() < deadline:
                if not bilibili_is_login_url(page.url) and "bilibili.com" in page.url:
                    await page.wait_for_timeout(2500)
                    identity = await read_bilibili_identity(page)
                    if identity.get("is_login"):
                        break
                else:
                    # 即使尚未跳转，也定期检查 nav 接口（某些扫码回调会停留在原页）
                    identity = await read_bilibili_identity(page)
                    if identity.get("is_login"):
                        await page.goto(BILIBILI_MEMBER_HOME_URL, wait_until="domcontentloaded", timeout=30000)
                        await page.wait_for_timeout(2000)
                        break
                await asyncio.sleep(2)
            else:
                return {
                    "success": False,
                    "status": "timeout",
                    "message": f"等待 B站网页端登录超时（{timeout}s）",
                    "account_file": str(web_account_path),
                    "current_url": page.url,
                }

            await context.storage_state(path=str(web_account_path))
            web_account_path.with_suffix(".identity.json").write_text(
                json.dumps(identity, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            bilibili_logger.success(
                _msg("🥳", f"B站网页端 cookie 已保存: {web_account_path}（UP主: {identity.get('uname')} / mid={identity.get('mid')}）")
            )
            return {
                "success": True,
                "status": "success",
                "message": "B站网页端登录成功",
                "account_file": str(web_account_path),
                "identity": identity,
                "current_url": page.url,
            }
        finally:
            await context.close()
            await browser.close()


async def check_bilibili_web_account(account_file: str | Path, *, headless: bool = True) -> bool:
    """检查 B站网页端本地 cookie 是否有效。"""
    web_account_path = resolve_bilibili_web_account_file(account_file)
    if not web_account_path.is_file():
        return False

    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(**build_bilibili_launch_kwargs(headless=headless))
        context = await browser.new_context(
            storage_state=str(web_account_path),
            viewport={"width": 1440, "height": 1000},
            locale="zh-CN",
        )
        try:
            page = await context.new_page()
            await page.goto(BILIBILI_MEMBER_HOME_URL, wait_until="domcontentloaded", timeout=60000)
            await page.wait_for_timeout(3000)
            if bilibili_is_login_url(page.url):
                bilibili_logger.info(_msg("🥹", f"B站网页端 cookie 已失效，跳转到: {page.url}"))
                return False
            identity = await read_bilibili_identity(page)
            if not identity.get("is_login"):
                bilibili_logger.info(_msg("🥹", "B站 /x/web-interface/nav 返回未登录，cookie 已失效"))
                return False
            try:
                await context.storage_state(path=str(web_account_path))
            except Exception:
                pass
            bilibili_logger.success(
                _msg("🥳", f"B站网页端 cookie 有效（UP主: {identity.get('uname')} / mid={identity.get('mid')}）")
            )
            return True
        except Exception as exc:
            bilibili_logger.warning(_msg("😵", f"B站网页端 cookie 校验出错，按失效处理: {exc}"))
            return False
        finally:
            await context.close()
            await browser.close()
