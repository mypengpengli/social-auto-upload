# 运行前提

这个 skill 默认假设当前环境已经具备：

- 已安装 `social-auto-upload`（可调用 `sau` 命令）
- 浏览器发布通道：已为 `patchright` 安装 Chromium（或系统已装 Chrome）
- 官方只读核验通道（可选，按需使用）：已通过 `sau douyin open-setup` 安装官方 `douyin-open-cli`，或系统中已安装 `douyin-open-cli`

## 推荐安装方式

在项目根目录执行：

```bash
uv pip install -e .
```

## 安装 patchright 浏览器（发布视频 / 图文必需）

Windows PowerShell：

```powershell
$env:PLAYWRIGHT_DOWNLOAD_HOST="https://npmmirror.com/mirrors/playwright"; patchright install chromium
```

Linux / macOS（bash / zsh）：

```bash
PLAYWRIGHT_DOWNLOAD_HOST="https://npmmirror.com/mirrors/playwright" patchright install chromium
```

## 安装官方 `douyin-open-cli`（作品查询 / 核验 / 文本 / 收藏所需）

执行：

```bash
sau douyin open-setup
```

程序会从抖音开放平台查询最新版本，做 SHA-256 校验后安装到项目目录的 `.tools/douyin-open-cli/`（不会被 Git 跟踪）。

也支持通过环境变量自定义路径：
- `SAU_DOUYIN_OPEN_CLI_BIN`：直接指定已安装的 `douyin-open-cli` 可执行文件路径
- `SAU_DOUYIN_OPEN_CLI_HOME`：自定义 `.tools` 安装目录

## 两套登录态说明

- **浏览器发布 Cookie**：保存于 `cookies/douyin_<account>.json`（由 `sau douyin login` 管理）
- **官方 CLI OAuth 凭据**：默认按账号隔离保存于 `cookies/douyin_open_cli_<account>/`（通过 `DOUYIN_OPEN_CLI_AUTH_DIR` 传入）；如需复用宿主机默认 `douyin-open-cli` 登录态，在命令中附加 `--use-default-auth`。

## 常见调用方式

### 如果 `sau` 已经在 PATH 中

```bash
sau douyin --help
```

### 如果虚拟环境存在，但还没有激活

Linux / macOS：

```bash
./.venv/bin/sau douyin --help
```

Windows PowerShell：

```powershell
.\.venv\Scripts\sau.exe douyin --help
```

## 无头和有头模式

- `--headless` 表示无头模式，`--headed` 表示有头模式（仅用于浏览器发布通道）
- 如果登录过程中生成了本地二维码图片，Agent 应优先直接把图片展示/发送给用户扫码，不要只告诉用户图片路径
