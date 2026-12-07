---
name: baijiahao-upload
description: 使用 social-auto-upload 的 `sau baijiahao` 登录百家号、检查账号、发布视频或图文文章（HTML/Markdown/TXT），并只读核验后台作品管理。Use when 用户要向百家号发布视频、发布图文文章或核验百家号登录态与已发布作品。
license: MIT-0
slug: social-auto-upload-baijiahao-upload
displayName: 百家号视频与图文文章发布
version: 2.0.0
summary: 登录百家号并发布视频或图文文章（支持封面、正文插图、AI 声明与草稿），支持只读后台 verify 核验。
---

# 百家号视频与图文发布

调用仓库现有 `sau baijiahao` CLI，不另写上传流程。账号名是本地会话别名；发布前可查看 `sau baijiahao upload-article --help`、`sau baijiahao upload-video --help` 或 `sau baijiahao verify --help`。

## 功能概览

| 功能 | 命令入口 | 说明 |
| --- | --- | --- |
| 登录 | `sau baijiahao login --account <name> [--headed]` | 百度 App 扫码登录并保存本地会话 |
| 账号校验 | `sau baijiahao check --account <name>` | 检查本地 cookie 是否有效 |
| 图文发布 | `sau baijiahao upload-article ...` | 支持 HTML/Markdown/TXT 原稿、段间插图、封面、`--ai-declaration`、`--draft`、`--prepare-only` |
| 视频发布 | `sau baijiahao upload-video ...` | 发布视频，支持 `--thumbnail` 封面与 `--collection` 合集 |
| 后台核验 | `sau baijiahao verify --account <name> [--title "<关键词>"]` | 只读查询百家号「作品管理」，确认文章/视频/草稿 ID 与审核状态 |

## 图文文章发布示例

标题支持 **2–64 字**；「设置封面」为必填项（未显式传 `--cover` 时自动回退使用正文首张本地图片，推荐 4:3 或 16:9 居中构图，避免 4:3 缩略图裁字）。Markdown 原稿首次使用需确认已执行 `sau article setup`。

```bash
# 1. 校验登录态
sau baijiahao check --account main

# 2. 发布图文文章（AI 自主勾选「采用AI生成内容」，自动上传正文图与封面）
sau baijiahao upload-article \
  --account main \
  --title "昨日AI圈11大新动态：阿里开源低价新模型，英伟达视频显存降近8倍" \
  --content-file "article.md" \
  --theme simple \
  --cover "cover_4x3.png" \
  --ai-declaration

# 仅存草稿（不公开发布）
sau baijiahao upload-article --account main --title "..." --content-file "article.md" --cover "cover.png" --draft

# 3. 后台只读核验
sau baijiahao verify --account main --title "昨日AI圈11大新动态" --type news
```

- `--theme`：仅对 `.md` 生效，可选 `plain / default / grace / simple / modern`。
- `--ai-declaration`：勾选「创作声明 → 采用AI生成内容」（由 AI 依据稿件属性自主判断是否开启）。
- `--no-auto-video` / `--no-auto-podcast`：关闭默认勾选的「智能创作 → 自动生成视频 / 自动生成播客」。
- `--draft`：点击「存草稿」保存到百家号草稿箱；`--prepare-only`：仅预填不保存不发布（两者互斥）。

## 视频发布示例

```bash
sau baijiahao upload-video --account main --file videos/demo.mp4 --title "标题" --desc "简介" --tags 百家号,测试 --thumbnail cover.png
```

## 安全与核验规则

- 出现「百度安全验证」滑块或扫码风控时，程序会立即中止并提示人工处理，绝不绕过。
- 发布超时或状态不明时，必须先运行 `sau baijiahao verify --account <name>` 核实「作品管理」列表，**严禁盲目重发**。
