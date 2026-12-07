"""bilibili 的命令参数与执行逻辑。"""
from __future__ import annotations
import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from uploader.bilibili_uploader.article import (
    BILIBILI_VISIBILITY_LABELS,
    BilibiliArticle,
    verify_bilibili_works,
)
from uploader.bilibili_uploader.runtime import run_biliup_command
from uploader.bilibili_uploader.web_session import (
    check_bilibili_web_account,
    login_bilibili_web_account,
)
from utils.article_render import ARTICLE_THEMES
from sau_commands.arguments import (
    SCHEDULE_FORMAT,
    add_runtime_flags,
    existing_file_path,
    has_interactive_terminal,
    parse_tags,
    resolve_account_file,
    schedule_value,
)


def register(platform_parsers):
    """声明本平台命令、参数及合法选项。"""
    schedule_help = SCHEDULE_FORMAT.replace("%", "%%")
    bilibili_parser = platform_parsers.add_parser("bilibili", help="Bilibili operations")
    bilibili_actions = bilibili_parser.add_subparsers(dest="action", required=True)

    for action_name in ("login", "check"):
        action_parser = bilibili_actions.add_parser(action_name, help=f"Bilibili {action_name}")
        action_parser.add_argument("--account", required=True, help="Bilibili user-defined account_name")

    bilibili_upload_video_parser = bilibili_actions.add_parser("upload-video", help="Upload one video to Bilibili")
    bilibili_upload_video_parser.add_argument("--account", required=True, help="Bilibili user-defined account_name")
    bilibili_upload_video_parser.add_argument("--file", required=True, type=existing_file_path, help="Video file path")
    bilibili_upload_video_parser.add_argument("--title", required=True, help="Video title")
    bilibili_upload_video_parser.add_argument("--desc", required=True, help="Video description")
    bilibili_upload_video_parser.add_argument("--tid", required=True, type=int, help="Bilibili category id")
    bilibili_upload_video_parser.add_argument("--tags", default="", help="Comma-separated tags, such as tag1,tag2")
    bilibili_upload_video_parser.add_argument("--thumbnail", type=existing_file_path, help="Optional Bilibili cover image path")
    bilibili_upload_video_parser.add_argument("--schedule", type=schedule_value, help=f"Schedule time in {schedule_help}")

    bilibili_web_login = bilibili_actions.add_parser("web-login", help="Log in to Bilibili creator center via browser (for opus/article/verify)")
    bilibili_web_login.add_argument("--account", required=True, help="Bilibili user-defined account_name")
    bilibili_web_login.add_argument("--timeout", type=int, default=600, help="Login timeout in seconds (default 600)")
    add_runtime_flags(bilibili_web_login)
    bilibili_web_login.set_defaults(headless=False)

    bilibili_web_check = bilibili_actions.add_parser("web-check", help="Check whether saved Bilibili web browser cookie is valid")
    bilibili_web_check.add_argument("--account", required=True, help="Bilibili user-defined account_name")
    add_runtime_flags(bilibili_web_check)

    bilibili_article = bilibili_actions.add_parser(
        "upload-article",
        help="Publish or draft a Bilibili opus/column article (HTML/Markdown/TXT) via browser",
    )
    bilibili_article.add_argument("--account", required=True, help="Bilibili user-defined account_name")
    bilibili_article.add_argument("--title", required=True, help="Article title (1-50 chars, <=30 recommended)")
    bilibili_article.add_argument(
        "--content-file",
        required=True,
        type=existing_file_path,
        help="UTF-8 HTML, Markdown, or TXT article file",
    )
    bilibili_article.add_argument("--theme", choices=tuple(ARTICLE_THEMES.keys()), default=None, help="Optional Markdown theme")
    bilibili_article.add_argument("--cover", type=existing_file_path, default=None, help="Optional custom 16:9 cover image path")
    bilibili_article.add_argument("--topic", default=None, help="Optional Bilibili topic keyword to search and bind")
    bilibili_article.add_argument("--original", action="store_true", help="Check 声明此文章为原创")
    bilibili_article.add_argument("--ai-declaration", action="store_true", help="Check AI辅助创作声明")
    bilibili_article.add_argument(
        "--visibility",
        choices=tuple(BILIBILI_VISIBILITY_LABELS.keys()),
        default="public",
        help="可见范围: public(所有人可见) / private(仅自己可见)",
    )
    bilibili_article.add_argument("--draft", action="store_true", help="Click 保存为草稿 instead of 发布")
    bilibili_article.add_argument("--prepare-only", action="store_true", help="Fill form without publishing or saving draft")
    bilibili_article.add_argument("--upload-timeout", type=int, default=60, help="Per-image upload timeout in seconds (default 60)")
    add_runtime_flags(bilibili_article)

    bilibili_verify = bilibili_actions.add_parser("verify", help="Read-only verify published/reviewing Bilibili opus/articles")
    bilibili_verify.add_argument("--account", required=True, help="Bilibili user-defined account_name")
    bilibili_verify.add_argument("--title", default=None, help="Title substring to match")
    bilibili_verify.add_argument("--opus-id", default=None, help="Exact opus_id or cv_id to match")
    bilibili_verify.add_argument("--limit", type=int, default=20, help="Max items to return (default 20)")
    add_runtime_flags(bilibili_verify)


@dataclass(slots=True)
class BilibiliVideoUploadRequest:
    account_name: str
    video_file: Path
    title: str
    description: str
    tid: int
    tags: list[str]
    publish_date: datetime | int
    thumbnail_file: Path | None = None


async def login_bilibili_account(account_name: str) -> dict:
    account_file = resolve_account_file("bilibili", account_name)
    if not has_interactive_terminal():
        return {
            "success": False,
            "message": (
                "Bilibili login requires a local interactive terminal. "
                f"Please run `sau bilibili login --account {account_name}` yourself in a local terminal. "
                "If the terminal QR code does not render completely, open `./qrcode.png` and scan that image."
            ),
            "account_file": str(account_file),
        }

    result = run_biliup_command(["-u", str(account_file), "login"], interactive=True)
    success = result.returncode == 0
    return {
        "success": success,
        "message": (result.stderr or result.stdout or "").strip() or "Bilibili login completed" if success else (result.stderr or result.stdout or "").strip() or "Bilibili login failed",
        "account_file": str(account_file),
    }


async def check_bilibili_account(account_name: str) -> bool:
    account_file = resolve_account_file("bilibili", account_name)
    if not account_file.exists():
        return False
    result = run_biliup_command(["-u", str(account_file), "renew"])
    return result.returncode == 0


async def upload_bilibili_video(request: BilibiliVideoUploadRequest) -> Path:
    account_file = resolve_account_file("bilibili", request.account_name)
    if not account_file.exists():
        raise RuntimeError(
            f"Bilibili account file is missing: {account_file}. Run `sau bilibili login --account {request.account_name}` first."
        )

    arguments = [
        "-u",
        str(account_file),
        "upload",
        str(request.video_file),
        "--title",
        request.title,
        "--desc",
        request.description,
        "--tid",
        str(request.tid),
    ]
    if request.tags:
        arguments.extend(["--tag", ",".join(request.tags)])
    if request.thumbnail_file:
        arguments.extend(["--cover", str(request.thumbnail_file)])
    if isinstance(request.publish_date, datetime):
        arguments.extend(["--dtime", str(int(request.publish_date.timestamp()))])

    result = run_biliup_command(arguments)
    if result.returncode != 0:
        raise RuntimeError((result.stderr or result.stdout or "").strip() or "Bilibili upload failed")
    return account_file


async def run(args):
    """执行本平台命令；发布结果由平台实现核验。"""
    if args.action == "login":
        result = await login_bilibili_account(args.account)
        if not result["success"]:
            raise RuntimeError(result["message"])
        print(f"Bilibili login flow completed: {result['account_file']}")
        return 0

    if args.action == "check":
        is_valid = await check_bilibili_account(args.account)
        print("valid" if is_valid else "invalid")
        return 0 if is_valid else 1

    if args.action == "upload-video":
        request = BilibiliVideoUploadRequest(
            account_name=args.account,
            video_file=args.file,
            title=args.title,
            description=args.desc,
            tid=args.tid,
            tags=parse_tags(args.tags),
            publish_date=args.schedule or 0,
            thumbnail_file=args.thumbnail,
        )
        await upload_bilibili_video(request)
        print(f"Bilibili video upload submitted: {request.video_file}")
        return 0

    if args.action == "web-login":
        account_file = resolve_account_file("bilibili", args.account)
        result = await login_bilibili_web_account(
            account_file,
            headless=getattr(args, "headless", False),
            timeout=getattr(args, "timeout", 600),
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
        if not result.get("success"):
            raise RuntimeError(result.get("message") or "B站网页端登录失败")
        return 0

    if args.action == "web-check":
        account_file = resolve_account_file("bilibili", args.account)
        is_valid = await check_bilibili_web_account(
            account_file,
            headless=getattr(args, "headless", True),
        )
        print("valid" if is_valid else "invalid")
        return 0 if is_valid else 1

    if args.action == "upload-article":
        account_file = resolve_account_file("bilibili", args.account)
        app = BilibiliArticle(
            title=args.title,
            content_file=args.content_file,
            account_file=account_file,
            cover=getattr(args, "cover", None),
            theme=getattr(args, "theme", None),
            topic=getattr(args, "topic", None),
            original=bool(getattr(args, "original", False)),
            ai_declaration=bool(getattr(args, "ai_declaration", False)),
            visibility=getattr(args, "visibility", "public") or "public",
            draft=bool(getattr(args, "draft", False)),
            prepare_only=bool(getattr(args, "prepare_only", False)),
            headless=bool(getattr(args, "headless", True)),
            debug=bool(getattr(args, "debug", False)),
            upload_timeout=int(getattr(args, "upload_timeout", 60)),
        )
        result = await app.main()
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0

    if args.action == "verify":
        account_file = resolve_account_file("bilibili", args.account)
        result = await verify_bilibili_works(
            account_file,
            title_query=getattr(args, "title", None),
            opus_id=getattr(args, "opus_id", None),
            limit=getattr(args, "limit", 20),
            headless=bool(getattr(args, "headless", True)),
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
        if not result.get("ok"):
            return 1
        if getattr(args, "title", None) or getattr(args, "opus_id", None):
            return 0 if result.get("matched_count", 0) > 0 else 1
        return 0

    raise RuntimeError(f"Unsupported Bilibili action: {args.action}")
