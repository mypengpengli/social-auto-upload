"""qiehao（企鹅号 / 腾讯内容开放平台 om.qq.com）的命令参数与执行逻辑。"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from sau_commands.arguments import (
    add_runtime_flags,
    existing_file_path,
    parse_tags,
    resolve_account_file,
)
from uploader.qiehao_uploader.article import (
    QIEHAO_DECLARATION_LABELS,
    QiehaoArticle,
    verify_qiehao_works,
)
from uploader.qiehao_uploader.session import (
    check_qiehao_account,
    login_qiehao_account,
)
from utils.article_render import ARTICLE_THEMES


def register(platform_parsers):
    """声明企鹅号命令、参数及合法选项。"""
    qiehao_parser = platform_parsers.add_parser("qiehao", help="Qiehao (企鹅号 om.qq.com) publishing and verification")
    qiehao_actions = qiehao_parser.add_subparsers(dest="action", required=True)

    qiehao_login = qiehao_actions.add_parser("login", help="Log in to Qiehao (om.qq.com) and save session")
    qiehao_login.add_argument("--account", required=True, help="Qiehao user-defined account_name")
    qiehao_login.add_argument("--timeout", type=int, default=600, help="Login timeout in seconds (default 600)")
    add_runtime_flags(qiehao_login)
    qiehao_login.set_defaults(headless=False)

    qiehao_check = qiehao_actions.add_parser("check", help="Check whether saved Qiehao cookie is valid")
    qiehao_check.add_argument("--account", required=True, help="Qiehao user-defined account_name")
    add_runtime_flags(qiehao_check)

    qiehao_article = qiehao_actions.add_parser(
        "upload-article",
        help="Publish or draft a Qiehao rich-text article (HTML/Markdown/TXT)",
    )
    qiehao_article.add_argument("--account", required=True, help="Qiehao user-defined account_name")
    qiehao_article.add_argument("--title", required=True, help="Article title (5-64 chars)")
    qiehao_article.add_argument(
        "--content-file",
        required=True,
        type=existing_file_path,
        help="UTF-8 HTML, Markdown, or TXT article file",
    )
    qiehao_article.add_argument(
        "--theme",
        choices=tuple(ARTICLE_THEMES.keys()),
        default=None,
        help="Optional Markdown rendering theme",
    )
    qiehao_article.add_argument(
        "--cover",
        type=existing_file_path,
        default=None,
        help="Optional single cover image path (defaults to first inline body image)",
    )
    qiehao_article.add_argument(
        "--no-cover",
        action="store_true",
        help="Do not set a cover image",
    )
    qiehao_article.add_argument(
        "--category",
        default=None,
        help="Optional article category name (e.g. 科技, 互联网, 数码)",
    )
    qiehao_article.add_argument(
        "--tags",
        default="",
        help="Optional comma-separated tags (up to 9, each <=8 chars)",
    )
    qiehao_article.add_argument(
        "--declaration",
        default=None,
        help=(
            "Optional 内容自主声明: "
            + ", ".join(f"{k}({v})" for k, v in QIEHAO_DECLARATION_LABELS.items())
            + ", or exact Chinese label"
        ),
    )
    qiehao_article.add_argument("--draft", action="store_true", help="Click 存草稿 instead of 发布")
    qiehao_article.add_argument("--prepare-only", action="store_true", help="Fill form without publishing or saving draft")
    qiehao_article.add_argument("--upload-timeout", type=int, default=60, help="Per-image upload timeout in seconds (default 60)")
    add_runtime_flags(qiehao_article)

    qiehao_verify = qiehao_actions.add_parser("verify", help="Read-only verify works in 企鹅号内容管理")
    qiehao_verify.add_argument("--account", required=True, help="Qiehao user-defined account_name")
    qiehao_verify.add_argument("--title", default=None, help="Title substring to match")
    qiehao_verify.add_argument("--article-id", default=None, help="Exact Qiehao article_id to match")
    qiehao_verify.add_argument("--type", choices=("all", "article", "video"), default="all", help="Work type filter")
    qiehao_verify.add_argument("--limit", type=int, default=20, help="Max items to return (default 20)")
    add_runtime_flags(qiehao_verify)


@dataclass(slots=True)
class QiehaoArticleUploadRequest:
    account_name: str
    title: str
    content_file: Path
    cover_file: Path | None = None
    no_cover: bool = False
    theme: str | None = None
    category: str | None = None
    tags: list[str] | None = None
    declaration: str | None = None
    draft: bool = False
    prepare_only: bool = False
    headless: bool = True
    debug: bool = False
    upload_timeout: int = 60


async def upload_qiehao_article(request: QiehaoArticleUploadRequest) -> dict:
    account_file = resolve_account_file("qiehao", request.account_name)
    app = QiehaoArticle(
        title=request.title,
        content_file=request.content_file,
        account_file=account_file,
        cover=request.cover_file,
        no_cover=request.no_cover,
        theme=request.theme,
        category=request.category,
        tags=request.tags,
        declaration=request.declaration,
        draft=request.draft,
        prepare_only=request.prepare_only,
        headless=request.headless,
        debug=request.debug,
        upload_timeout=request.upload_timeout,
    )
    return await app.main()


async def run(args):
    account_file = resolve_account_file("qiehao", args.account)
    if args.action == "login":
        result = await login_qiehao_account(
            account_file,
            headless=getattr(args, "headless", False),
            timeout=getattr(args, "timeout", 600),
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
        if not result.get("success"):
            raise RuntimeError(result.get("message") or "企鹅号登录失败")
        return 0

    if args.action == "check":
        is_valid = await check_qiehao_account(
            account_file,
            headless=getattr(args, "headless", True),
        )
        print("valid" if is_valid else "invalid")
        return 0 if is_valid else 1

    if args.action == "upload-article":
        request = QiehaoArticleUploadRequest(
            account_name=args.account,
            title=args.title,
            content_file=args.content_file,
            cover_file=getattr(args, "cover", None),
            no_cover=bool(getattr(args, "no_cover", False)),
            theme=getattr(args, "theme", None),
            category=getattr(args, "category", None),
            tags=parse_tags(getattr(args, "tags", "") or ""),
            declaration=getattr(args, "declaration", None),
            draft=bool(getattr(args, "draft", False)),
            prepare_only=bool(getattr(args, "prepare_only", False)),
            headless=bool(getattr(args, "headless", True)),
            debug=bool(getattr(args, "debug", False)),
            upload_timeout=int(getattr(args, "upload_timeout", 60)),
        )
        result = await upload_qiehao_article(request)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0

    if args.action == "verify":
        result = await verify_qiehao_works(
            account_file,
            title_query=getattr(args, "title", None),
            article_id=getattr(args, "article_id", None),
            media_type=getattr(args, "type", "all"),
            limit=getattr(args, "limit", 20),
            headless=bool(getattr(args, "headless", True)),
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
        if not result.get("ok"):
            return 1
        if getattr(args, "title", None) or getattr(args, "article_id", None):
            return 0 if result.get("matched_count", 0) > 0 else 1
        return 0

    raise RuntimeError(f"Unsupported Qiehao action: {args.action}")
