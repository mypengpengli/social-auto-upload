"""toutiao（今日头条）的命令参数与执行逻辑（登录、校验、图文发布与后台核验）。"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from sau_commands.arguments import (
    add_runtime_flags,
    existing_file_path,
    parse_image_files,
    parse_tags,
    resolve_account_file,
)
from uploader.toutiao_uploader.article import (
    TOUTIAO_DECLARATION_LABELS,
    ToutiaoArticle,
    parse_toutiao_declarations,
    verify_toutiao_content,
)
from uploader.toutiao_uploader.note import ToutiaoNote
from uploader.toutiao_uploader.session import (
    check_toutiao_account,
    login_toutiao_account,
)
from utils.article_render import ARTICLE_THEMES


def register(platform_parsers):
    """声明今日头条命令、参数及合法选项。"""
    toutiao_parser = platform_parsers.add_parser("toutiao", help="Toutiao (今日头条) article publishing and verification")
    toutiao_actions = toutiao_parser.add_subparsers(dest="action", required=True)

    toutiao_login = toutiao_actions.add_parser("login", help="Log in to Toutiao creator studio and save session")
    toutiao_login.add_argument("--account", required=True, help="Toutiao user-defined account_name")
    toutiao_login.add_argument("--timeout", type=int, default=600, help="Login timeout in seconds (default 600)")
    add_runtime_flags(toutiao_login)
    toutiao_login.set_defaults(headless=False)

    toutiao_check = toutiao_actions.add_parser("check", help="Check whether saved Toutiao cookie is valid")
    toutiao_check.add_argument("--account", required=True, help="Toutiao user-defined account_name")
    add_runtime_flags(toutiao_check)

    toutiao_article = toutiao_actions.add_parser(
        "upload-article",
        help="Publish or draft a Toutiao rich-text article (HTML/Markdown/TXT)",
    )
    toutiao_article.add_argument("--account", required=True, help="Toutiao user-defined account_name")
    toutiao_article.add_argument("--title", required=True, help="Article title (2-30 chars)")
    toutiao_article.add_argument(
        "--content-file",
        required=True,
        type=existing_file_path,
        help="UTF-8 HTML, Markdown, or TXT article file",
    )
    toutiao_article.add_argument(
        "--theme",
        choices=tuple(ARTICLE_THEMES.keys()),
        default=None,
        help="Optional Markdown rendering theme (default when omitted for .md)",
    )
    toutiao_article.add_argument(
        "--cover",
        type=existing_file_path,
        default=None,
        help="Optional single cover image path (defaults to first inline body image)",
    )
    toutiao_article.add_argument(
        "--no-cover",
        action="store_true",
        help="Select 无封面 instead of uploading a cover image",
    )
    toutiao_article.add_argument(
        "--declarations",
        default="",
        help=(
            "Comma-separated 作品声明 keys: "
            + ",".join(TOUTIAO_DECLARATION_LABELS.keys())
            + " (e.g. network,ai)"
        ),
    )
    toutiao_article.add_argument(
        "--first-publish",
        action="store_true",
        help="Check 声明首发「头条首发」 (only for 72h Toutiao-exclusive articles)",
    )
    toutiao_article.add_argument(
        "--no-weitoutiao",
        action="store_true",
        help="Uncheck 同时发布微头条",
    )
    toutiao_article.add_argument(
        "--no-ads",
        action="store_true",
        help="Select 不投放广告 instead of 投放广告赚收益",
    )
    toutiao_article.add_argument(
        "--draft",
        action="store_true",
        help="Wait for auto-saved draft without clicking publish",
    )
    toutiao_article.add_argument(
        "--prepare-only",
        action="store_true",
        help="Fill title, body, images, cover, and options without publishing",
    )
    toutiao_article.add_argument(
        "--upload-timeout",
        type=int,
        default=60,
        help="Per-image upload timeout in seconds (default 60)",
    )
    add_runtime_flags(toutiao_article)
    # 实机验证：头条号 /mp/agw/article/publish 在无头模式下会返回 code=7050（保存失败），默认使用有头模式。
    toutiao_article.set_defaults(headless=False)

    toutiao_note = toutiao_actions.add_parser(
        "upload-note",
        help="Publish or draft a Toutiao 微头条 multi-image post (1-9 images + short text + #tags#)",
    )
    toutiao_note.add_argument("--account", required=True, help="Toutiao user-defined account_name")
    toutiao_note.add_argument(
        "--images",
        required=True,
        nargs="+",
        type=existing_file_path,
        help="1-9 image paths (e.g. 3:4 poster cards)",
    )
    toutiao_note.add_argument("--title", default="", help="Optional hook headline prepended as the first line")
    toutiao_note.add_argument("--note", default="", help="Optional body text")
    toutiao_note.add_argument(
        "--notef",
        "--note-file",
        dest="notef",
        type=existing_file_path,
        help="Read UTF-8 body text from file",
    )
    toutiao_note.add_argument("--tags", default="", help="Comma-separated tags formatted as #tag#")
    toutiao_note.add_argument(
        "--declarations",
        default="",
        help=(
            "Comma-separated 作品声明 keys: "
            + ",".join(TOUTIAO_DECLARATION_LABELS.keys())
            + " (e.g. personal or ai)"
        ),
    )
    toutiao_note.add_argument(
        "--first-publish",
        action="store_true",
        help="Check 声明首发「头条首发」 (only for 72h Toutiao-exclusive posts)",
    )
    toutiao_note.add_argument("--draft", action="store_true", help="Click 存草稿 instead of publishing")
    toutiao_note.add_argument("--prepare-only", action="store_true", help="Fill images, body, and options without publishing")
    toutiao_note.add_argument("--upload-timeout", type=int, default=60, help="Upload timeout in seconds (default 60)")
    add_runtime_flags(toutiao_note)
    toutiao_note.set_defaults(headless=False)

    toutiao_verify = toutiao_actions.add_parser(
        "verify",
        help="Read-only verify published/reviewing/draft works in 头条号作品管理",
    )
    toutiao_verify.add_argument("--account", required=True, help="Toutiao user-defined account_name")
    toutiao_verify.add_argument("--title", default=None, help="Title substring to match")
    toutiao_verify.add_argument("--group-id", default=None, help="Exact Toutiao group_id / gid to match")
    toutiao_verify.add_argument(
        "--type",
        dest="content_type",
        choices=("all", "article", "weitoutiao"),
        default="all",
        help="Filter content tab (all/article/weitoutiao)",
    )
    toutiao_verify.add_argument(
        "--collection",
        choices=("all", "draft"),
        default="all",
        help="Query published content list (all) or draft box (draft)",
    )
    add_runtime_flags(toutiao_verify)


@dataclass(slots=True)
class ToutiaoArticleUploadRequest:
    account_name: str
    title: str
    content_file: Path
    cover_file: Path | None = None
    no_cover: bool = False
    theme: str | None = None
    declarations: list[str] | None = None
    first_publish: bool = False
    weitoutiao: bool = True
    ads: bool = True
    draft: bool = False
    prepare_only: bool = False
    upload_timeout: int = 60
    debug: bool = False
    headless: bool = True


async def upload_toutiao_article(request: ToutiaoArticleUploadRequest) -> dict:
    account_file = resolve_account_file("toutiao", request.account_name)
    if not account_file.exists():
        raise RuntimeError(
            f"Toutiao cookie is missing: {account_file}. Run `sau toutiao login --account {request.account_name}` first."
        )
    app = ToutiaoArticle(
        title=request.title,
        content_file=request.content_file,
        account_file=account_file,
        cover=request.cover_file,
        no_cover=request.no_cover,
        theme=request.theme,
        declarations=request.declarations,
        first_publish=request.first_publish,
        weitoutiao=request.weitoutiao,
        ads=request.ads,
        draft=request.draft,
        prepare_only=request.prepare_only,
        upload_timeout=request.upload_timeout,
        debug=request.debug,
        headless=request.headless,
    )
    return await app.main()


async def run(args):
    """执行今日头条命令。"""
    account_file = resolve_account_file("toutiao", args.account)
    if args.action == "login":
        result = await login_toutiao_account(
            account_file,
            headless=bool(getattr(args, "headless", False)),
            timeout=int(getattr(args, "timeout", 600)),
        )
        if not result.get("success"):
            raise RuntimeError(result.get("message") or "今日头条登录失败")
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0

    if args.action == "check":
        is_valid = await check_toutiao_account(account_file, headless=bool(getattr(args, "headless", True)))
        print("valid" if is_valid else "invalid")
        return 0 if is_valid else 1

    if args.action == "upload-article":
        request = ToutiaoArticleUploadRequest(
            account_name=args.account,
            title=args.title,
            content_file=args.content_file,
            cover_file=getattr(args, "cover", None),
            no_cover=bool(getattr(args, "no_cover", False)),
            theme=getattr(args, "theme", None),
            declarations=parse_toutiao_declarations(getattr(args, "declarations", "")),
            first_publish=bool(getattr(args, "first_publish", False)),
            weitoutiao=not bool(getattr(args, "no_weitoutiao", False)),
            ads=not bool(getattr(args, "no_ads", False)),
            draft=bool(getattr(args, "draft", False)),
            prepare_only=bool(getattr(args, "prepare_only", False)),
            upload_timeout=int(getattr(args, "upload_timeout", 60)),
            debug=bool(getattr(args, "debug", False)),
            headless=bool(getattr(args, "headless", True)),
        )
        result = await upload_toutiao_article(request)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0

    if args.action == "upload-note":
        note_file = getattr(args, "notef", None)
        note_text = note_file.read_text(encoding="utf-8").strip() if note_file else (getattr(args, "note", "") or "")
        app = ToutiaoNote(
            images=parse_image_files(args.images),
            account_file=account_file,
            title=getattr(args, "title", "") or "",
            note=note_text,
            tags=parse_tags(getattr(args, "tags", "") or ""),
            declarations=parse_toutiao_declarations(getattr(args, "declarations", "")),
            first_publish=bool(getattr(args, "first_publish", False)),
            draft=bool(getattr(args, "draft", False)),
            prepare_only=bool(getattr(args, "prepare_only", False)),
            upload_timeout=int(getattr(args, "upload_timeout", 60)),
            debug=bool(getattr(args, "debug", False)),
            headless=bool(getattr(args, "headless", False)),
        )
        result = await app.main()
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0

    if args.action == "verify":
        result = await verify_toutiao_content(
            account_file,
            title=getattr(args, "title", None),
            group_id=getattr(args, "group_id", None),
            content_type=getattr(args, "content_type", "all"),
            collection=getattr(args, "collection", "all"),
            headless=bool(getattr(args, "headless", True)),
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
        has_filter = bool(getattr(args, "title", None) or getattr(args, "group_id", None))
        return 0 if (not has_filter or result["matched_count"] > 0) else 1

    raise RuntimeError(f"Unsupported Toutiao action: {args.action}")
