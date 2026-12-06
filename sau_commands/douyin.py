"""douyin 的命令参数与执行逻辑。"""
from __future__ import annotations
import json
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from uploader.douyin_uploader.main import (
    DOUYIN_PUBLISH_STRATEGY_IMMEDIATE,
    DOUYIN_PUBLISH_STRATEGY_SCHEDULED,
    DouYinNote,
    DouYinVideo,
    cookie_auth as douyin_cookie_auth,
    douyin_setup,
    verify_douyin_creator_work,
)
from uploader.douyin_uploader.open_cli import (
    install_douyin_open_cli,
    open_cli_auth_login,
    open_cli_auth_logout,
    open_cli_auth_status,
    open_cli_list_favorites,
    open_cli_list_videos,
    open_cli_video_text,
    verify_published_video,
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
    douyin_parser = platform_parsers.add_parser("douyin", help="Douyin operations")
    douyin_actions = douyin_parser.add_subparsers(dest="action", required=True)

    for action_name in ("login", "check"):
        action_parser = douyin_actions.add_parser(action_name, help=f"Douyin {action_name}")
        action_parser.add_argument("--account", required=True, help="Douyin user-defined account_name")
        if action_name == "login":
            add_runtime_flags(action_parser)

    upload_video_parser = douyin_actions.add_parser("upload-video", help="Upload one video to Douyin")
    upload_video_parser.add_argument("--account", required=True, help="Douyin user-defined account_name")
    upload_video_parser.add_argument("--file", required=True, type=existing_file_path, help="Video file path")
    upload_video_parser.add_argument("--title", required=True, help="Video title")
    upload_video_parser.add_argument("--desc", default="", help="Optional video description")
    upload_video_parser.add_argument("--tags", default="", help="Comma-separated tags, such as tag1,tag2")
    upload_video_parser.add_argument("--schedule", type=schedule_value, help=f"Schedule time in {schedule_help}")
    upload_video_parser.add_argument("--thumbnail", type=existing_file_path, help="Optional 3:4 portrait thumbnail path")
    upload_video_parser.add_argument("--thumbnail-landscape", type=existing_file_path, help="Optional 4:3 landscape thumbnail path")
    upload_video_parser.add_argument("--thumbnail-portrait", type=existing_file_path, help="Optional 3:4 portrait thumbnail path")
    upload_video_parser.add_argument("--product-link", default="", help="Optional product link")
    upload_video_parser.add_argument("--product-title", default="", help="Optional product title")
    upload_video_parser.add_argument(
        "--declaration",
        help="Exact Douyin self-declaration option text; omitted means do not set one",
    )
    upload_video_parser.add_argument("--collection", default=None, help="Optional collection name to add the work into (must already exist)")
    add_runtime_flags(upload_video_parser)

    upload_note_parser = douyin_actions.add_parser("upload-note", help="Upload one note to Douyin")
    upload_note_parser.add_argument("--account", required=True, help="Douyin user-defined account_name")
    upload_note_parser.add_argument("--images", required=True, nargs="+", type=existing_file_path, help="Image file paths")
    upload_note_parser.add_argument("--title", required=True, help="Note title (<=20 chars)")
    upload_note_parser.add_argument("--note", default="", help="Optional note content")
    upload_note_parser.add_argument("--notef", "--note-file", dest="notef", default="", help="Read note content from file (txt/md)")
    upload_note_parser.add_argument("--tags", default="", help="Comma-separated tags, such as tag1,tag2")
    upload_note_parser.add_argument("--bgm", default="", help="BGM music name to search and select")
    upload_note_parser.add_argument(
        "--declaration",
        help="Exact Douyin self-declaration option text (e.g. 内容为个人观点或见解 / 内容由AI生成); omitted means leave default",
    )
    upload_note_parser.add_argument("--prepare-only", action="store_true", help="Upload and fill only; do not click publish")
    upload_note_parser.add_argument("--schedule", type=schedule_value, help=f"Schedule time in {schedule_help}")
    add_runtime_flags(upload_note_parser)

    # 抖音官方 douyin-open-cli 只读与授权能力（当前官方版本仅开放查询，不替代浏览器发布）
    open_setup_parser = douyin_actions.add_parser(
        "open-setup",
        help="Install or update official douyin-open-cli into local .tools/douyin-open-cli/",
    )
    open_setup_parser.add_argument("--force", action="store_true", help="Reinstall even if current version matches")
    open_setup_parser.add_argument("--version", default=None, help="Install a specific semver release")

    open_login_parser = douyin_actions.add_parser(
        "open-login",
        help="Authorize official douyin-open-cli (QR code OAuth; read-only queries & verification)",
    )
    open_login_parser.add_argument("--account", default=None, help="Optional local account alias for isolated open-cli credentials")
    open_login_parser.add_argument("--use-default-auth", action="store_true", help="Use douyin-open-cli global default credential store")
    login_mode = open_login_parser.add_mutually_exclusive_group()
    login_mode.add_argument("--begin", action="store_true", help="Start non-blocking login and return QR image path")
    login_mode.add_argument("--complete", action="store_true", help="Check pending non-blocking login once")
    open_login_parser.add_argument("--force", action="store_true", help="Force requesting a new QR authorization")

    for action_name, help_text in (
        ("open-status", "Check official douyin-open-cli authorization status"),
        ("open-logout", "Log out official douyin-open-cli local credentials"),
    ):
        open_auth_parser = douyin_actions.add_parser(action_name, help=help_text)
        open_auth_parser.add_argument("--account", default=None, help="Optional local account alias for isolated open-cli credentials")
        open_auth_parser.add_argument("--use-default-auth", action="store_true", help="Use douyin-open-cli global default credential store")

    list_videos_parser = douyin_actions.add_parser(
        "list-videos",
        help="List published Douyin videos via official douyin-open-cli (read-only)",
    )
    list_videos_parser.add_argument("--account", default=None, help="Optional local account alias for isolated open-cli credentials")
    list_videos_parser.add_argument("--use-default-auth", action="store_true", help="Use douyin-open-cli global default credential store")
    list_videos_parser.add_argument("--count", type=int, default=20, help="Maximum items to fetch (1-30)")
    list_videos_parser.add_argument("--min-time", type=int, default=0, help="Inclusive lower timestamp (ms)")
    list_videos_parser.add_argument("--max-time", type=int, default=0, help="Exclusive upper timestamp (ms)")
    list_videos_parser.add_argument("--extra", default="", help="Optional business extension string")
    list_videos_parser.add_argument("--dry-run", action="store_true", help="Preview request locally without sending")

    video_text_parser = douyin_actions.add_parser(
        "video-text",
        help="Fetch video transcript text via official douyin-open-cli (read-only)",
    )
    video_text_parser.add_argument("--account", default=None, help="Optional local account alias for isolated open-cli credentials")
    video_text_parser.add_argument("--use-default-auth", action="store_true", help="Use douyin-open-cli global default credential store")
    video_text_parser.add_argument("--video-id", required=True, help="Positive numeric Douyin item_id / video_id")
    video_text_parser.add_argument("--dry-run", action="store_true", help="Preview request locally without sending")

    list_favorites_parser = douyin_actions.add_parser(
        "list-favorites",
        help="List collected favorite videos via official douyin-open-cli (read-only)",
    )
    list_favorites_parser.add_argument("--account", default=None, help="Optional local account alias for isolated open-cli credentials")
    list_favorites_parser.add_argument("--use-default-auth", action="store_true", help="Use douyin-open-cli global default credential store")
    list_favorites_parser.add_argument("--count", type=int, default=20, help="Maximum items to fetch (1-30)")
    list_favorites_parser.add_argument("--min-time", type=int, default=0, help="Inclusive lower timestamp (us)")
    list_favorites_parser.add_argument("--max-time", type=int, default=0, help="Exclusive upper timestamp (us)")
    list_favorites_parser.add_argument("--extra", default="", help="Optional business extension string")
    list_favorites_parser.add_argument("--dry-run", action="store_true", help="Preview request locally without sending")

    verify_parser = douyin_actions.add_parser(
        "verify",
        help="Verify whether a published video/note appears in recent works (via open-cli or creator manage cookie)",
    )
    verify_parser.add_argument("--account", default=None, help="Local account alias")
    verify_parser.add_argument("--use-default-auth", action="store_true", help="Use douyin-open-cli global default credential store")
    verify_parser.add_argument("--title", default=None, help="Expected title substring to match")
    verify_parser.add_argument("--video-id", default=None, help="Expected numeric video/item ID to match")
    verify_parser.add_argument("--count", type=int, default=20, help="How many recent videos to inspect (1-30, open-cli only)")
    verify_parser.add_argument(
        "--source",
        choices=("open-cli", "creator"),
        default="open-cli",
        help="Verification source: open-cli (official OAuth CLI) or creator (reuse browser cookie on 内容管理, supports notes & videos)",
    )
    add_runtime_flags(verify_parser)


@dataclass(slots=True)
class DouyinVideoUploadRequest:
    account_name: str
    video_file: Path
    title: str
    description: str
    tags: list[str]
    publish_date: datetime | int
    thumbnail_file: Path | None = None
    thumbnail_landscape_file: Path | None = None
    thumbnail_portrait_file: Path | None = None
    product_link: str = ""
    product_title: str = ""
    publish_strategy: str = DOUYIN_PUBLISH_STRATEGY_IMMEDIATE
    debug: bool = True
    headless: bool = True
    declaration: str | None = None
    collection_name: str | None = None


@dataclass(slots=True)
class DouyinNoteUploadRequest:
    account_name: str
    image_files: list[Path]
    title: str
    note: str
    tags: list[str]
    publish_date: datetime | int
    publish_strategy: str = DOUYIN_PUBLISH_STRATEGY_IMMEDIATE
    debug: bool = True
    headless: bool = True
    bgm: str = ""
    declaration: str | None = None
    prepare_only: bool = False


async def login_douyin_account(account_name: str, headless: bool = True) -> dict:
    account_file = resolve_account_file("douyin", account_name)
    return await douyin_setup(str(account_file), handle=True, return_detail=True, headless=headless)


async def check_douyin_account(account_name: str) -> bool:
    account_file = resolve_account_file("douyin", account_name)
    if not account_file.exists():
        return False
    return await douyin_cookie_auth(str(account_file))


async def upload_video(request: DouyinVideoUploadRequest) -> Path:
    account_file = resolve_account_file("douyin", request.account_name)
    is_ready = await douyin_setup(str(account_file), handle=False)
    if not is_ready:
        raise RuntimeError(
            f"Douyin cookie is missing or expired: {account_file}. Run `sau douyin login --account {request.account_name}` first."
        )

    app = DouYinVideo(
        request.title,
        str(request.video_file),
        request.tags,
        request.publish_date,
        str(account_file),
        desc=request.description,
        thumbnail_landscape_path=(
            str(request.thumbnail_landscape_file) if request.thumbnail_landscape_file else None
        ),
        thumbnail_portrait_path=str(
            request.thumbnail_portrait_file or request.thumbnail_file
        ) if request.thumbnail_portrait_file or request.thumbnail_file else None,
        productLink=request.product_link,
        productTitle=request.product_title,
        declaration=request.declaration,
        publish_strategy=request.publish_strategy,
        debug=request.debug,
        headless=request.headless,
        collection_name=request.collection_name,
    )
    await app.douyin_upload_video()
    return account_file


async def upload_note(request: DouyinNoteUploadRequest) -> Path:
    account_file = resolve_account_file("douyin", request.account_name)
    is_ready = await douyin_setup(str(account_file), handle=False)
    if not is_ready:
        raise RuntimeError(
            f"Douyin cookie is missing or expired: {account_file}. Run `sau douyin login --account {request.account_name}` first."
        )

    app = DouYinNote(
        image_paths=[str(path) for path in request.image_files],
        title=request.title,
        note=request.note,
        tags=request.tags,
        publish_date=request.publish_date,
        account_file=str(account_file),
        publish_strategy=request.publish_strategy,
        debug=request.debug,
        headless=request.headless,
        bgm=request.bgm,
        declaration=request.declaration,
        prepare_only=request.prepare_only,
    )
    await app.douyin_upload_note()
    return account_file


async def run(args):
    """执行本平台命令；发布结果由平台实现核验。"""
    if args.action == "login":
        result = await login_douyin_account(args.account, headless=args.headless)
        if not result["success"]:
            raise RuntimeError(result["message"])
        print(f"Douyin login flow completed: {result['account_file']}")
        return 0

    if args.action == "check":
        is_valid = await check_douyin_account(args.account)
        print("valid" if is_valid else "invalid")
        return 0 if is_valid else 1

    if args.action == "upload-video":
        publish_strategy = DOUYIN_PUBLISH_STRATEGY_SCHEDULED if args.schedule else DOUYIN_PUBLISH_STRATEGY_IMMEDIATE
        request = DouyinVideoUploadRequest(
            account_name=args.account,
            video_file=args.file,
            title=args.title,
            description=args.desc,
            tags=parse_tags(args.tags),
            publish_date=args.schedule or 0,
            thumbnail_file=args.thumbnail,
            thumbnail_landscape_file=args.thumbnail_landscape,
            thumbnail_portrait_file=args.thumbnail_portrait,
            product_link=args.product_link,
            product_title=args.product_title,
            declaration=args.declaration,
            publish_strategy=publish_strategy,
            debug=args.debug,
            headless=args.headless,
            collection_name=args.collection,
        )
        await upload_video(request)
        print(f"Douyin video upload submitted: {request.video_file}")
        return 0

    if args.action == "upload-note":
        publish_strategy = DOUYIN_PUBLISH_STRATEGY_SCHEDULED if args.schedule else DOUYIN_PUBLISH_STRATEGY_IMMEDIATE
        # 如果指定了 --notef，读取文件内容作为 note
        note_content = args.note
        if args.notef:
            note_file = Path(args.notef)
            if not note_file.exists():
                print(f"错误：文件不存在: {note_file}", file=sys.stderr)
                return 1
            note_content = note_file.read_text(encoding="utf-8")

        request = DouyinNoteUploadRequest(
            account_name=args.account,
            image_files=parse_image_files(args.images),
            title=args.title,
            note=note_content,
            tags=parse_tags(args.tags),
            publish_date=args.schedule or 0,
            publish_strategy=publish_strategy,
            debug=args.debug,
            headless=args.headless,
            bgm=args.bgm or "",
            declaration=getattr(args, "declaration", None),
            prepare_only=getattr(args, "prepare_only", False),
        )
        await upload_note(request)
        if request.prepare_only:
            print(f"Douyin note prepared (not published): {len(request.image_files)} images")
        else:
            print(f"Douyin note upload submitted: {len(request.image_files)} images")
        return 0

    if args.action == "open-setup":
        result = install_douyin_open_cli(force=args.force, version=args.version)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0

    if args.action == "open-login":
        result = open_cli_auth_login(
            args.account,
            begin=args.begin,
            complete=args.complete,
            force=args.force,
            use_default_auth=args.use_default_auth,
        )
        if args.begin or args.complete:
            print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result.get("ok", False) else 1

    if args.action == "open-status":
        result = open_cli_auth_status(args.account, use_default_auth=args.use_default_auth)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result.get("ok", False) else 1

    if args.action == "open-logout":
        result = open_cli_auth_logout(args.account, use_default_auth=args.use_default_auth)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result.get("ok", False) else 1

    if args.action == "list-videos":
        result = open_cli_list_videos(
            args.account,
            count=args.count,
            min_time=args.min_time,
            max_time=args.max_time,
            extra=args.extra,
            dry_run=args.dry_run,
            use_default_auth=args.use_default_auth,
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result.get("ok", False) else 1

    if args.action == "video-text":
        result = open_cli_video_text(
            args.video_id,
            args.account,
            dry_run=args.dry_run,
            use_default_auth=args.use_default_auth,
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result.get("ok", False) else 1

    if args.action == "list-favorites":
        result = open_cli_list_favorites(
            args.account,
            count=args.count,
            min_time=args.min_time,
            max_time=args.max_time,
            extra=args.extra,
            dry_run=args.dry_run,
            use_default_auth=args.use_default_auth,
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result.get("ok", False) else 1

    if args.action == "verify":
        if getattr(args, "source", "open-cli") == "creator":
            if not args.account:
                raise ValueError("--source creator 必须指定 --account")
            account_file = resolve_account_file("douyin", args.account)
            result = await verify_douyin_creator_work(
                account_file,
                title=args.title,
                video_id=args.video_id,
                headless=getattr(args, "headless", True),
            )
        else:
            result = verify_published_video(
                args.account,
                title=args.title,
                video_id=args.video_id,
                count=args.count,
                use_default_auth=args.use_default_auth,
            )
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result.get("verified", False) else 1

    raise RuntimeError(f"Unsupported Douyin action: {args.action}")
