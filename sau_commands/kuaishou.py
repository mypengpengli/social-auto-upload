"""kuaishou 的命令参数与执行逻辑。"""
from __future__ import annotations
import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from uploader.ks_uploader.main import (
    KUAISHOU_DECLARATION_LABELS,
    KUAISHOU_MANAGE_STATUS_TABS,
    KUAISHOU_PUBLISH_STRATEGY_IMMEDIATE,
    KUAISHOU_PUBLISH_STRATEGY_SCHEDULED,
    KUAISHOU_VISIBILITY_LABELS,
    KSNote,
    KSVideo,
    cookie_auth as kuaishou_cookie_auth,
    ks_setup,
    verify_kuaishou_works,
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
    kuaishou_parser = platform_parsers.add_parser("kuaishou", help="Kuaishou operations")
    kuaishou_actions = kuaishou_parser.add_subparsers(dest="action", required=True)

    for action_name in ("login", "check"):
        action_parser = kuaishou_actions.add_parser(action_name, help=f"Kuaishou {action_name}")
        action_parser.add_argument("--account", required=True, help="Kuaishou user-defined account_name")
        if action_name == "login":
            add_runtime_flags(action_parser)

    kuaishou_upload_video_parser = kuaishou_actions.add_parser("upload-video", help="Upload one video to Kuaishou")
    kuaishou_upload_video_parser.add_argument("--account", required=True, help="Kuaishou user-defined account_name")
    kuaishou_upload_video_parser.add_argument("--file", required=True, type=existing_file_path, help="Video file path")
    kuaishou_upload_video_parser.add_argument("--title", required=True, help="Video title")
    kuaishou_upload_video_parser.add_argument("--desc", default="", help="Optional video description")
    kuaishou_upload_video_parser.add_argument("--tags", default="", help="Comma-separated tags, such as tag1,tag2")
    kuaishou_upload_video_parser.add_argument("--schedule", type=schedule_value, help=f"Schedule time in {schedule_help}")
    kuaishou_upload_video_parser.add_argument("--thumbnail", type=existing_file_path, help="Optional thumbnail path")
    kuaishou_upload_video_parser.add_argument("--collection", default=None, help="Optional collection name to add the work into (must already exist)")
    add_runtime_flags(kuaishou_upload_video_parser)

    kuaishou_upload_note_parser = kuaishou_actions.add_parser("upload-note", help="Upload one note (图文) to Kuaishou")
    kuaishou_upload_note_parser.add_argument("--account", required=True, help="Kuaishou user-defined account_name")
    kuaishou_upload_note_parser.add_argument("--images", required=True, nargs="+", type=existing_file_path, help="Image file paths (1-31 images, 3:4 recommended)")
    kuaishou_upload_note_parser.add_argument("--title", default="", help="Optional fallback title/caption (Kuaishou note has a single 500-char 作品描述 box)")
    kuaishou_upload_note_parser.add_argument("--note", default="", help="Note description text (<=500 chars including tags)")
    kuaishou_upload_note_parser.add_argument("--notef", "--note-file", dest="notef", type=existing_file_path, default=None, help="UTF-8 text file containing note description")
    kuaishou_upload_note_parser.add_argument("--tags", default="", help="Comma-separated tags (up to 3), such as AI日报,开源大模型")
    kuaishou_upload_note_parser.add_argument(
        "--declaration",
        default=None,
        help=(
            "Optional 作者声明: "
            + ", ".join(f"{k}({v})" for k, v in KUAISHOU_DECLARATION_LABELS.items())
            + ", or exact Chinese label"
        ),
    )
    kuaishou_upload_note_parser.add_argument(
        "--visibility",
        choices=tuple(KUAISHOU_VISIBILITY_LABELS.keys()),
        default="public",
        help="查看权限: public(所有人可见) / friends(好友可见) / private(仅自己可见)",
    )
    kuaishou_upload_note_parser.add_argument("--schedule", type=schedule_value, help=f"Schedule time in {schedule_help}")
    kuaishou_upload_note_parser.add_argument("--prepare-only", action="store_true", help="Upload images and fill form without clicking Publish")
    add_runtime_flags(kuaishou_upload_note_parser)

    kuaishou_verify_parser = kuaishou_actions.add_parser("verify", help="Read-only verify works in 快手作品管理")
    kuaishou_verify_parser.add_argument("--account", required=True, help="Kuaishou user-defined account_name")
    kuaishou_verify_parser.add_argument("--title", default=None, help="Substring to match against work caption/title")
    kuaishou_verify_parser.add_argument("--photo-id", default=None, help="Exact Kuaishou photo_id to match")
    kuaishou_verify_parser.add_argument(
        "--status",
        choices=tuple(KUAISHOU_MANAGE_STATUS_TABS.keys()),
        default="all",
        help="Work status tab to inspect (default: all)",
    )
    kuaishou_verify_parser.add_argument("--limit", type=int, default=20, help="Max items to return (default 20)")
    add_runtime_flags(kuaishou_verify_parser)


@dataclass(slots=True)
class KuaishouVideoUploadRequest:
    account_name: str
    video_file: Path
    title: str
    description: str
    tags: list[str]
    publish_date: datetime | int
    thumbnail_file: Path | None = None
    publish_strategy: str = KUAISHOU_PUBLISH_STRATEGY_IMMEDIATE
    debug: bool = True
    headless: bool = True
    collection_name: str | None = None


@dataclass(slots=True)
class KuaishouNoteUploadRequest:
    account_name: str
    image_files: list[Path]
    title: str
    note: str
    tags: list[str]
    publish_date: datetime | int
    publish_strategy: str = KUAISHOU_PUBLISH_STRATEGY_IMMEDIATE
    debug: bool = True
    headless: bool = True
    declaration: str | None = None
    visibility: str = "public"
    prepare_only: bool = False


async def login_kuaishou_account(account_name: str, headless: bool = True) -> dict:
    account_file = resolve_account_file("kuaishou", account_name)
    return await ks_setup(str(account_file), handle=True, return_detail=True, headless=headless)


async def check_kuaishou_account(account_name: str) -> bool:
    account_file = resolve_account_file("kuaishou", account_name)
    if not account_file.exists():
        return False
    return await kuaishou_cookie_auth(str(account_file))


async def upload_kuaishou_video(request: KuaishouVideoUploadRequest) -> Path:
    account_file = resolve_account_file("kuaishou", request.account_name)
    is_ready = await ks_setup(str(account_file), handle=False)
    if not is_ready:
        raise RuntimeError(
            f"Kuaishou cookie is missing or expired: {account_file}. Run `sau kuaishou login --account {request.account_name}` first."
        )

    app = KSVideo(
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
        collection_name=request.collection_name,
    )
    await app.main()
    return account_file


async def upload_kuaishou_note(request: KuaishouNoteUploadRequest) -> dict:
    account_file = resolve_account_file("kuaishou", request.account_name)
    is_ready = await ks_setup(str(account_file), handle=False)
    if not is_ready:
        raise RuntimeError(
            f"Kuaishou cookie is missing or expired: {account_file}. Run `sau kuaishou login --account {request.account_name}` first."
        )

    app = KSNote(
        image_paths=[str(path) for path in request.image_files],
        title=request.title,
        note=request.note,
        tags=request.tags,
        publish_date=request.publish_date,
        account_file=str(account_file),
        publish_strategy=request.publish_strategy,
        debug=request.debug,
        headless=request.headless,
        declaration=request.declaration,
        visibility=request.visibility,
        prepare_only=request.prepare_only,
        skip_cookie_check=True,
    )
    result = await app.main()
    return result or {"status": "prepared" if request.prepare_only else "published"}


async def verify_kuaishou_account_works(
    account_name: str,
    *,
    title_query: str | None = None,
    photo_id: str | None = None,
    status_tab: str = "all",
    limit: int = 20,
    headless: bool = True,
) -> dict:
    account_file = resolve_account_file("kuaishou", account_name)
    return await verify_kuaishou_works(
        str(account_file),
        title_query=title_query,
        photo_id=photo_id,
        status_tab=status_tab,
        limit=limit,
        headless=headless,
    )


async def run(args):
    """执行本平台命令；发布结果由平台实现核验。"""
    if args.action == "login":
        result = await login_kuaishou_account(args.account, headless=args.headless)
        if not result["success"]:
            raise RuntimeError(result["message"])
        print(f"Kuaishou login flow completed: {result['account_file']}")
        return 0

    if args.action == "check":
        is_valid = await check_kuaishou_account(args.account)
        print("valid" if is_valid else "invalid")
        return 0 if is_valid else 1

    if args.action == "verify":
        result = await verify_kuaishou_account_works(
            args.account,
            title_query=getattr(args, "title", None),
            photo_id=getattr(args, "photo_id", None),
            status_tab=getattr(args, "status", "all"),
            limit=getattr(args, "limit", 20),
            headless=getattr(args, "headless", True),
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
        if not result.get("ok"):
            return 1
        if getattr(args, "title", None) or getattr(args, "photo_id", None):
            return 0 if result.get("matched_count", 0) > 0 else 1
        return 0

    publish_strategy = KUAISHOU_PUBLISH_STRATEGY_SCHEDULED if args.schedule else KUAISHOU_PUBLISH_STRATEGY_IMMEDIATE

    if args.action == "upload-video":
        request = KuaishouVideoUploadRequest(
            account_name=args.account,
            video_file=args.file,
            title=args.title,
            description=args.desc,
            tags=parse_tags(args.tags),
            publish_date=args.schedule or 0,
            thumbnail_file=args.thumbnail,
            publish_strategy=publish_strategy,
            debug=args.debug,
            headless=args.headless,
            collection_name=args.collection,
        )
        await upload_kuaishou_video(request)
        print(f"Kuaishou video upload submitted: {request.video_file}")
        return 0

    if args.action == "upload-note":
        note_text = getattr(args, "note", "") or ""
        notef_path = getattr(args, "notef", None)
        if notef_path:
            note_text = Path(notef_path).read_text(encoding="utf-8").strip()
        request = KuaishouNoteUploadRequest(
            account_name=args.account,
            image_files=parse_image_files(args.images),
            title=getattr(args, "title", "") or "",
            note=note_text,
            tags=parse_tags(args.tags),
            publish_date=args.schedule or 0,
            publish_strategy=publish_strategy,
            debug=args.debug,
            headless=args.headless,
            declaration=getattr(args, "declaration", None),
            visibility=getattr(args, "visibility", "public") or "public",
            prepare_only=bool(getattr(args, "prepare_only", False)),
        )
        result = await upload_kuaishou_note(request)
        if request.prepare_only:
            print(f"Kuaishou note prepared (not published): {json.dumps(result, ensure_ascii=False)}")
        else:
            print(f"Kuaishou note upload submitted: {len(request.image_files)} images | {json.dumps(result, ensure_ascii=False)}")
        return 0

    raise RuntimeError(f"Unsupported Kuaishou action: {args.action}")
