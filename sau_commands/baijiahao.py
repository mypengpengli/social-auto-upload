"""baijiahao 的命令参数与执行逻辑（视频、图文文章发布与后台核验）。"""
from __future__ import annotations
import json
from dataclasses import dataclass
from pathlib import Path
from uploader.baijiahao_uploader.article import (
    BaiJiaHaoArticle,
    verify_baijiahao_content,
)
from uploader.baijiahao_uploader.main import (
    BaiJiaHaoVideo,
    baijiahao_setup,
    cookie_auth as baijiahao_cookie_auth,
)
from sau_commands.arguments import (
    SCHEDULE_FORMAT,
    add_runtime_flags,
    existing_file_path,
    parse_tags,
    resolve_account_file,
)
from utils.article_render import ARTICLE_THEMES


def register(platform_parsers):
    """声明本平台命令、参数及合法选项。"""
    schedule_help = SCHEDULE_FORMAT.replace("%", "%%")
    baijiahao_parser = platform_parsers.add_parser("baijiahao", help="Baidu Baijiahao operations")
    baijiahao_actions = baijiahao_parser.add_subparsers(dest="action", required=True)

    for action_name in ("login", "check"):
        action_parser = baijiahao_actions.add_parser(action_name, help=f"Baijiahao {action_name}")
        action_parser.add_argument("--account", required=True, help="Baijiahao user-defined account_name")
        if action_name == "login":
            add_runtime_flags(action_parser)

    baijiahao_upload_video_parser = baijiahao_actions.add_parser("upload-video", help="Upload one video to Baijiahao")
    baijiahao_upload_video_parser.add_argument("--account", required=True, help="Baijiahao user-defined account_name")
    baijiahao_upload_video_parser.add_argument("--file", required=True, type=existing_file_path, help="Video file path")
    baijiahao_upload_video_parser.add_argument("--title", required=True, help="Video title")
    baijiahao_upload_video_parser.add_argument("--desc", default="", help="Optional video description")
    baijiahao_upload_video_parser.add_argument("--tags", default="", help="Comma-separated tags, such as tag1,tag2")
    baijiahao_upload_video_parser.add_argument("--thumbnail", type=existing_file_path, help="Optional cover image path")
    baijiahao_upload_video_parser.add_argument("--collection", default=None, help="Optional collection name")
    add_runtime_flags(baijiahao_upload_video_parser)

    baijiahao_upload_article_parser = baijiahao_actions.add_parser(
        "upload-article",
        help="Upload or save a Baijiahao rich-text article (HTML/Markdown/TXT)",
    )
    baijiahao_upload_article_parser.add_argument("--account", required=True, help="Baijiahao user-defined account_name")
    baijiahao_upload_article_parser.add_argument("--title", required=True, help="Article title (2-64 chars)")
    baijiahao_upload_article_parser.add_argument(
        "--content-file",
        required=True,
        type=existing_file_path,
        help="UTF-8 HTML, Markdown, or TXT article file",
    )
    baijiahao_upload_article_parser.add_argument(
        "--theme",
        choices=tuple(ARTICLE_THEMES.keys()),
        default=None,
        help="Optional Markdown rendering theme (default when omitted for .md)",
    )
    baijiahao_upload_article_parser.add_argument(
        "--cover",
        type=existing_file_path,
        default=None,
        help="Optional cover image path (defaults to first inline body image if omitted)",
    )
    baijiahao_upload_article_parser.add_argument(
        "--ai-declaration",
        action="store_true",
        help="Check 创作声明「采用AI生成内容」",
    )
    baijiahao_upload_article_parser.add_argument(
        "--no-auto-video",
        action="store_true",
        help="Uncheck 智能创作「自动生成视频」",
    )
    baijiahao_upload_article_parser.add_argument(
        "--no-auto-podcast",
        action="store_true",
        help="Uncheck 智能创作「自动生成播客」",
    )
    baijiahao_upload_article_parser.add_argument(
        "--draft",
        action="store_true",
        help="Save to Baijiahao drafts (存草稿) instead of publishing",
    )
    baijiahao_upload_article_parser.add_argument(
        "--prepare-only",
        action="store_true",
        help="Fill title, body, images, cover, and options without saving or publishing",
    )
    baijiahao_upload_article_parser.add_argument(
        "--upload-timeout",
        type=int,
        default=60,
        help="Per-image upload timeout in seconds (default 60)",
    )
    add_runtime_flags(baijiahao_upload_article_parser)

    baijiahao_verify_parser = baijiahao_actions.add_parser(
        "verify",
        help="Read-only verify published/draft Baijiahao works in 作品管理",
    )
    baijiahao_verify_parser.add_argument("--account", required=True, help="Baijiahao user-defined account_name")
    baijiahao_verify_parser.add_argument("--title", default=None, help="Title substring to match")
    baijiahao_verify_parser.add_argument("--article-id", default=None, help="Exact Baijiahao article_id to match")
    baijiahao_verify_parser.add_argument(
        "--type",
        dest="content_type",
        choices=("all", "news", "video"),
        default="all",
        help="Filter by content type (all/news/video)",
    )
    baijiahao_verify_parser.add_argument(
        "--collection",
        choices=("all", "publish", "draft"),
        default="all",
        help="Filter by status collection (all/publish/draft)",
    )
    add_runtime_flags(baijiahao_verify_parser)


@dataclass(slots=True)
class BaijiahaoVideoUploadRequest:
    account_name: str
    video_file: Path
    title: str
    description: str
    tags: list[str]
    thumbnail_file: Path | None = None
    collection_name: str | None = None
    debug: bool = True
    headless: bool = True


@dataclass(slots=True)
class BaijiahaoArticleUploadRequest:
    account_name: str
    title: str
    content_file: Path
    cover_file: Path | None = None
    theme: str | None = None
    ai_declaration: bool = False
    auto_video: bool = True
    auto_podcast: bool = True
    draft: bool = False
    prepare_only: bool = False
    upload_timeout: int = 60
    debug: bool = False
    headless: bool = True


async def login_baijiahao_account(account_name: str, headless: bool = True, qrcode_callback=None) -> dict:
    account_file = resolve_account_file("baijiahao", account_name)
    return await baijiahao_setup(str(account_file), handle=True, return_detail=True, headless=headless, qrcode_callback=qrcode_callback)


async def check_baijiahao_account(account_name: str) -> bool:
    account_file = resolve_account_file("baijiahao", account_name)
    if not account_file.exists():
        return False
    return await baijiahao_cookie_auth(str(account_file))


async def upload_baijiahao_video(request: BaijiahaoVideoUploadRequest) -> Path:
    account_file = resolve_account_file("baijiahao", request.account_name)
    is_ready = await baijiahao_setup(str(account_file), handle=False)
    if not is_ready:
        raise RuntimeError(
            f"Baijiahao cookie is missing or expired: {account_file}. Run `sau baijiahao login --account {request.account_name}` first."
        )

    app = BaiJiaHaoVideo(
        title=request.title,
        file_path=str(request.video_file),
        tags=request.tags,
        account_file=str(account_file),
        desc=request.description,
        thumbnail_path=str(request.thumbnail_file) if request.thumbnail_file else None,
        collection_name=request.collection_name,
        debug=request.debug,
        headless=request.headless,
    )
    await app.main()
    return account_file


async def upload_baijiahao_article(request: BaijiahaoArticleUploadRequest) -> dict:
    account_file = resolve_account_file("baijiahao", request.account_name)
    if not account_file.exists():
        raise RuntimeError(
            f"Baijiahao cookie is missing: {account_file}. Run `sau baijiahao login --account {request.account_name}` first."
        )
    app = BaiJiaHaoArticle(
        title=request.title,
        content_file=request.content_file,
        account_file=account_file,
        cover=request.cover_file,
        theme=request.theme,
        ai_declaration=request.ai_declaration,
        auto_video=request.auto_video,
        auto_podcast=request.auto_podcast,
        draft=request.draft,
        prepare_only=request.prepare_only,
        upload_timeout=request.upload_timeout,
        debug=request.debug,
        headless=request.headless,
    )
    return await app.main()


async def run(args):
    """执行本平台命令；发布结果由平台实现核验。"""
    if args.action == "login":
        result = await login_baijiahao_account(args.account, headless=args.headless)
        if not result["success"]:
            raise RuntimeError(result["message"])
        print(f"Baijiahao login flow completed: {result['account_file']}")
        return 0

    if args.action == "check":
        is_valid = await check_baijiahao_account(args.account)
        print("valid" if is_valid else "invalid")
        return 0 if is_valid else 1

    if args.action == "upload-video":
        request = BaijiahaoVideoUploadRequest(
            account_name=args.account,
            video_file=args.file,
            title=args.title,
            description=args.desc,
            tags=parse_tags(args.tags),
            thumbnail_file=args.thumbnail,
            collection_name=args.collection,
            debug=args.debug,
            headless=args.headless,
        )
        await upload_baijiahao_video(request)
        print(f"Baijiahao video upload submitted: {request.video_file}")
        return 0

    if args.action == "upload-article":
        request = BaijiahaoArticleUploadRequest(
            account_name=args.account,
            title=args.title,
            content_file=args.content_file,
            cover_file=getattr(args, "cover", None),
            theme=getattr(args, "theme", None),
            ai_declaration=bool(getattr(args, "ai_declaration", False)),
            auto_video=not bool(getattr(args, "no_auto_video", False)),
            auto_podcast=not bool(getattr(args, "no_auto_podcast", False)),
            draft=bool(getattr(args, "draft", False)),
            prepare_only=bool(getattr(args, "prepare_only", False)),
            upload_timeout=int(getattr(args, "upload_timeout", 60)),
            debug=bool(getattr(args, "debug", False)),
            headless=bool(getattr(args, "headless", True)),
        )
        result = await upload_baijiahao_article(request)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0

    if args.action == "verify":
        account_file = resolve_account_file("baijiahao", args.account)
        result = await verify_baijiahao_content(
            account_file,
            title=getattr(args, "title", None),
            article_id=getattr(args, "article_id", None),
            content_type=getattr(args, "content_type", "all"),
            collection=getattr(args, "collection", "all"),
            headless=bool(getattr(args, "headless", True)),
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if (not getattr(args, "title", None) and not getattr(args, "article_id", None)) or result["matched_count"] > 0 else 1

    raise RuntimeError(f"Unsupported Baijiahao action: {args.action}")
