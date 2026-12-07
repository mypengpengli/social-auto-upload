# 快手 CLI 契约

这个 skill 默认假设当前环境已经安装并可调用 `sau` 命令。

## 命令列表

### 登录

```bash
sau kuaishou login --account <account>
```

- 必填参数:
  - `--account`
- 作用:
  - 启动快手登录流程，为指定账号生成或刷新 cookie 文件
  - 如果登录过程中生成本地二维码图片，agent 应优先直接把图片展示/发送给用户扫码，而不是只回传路径
- 账号说明:
  - `--account` 传的是用户自定义的 `account_name`，不是固定只能叫 `creator`
  - 一个 `account_name` 对应一个账号文件，可用于多账号隔离和并发任务

### 校验 cookie

```bash
sau kuaishou check --account <account>
```

- 必填参数:
  - `--account`
- 预期输出:
  - `valid`：cookie 可用
  - `invalid`：cookie 缺失或已失效

### 上传视频

```bash
sau kuaishou upload-video \
  --account <account> \
  --file <video-path> \
  --title "<title>" \
  [--desc "<description>"] \
  [--tags tag1,tag2] \
  [--schedule "YYYY-MM-DD HH:MM"] \
  [--thumbnail <image-path>] \
  [--debug] \
  [--headless | --headed]
```

- 必填参数:
  - `--account`
  - `--file`
  - `--title`
- 可选参数:
  - `--desc`
  - `--tags`
  - `--schedule`
  - `--thumbnail`
  - `--debug`
  - `--headless`
  - `--headed`

### 上传图文

```bash
sau kuaishou upload-note \
  --account <account> \
  --images <image-1> [image-2 ...] \
  [--note "<content>" | --notef <note.txt>] \
  [--title "<fallback-title>"] \
  [--tags tag1,tag2,tag3] \
  [--declaration ai|entertainment|personal|network|none] \
  [--visibility public|friends|private] \
  [--schedule "YYYY-MM-DD HH:MM"] \
  [--prepare-only] \
  [--debug] \
  [--headless | --headed]
```

- 必填参数:
  - `--account`
  - `--images`（1–31 张，单张 ≤ 15MB，官方推荐 3:4 竖版）
  - `--note` / `--notef` / `--title` 至少传一个（快手图文无独立标题框，单一「作品描述」框硬上限 500 字，含话题）
- 可选参数:
  - `--notef` / `--note-file`：从 UTF-8 文本文件读取多段正文
  - `--tags`：逗号分隔话题，最多 3 个
  - `--declaration`：作者声明，支持 `ai`（内容为AI生成）、`entertainment`（演绎情节，仅供娱乐）、`personal`（个人观点，仅供参考）、`network`（素材来源于网络）或直接传完整中文选项
  - `--visibility`：查看权限（`public` / `friends` / `private`，默认 `public`）
  - `--schedule`
  - `--prepare-only`：仅上传并填表，不点发布
  - `--debug`
  - `--headless` / `--headed`

### 后台只读核验

```bash
sau kuaishou verify \
  --account <account> \
  [--title "<substring>"] \
  [--photo-id "<work_id>"] \
  [--status all|published|pending|rejected] \
  [--limit 20] \
  [--headless | --headed]
```

- 作用: 只读打开快手创作者平台「作品管理」，拦截签名列表接口输出结构化 JSON（含 `account_name`、`user_id`、`matched_count`、`items[].photo_id`、`media_type`、`status`、`create_time`）。传入 `--title` 或 `--photo-id` 时，匹配成功返回退出码 `0`，未匹配返回 `1`。

## 发布策略

- 如果不传 `--schedule`，CLI 使用立即发布
- 如果传了 `--schedule`，CLI 自动切换为定时发布
- 时间格式为:

```text
YYYY-MM-DD HH:MM
```

## 额外说明

- `upload-video` 每次命令只支持一个视频文件
- `upload-note` 每次命令支持多张图片
- 视频描述字段统一使用 `--desc`
- 图文正文统一使用 `--note`
- `upload-note` 当前要求传入真实的多张图片文件，而不是同一路径重复多次
