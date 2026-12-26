#!/usr/bin/env python3
"""Push Xiaohongshu poster cards (MediaGroup album) + ready-to-copy title/caption to Telegram.

Credentials are read from environment variables (`TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` /
`TELEGRAM_HOME_CHANNEL` / `TELEGRAM_ALLOWED_USERS`) or an optional `--env-file` (defaulting to
`~/.hermes/.env` if present). Tokens are never printed or written to stdout/stderr.
"""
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


def _post_multipart(url: str, fields: dict[str, str], files: list[tuple[str, str, bytes, str]]) -> dict:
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


def _post_json(url: str, payload: dict) -> dict:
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


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Send Xiaohongshu poster cards and caption to Telegram.")
    parser.add_argument("--config", default=None, help="Optional JSON config file (images/title/notef/tags/date).")
    parser.add_argument("--images", nargs="+", default=None, help="Ordered list of image paths (1-10).")
    parser.add_argument("--title", default=None, help="Note title (<=20 chars for Xiaohongshu).")
    parser.add_argument("--notef", default=None, help="Path to plain-text note body file.")
    parser.add_argument("--tags", default=None, help="Comma-separated hashtags without #.")
    parser.add_argument("--date", default=None, help="Optional date label (e.g. 2026-12-21).")
    parser.add_argument("--chat-id", default=None, help="Override Telegram chat_id.")
    parser.add_argument(
        "--env-file",
        default=None,
        help="Optional .env file containing TELEGRAM_BOT_TOKEN and TELEGRAM_HOME_CHANNEL (defaults to ~/.hermes/.env).",
    )
    parser.add_argument("--dry-run", action="store_true", help="Validate inputs and print JSON summary without sending.")
    return parser


def _resolve_config_inputs(args: argparse.Namespace) -> dict:
    cfg: dict = {}
    base_dir: Path | None = None
    if args.config:
        cfg_path = Path(args.config).expanduser().resolve()
        if not cfg_path.exists():
            raise FileNotFoundError(f"config file not found: {cfg_path}")
        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        base_dir = cfg_path.parent

    def _rp(raw: str) -> Path:
        p = Path(raw).expanduser()
        return (base_dir / p).resolve() if (not p.is_absolute() and base_dir is not None) else p

    raw_images = args.images if args.images else cfg.get("images")
    if not raw_images or not isinstance(raw_images, list):
        raise ValueError("Missing images: provide --images or set 'images' in --config.")
    title = args.title if args.title is not None else cfg.get("title")
    if not title:
        raise ValueError("Missing title: provide --title or set 'title' in --config.")
    raw_notef = args.notef if args.notef is not None else cfg.get("notef")
    if not raw_notef:
        raise ValueError("Missing notef: provide --notef or set 'notef' in --config.")

    raw_tags = args.tags if args.tags is not None else cfg.get("tags", "")
    if isinstance(raw_tags, list):
        tags = [str(t).strip() for t in raw_tags if str(t).strip()]
    else:
        tags = [t.strip() for t in str(raw_tags).split(",") if t.strip()]

    date = args.date if args.date is not None else str(cfg.get("date", ""))
    chat_id = args.chat_id if args.chat_id is not None else cfg.get("chat_id")
    env_file = args.env_file if args.env_file is not None else cfg.get("env_file")
    env_path = Path(env_file).expanduser() if env_file else (Path.home() / ".hermes" / ".env")
    return {
        "image_paths": [_rp(str(p)) for p in raw_images],
        "title": str(title),
        "note_path": _rp(str(raw_notef)),
        "tags": tags,
        "date": str(date),
        "chat_id": str(chat_id) if chat_id is not None else None,
        "env_path": env_path,
        "dry_run": bool(args.dry_run),
    }


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    resolved = _resolve_config_inputs(args)

    image_paths: list[Path] = resolved["image_paths"]
    if not (1 <= len(image_paths) <= 10):
        print("ERROR: Telegram media group supports 1 to 10 images.", file=sys.stderr)
        return 1
    for p in image_paths:
        if not p.exists():
            print(f"ERROR: image not found: {p}", file=sys.stderr)
            return 1

    note_path: Path = resolved["note_path"]
    if not note_path.exists():
        print(f"ERROR: note file not found: {note_path}", file=sys.stderr)
        return 1

    title: str = resolved["title"]
    tags: list[str] = resolved["tags"]
    date: str = resolved["date"]
    copy_msg = format_copy_message(title, note_path.read_text(encoding="utf-8"), tags)

    if resolved["dry_run"]:
        print(
            json.dumps(
                {
                    "ok": True,
                    "dry_run": True,
                    "title": title,
                    "date": date,
                    "images_count": len(image_paths),
                    "tags": tags,
                    "copy_length": len(copy_msg),
                },
                ensure_ascii=False,
            )
        )
        return 0

    token, chat_id = resolve_telegram_config(resolved["env_path"], resolved["chat_id"])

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
        item = {"type": "photo", "media": f"attach://{key}"}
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


if __name__ == "__main__":
    raise SystemExit(main())
