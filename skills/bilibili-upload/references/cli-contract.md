# Bilibili CLI 契约

这个 skill 默认假设当前环境已经安装并可调用 `sau` 命令。

## 命令列表

### 登录

```bash
sau bilibili login --account <account>
```

- 必填参数：
  - `--account`
- 作用：
  - 自动准备 `biliup`
  - 触发 Bilibili 登录流程
- 账号说明：
  - `--account` 传的是用户自定义的 `account_name`，不是固定只能叫 `creator`
  - 一个 `account_name` 对应一个账号文件，可用于多账号隔离和并发任务
- 登录方式说明：
  - 这个命令应该由用户自己在本地真实终端里运行
  - 如果终端二维码显示不完整，可直接打开当前目录下的 `qrcode.png` 扫码
  - agent 不应该在非交互环境里硬跑这个命令

### 校验账号

```bash
sau bilibili check --account <account>
```

- 必填参数：
  - `--account`
- 预期输出：
  - `valid`
  - `invalid`

### 上传视频

```bash
sau bilibili upload-video \
  --account <account> \
  --file <video-path> \
  --title "<title>" \
  --desc "<desc>" \
  --tid <category-id> \
  [--tags tag1,tag2] \
  [--schedule "YYYY-MM-DD HH:MM"]
```

- 必填参数：
  - `--account`
  - `--file`
  - `--title`
  - `--desc`
  - `--tid`
- 可选参数：
  - `--tags`
  - `--schedule`

## 额外说明

- `--tid` 第一版必须传
- `--tags` 使用逗号分隔
- `--schedule` 走 `sau` 统一时间格式
- 程序会自动准备和更新 `biliup`

---

## 网页端新版图文 / 专栏命令

凭证独立保存在 `cookies/bilibili_<account>_web.json`（不覆盖 `biliup` 的 `bilibili_<account>.json`）。

### 网页端扫码登录

```bash
sau bilibili web-login --account <account> [--timeout 600]
```

### 校验网页端登录态

```bash
sau bilibili web-check --account <account> [--headed]
```

- 返回 `valid` / `invalid`（退出码 `0` / `1`），并自动刷新落盘 Cookie。

### 发布新版图文 / 专栏

```bash
sau bilibili upload-article \
  --account <account> \
  --title "<title>" \
  --content-file <path.md|html|txt> \
  [--theme plain|simple|warm|magazine|tech] \
  [--cover <image-path>] \
  [--topic "<topic-name>"] \
  [--original] \
  [--ai-declaration] \
  [--visibility public|private] \
  [--draft | --prepare-only] \
  [--headless | --headed] \
  [--debug] \
  [--upload-timeout 60]
```

- 标题：1–50 字（建议 ≤ 30 字）。
- 正文：支持 HTML / Markdown（配合 `--theme plain` 保留原生样式）/ TXT；文中本地图片按原位自动上传插入。
- 封面：开启「自定义封面」后自动本地上传并在「选择封面的截取位置」弹窗中确认 16:9 裁剪。
- 声明：`--original` 勾选「声明此文章为原创，未经授权禁止转载」；`--ai-declaration` 勾选「AI辅助创作声明」。

### 只读核验图文管理

```bash
sau bilibili verify --account <account> [--title "<keyword>"] [--opus-id <id>] [--limit 20] [--headed]
```

- 只读访问 `member.bilibili.com/platform/upload-manager/opus`，合并 `/x/polymer/web-dynamic/v1/opus/creationlist` 与 `/x/article/creative/article/list`，输出包含 `opus_id`、`cv_id`、`status`、`pub_time`、`url`、`cv_url` 的结构化 JSON。
