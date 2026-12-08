"""xiaohongshu 的命令参数与执行逻辑。"""
from __future__ import annotations
import json
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from uploader.xiaohongshu_uploader.main import (
    XHS_DECLARATION_TYPES,
    XIAOHONGSHU_PUBLISH_STRATEGY_IMMEDIATE,
    XIAOHONGSHU_PUBLISH_STRATEGY_SCHEDULED,
    XiaoHongShuNote,
    XiaoHongShuVideo,
    cookie_auth as xiaohongshu_cookie_auth,
    open_xiaohongshu_draft_box,
    verify_xiaohongshu_note,
    xiaohongshu_setup,
)
from sau_commands.arguments import (
    SCHEDULE_FORMAT,
    add_runtime_flags,
    existing_file_path,
    parse_image_files,
    parse_tags,
    resolve_account_file,
    schedule_value,
)


def register(platform_parsers):
    """声明本平台命令、参数及合法选项。"""
    schedule_help = SCHEDULE_FORMAT.replace("%", "%%")
    xiaohongshu_parser = platform_parsers.add_parser("xiaohongshu", help="Xiaohongshu operations")
    xiaohongshu_actions = xiaohongshu_parser.add_subparsers(dest="action", required=True)

    for action_name in ("login", "check"):
        action_parser = xiaohongshu_actions.add_parser(action_name, help=f"Xiaohongshu {action_name}")
        action_parser.add_argument("--account", required=True, help="Xiaohongshu user-defined account_name")
        if action_name == "login":
            add_runtime_flags(action_parser)

    xiaohongshu_upload_video_parser = xiaohongshu_actions.add_parser("upload-video", help="Upload one video to Xiaohongshu")
    xiaohongshu_upload_video_parser.add_argument("--account", required=True, help="Xiaohongshu user-defined account_name")
    xiaohongshu_upload_video_parser.add_argument("--file", required=True, type=existing_file_path, help="Video file path")
    xiaohongshu_upload_video_parser.add_argument("--title", required=True, help="Video title")
    xiaohongshu_upload_video_parser.add_argument("--desc", default="", help="Optional video description")
    xiaohongshu_upload_video_parser.add_argument("--tags", default="", help="Comma-separated tags, such as tag1,tag2")
    xiaohongshu_upload_video_parser.add_argument("--schedule", type=schedule_value, help=f"Schedule time in {schedule_help}")
    xiaohongshu_upload_video_parser.add_argument("--thumbnail", type=existing_file_path, help="Optional thumbnail path")
    xiaohongshu_upload_video_parser.add_argument("--original", action="store_true", help="Enable Xiaohongshu 原创声明 and auto-confirm agreement")
    xiaohongshu_upload_video_parser.add_argument(
        "--declaration",
        choices=XHS_DECLARATION_TYPES,
        default="none",
        help="内容类型声明：none/ai/fiction/ad/self-shot/repost",
    )
    xiaohongshu_upload_video_parser.add_argument("--repost-source", default="", help="媒体来源名称（--declaration repost 时必填）")
    xiaohongshu_upload_video_parser.add_argument("--draft", action="store_true", help="填好后点击「暂存离开」存入草稿箱，由本人手动发布")
    xiaohongshu_upload_video_parser.add_argument("--prepare-only", action="store_true", help="仅上传并填表，不点击发布")
    add_runtime_flags(xiaohongshu_upload_video_parser)

    xiaohongshu_upload_note_parser = xiaohongshu_actions.add_parser("upload-note", help="Upload one note to Xiaohongshu")
    xiaohongshu_upload_note_parser.add_argument("--account", required=True, help="Xiaohongshu user-defined account_name")
    xiaohongshu_upload_note_parser.add_argument("--images", required=True, nargs="+", type=existing_file_path, help="Image file paths")
    xiaohongshu_upload_note_parser.add_argument("--title", required=True, help="Note title (<=20 chars)")
    xiaohongshu_upload_note_parser.add_argument("--note", default="", help="Optional note content")
    xiaohongshu_upload_note_parser.add_argument("--notef", "--note-file", dest="notef", type=existing_file_path, help="Read UTF-8 note content from file")
    xiaohongshu_upload_note_parser.add_argument("--tags", default="", help="Comma-separated tags, such as tag1,tag2")
    xiaohongshu_upload_note_parser.add_argument("--schedule", type=schedule_value, help=f"Schedule time in {schedule_help}")
    xiaohongshu_upload_note_parser.add_argument("--original", action="store_true", help="Enable Xiaohongshu 原创声明 and auto-confirm agreement")
    xiaohongshu_upload_note_parser.add_argument(
        "--declaration",
        choices=XHS_DECLARATION_TYPES,
        default="none",
        help="内容类型声明：none/ai/fiction/ad/self-shot/repost",
    )
    xiaohongshu_upload_note_parser.add_argument("--repost-source", default="", help="媒体来源名称（--declaration repost 时必填）")
    xiaohongshu_upload_note_parser.add_argument("--draft", action="store_true", help="填好后点击「暂存离开」存入草稿箱，由本人手动发布")
    xiaohongshu_upload_note_parser.add_argument("--prepare-only", action="store_true", help="仅上传并填表，不点击发布")
    add_runtime_flags(xiaohongshu_upload_note_parser)

    xiaohongshu_verify_parser = xiaohongshu_actions.add_parser("verify", help="Read-only verify published/reviewing notes in 笔记管理")
    xiaohongshu_verify_parser.add_argument("--account", required=True, help="Xiaohongshu user-defined account_name")
    xiaohongshu_verify_parser.add_argument("--title", default=None, help="Title substring to match")
    xiaohongshu_verify_parser.add_argument("--note-id", default=None, help="Exact Xiaohongshu note ID to match")
    add_runtime_flags(xiaohongshu_verify_parser)

    xiaohongshu_open_draft_parser = xiaohongshu_actions.add_parser(
        "open-draft",
        help="Open persistent Chrome profile directly at Xiaohongshu 草稿箱 so you can click publish manually",
    )
    xiaohongshu_open_draft_parser.add_argument("--account", required=True, help="Xiaohongshu user-defined account_name")
    xiaohongshu_open_draft_parser.add_argument(
        "--target",
        choices=("image", "video"),
        default="image",
        help="Publish tab to open (default: image)",
    )
    xiaohongshu_open_draft_parser.add_argument(
        "--timeout",
        type=int,
        default=600,
        help="Max seconds to keep the draft window open (default: 600)",
    )


@dataclass(slots=True)
class XiaohongshuVideoUploadRequest:
    account_name: str
    video_file: Path
    title: str
    description: str
    tags: list[str]
    publish_date: datetime | int
    thumbnail_file: Path | None = None
    publish_strategy: str = XIAOHONGSHU_PUBLISH_STRATEGY_IMMEDIATE
    debug: bool = True
    headless: bool = True
    original: bool = False
    declaration: str = "none"
    repost_source: str = ""
    prepare_only: bool = False
    draft: bool = False


@dataclass(slots=True)
class XiaohongshuNoteUploadRequest:
    account_name: str
    image_files: list[Path]
    title: str
    note: str
    tags: list[str]
    publish_date: datetime | int
    publish_strategy: str = XIAOHONGSHU_PUBLISH_STRATEGY_IMMEDIATE
    debug: bool = True
    headless: bool = True
    original: bool = False
    declaration: str = "none"
    repost_source: str = ""
    prepare_only: bool = False
    draft: bool = False


async def login_xiaohongshu_account(account_name: str, headless: bool = True) -> dict:
    account_file = resolve_account_file("xiaohongshu", account_name)
    return await xiaohongshu_setup(str(account_file), handle=True, return_detail=True, headless=headless)


async def check_xiaohongshu_account(account_name: str) -> bool:
    account_file = resolve_account_file("xiaohongshu", account_name)
    if not account_file.exists():
        return False
    return await xiaohongshu_cookie_auth(str(account_file))


async def upload_xiaohongshu_video(request: XiaohongshuVideoUploadRequest) -> Path:
    account_file = resolve_account_file("xiaohongshu", request.account_name)
    is_ready = await xiaohongshu_setup(str(account_file), handle=False)
    if not is_ready:
        raise RuntimeError(
            f"Xiaohongshu cookie is missing or expired: {account_file}. Run `sau xiaohongshu login --account {request.account_name}` first."
        )

    app = XiaoHongShuVideo(
        title=request.title,
        file_path=str(request.video_file),
        desc=request.description,
        tags=request.tags,
        publish_date=request.publish_date,
        account_file=str(account_file),
        thumbnail_path=str(request.thumbnail_file) if request.thumbnail_file else None,
        publish_strategy=request.publish_strategy,
        debug=request.debug,
        headless=request.headless,
        original=request.original,
        declaration=request.declaration,
        repost_source=request.repost_source,
        prepare_only=request.prepare_only,
        draft=request.draft,
    )
    await app.main()
    return account_file


async def upload_xiaohongshu_note(request: XiaohongshuNoteUploadRequest) -> Path:
    account_file = resolve_account_file("xiaohongshu", request.account_name)
    is_ready = await xiaohongshu_setup(str(account_file), handle=False)
    if not is_ready:
        raise RuntimeError(
            f"Xiaohongshu cookie is missing or expired: {account_file}. Run `sau xiaohongshu login --account {request.account_name}` first."
        )

    app = XiaoHongShuNote(
        image_paths=[str(path) for path in request.image_files],
        title=request.title,
        desc=request.note,
        note=request.note,
        tags=request.tags,
        publish_date=request.publish_date,
        account_file=str(account_file),
        publish_strategy=request.publish_strategy,
        debug=request.debug,
        headless=request.headless,
        original=request.original,
        declaration=request.declaration,
        repost_source=request.repost_source,
        prepare_only=request.prepare_only,
        draft=request.draft,
    )
    await app.main()
    return account_file


async def run(args):
    """执行本平台命令；发布结果由平台实现核验。"""
    if args.action == "login":
        result = await login_xiaohongshu_account(args.account, headless=args.headless)
        if not result["success"]:
            raise RuntimeError(result["message"])
        print(f"Xiaohongshu login flow completed: {result['account_file']}")
        return 0

    if args.action == "check":
        is_valid = await check_xiaohongshu_account(args.account)
        print("valid" if is_valid else "invalid")
        return 0 if is_valid else 1

    if args.action == "verify":
        account_file = resolve_account_file("xiaohongshu", args.account)
        result = await verify_xiaohongshu_note(
            account_file,
            title=args.title,
            note_id=args.note_id,
            headless=args.headless,
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result.get("verified") else 1

    if args.action == "open-draft":
        account_file = resolve_account_file("xiaohongshu", args.account)
        result = await open_xiaohongshu_draft_box(
            account_file,
            target=args.target,
            timeout=args.timeout,
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0

    publish_strategy = (
        XIAOHONGSHU_PUBLISH_STRATEGY_SCHEDULED if args.schedule else XIAOHONGSHU_PUBLISH_STRATEGY_IMMEDIATE
    )

    if args.action == "upload-video":
        parsed_tags = parse_tags(args.tags)
        if len(parsed_tags) > 10:
            print(f"错误：小红书标签最多 10 个，当前提供了 {len(parsed_tags)} 个: {parsed_tags}", file=sys.stderr)
            return 1
        request = XiaohongshuVideoUploadRequest(
            account_name=args.account,
            video_file=args.file,
            title=args.title,
            description=args.desc,
            tags=parsed_tags,
            publish_date=args.schedule or 0,
            thumbnail_file=args.thumbnail,
            publish_strategy=publish_strategy,
            debug=args.debug,
            headless=args.headless,
            original=getattr(args, "original", False),
            declaration=getattr(args, "declaration", "none"),
            repost_source=getattr(args, "repost_source", ""),
            prepare_only=getattr(args, "prepare_only", False),
            draft=getattr(args, "draft", False),
        )
        await upload_xiaohongshu_video(request)
        if request.prepare_only:
            print(f"Xiaohongshu video prepared (not published): {request.video_file}")
        elif request.draft:
            print(f"Xiaohongshu video saved to drafts: {request.video_file}")
        else:
            print(f"Xiaohongshu video upload submitted: {request.video_file}")
        return 0

    if args.action == "upload-note":
        parsed_tags = parse_tags(args.tags)
        if len(parsed_tags) > 10:
            print(f"错误：小红书标签最多 10 个，当前提供了 {len(parsed_tags)} 个: {parsed_tags}", file=sys.stderr)
            return 1
        note_file = getattr(args, "notef", None)
        note_text = note_file.read_text(encoding="utf-8").strip() if note_file else args.note
        request = XiaohongshuNoteUploadRequest(
            account_name=args.account,
            image_files=parse_image_files(args.images),
            title=args.title,
            note=note_text,
            tags=parsed_tags,
            publish_date=args.schedule or 0,
            publish_strategy=publish_strategy,
            debug=args.debug,
            headless=args.headless,
            original=getattr(args, "original", False),
            declaration=getattr(args, "declaration", "none"),
            repost_source=getattr(args, "repost_source", ""),
            prepare_only=getattr(args, "prepare_only", False),
            draft=getattr(args, "draft", False),
        )
        await upload_xiaohongshu_note(request)
        if request.prepare_only:
            print(f"Xiaohongshu note prepared (not published): {len(request.image_files)} images")
        elif request.draft:
            print(f"Xiaohongshu note saved to drafts: {len(request.image_files)} images")
        else:
            print(f"Xiaohongshu note upload submitted: {len(request.image_files)} images")
        return 0

    raise RuntimeError(f"Unsupported Xiaohongshu action: {args.action}")
