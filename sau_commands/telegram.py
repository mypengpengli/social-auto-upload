"""Telegram 推送命令：`sau telegram send-note`（支持 --config 免引号前缀自动放行）。"""
from __future__ import annotations

import argparse
import json
import mimetypes
import os
import sys
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from typing import Any


def _load_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.exists():
        return values
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        values[k.strip()] = v.strip().strip('"').strip("'")
    return values


def resolve_telegram_config(env_file: Path | None, chat_id_override: str | None) -> tuple[str, str]:
    file_env = _load_env_file(env_file) if env_file else {}
    token = os.environ.get("TELEGRAM_BOT_TOKEN") or file_env.get("TELEGRAM_BOT_TOKEN", "")
    chat_id = (
        chat_id_override
        or os.environ.get("TELEGRAM_CHAT_ID")
        or os.environ.get("TELEGRAM_HOME_CHANNEL")
        or file_env.get("TELEGRAM_CHAT_ID")
        or file_env.get("TELEGRAM_HOME_CHANNEL")
        or (os.environ.get("TELEGRAM_ALLOWED_USERS") or file_env.get("TELEGRAM_ALLOWED_USERS", "")).split(",")[0].strip()
    )
    if not token or not chat_id:
        raise RuntimeError(
            "Missing Telegram credentials: set TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID/TELEGRAM_HOME_CHANNEL "
            "or pass --env-file."
        )
    return token, chat_id


def _post_multipart(url: str, fields: dict[str, str], files: list[tuple[str, str, bytes, str]]) -> dict[str, Any]:
    boundary = f"----SAUTelegram{uuid.uuid4().hex}"
    body = bytearray()
    for name, value in fields.items():
        body.extend(f"--{boundary}\r\n".encode("utf-8"))
        body.extend(f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode("utf-8"))
        body.extend(value.encode("utf-8"))
        body.extend(b"\r\n")
    for field_name, filename, content, content_type in files:
        body.extend(f"--{boundary}\r\n".encode("utf-8"))
        body.extend(
            f'Content-Disposition: form-data; name="{field_name}"; filename="{filename}"\r\n'.encode("utf-8")
        )
        body.extend(f"Content-Type: {content_type}\r\n\r\n".encode("utf-8"))
        body.extend(content)
        body.extend(b"\r\n")
    body.extend(f"--{boundary}--\r\n".encode("utf-8"))

    req = urllib.request.Request(
        url,
        data=bytes(body),
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _post_json(url: str, payload: dict[str, Any]) -> dict[str, Any]:
    req = urllib.request.Request(
        url,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def format_copy_message(title: str, body: str, tags: list[str]) -> str:
    clean_tags = [t.strip().lstrip("#") for t in tags if t.strip()]
    tags_line = " ".join(f"#{t}" for t in clean_tags)
    parts = [f"【标题（{len(title)}字）】\n{title}", f"【正文（直接复制）】\n{body.strip()}"]
    if tags_line:
        parts.append(tags_line)
    return "\n\n".join(parts)


def _normalize_tags(raw_tags: Any) -> list[str]:
    if not raw_tags:
        return []
    if isinstance(raw_tags, list):
        return [str(t).strip() for t in raw_tags if str(t).strip()]
    return [t.strip() for t in str(raw_tags).split(",") if t.strip()]


def _resolve_path(raw: str, base_dir: Path | None) -> Path:
    p = Path(raw).expanduser()
    if not p.is_absolute() and base_dir is not None:
        return (base_dir / p).resolve()
    return p


def load_note_params(args: argparse.Namespace) -> dict[str, Any]:
    cfg: dict[str, Any] = {}
    base_dir: Path | None = None
    if getattr(args, "config", None):
        cfg_path = Path(args.config).expanduser().resolve()
        if not cfg_path.exists():
            raise FileNotFoundError(f"config file not found: {cfg_path}")
        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        base_dir = cfg_path.parent

    raw_images = args.images if args.images else cfg.get("images")
    if not raw_images or not isinstance(raw_images, list):
        raise ValueError("Missing images: provide --images or set 'images' list in --config.")
    image_paths = [_resolve_path(str(p), base_dir) for p in raw_images]

    title = args.title if args.title is not None else cfg.get("title")
    if not title:
        raise ValueError("Missing title: provide --title or set 'title' in --config.")

    raw_notef = args.notef if args.notef is not None else cfg.get("notef")
    if not raw_notef:
        raise ValueError("Missing notef: provide --notef or set 'notef' in --config.")
    note_path = _resolve_path(str(raw_notef), base_dir)

    tags = _normalize_tags(args.tags if args.tags is not None else cfg.get("tags", ""))
    date = args.date if args.date is not None else str(cfg.get("date", ""))
    chat_id = args.chat_id if args.chat_id is not None else cfg.get("chat_id")
    env_file_raw = args.env_file if args.env_file is not None else cfg.get("env_file")
    env_path = Path(env_file_raw).expanduser() if env_file_raw else (Path.home() / ".hermes" / ".env")

    return {
        "image_paths": image_paths,
        "title": str(title),
        "note_path": note_path,
        "tags": tags,
        "date": str(date),
        "chat_id": str(chat_id) if chat_id is not None else None,
        "env_path": env_path,
        "dry_run": bool(getattr(args, "dry_run", False)),
    }


def send_note(params: dict[str, Any]) -> int:
    image_paths: list[Path] = params["image_paths"]
    if not (1 <= len(image_paths) <= 10):
        print("ERROR: Telegram media group supports 1 to 10 images.", file=sys.stderr)
        return 1
    for p in image_paths:
        if not p.exists():
            print(f"ERROR: image not found: {p}", file=sys.stderr)
            return 1

    note_path: Path = params["note_path"]
    if not note_path.exists():
        print(f"ERROR: note file not found: {note_path}", file=sys.stderr)
        return 1

    title: str = params["title"]
    tags: list[str] = params["tags"]
    date: str = params["date"]
    copy_msg = format_copy_message(title, note_path.read_text(encoding="utf-8"), tags)

    if params.get("dry_run"):
        print(
            json.dumps(
                {
                    "ok": True,
                    "dry_run": True,
                    "title": title,
                    "date": date,
                    "images_count": len(image_paths),
                    "images": [str(p) for p in image_paths],
                    "tags": tags,
                    "copy_length": len(copy_msg),
                },
                ensure_ascii=False,
            )
        )
        return 0

    token, chat_id = resolve_telegram_config(params["env_path"], params["chat_id"])

    date_tag = f"（{date}）" if date else ""
    album_caption = (
        f"📌 小红书手动发布素材{date_tag}\n"
        f"标题：{title}\n"
        f"共 {len(image_paths)} 张 3:4 大字报（按顺序保存即可），可直接复制下一条正文发布 👇"
    )

    media = []
    files = []
    for idx, p in enumerate(image_paths):
        key = f"photo{idx}"
        item: dict[str, Any] = {"type": "photo", "media": f"attach://{key}"}
        if idx == 0:
            item["caption"] = album_caption
        media.append(item)
        ctype = mimetypes.guess_type(p.name)[0] or "image/png"
        files.append((key, p.name, p.read_bytes(), ctype))

    try:
        if len(image_paths) == 1:
            res_media = _post_multipart(
                f"https://api.telegram.org/bot{token}/sendPhoto",
                fields={"chat_id": chat_id, "caption": album_caption},
                files=[("photo", image_paths[0].name, image_paths[0].read_bytes(), files[0][3])],
            )
            if not res_media.get("ok"):
                print("ERROR: sendPhoto failed:", res_media.get("description"), file=sys.stderr)
                return 1
            media_ids = [res_media["result"]["message_id"]]
        else:
            res_media = _post_multipart(
                f"https://api.telegram.org/bot{token}/sendMediaGroup",
                fields={"chat_id": chat_id, "media": json.dumps(media, ensure_ascii=False)},
                files=files,
            )
            if not res_media.get("ok"):
                print("ERROR: sendMediaGroup failed:", res_media.get("description"), file=sys.stderr)
                return 1
            media_ids = [m.get("message_id") for m in res_media.get("result", [])]

        res_msg = _post_json(
            f"https://api.telegram.org/bot{token}/sendMessage",
            {"chat_id": chat_id, "text": copy_msg, "disable_web_page_preview": True},
        )
        if not res_msg.get("ok"):
            print("ERROR: sendMessage failed:", res_msg.get("description"), file=sys.stderr)
            return 1

        print(
            json.dumps(
                {
                    "ok": True,
                    "chat_id": chat_id,
                    "photos_sent": len(media_ids),
                    "media_message_ids": media_ids,
                    "text_message_id": res_msg.get("result", {}).get("message_id"),
                },
                ensure_ascii=False,
            )
        )
        return 0
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace").replace(token, "***")
        print(f"HTTP_ERROR {exc.code}: {detail}", file=sys.stderr)
        return 1
    except Exception as exc:  # pragma: no cover
        print(f"ERROR: {str(exc).replace(token, '***')}", file=sys.stderr)
        return 1


def register(platform_parsers) -> None:
    tg_parser = platform_parsers.add_parser("telegram", help="Telegram 素材推送命令")
    sub = tg_parser.add_subparsers(dest="action", required=True)

    send_p = sub.add_parser(
        "send-note",
        help="推送图文卡片相册与可复制标题正文到 Telegram（推荐配合 --config 免引号调用）",
    )
    send_p.add_argument("--config", default=None, help="JSON 配置文件路径（含 images/title/notef/tags/date）")
    send_p.add_argument("--images", nargs="+", default=None, help="有序图片路径列表（1–10 张）")
    send_p.add_argument("--title", default=None, help="笔记标题（小红书 <=20 字）")
    send_p.add_argument("--notef", default=None, help="纯文本正文文件路径")
    send_p.add_argument("--tags", default=None, help="逗号分隔的话题标签（不含 #）")
    send_p.add_argument("--date", default=None, help="可选日期标签（如 2026-12-25）")
    send_p.add_argument("--chat-id", default=None, help="覆盖目标 Telegram chat_id")
    send_p.add_argument("--env-file", default=None, help="可选 .env 文件路径（默认 ~/.hermes/.env）")
    send_p.add_argument("--dry-run", action="store_true", help="仅校验配置并输出摘要，不发起网络请求")


async def run(args: argparse.Namespace) -> int:
    if args.action == "send-note":
        params = load_note_params(args)
        return send_note(params)
    raise RuntimeError(f"Unsupported telegram action: {args.action}")
