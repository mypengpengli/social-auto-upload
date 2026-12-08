# -*- coding: utf-8 -*-
"""Bilibili 网页端（创作中心新版图文/专栏）文章发布与只读后台核验。

基于 2026 版 B站创作中心实机 DOM：
- 发布页：`https://member.bilibili.com/platform/upload/text/new-edit`（内嵌 `york/read-editor` iframe）
- 标题：`textarea.title-input__inner`（1–50 字，建议 ≤30 字）
- 正文：`.tiptap.ProseMirror.eva3-editor`（支持 HTML/Markdown/TXT 剪贴板粘贴与段间插图）
- 插图：`eva3-toolbar-image`（直接触发 file chooser 上传）
- 封面：`自定义封面` 开关 → `.select-cover .upload-button` → `本地上传`
- 声明：`声明此文章为原创`、`AI辅助创作声明`
- 话题：`button.topic-button` → `input.topic-search-input`
- 提交：`保存为草稿`、`发布`（`button.vui_button.vui_button--blue`）
- 核验：只读访问 `https://member.bilibili.com/platform/upload-manager/opus` 拦截 `/opus/creationlist` 及 `/article/creative/article/list`
"""
from __future__ import annotations

import asyncio
import json
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from patchright.async_api import Frame, Locator, Page, Playwright, async_playwright

from conf import LOCAL_CHROME_HEADLESS
from uploader.bilibili_uploader.web_session import (
    BILIBILI_ARTICLE_EDIT_URL,
    _msg,
    bilibili_is_login_url,
    build_bilibili_launch_kwargs,
    read_bilibili_identity,
    resolve_bilibili_web_account_file,
)
from utils.article_render import ARTICLE_THEMES, load_article
from utils.log import bilibili_logger

BILIBILI_OPUS_MANAGE_URL = "https://member.bilibili.com/platform/upload-manager/opus"
BILIBILI_TITLE_MIN = 1
BILIBILI_TITLE_MAX = 50
BILIBILI_IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp"}
BILIBILI_BEIJING_TZ = timezone(timedelta(hours=8))

BILIBILI_VISIBILITY_LABELS = {
    "public": "所有人可见",
    "private": "仅自己可见",
}

BILIBILI_SECURITY_KEYWORDS = (
    "安全验证",
    "滑块验证",
    "极验",
    "请依次点击",
    "短信验证",
    "手机验证",
    "人机验证",
)


def validate_bilibili_title(title: str) -> str:
    cleaned = (title or "").strip()
    if not (BILIBILI_TITLE_MIN <= len(cleaned) <= BILIBILI_TITLE_MAX):
        raise ValueError(
            f"B站图文/专栏标题需为 {BILIBILI_TITLE_MIN}–{BILIBILI_TITLE_MAX} 字，当前为 {len(cleaned)} 字"
        )
    return cleaned


def normalize_bilibili_visibility(value: str | None) -> str:
    if value is None or not str(value).strip():
        return "public"
    raw = str(value).strip().lower()
    if raw in BILIBILI_VISIBILITY_LABELS:
        return raw
    for k, v in BILIBILI_VISIBILITY_LABELS.items():
        if str(value).strip() == v:
            return k
    raise ValueError(f"不支持的 B站可见范围: {value!r}，可选: public(所有人可见), private(仅自己可见)")


def _prepare_body_html_and_markers(parts: list[str | Path]) -> tuple[str, list[tuple[str, Path]]]:
    html_chunks: list[str] = []
    insertions: list[tuple[str, Path]] = []
    for part in parts:
        if isinstance(part, Path):
            marker = f"SAU_BILI_IMG_{uuid4().hex}"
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


def _format_bili_ts(ts) -> str:
    if ts is None or ts == "":
        return ""
    if isinstance(ts, str):
        s = ts.strip()
        if not s:
            return ""
        if not s.isdigit():
            return s
        ts = int(s)
    if isinstance(ts, (int, float)) and ts > 0:
        sec = ts / 1000.0 if ts > 1e12 else float(ts)
        return datetime.fromtimestamp(sec, tz=BILIBILI_BEIJING_TZ).strftime("%Y-%m-%d %H:%M:%S")
    return ""


def _normalize_bilibili_opus_item(raw: dict) -> dict[str, Any]:
    """标准化 /opus/creationlist 或 /creative/article/list 的单条图文作品。"""
    dyn_id = str(raw.get("dyn_id") or raw.get("opus_id") or "")
    cv_id = str(raw.get("rid") or raw.get("id") or "")
    title = str(
        raw.get("title")
        or (raw.get("basic") or {}).get("title")
        or raw.get("content")
        or ""
    ).strip()

    state = raw.get("state")
    if state is None:
        state = raw.get("audit_status")
    status_text = str(raw.get("state_desc") or raw.get("status_text") or "").strip()
    if not status_text and state is not None:
        state_map = {
            0: "已发布",
            -2: "退回",
            -4: "审核中",
            -30: "审核中",
            2: "已发布",
            3: "审核中",
            4: "已发布",
        }
        status_text = state_map.get(state, str(state))

    pub_time = _format_bili_ts(
        raw.get("pub_ts")
        or raw.get("publish_time")
        or raw.get("ctime")
        or raw.get("pub_time")
    )
    url = ""
    if dyn_id:
        url = f"https://www.bilibili.com/opus/{dyn_id}"
    elif cv_id:
        url = f"https://www.bilibili.com/read/cv{cv_id}"

    stat = raw.get("stat") or raw.get("stats") or {}
    return {
        "opus_id": dyn_id,
        "cv_id": cv_id,
        "title": title,
        "status": status_text or "已提交",
        "state_code": state,
        "pub_time": pub_time,
        "url": url,
        "view_count": stat.get("view") if isinstance(stat, dict) else raw.get("view"),
        "like_count": stat.get("like") if isinstance(stat, dict) else raw.get("like"),
    }


def _merge_bilibili_work_lists(
    creation_items: list[dict[str, Any]],
    article_items: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """合并 creationlist 与 article/list 两条接口数据，按 opus_id 与 cv_id 去重并互补精确状态/时间/阅读数。"""
    article_by_id: dict[str, dict[str, Any]] = {}
    for art in article_items:
        aid = str(art.get("id") or "").strip()
        if aid:
            article_by_id[aid] = art

    normalized: list[dict[str, Any]] = []
    seen_opus: set[str] = set()
    seen_cv: set[str] = set()

    for item in creation_items:
        norm = _normalize_bilibili_opus_item(item)
        cv_id = norm.get("cv_id") or ""
        if cv_id and cv_id in article_by_id:
            art_norm = _normalize_bilibili_opus_item(article_by_id[cv_id])
            if not norm["title"] and art_norm["title"]:
                norm["title"] = art_norm["title"]
            if art_norm.get("state_code") is not None:
                norm["state_code"] = art_norm["state_code"]
                norm["status"] = art_norm["status"]
            if art_norm.get("pub_time") and len(art_norm["pub_time"]) >= len(norm.get("pub_time") or ""):
                norm["pub_time"] = art_norm["pub_time"]
            if norm.get("view_count") in ("-", None, "") and art_norm.get("view_count") not in ("-", None, ""):
                norm["view_count"] = art_norm["view_count"]
            if norm.get("like_count") in ("-", None, "") and art_norm.get("like_count") not in ("-", None, ""):
                norm["like_count"] = art_norm["like_count"]
            norm["cv_url"] = f"https://www.bilibili.com/read/cv{cv_id}"

        oid = norm.get("opus_id") or ""
        if (oid and oid in seen_opus) or (cv_id and cv_id in seen_cv):
            continue
        if oid:
            seen_opus.add(oid)
        if cv_id:
            seen_cv.add(cv_id)
        normalized.append(norm)

    for art in article_items:
        norm = _normalize_bilibili_opus_item(art)
        oid = norm.get("opus_id") or ""
        cv_id = norm.get("cv_id") or ""
        if (oid and oid in seen_opus) or (cv_id and cv_id in seen_cv):
            continue
        if oid:
            seen_opus.add(oid)
        if cv_id:
            seen_cv.add(cv_id)
        normalized.append(norm)

    return normalized


def _filter_bilibili_works(
    items: list[dict[str, Any]],
    *,
    title_query: str | None = None,
    opus_id: str | None = None,
) -> list[dict[str, Any]]:
    matched = list(items)
    if opus_id:
        oid = str(opus_id).strip()
        matched = [
            item for item in matched
            if item.get("opus_id") == oid or item.get("cv_id") == oid
        ]
    if title_query:
        needle = str(title_query).strip().lower()
        matched = [item for item in matched if needle in (item.get("title") or "").lower()]
    return matched


class BilibiliArticle:
    """B站创作中心新版图文/专栏发布器（HTML/Markdown/TXT、段间插图、自定义封面、原创与 AI 声明、话题、草稿与发布）。"""

    def __init__(
        self,
        title: str,
        content_file: str | Path,
        account_file: str | Path,
        *,
        cover: str | Path | None = None,
        theme: str | None = None,
        topic: str | None = None,
        original: bool = False,
        ai_declaration: bool = False,
        visibility: str = "public",
        draft: bool = False,
        prepare_only: bool = False,
        headless: bool = LOCAL_CHROME_HEADLESS,
        debug: bool = False,
        upload_timeout: int = 60,
    ):
        self.title = title
        self.content_file = Path(content_file).expanduser().resolve()
        self.account_file = resolve_bilibili_web_account_file(account_file)
        self.cover = Path(cover).expanduser().resolve() if cover else None
        self.theme = theme
        self.topic = (topic or "").strip() or None
        self.original = bool(original)
        self.ai_declaration = bool(ai_declaration)
        self.visibility = normalize_bilibili_visibility(visibility)
        self.draft = bool(draft)
        self.prepare_only = bool(prepare_only)
        self.headless = bool(headless)
        self.debug = bool(debug)
        self.upload_timeout = int(upload_timeout)
        self.document = None
        self.effective_cover: Path | None = None

    def validate_upload_args(self) -> None:
        self.title = validate_bilibili_title(self.title)
        if self.draft and self.prepare_only:
            raise ValueError("--draft 与 --prepare-only 不能同时指定")
        if self.theme is not None and self.theme not in ARTICLE_THEMES:
            raise ValueError(f"--theme 必须为: {', '.join(ARTICLE_THEMES)}")
        if self.upload_timeout <= 0:
            raise ValueError("--upload-timeout 必须大于 0")
        if not self.account_file.is_file():
            raise FileNotFoundError(
                f"B站网页端 cookie 不存在，请先运行 `sau bilibili web-login`: {self.account_file}"
            )
        if not self.content_file.is_file():
            raise FileNotFoundError(f"正文文件不存在: {self.content_file}")

        self.document = load_article(self.content_file, theme=self.theme)
        if not "".join(self.document.text).strip():
            raise ValueError("B站图文正文不能为空")

        for img in self.document.images:
            if not img.is_file():
                raise FileNotFoundError(f"正文图片不存在: {img}")
            if img.suffix.lower() not in BILIBILI_IMAGE_SUFFIXES:
                raise ValueError(f"B站正文图片格式不支持（需 jpg/png/webp）: {img.suffix}")

        if self.cover is not None:
            if not self.cover.is_file():
                raise FileNotFoundError(f"封面图片不存在: {self.cover}")
            if self.cover.suffix.lower() not in BILIBILI_IMAGE_SUFFIXES:
                raise ValueError(f"B站封面图片格式不支持（需 jpg/png）: {self.cover.suffix}")
            self.effective_cover = self.cover
        elif self.document.images:
            self.effective_cover = self.document.images[0]
        else:
            self.effective_cover = None

    async def _save_debug_screenshot(self, page: Page, tag: str) -> str:
        out_dir = self.account_file.parent / "bilibili_debug"
        out_dir.mkdir(parents=True, exist_ok=True)
        path = out_dir / f"{tag}_{time.strftime('%Y%m%d_%H%M%S')}.png"
        try:
            await page.screenshot(path=str(path), full_page=True)
        except Exception:
            pass
        return str(path)

    async def _wait_editor_frame(self, page: Page, timeout_s: float = 35.0) -> Frame:
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            for fr in page.frames:
                if "york/read-editor" in fr.url:
                    title_inp = fr.locator("textarea.title-input__inner").first
                    try:
                        if await title_inp.count() and await title_inp.is_visible():
                            return fr
                    except Exception:
                        pass
            await asyncio.sleep(0.5)
        raise TimeoutError("等待 B站新版图文编辑器 iframe (york/read-editor) 加载超时")

    async def _fill_title(self, ed_frame: Frame) -> None:
        title_box = ed_frame.locator("textarea.title-input__inner").first
        await title_box.wait_for(state="visible", timeout=20000)
        await title_box.click()
        await title_box.fill(self.title)
        await ed_frame.wait_for_timeout(400)
        actual = (await title_box.input_value()).strip()
        if actual != self.title:
            raise RuntimeError(f"B站标题写入不一致：期望 {self.title!r}，实际 {actual!r}")
        bilibili_logger.info(_msg("🏷️", f"标题已填写: {self.title}"))

    async def _fill_body(self, page: Page, ed_frame: Frame) -> None:
        assert self.document is not None
        html, insertions = _prepare_body_html_and_markers(self.document.parts)

        await page.context.grant_permissions(
            ["clipboard-read", "clipboard-write"], origin="https://member.bilibili.com"
        )
        body = ed_frame.locator(".tiptap.ProseMirror").first
        await body.wait_for(state="visible", timeout=20000)
        await body.click()

        shortcut = "Meta" if sys.platform == "darwin" else "Control"
        await page.keyboard.press(f"{shortcut}+KeyA")
        await page.keyboard.press("Backspace")
        await ed_frame.evaluate(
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
            raise RuntimeError("B站图文正文粘贴后内容为空")
        bilibili_logger.info(_msg("✍️", f"正文已粘贴（约 {len(body_text)} 字），待插入图片 {len(insertions)} 张"))

        for idx, (marker, img_path) in enumerate(insertions, start=1):
            before_imgs = await body.locator("img").count()
            await _select_marker_in_body(body, marker)
            await page.keyboard.press("Backspace")
            await page.wait_for_timeout(300)

            bfs_done = asyncio.Event()

            async def _on_bfs_resp(resp):
                if "bilibili.com" in resp.url and resp.request.method == "POST" and any(
                    k in resp.url.lower() for k in ("upload_bfs", "bfs", "upcover", "draw/upload")
                ):
                    try:
                        d = await resp.json()
                        if isinstance(d, dict) and d.get("code") == 0:
                            bfs_done.set()
                    except Exception:
                        pass

            page.on("response", _on_bfs_resp)
            try:
                img_tool = ed_frame.locator("eva3-toolbar-image").first
                await img_tool.wait_for(state="visible", timeout=10000)
                try:
                    async with page.expect_file_chooser(timeout=4000) as fc_info:
                        await img_tool.click()
                    fc = await fc_info.value
                    await fc.set_files(str(img_path))
                except Exception:
                    menu_item = ed_frame.get_by_text("上传图片", exact=True).first
                    async with page.expect_file_chooser(timeout=8000) as fc_info:
                        await menu_item.click()
                    fc = await fc_info.value
                    await fc.set_files(str(img_path))

                bilibili_logger.info(_msg("📤", f"正在上传正文图 {idx}/{len(insertions)}: {img_path.name}"))

                deadline = time.monotonic() + self.upload_timeout
                img_appeared_at: float | None = None
                while time.monotonic() < deadline:
                    if await body.locator("img").count() > before_imgs:
                        loaded = await body.locator("img").nth(before_imgs).evaluate(
                            "img => img.complete && img.naturalWidth > 0"
                        )
                        if loaded:
                            if bfs_done.is_set():
                                break
                            if img_appeared_at is None:
                                img_appeared_at = time.monotonic()
                            elif (time.monotonic() - img_appeared_at) >= 4.0:
                                # 兜底：若图片已稳定渲染且未捕获到独立 bfs 响应（如复用缓存）也视为完成
                                break
                    await asyncio.sleep(0.4)
                else:
                    raise TimeoutError(f"B站正文第 {idx} 张图片上传超时: {img_path.name}")
            finally:
                try:
                    page.remove_listener("response", _on_bfs_resp)
                except Exception:
                    pass
            bilibili_logger.success(_msg("🖼️", f"正文图 {idx}/{len(insertions)} 已上传插入: {img_path.name}"))
            # 关闭可能残留的顶部「上传图片」下拉浮层
            try:
                await page.keyboard.press("Escape")
            except Exception:
                pass
            await page.wait_for_timeout(600)

    async def _open_settings_panel(self, ed_frame: Frame) -> None:
        settings_btn = ed_frame.locator("button.settings-button").first
        if await settings_btn.count():
            txt = (await settings_btn.inner_text()).strip()
            if "发布设置" in txt:
                await settings_btn.click()
                await ed_frame.wait_for_timeout(800)

    async def _upload_cover(self, page: Page, ed_frame: Frame) -> None:
        if not self.effective_cover:
            return
        # 开启「自定义封面」开关
        await ed_frame.evaluate(
            """() => {
                const l = [...document.querySelectorAll('label.form-item-label')].find(x => x.textContent.trim() === '自定义封面');
                const sw = l && l.parentElement ? l.parentElement.querySelector('.vui_switch--switch') : null;
                if (sw) {
                    sw.scrollIntoView({block: 'center'});
                    if (sw.getAttribute('aria-checked') !== 'true') sw.click();
                }
            }"""
        )
        await page.wait_for_timeout(800)

        upload_btn = ed_frame.locator(".select-cover .upload-button").first
        if not await upload_btn.count():
            # 若已有封面，跳过
            if await ed_frame.locator(".select-cover img").count():
                bilibili_logger.info(_msg("🖼️", "自定义封面区域已存在封面图"))
                return
            raise RuntimeError("开启自定义封面后未找到上传按钮 (.select-cover .upload-button)")

        await upload_btn.evaluate("el => el.scrollIntoView({block: 'center'})")
        await upload_btn.click()
        await page.wait_for_timeout(500)

        local_opt = ed_frame.get_by_text("本地上传", exact=True).first
        await local_opt.wait_for(state="visible", timeout=5000)

        cover_bfs_done = asyncio.Event()

        async def _on_cover_resp(resp):
            url_l = resp.url.lower()
            if "bilibili.com" in url_l and ("upload_bfs" in url_l or "cover" in url_l) and resp.request.method == "POST":
                try:
                    data = await resp.json()
                    if isinstance(data, dict) and data.get("code") == 0:
                        cover_bfs_done.set()
                except Exception:
                    pass

        page.on("response", _on_cover_resp)
        try:
            async with page.expect_file_chooser(timeout=10000) as fc_info:
                await local_opt.click()
            fc = await fc_info.value
            await fc.set_files(str(self.effective_cover))
            bilibili_logger.info(_msg("📤", f"正在上传自定义封面: {self.effective_cover.name}"))
            await page.wait_for_timeout(1200)

            # 轮询等待封面裁剪弹窗（「选择封面的截取位置」→ 点击弹窗内可见「确定」按钮）与封面预览落盘
            last_crop_click_at = 0.0
            crop_confirmed_count = 0
            deadline = time.monotonic() + self.upload_timeout
            while time.monotonic() < deadline:
                crop_state = await ed_frame.evaluate(
                    """() => {
                        const all = [...document.querySelectorAll('*')];
                        const titleEl = all.find(el => {
                            if (el.children.length > 0) return false;
                            const txt = (el.textContent || '').trim();
                            if (!txt.includes('选择封面的截取位置')) return false;
                            const r = el.getBoundingClientRect();
                            return r.width > 0 && r.height > 0;
                        });
                        if (!titleEl) return { open: false, clicked: false };
                        let box = titleEl.parentElement;
                        while (box && box !== document.body) {
                            const candidates = [...box.querySelectorAll('button, .vui_button, [role="button"], div, span')].filter(el => {
                                const r = el.getBoundingClientRect();
                                if (r.width < 30 || r.height < 20) return false;
                                const style = getComputedStyle(el);
                                if (style.display === 'none' || style.visibility === 'hidden' || style.opacity === '0') return false;
                                const t = (el.innerText || el.textContent || '').trim();
                                return t === '确定' || t === '确认';
                            });
                            if (candidates.length) {
                                const btn = candidates.find(b => b.tagName === 'BUTTON' || (b.className && String(b.className).includes('button'))) || candidates[candidates.length - 1];
                                return { open: true, hasBtn: true, disabled: !!btn.disabled };
                            }
                            box = box.parentElement;
                        }
                        return { open: true, hasBtn: false, disabled: false };
                    }"""
                )

                if crop_state.get("open"):
                    if crop_state.get("hasBtn") and not crop_state.get("disabled") and (time.monotonic() - last_crop_click_at >= 2.0):
                        clicked = await ed_frame.evaluate(
                            """() => {
                                const all = [...document.querySelectorAll('*')];
                                const titleEl = all.find(el => {
                                    if (el.children.length > 0) return false;
                                    const txt = (el.textContent || '').trim();
                                    if (!txt.includes('选择封面的截取位置')) return false;
                                    const r = el.getBoundingClientRect();
                                    return r.width > 0 && r.height > 0;
                                });
                                if (!titleEl) return false;
                                let box = titleEl.parentElement;
                                while (box && box !== document.body) {
                                    const candidates = [...box.querySelectorAll('button, .vui_button, [role="button"], div, span')].filter(el => {
                                        const r = el.getBoundingClientRect();
                                        if (r.width < 30 || r.height < 20) return false;
                                        const style = getComputedStyle(el);
                                        if (style.display === 'none' || style.visibility === 'hidden' || style.opacity === '0') return false;
                                        const t = (el.innerText || el.textContent || '').trim();
                                        return t === '确定' || t === '确认';
                                    });
                                    if (candidates.length) {
                                        const btn = candidates.find(b => b.tagName === 'BUTTON' || (b.className && String(b.className).includes('button'))) || candidates[candidates.length - 1];
                                        btn.click();
                                        return true;
                                    }
                                    box = box.parentElement;
                                }
                                return false;
                            }"""
                        )
                        if clicked:
                            last_crop_click_at = time.monotonic()
                            crop_confirmed_count += 1
                            bilibili_logger.info(_msg("✅", "已确认 B站封面裁剪弹窗"))
                            await page.wait_for_timeout(1200)
                            continue
                    await asyncio.sleep(0.5)
                    continue

                has_preview = await ed_frame.evaluate(
                    """() => {
                        const box = document.querySelector('.select-cover');
                        if (!box) return false;
                        if (box.querySelector('img, canvas')) return true;
                        const bg = [...box.querySelectorAll('*')].some(el => {
                            const s = getComputedStyle(el).backgroundImage || '';
                            return s.includes('url(') && !s.includes('none');
                        });
                        return bg;
                    }"""
                )
                if has_preview or (crop_confirmed_count > 0 and cover_bfs_done.is_set()):
                    break
                await asyncio.sleep(0.5)
            else:
                raise TimeoutError(f"B站自定义封面上传后未检测到预览图: {self.effective_cover.name}")
        finally:
            try:
                page.remove_listener("response", _on_cover_resp)
            except Exception:
                pass
        bilibili_logger.success(_msg("🖼️", f"自定义封面已设置: {self.effective_cover.name}"))

    async def _apply_settings(self, page: Page, ed_frame: Frame) -> None:
        await self._open_settings_panel(ed_frame)

        # 1. 可见范围
        if self.visibility != "public":
            label_text = BILIBILI_VISIBILITY_LABELS[self.visibility]
            await ed_frame.evaluate(
                """(targetText) => {
                    const radios = [...document.querySelectorAll('label.vui_radio')];
                    const hit = radios.find(r => (r.textContent || '').includes(targetText));
                    if (hit) { hit.scrollIntoView({block: 'center'}); hit.click(); }
                }""",
                label_text,
            )
            await page.wait_for_timeout(300)
            bilibili_logger.info(_msg("🔒", f"已设置可见范围: {label_text}"))

        # 2. 自定义封面
        await self._upload_cover(page, ed_frame)

        # 3. 创作声明（原创 / AI辅助创作声明）
        if self.original:
            await ed_frame.evaluate(
                """() => {
                    const labels = [...document.querySelectorAll('label.vui_checkbox')];
                    const hit = labels.find(l => (l.textContent || '').includes('声明此文章为原创'));
                    if (hit && !hit.className.includes('checked')) {
                        const box = hit.querySelector('.vui_checkbox--input-box, input.vui_checkbox--input-original') || hit;
                        box.scrollIntoView({block: 'center'});
                        box.click();
                    }
                }"""
            )
            await page.wait_for_timeout(300)
            bilibili_logger.info(_msg("📝", "已勾选「声明此文章为原创」"))

        if self.ai_declaration:
            await ed_frame.evaluate(
                """() => {
                    const labels = [...document.querySelectorAll('label.vui_checkbox')];
                    const hit = labels.find(l => (l.textContent || '').includes('AI辅助创作声明'));
                    if (hit && !hit.className.includes('checked')) {
                        const box = hit.querySelector('.vui_checkbox--input-box, input.vui_checkbox--input-original') || hit;
                        box.scrollIntoView({block: 'center'});
                        box.click();
                    }
                }"""
            )
            await page.wait_for_timeout(300)
            bilibili_logger.success(_msg("🏷️", "已勾选「AI辅助创作声明」"))

        # 4. 话题（选填）
        if self.topic:
            topic_btn = ed_frame.locator("button.topic-button").first
            if await topic_btn.count():
                await topic_btn.evaluate("el => el.scrollIntoView({block: 'center'})")
                await topic_btn.click(timeout=8000)
                await page.wait_for_timeout(800)
                search_inp = ed_frame.locator("input.topic-search-input").first
                if await search_inp.count():
                    await search_inp.fill(self.topic)
                    await page.wait_for_timeout(1500)
                    # 选中搜索结果中的第一个话题 radio
                    first_radio = ed_frame.locator(".vui_dialog label.vui_radio, [class*='topic'] label.vui_radio").first
                    if await first_radio.count():
                        await first_radio.click(force=True)
                        await page.wait_for_timeout(300)
                        confirm_btn = ed_frame.locator("button").filter(has_text=re.compile(r"^确认$")).last
                        if await confirm_btn.count() and not await confirm_btn.is_disabled():
                            await confirm_btn.click()
                            await page.wait_for_timeout(500)
                            bilibili_logger.info(_msg("🏷️", f"已关联话题: {self.topic}"))
                    else:
                        cancel_btn = ed_frame.locator("button").filter(has_text=re.compile(r"^取消$")).last
                        if await cancel_btn.count():
                            await cancel_btn.click()
                        bilibili_logger.warning(_msg("⚠️", f"未搜索到匹配 B站话题「{self.topic}」，已跳过"))

    async def _save_draft(self, page: Page, ed_frame: Frame) -> dict[str, Any]:
        draft_responses: list[dict] = []

        async def _on_resp(resp):
            if "bilibili.com" in resp.url and resp.request.method == "POST" and any(
                k in resp.url.lower() for k in ("draft", "save", "opus", "article")
            ):
                try:
                    data = await resp.json()
                    draft_responses.append({"url": resp.url.split("?")[0], "data": data})
                except Exception:
                    pass

        page.on("response", _on_resp)
        try:
            draft_btn = ed_frame.locator("button.vui_button").filter(has_text=re.compile(r"^保存为草稿$")).first
            await draft_btn.click(timeout=10000)
            deadline = time.monotonic() + 20
            while time.monotonic() < deadline:
                for item in draft_responses:
                    d = item["data"]
                    if isinstance(d, dict) and d.get("code") == 0:
                        payload = d.get("data") if isinstance(d.get("data"), dict) else {}
                        aid = str(payload.get("aid") or payload.get("draft_id") or payload.get("id") or "")
                        bilibili_logger.success(_msg("💾", f"B站草稿已保存 (id={aid or 'ok'})"))
                        return {"status": "draft_saved", "draft_id": aid, "api_url": item["url"]}
                await asyncio.sleep(0.5)
            raise TimeoutError("点击「保存为草稿」后 20 秒内未收到成功确认")
        finally:
            try:
                page.remove_listener("response", _on_resp)
            except Exception:
                pass

    async def _submit_publish(self, page: Page, ed_frame: Frame) -> dict[str, Any]:
        publish_responses: list[dict] = []

        async def _on_resp(resp):
            if "bilibili.com" not in resp.url or resp.request.method != "POST":
                return
            lower = resp.url.lower()
            if any(skip in lower for skip in ("log/web", "gaia", "ticket", "upload", "bfs", "report")):
                return
            try:
                data = await resp.json()
            except Exception:
                return
            clean_url = resp.url.split("?")[0]
            if self.debug:
                bilibili_logger.info(_msg("📡", f"B站 POST 响应: {clean_url} -> code={data.get('code') if isinstance(data, dict) else '?'} msg={data.get('message') or data.get('msg') if isinstance(data, dict) else ''}"))
            if "draft" in lower and not any(k in lower for k in ("publish", "submit", "create")):
                return
            if any(
                k in lower
                for k in (
                    "create/dyn",
                    "create/opus",
                    "opus/create",
                    "article/addup",
                    "article/create",
                    "article/add",
                    "opus/add",
                    "publish",
                    "submit",
                )
            ):
                publish_responses.append({"url": clean_url, "data": data})

        page.on("response", _on_resp)
        try:
            await page.wait_for_timeout(1500)
            pub_btn = ed_frame.locator("button.vui_button.vui_button--blue").filter(
                has_text=re.compile(r"^发布$")
            ).first
            await pub_btn.wait_for(state="visible", timeout=10000)
            await pub_btn.click(timeout=10000)
            bilibili_logger.info(_msg("🚀", "已点击 B站「发布」按钮，等待提交确认"))

            confirm_clicked = False
            deadline = time.monotonic() + 45
            while time.monotonic() < deadline:
                # 1) 检查二次确认弹窗（仅点击当前可见按钮）
                if not confirm_clicked:
                    for scope in (ed_frame, page):
                        cbtns = scope.locator("button.vui_button--blue:visible, button.vui_button--primary:visible").filter(
                            has_text=re.compile(r"^(确认发布|继续发布|确定|确认)$")
                        )
                        if await cbtns.count():
                            cbtn = cbtns.last
                            try:
                                if await cbtn.is_visible() and not await cbtn.is_disabled():
                                    await cbtn.click()
                                    confirm_clicked = True
                                    bilibili_logger.info(_msg("✅", "已点击 B站发布确认按钮"))
                                    break
                            except Exception:
                                pass

                # 2) 检测风控/验证码拦截
                try:
                    txt = await page.inner_text("body")
                    for kw in BILIBILI_SECURITY_KEYWORDS:
                        if kw in txt:
                            dbg = await self._save_debug_screenshot(page, "publish_security_blocked")
                            raise RuntimeError(
                                f"B站触发安全验证拦截（{kw}），请人工处理；切勿自动重发，请先运行 `sau bilibili verify` 核实（截图: {dbg}）"
                            )
                except RuntimeError:
                    raise
                except Exception:
                    pass

                # 3) 检查发布接口返回
                for item in publish_responses:
                    d = item["data"]
                    if not isinstance(d, dict):
                        continue
                    code = d.get("code")
                    if code is not None and code != 0:
                        dbg = await self._save_debug_screenshot(page, "publish_api_error")
                        raise RuntimeError(
                            f"B站图文发布接口返回错误（{item['url']}）: code={code}, message={d.get('message') or d.get('msg')}（截图: {dbg}）"
                        )
                    if code == 0:
                        payload = d.get("data") if isinstance(d.get("data"), dict) else {}
                        opus_id = str(
                            payload.get("dyn_id_str")
                            or payload.get("dyn_id")
                            or payload.get("opus_id")
                            or ""
                        )
                        cv_id = str(payload.get("aid") or payload.get("id") or "")
                        await page.wait_for_timeout(1500)
                        bilibili_logger.success(
                            _msg("🥳", f"B站图文发布成功 (opus_id={opus_id or 'pending'}, cv_id={cv_id or ''})")
                        )
                        return {
                            "status": "published",
                            "opus_id": opus_id,
                            "cv_id": cv_id,
                            "api_url": item["url"],
                            "url": f"https://www.bilibili.com/opus/{opus_id}" if opus_id else page.url,
                        }

                # 4) 检测提交成功弹窗（「你的专栏已提交成功」/「发布成功」+「点击查看」）
                success_modal_visible = False
                for scope in (ed_frame, page):
                    try:
                        hit = await scope.evaluate(
                            """() => {
                                const text = (document.body && document.body.innerText) || '';
                                return text.includes('你的专栏已提交成功') || text.includes('专栏已提交成功') || text.includes('图文发布成功');
                            }"""
                        )
                        if hit:
                            success_modal_visible = True
                            break
                    except Exception:
                        pass

                if success_modal_visible:
                    opus_id = ""
                    cv_id = ""
                    await page.wait_for_timeout(1500)
                    try:
                        r = await page.context.request.get(
                            "https://api.bilibili.com/x/article/creative/article/list?group=0&sort=&pn=1&ps=5",
                            headers={"Referer": "https://member.bilibili.com/"},
                            timeout=10000,
                        )
                        if r.ok:
                            d = await r.json()
                            arts = ((d.get("artlist") or {}).get("articles")) or []
                            for a in arts:
                                if str(a.get("title") or "").strip() == self.title:
                                    cv_id = str(a.get("id") or "")
                                    break
                    except Exception:
                        pass
                    result_url = (
                        f"https://www.bilibili.com/opus/{opus_id}"
                        if opus_id
                        else (f"https://www.bilibili.com/read/cv{cv_id}" if cv_id else page.url)
                    )
                    bilibili_logger.success(
                        _msg("🥳", f"B站图文已提交成功 (cv_id={cv_id or 'pending'}, url={result_url})")
                    )
                    return {
                        "status": "published",
                        "opus_id": opus_id,
                        "cv_id": cv_id,
                        "url": result_url,
                    }

                # 5) 检测跳转到管理页或作品页
                if any(k in page.url for k in ("upload-manager/opus", "/opus/", "/read/cv")):
                    bilibili_logger.success(_msg("🥳", f"B站图文发布成功，已跳转: {page.url}"))
                    return {"status": "published", "opus_id": "", "cv_id": "", "url": page.url}

                await asyncio.sleep(1.0)

            dbg = await self._save_debug_screenshot(page, "publish_timeout")
            raise TimeoutError(
                f"B站图文发布在 45 秒内未收到成功确认（当前 URL: {page.url}，截图: {dbg}）。"
                "请先执行 `sau bilibili verify --account <name>` 核实图文管理，切勿盲目重发。"
            )
        finally:
            try:
                page.remove_listener("response", _on_resp)
            except Exception:
                pass

    async def upload(self, playwright: Playwright) -> dict[str, Any]:
        bilibili_logger.info(_msg("🧍", "先校验 B站图文原稿、封面与声明参数"))
        self.validate_upload_args()

        browser = await playwright.chromium.launch(**build_bilibili_launch_kwargs(headless=self.headless))
        context = await browser.new_context(
            storage_state=str(self.account_file),
            viewport={"width": 1440, "height": 1100},
            locale="zh-CN",
        )
        logged_in = False
        try:
            page = await context.new_page()
            await page.goto(BILIBILI_ARTICLE_EDIT_URL, wait_until="domcontentloaded", timeout=60000)
            await page.wait_for_timeout(3000)
            if bilibili_is_login_url(page.url):
                raise RuntimeError(f"B站网页端 cookie 已失效，请先重新登录: {self.account_file}")
            identity = await read_bilibili_identity(page)
            if not identity.get("is_login"):
                raise RuntimeError(f"B站网页端登录态失效，请先运行 `sau bilibili web-login`: {self.account_file}")
            logged_in = True

            ed_frame = await self._wait_editor_frame(page, timeout_s=35.0)
            bilibili_logger.info(
                _msg("🧭", f"B站新版图文编辑器已就绪（UP主: {identity.get('uname')} / mid={identity.get('mid')}）")
            )

            await self._fill_title(ed_frame)
            await self._fill_body(page, ed_frame)
            await self._apply_settings(page, ed_frame)

            base_meta = {
                "title": self.title,
                "cover": str(self.effective_cover) if self.effective_cover else None,
                "inline_images": len(self.document.images) if self.document else 0,
                "original": self.original,
                "ai_declaration": self.ai_declaration,
                "visibility": self.visibility,
                "topic": self.topic,
            }

            if self.prepare_only:
                shot = await self._save_debug_screenshot(page, "prepared") if self.debug else None
                bilibili_logger.success(_msg("🧪", "prepare-only 模式完成：标题、正文、插图、封面与声明均已填好，未发布"))
                result = {"status": "prepared", "url": page.url, "screenshot": shot, **base_meta}
            elif self.draft:
                draft_res = await self._save_draft(page, ed_frame)
                result = {**draft_res, **base_meta}
            else:
                pub_res = await self._submit_publish(page, ed_frame)
                result = {**pub_res, **base_meta}

            return result
        except Exception:
            if self.debug and "page" in locals():
                shot = await self._save_debug_screenshot(page, "error")
                bilibili_logger.warning(_msg("📸", f"出错现场截图已保存: {shot}"))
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


async def verify_bilibili_works(
    account_file: str | Path,
    *,
    title_query: str | None = None,
    opus_id: str | None = None,
    limit: int = 20,
    headless: bool = True,
) -> dict[str, Any]:
    """只读访问 B站创作中心「图文管理」拦截 creationlist 与 article/list 核验图文作品。"""
    web_account_path = resolve_bilibili_web_account_file(account_file)
    if not web_account_path.is_file():
        return {
            "ok": False,
            "reason": "cookie_missing",
            "message": f"B站网页端 cookie 不存在，请先运行 `sau bilibili web-login`: {web_account_path}",
        }

    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(**build_bilibili_launch_kwargs(headless=headless))
        context = await browser.new_context(
            storage_state=str(web_account_path),
            viewport={"width": 1440, "height": 1000},
            locale="zh-CN",
        )
        try:
            page = await context.new_page()
            creation_items: list[dict] = []

            async def _on_resp(resp):
                if "/opus/creationlist" in resp.url:
                    try:
                        payload = await resp.json()
                        items = ((payload.get("data") or {}).get("items")) or []
                        if isinstance(items, list):
                            creation_items.extend(items)
                    except Exception:
                        pass

            page.on("response", _on_resp)
            await page.goto(BILIBILI_OPUS_MANAGE_URL, wait_until="domcontentloaded", timeout=60000)

            deadline = time.monotonic() + 18
            while time.monotonic() < deadline:
                if bilibili_is_login_url(page.url):
                    return {
                        "ok": False,
                        "reason": "not_logged_in",
                        "message": "B站网页端登录态已失效，请重新登录",
                        "url": page.url,
                    }
                if creation_items:
                    break
                await asyncio.sleep(0.5)

            identity = await read_bilibili_identity(page)
            if not identity.get("is_login"):
                return {
                    "ok": False,
                    "reason": "not_logged_in",
                    "message": "B站 /x/web-interface/nav 返回未登录",
                }
            try:
                await context.storage_state(path=str(web_account_path))
            except Exception:
                pass

            # 同时读取 /x/article/creative/article/list 补充精确标题、cv_id、状态与阅读数据
            article_fallback: list[dict] = []
            try:
                r = await context.request.get(
                    f"https://api.bilibili.com/x/article/creative/article/list?group=0&sort=&pn=1&ps={max(20, int(limit))}",
                    headers={"Referer": "https://member.bilibili.com/"},
                    timeout=10000,
                )
                if r.ok:
                    d = await r.json()
                    arts = ((d.get("artlist") or {}).get("articles")) or []
                    if isinstance(arts, list):
                        article_fallback.extend(arts)
            except Exception:
                pass

            normalized = _merge_bilibili_work_lists(creation_items, article_fallback)

            matched = _filter_bilibili_works(
                normalized,
                title_query=title_query,
                opus_id=opus_id,
            )
            return {
                "ok": True,
                "uname": identity.get("uname", ""),
                "mid": identity.get("mid"),
                "fetched_count": len(normalized),
                "matched_count": len(matched),
                "items": matched[: max(1, int(limit))],
            }
        finally:
            await context.close()
            await browser.close()
