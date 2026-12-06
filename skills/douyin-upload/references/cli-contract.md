# 抖音 CLI 契约

本 skill 假设当前环境已安装并可调用 `sau` 命令。

---

## 一、浏览器发布通道（视频 / 图文投稿）

> 说明：抖音官方 `douyin-open-cli` 当前版本（`v1.0.12`）不包含上传/发布接口，以下投稿命令统一由本仓库浏览器自动化通道执行。

### 登录

```bash
sau douyin login --account <account> [--headless | --headed] [--debug]
```

- 必填参数：`--account`（用户自定义账号别名，对应 `cookies/douyin_<account>.json`）
- 如生成本地二维码图片，Agent 应优先直接展示/发送该图片给用户扫码，而不是只回传路径。

### 校验 Cookie

```bash
sau douyin check --account <account>
```

- 预期输出：`valid`（退出码 0）或 `invalid`（退出码 1）。

### 上传视频

```bash
sau douyin upload-video \
  --account <account> \
  --file <video-path> \
  --title "<title>" \
  [--desc "<description>"] \
  [--tags tag1,tag2] \
  [--schedule "YYYY-MM-DD HH:MM"] \
  [--thumbnail <portrait-3-4-image>] \
  [--thumbnail-landscape <landscape-4-3-image>] \
  [--thumbnail-portrait <portrait-3-4-image>] \
  [--product-link <url>] \
  [--product-title "<title>"] \
  [--declaration "<exact-declaration-text>"] \
  [--collection "<existing-collection-name>"] \
  [--debug] \
  [--headless | --headed]
```

- 必填参数：`--account`、`--file`、`--title`
- 可选参数：
  - `--desc`：作品正文描述
  - `--tags`：逗号分隔话题标签（无需带 `#`）
  - `--schedule`：定时发布时间，格式 `YYYY-MM-DD HH:MM`（省略则立即发布）
  - `--thumbnail` / `--thumbnail-portrait`：3:4 竖版封面
  - `--thumbnail-landscape`：4:3 横版封面
  - `--product-link` / `--product-title`：商品购物车链接与短标题
  - `--declaration`：抖音自主声明精确选项文案（省略时不主动勾选）
  - `--collection`：已存在的合集名称
  - `--debug`、`--headless` / `--headed`

### 上传图文

```bash
sau douyin upload-note \
  --account <account> \
  --images <image-1> [image-2 ...] \
  --title "<title>" \
  [--note "<content>"] \
  [--notef <note-text-file>] \
  [--tags tag1,tag2] \
  [--bgm "<music-name>"] \
  [--declaration "<exact-declaration-text>"] \
  [--prepare-only] \
  [--schedule "YYYY-MM-DD HH:MM"] \
  [--debug] \
  [--headless | --headed]
```

- 必填参数：`--account`、`--images`（不支持 GIF，最多 35 张）、`--title`（最多 20 字）
- 可选参数：`--note`、`--notef`（`--note-file`，从 txt/md 文件读取正文）、`--tags`、`--bgm`（搜索并选择背景音乐）、`--declaration`（抖音自主声明精确选项文案，如 `内容为个人观点或见解` / `内容由AI生成`）、`--prepare-only`（仅上传与填表不点击发布）、`--schedule`、`--debug`、`--headless` / `--headed`

---

## 二、官方 `douyin-open-cli` 只读通道（作品查询 / 核验 / 文本 / 收藏）

> 说明：通过 `DOUYIN_OPEN_CLI_AUTH_DIR` 将各 `--account` 的 OAuth 凭据隔离保存在 `cookies/douyin_open_cli_<account>/`；传 `--use-default-auth` 可改用全局默认 `douyin-open-cli` 凭据存储。所有只读与状态命令默认输出 JSON。

### 安装或更新官方 `douyin-open-cli`

```bash
sau douyin open-setup [--version <semver>] [--force]
```

- 从抖音开放平台官方接口查询版本，下载对应平台压缩包并严格验证 `SHA256SUMS` 后安装到项目本地 `.tools/douyin-open-cli/`。

### 官方 CLI 扫码授权

```bash
# 人类终端交互登录
sau douyin open-login --account <account> [--force] [--use-default-auth]

# Agent 非阻塞登录（推荐）
sau douyin open-login --account <account> --begin [--force] [--use-default-auth]
sau douyin open-login --account <account> --complete [--use-default-auth]
```

### 检查官方 CLI 登录态 / 退出登录

```bash
sau douyin open-status --account <account> [--use-default-auth]
sau douyin open-logout --account <account> [--use-default-auth]
```

### 查询已发布作品列表

```bash
sau douyin list-videos \
  --account <account> \
  [--count 20] \
  [--min-time <ms>] \
  [--max-time <ms>] \
  [--extra "<str>"] \
  [--dry-run] \
  [--use-default-auth]
```

- `--count` 范围 `1-30`，时间单位为毫秒（ms）。

### 发布后作品核验

```bash
# 方式 A：复用浏览器 Cookie 只读核验「内容管理」（支持视频 + 图文，无需单独 OAuth）
sau douyin verify \
  --account <account> \
  --source creator \
  [--title "<title-substring>"] \
  [--video-id <numeric-id>] \
  [--headless | --headed]

# 方式 B：官方 douyin-open-cli 只读核验（视频）
sau douyin verify \
  --account <account> \
  [--source open-cli] \
  [--title "<title-substring>"] \
  [--video-id <numeric-id>] \
  [--count 20] \
  [--use-default-auth]
```

- `--source creator` 直接复用 `cookies/douyin_<account>.json` 查询创作者中心 `/janus/douyin/creator/pc/work_list`，可同时核验视频与图文；命中返回退出码 `0`（`"verified": true`），未命中返回 `1`。

### 提取作品口播/高质量文本

```bash
sau douyin video-text \
  --account <account> \
  --video-id <numeric-id> \
  [--dry-run] \
  [--use-default-auth]
```

- 返回官方接口的 `high_quality_text`（不下载视频文件）。

### 查询收藏作品列表

```bash
sau douyin list-favorites \
  --account <account> \
  [--count 20] \
  [--min-time <us>] \
  [--max-time <us>] \
  [--extra "<str>"] \
  [--dry-run] \
  [--use-default-auth]
```

- `--count` 范围 `1-30`，时间单位为微秒（µs）。
