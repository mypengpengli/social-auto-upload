"""抖音官方命令行工具（douyin-open-cli）的本地运行时管理与只读查询适配。

说明（基于 douyin-open-cli v1.0.12 实测验证）：
- 官方 `douyin-open-cli` 当前仅提供只读与授权能力：
  `auth login/status/logout`、`video list`、`video text/parse`、`user favorites`、`self update`。
- 官方 CLI 当前不包含视频/图文上传与发布子命令；视频与图文投稿仍由本仓库
  `uploader/douyin_uploader/main.py`（Patchright 浏览器自动化）承担。
- 本模块将官方 CLI 的只读查询能力（含发布后作品核验、作品逐字稿提取、收藏查询）
  接入 `sau douyin`，并通过 `DOUYIN_OPEN_CLI_AUTH_DIR` 支持按 `--account` 隔离凭据。
"""
from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import shutil
import stat
import subprocess
import tarfile
import tempfile
import zipfile
from pathlib import Path
from typing import Any

import requests

from conf import BASE_DIR

DOUYIN_OPEN_CLI_VERSION_API = "https://open.douyin.com/api/douyin/v1/cli/version/"
DOUYIN_OPEN_CLI_RELEASE_BASE_URL = "https://lf-aihub.douyinpic.com/obj/developer/douyin-open-cli"
DOUYIN_OPEN_CLI_BIN_ENV = "SAU_DOUYIN_OPEN_CLI_BIN"
DOUYIN_OPEN_CLI_HOME_ENV = "SAU_DOUYIN_OPEN_CLI_HOME"
SEMVER_RE = re.compile(
    r"^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)(-[0-9A-Za-z.-]+)?(\+[0-9A-Za-z.-]+)?$"
)


def _normalize_os(system_name: str | None = None) -> str:
    value = (system_name or platform.system()).strip().lower()
    if value == "darwin":
        return "darwin"
    if value == "linux":
        return "linux"
    if value == "windows":
        return "windows"
    raise RuntimeError(f"Unsupported OS for douyin-open-cli: {value}")


def _normalize_arch(machine_name: str | None = None) -> str:
    value = (machine_name or platform.machine()).strip().lower()
    mapping = {
        "x86_64": "amd64",
        "amd64": "amd64",
        "x64": "amd64",
        "arm64": "arm64",
        "aarch64": "arm64",
    }
    if value not in mapping:
        raise RuntimeError(f"Unsupported CPU architecture for douyin-open-cli: {value}")
    return mapping[value]


def get_open_cli_home() -> Path:
    custom_home = os.environ.get(DOUYIN_OPEN_CLI_HOME_ENV, "").strip()
    if custom_home:
        return Path(custom_home).expanduser().resolve()
    return (Path(BASE_DIR) / ".tools" / "douyin-open-cli").resolve()


def build_managed_binary_path(system_name: str | None = None) -> Path:
    os_name = _normalize_os(system_name)
    exe_name = "douyin-open-cli.exe" if os_name == "windows" else "douyin-open-cli"
    return get_open_cli_home() / exe_name


def get_open_cli_auth_dir(account_name: str) -> Path:
    cleaned = account_name.strip()
    if not cleaned or any(sep in cleaned for sep in ("/", "\\", "..")):
        raise ValueError(f"非法的账号别名: {account_name!r}")
    auth_dir = (Path(BASE_DIR) / "cookies" / f"douyin_open_cli_{cleaned}").resolve()
    auth_dir.mkdir(parents=True, exist_ok=True)
    if os.name != "nt":
        try:
            auth_dir.chmod(0o700)
        except OSError:
            pass
    return auth_dir


def find_douyin_open_cli() -> Path | None:
    env_bin = os.environ.get(DOUYIN_OPEN_CLI_BIN_ENV, "").strip()
    if env_bin:
        candidate = Path(env_bin).expanduser().resolve()
        if candidate.is_file():
            return candidate
        raise FileNotFoundError(f"{DOUYIN_OPEN_CLI_BIN_ENV} 指向的文件不存在: {candidate}")

    managed = build_managed_binary_path()
    if managed.is_file():
        return managed

    in_path = shutil.which("douyin-open-cli")
    if in_path:
        return Path(in_path).resolve()

    default_local = Path.home() / ".local" / "bin" / ("douyin-open-cli.exe" if os.name == "nt" else "douyin-open-cli")
    if default_local.is_file():
        return default_local.resolve()

    return None


def require_douyin_open_cli() -> Path:
    binary = find_douyin_open_cli()
    if binary is None:
        raise RuntimeError(
            "未检测到抖音官方 douyin-open-cli。请先运行 `sau douyin open-setup` 自动安装到本地 `.tools/douyin-open-cli/`，"
            "或通过环境变量 SAU_DOUYIN_OPEN_CLI_BIN 指定已安装的可执行文件路径。"
        )
    return binary


def fetch_latest_open_cli_version(timeout: int = 30) -> str:
    response = requests.get(
        DOUYIN_OPEN_CLI_VERSION_API,
        headers={"User-Agent": "social-auto-upload"},
        timeout=timeout,
    )
    response.raise_for_status()
    payload = response.json()
    version = payload.get("latest_version") or (payload.get("data") or {}).get("latest_version") or ""
    version = str(version).strip()
    if not SEMVER_RE.fullmatch(version):
        raise RuntimeError(f"抖音开放平台返回了无效的版本号: {version!r}")
    return version


def _parse_checksum_manifest(manifest_text: str, archive_name: str) -> str:
    matches: list[str] = []
    for line in manifest_text.splitlines():
        parts = line.strip().split()
        if len(parts) == 2 and parts[1] == archive_name:
            matches.append(parts[0].lower())
    if len(matches) != 1 or not re.fullmatch(r"[0-9a-f]{64}", matches[0]):
        raise RuntimeError(f"校验清单中缺少 {archive_name} 的唯一有效 SHA-256 记录")
    return matches[0]


def _extract_binary_from_archive(archive_path: Path, extract_root: Path, os_name: str) -> Path:
    expected_exe = "douyin-open-cli.exe" if os_name == "windows" else "douyin-open-cli"
    if archive_path.suffix.lower() == ".zip":
        with zipfile.ZipFile(archive_path) as zf:
            for member in zf.infolist():
                member_path = Path(member.filename)
                if member_path.is_absolute() or ".." in member_path.parts:
                    raise RuntimeError(f"压缩包包含非法路径: {member.filename}")
            zf.extractall(extract_root)
    else:
        with tarfile.open(archive_path, "r:gz") as tf:
            for member in tf.getmembers():
                if not (member.isfile() or member.isdir()):
                    raise RuntimeError(f"压缩包包含非常规文件项: {member.name}")
                member_path = Path(member.name)
                if member_path.is_absolute() or ".." in member_path.parts:
                    raise RuntimeError(f"压缩包包含非法路径: {member.name}")
            tf.extractall(extract_root)

    candidates = [
        p for p in extract_root.rglob("*")
        if p.is_file() and p.name == expected_exe
    ]
    if not candidates:
        raise RuntimeError(f"解压后的发布包中未找到可执行文件 {expected_exe}")
    candidates.sort(key=lambda item: len(str(item)))
    return candidates[0]


def install_douyin_open_cli(
    *,
    force: bool = False,
    version: str | None = None,
    base_url: str | None = None,
) -> dict[str, Any]:
    """从抖音开放平台官方 CDN 下载、校验 SHA-256 并安装 douyin-open-cli 到项目本地目录。"""
    os_name = _normalize_os()
    arch_name = _normalize_arch()
    dest = build_managed_binary_path(os_name)
    version_file = dest.with_name("version.txt")

    target_version = (version or "").strip() or fetch_latest_open_cli_version()
    if not SEMVER_RE.fullmatch(target_version):
        raise ValueError(f"无效的 douyin-open-cli 版本号: {target_version!r}")

    installed_version = version_file.read_text(encoding="utf-8").strip() if version_file.is_file() else None
    if dest.is_file() and installed_version == target_version and not force:
        return {
            "success": True,
            "status": "already_up_to_date",
            "version": target_version,
            "binary_path": str(dest),
        }

    release_base = (base_url or os.environ.get("DOUYIN_OPEN_CLI_RELEASE_BASE_URL") or DOUYIN_OPEN_CLI_RELEASE_BASE_URL).rstrip("/")
    if not release_base.startswith("https://"):
        raise ValueError(f"发布包地址必须使用 HTTPS: {release_base}")

    ext = "zip" if os_name == "windows" else "tar.gz"
    archive_name = f"douyin-open-cli-{target_version}-{os_name}-{arch_name}.{ext}"
    sums_name = f"SHA256SUMS-{target_version}"

    sums_resp = requests.get(f"{release_base}/{sums_name}", headers={"User-Agent": "social-auto-upload"}, timeout=30)
    sums_resp.raise_for_status()
    expected_sha256 = _parse_checksum_manifest(sums_resp.text, archive_name)

    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="douyin-open-cli-", dir=str(dest.parent)) as tmp_dir:
        tmp_root = Path(tmp_dir)
        archive_path = tmp_root / archive_name
        hasher = hashlib.sha256()
        with requests.get(
            f"{release_base}/{archive_name}",
            headers={"User-Agent": "social-auto-upload"},
            stream=True,
            timeout=120,
        ) as resp:
            resp.raise_for_status()
            with archive_path.open("wb") as fh:
                for chunk in resp.iter_content(chunk_size=1024 * 1024):
                    if chunk:
                        fh.write(chunk)
                        hasher.update(chunk)

        actual_sha256 = hasher.hexdigest().lower()
        if actual_sha256 != expected_sha256:
            raise RuntimeError(
                f"douyin-open-cli 校验失败: expected={expected_sha256}, actual={actual_sha256}"
            )

        extract_root = tmp_root / "extract"
        extract_root.mkdir(parents=True, exist_ok=True)
        extracted_binary = _extract_binary_from_archive(archive_path, extract_root, os_name)

        staged = dest.with_name(f"{dest.name}.tmp")
        shutil.copy2(extracted_binary, staged)
        if os_name != "windows":
            staged.chmod(staged.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        staged.replace(dest)

        # 同时保留官方随包分发的参考文档，便于离线核对命令差异。
        extracted_skill = extract_root / "skills" / "douyin-open-cli"
        if extracted_skill.is_dir():
            skill_dest = dest.parent / "upstream-skill"
            if skill_dest.exists():
                shutil.rmtree(skill_dest)
            shutil.copytree(extracted_skill, skill_dest)

    version_file.write_text(target_version, encoding="utf-8")
    return {
        "success": True,
        "status": "installed",
        "version": target_version,
        "binary_path": str(dest),
        "sha256": actual_sha256,
    }


def _build_env(account_name: str | None, use_default_auth: bool = False) -> dict[str, str]:
    env = os.environ.copy()
    if account_name and not use_default_auth:
        env["DOUYIN_OPEN_CLI_AUTH_DIR"] = str(get_open_cli_auth_dir(account_name))
    return env


def run_open_cli(
    arguments: list[str],
    *,
    account_name: str | None = None,
    use_default_auth: bool = False,
    interactive: bool = False,
    timeout: int = 120,
) -> dict[str, Any]:
    """执行 douyin-open-cli 并解析 JSON 输出；不吞掉服务端返回的 data/error 详情。"""
    binary = require_douyin_open_cli()
    env = _build_env(account_name, use_default_auth=use_default_auth)
    command = [str(binary), *arguments]

    if interactive:
        completed = subprocess.run(command, env=env, check=False)
        return {
            "ok": completed.returncode == 0,
            "returncode": completed.returncode,
            "binary_path": str(binary),
            "auth_dir": env.get("DOUYIN_OPEN_CLI_AUTH_DIR"),
        }

    completed = subprocess.run(
        command,
        env=env,
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )
    stdout = (completed.stdout or "").strip()
    stderr = (completed.stderr or "").strip()

    parsed: dict[str, Any]
    if stdout:
        try:
            loaded = json.loads(stdout)
            parsed = loaded if isinstance(loaded, dict) else {"ok": completed.returncode == 0, "data": loaded}
        except json.JSONDecodeError:
            parsed = {
                "ok": completed.returncode == 0,
                "raw_stdout": stdout,
            }
    else:
        parsed = {"ok": completed.returncode == 0}

    if stderr:
        parsed.setdefault("_stderr", stderr)
    parsed.setdefault("_returncode", completed.returncode)
    parsed.setdefault("_binary_path", str(binary))
    if account_name and not use_default_auth:
        parsed.setdefault("_auth_dir", env.get("DOUYIN_OPEN_CLI_AUTH_DIR"))
    return parsed


def open_cli_auth_status(account_name: str | None = None, *, use_default_auth: bool = False) -> dict[str, Any]:
    return run_open_cli(
        ["auth", "status", "--output", "json"],
        account_name=account_name,
        use_default_auth=use_default_auth,
    )


def open_cli_auth_login(
    account_name: str | None = None,
    *,
    begin: bool = False,
    complete: bool = False,
    force: bool = False,
    use_default_auth: bool = False,
) -> dict[str, Any]:
    if begin and complete:
        raise ValueError("--begin 与 --complete 互斥，不能同时指定")
    args = ["auth", "login", "--output", "json"]
    if begin:
        args.append("--begin")
    elif complete:
        args.append("--complete")
    if force:
        args.append("--force")

    # 非阻塞 begin/complete 捕获 JSON 返回；人类直接登录则交互式输出二维码并等待扫码。
    interactive = not (begin or complete)
    return run_open_cli(
        args,
        account_name=account_name,
        use_default_auth=use_default_auth,
        interactive=interactive,
        timeout=300,
    )


def open_cli_auth_logout(account_name: str | None = None, *, use_default_auth: bool = False) -> dict[str, Any]:
    return run_open_cli(
        ["auth", "logout", "--output", "json"],
        account_name=account_name,
        use_default_auth=use_default_auth,
    )


def open_cli_list_videos(
    account_name: str | None = None,
    *,
    count: int = 20,
    min_time: int = 0,
    max_time: int = 0,
    extra: str = "",
    dry_run: bool = False,
    use_default_auth: bool = False,
) -> dict[str, Any]:
    if not 1 <= count <= 30:
        raise ValueError("count 必须在 1 到 30 之间")
    args = ["video", "list", "--count", str(count), "--output", "json"]
    if min_time > 0:
        args.extend(["--min-time", str(min_time)])
    if max_time > 0:
        args.extend(["--max-time", str(max_time)])
    if extra:
        args.extend(["--extra", extra])
    if dry_run:
        args.append("--dry-run")
    return run_open_cli(args, account_name=account_name, use_default_auth=use_default_auth)


def open_cli_video_text(
    video_id: str | int,
    account_name: str | None = None,
    *,
    dry_run: bool = False,
    use_default_auth: bool = False,
) -> dict[str, Any]:
    vid = str(video_id).strip()
    if not vid.isdigit() or int(vid) <= 0:
        raise ValueError(f"video_id 必须为正整数: {video_id!r}")
    args = ["video", "text", "--video-id", vid, "--output", "json"]
    if dry_run:
        args.append("--dry-run")
    return run_open_cli(args, account_name=account_name, use_default_auth=use_default_auth)


def open_cli_list_favorites(
    account_name: str | None = None,
    *,
    count: int = 20,
    min_time: int = 0,
    max_time: int = 0,
    extra: str = "",
    dry_run: bool = False,
    use_default_auth: bool = False,
) -> dict[str, Any]:
    if not 1 <= count <= 30:
        raise ValueError("count 必须在 1 到 30 之间")
    args = ["user", "favorites", "--count", str(count), "--output", "json"]
    if min_time > 0:
        args.extend(["--min-time", str(min_time)])
    if max_time > 0:
        args.extend(["--max-time", str(max_time)])
    if extra:
        args.extend(["--extra", extra])
    if dry_run:
        args.append("--dry-run")
    return run_open_cli(args, account_name=account_name, use_default_auth=use_default_auth)


def _extract_video_items(payload: Any) -> list[dict[str, Any]]:
    """兼容不同 OpenAPI 响应层级，提取作品条目列表。"""
    if isinstance(payload, list):
        return [item for item in payload if isinstance(item, dict)]
    if not isinstance(payload, dict):
        return []
    for key in ("list", "items", "videos", "aweme_list", "publish_list", "video_list"):
        value = payload.get(key)
        if isinstance(value, list):
            return [item for item in value if isinstance(item, dict)]
    for nested_key in ("data", "result", "response"):
        nested = payload.get(nested_key)
        if isinstance(nested, (dict, list)):
            found = _extract_video_items(nested)
            if found:
                return found
    return []


def _item_video_id(item: dict[str, Any]) -> str:
    for key in ("item_id", "video_id", "aweme_id", "id"):
        val = item.get(key)
        if val is not None and str(val).strip():
            return str(val).strip()
    return ""


def _item_title(item: dict[str, Any]) -> str:
    for key in ("title", "desc", "caption", "share_title"):
        val = item.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    return ""


def verify_published_video(
    account_name: str | None = None,
    *,
    title: str | None = None,
    video_id: str | None = None,
    count: int = 20,
    use_default_auth: bool = False,
) -> dict[str, Any]:
    """借助官方 douyin-open-cli 只读接口核对最近已发布作品列表中是否存在目标作品。"""
    if not title and not video_id:
        raise ValueError("verify 必须至少提供 --title 或 --video-id")

    raw = open_cli_list_videos(
        account_name=account_name,
        count=count,
        use_default_auth=use_default_auth,
    )
    if raw.get("ok") is False or raw.get("_returncode", 0) != 0:
        return {
            "success": False,
            "verified": False,
            "source": "douyin-open-cli",
            "account": account_name,
            "query": {"title": title, "video_id": video_id, "count": count},
            "raw": raw,
        }

    items = _extract_video_items(raw)
    needle_title = (title or "").strip().lower()
    needle_id = str(video_id).strip() if video_id is not None else ""

    matches: list[dict[str, Any]] = []
    for item in items:
        item_id = _item_video_id(item)
        item_title = _item_title(item)
        id_ok = (not needle_id) or (item_id == needle_id)
        title_ok = (not needle_title) or (needle_title in item_title.lower())
        if id_ok and title_ok:
            matches.append(
                {
                    "video_id": item_id,
                    "title": item_title,
                    "item": item,
                }
            )

    return {
        "success": True,
        "verified": bool(matches),
        "source": "douyin-open-cli",
        "account": account_name,
        "checked_count": len(items),
        "matched_count": len(matches),
        "matches": matches,
        "query": {"title": title, "video_id": video_id, "count": count},
    }
