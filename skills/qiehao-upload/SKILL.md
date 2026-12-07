---
name: qiehao-upload
description: 使用 social-auto-upload 的 `sau qiehao` 登录企鹅号（腾讯内容开放平台 om.qq.com）、检查账号、发布图文文章（HTML/Markdown/TXT、段间插图、单图封面、分类、标签、内容自主声明、草稿）并只读核验后台内容管理。Use when 用户要向企鹅号发布图文文章或核验企鹅号登录态与已发布作品。
license: MIT-0
slug: social-auto-upload-qiehao-upload
displayName: 企鹅号图文文章发布
version: 1.0.0
summary: 登录腾讯内容开放平台（企鹅号）并发布图文文章，支持封面、正文插图、分类、标签、10 项自主声明、草稿及只读后台 verify 核验。
---

# 企鹅号图文文章发布

调用仓库现有 `sau qiehao` CLI，不另写网页上传流程。账号名是本地会话别名；发布前可查看 `sau qiehao upload-article --help` 或 `sau qiehao verify --help`。

## 功能概览

| 功能 | 命令入口 | 说明 |
| --- | --- | --- |
| 登录 | `sau qiehao login --account <name> [--headed]` | 在可见浏览器中通过微信/QQ/手机号登录企鹅号（`om.qq.com`）并保存本地会话 |
| 账号校验 | `sau qiehao check --account <name>` | 检查本地 cookie 是否有效 |
| 图文发布 | `sau qiehao upload-article ...` | 支持 HTML/Markdown/TXT 原稿、段间插图、单图封面、分类、标签（最多 9 个、每个 ≤ 8 字）、10 项内容自主声明、`--draft`、`--prepare-only` |
| 后台核验 | `sau qiehao verify --account <name> [--title "<关键词>"]` | 只读核验「内容管理」`/marticle/article/list` 确认 `article_id` 与状态 |

## 图文文章发布示例

标题支持 **5–64 字**；Markdown 原稿首次使用需确认已执行 `sau article setup`。正文开头不要重复写 `# H1` 标题。

```bash
# 1. 校验登录态（纯无头）
sau qiehao check --account main

# 2. 发布图文文章（纯无头，AI 自主填写分类、标签与内容自主声明）
sau qiehao upload-article \
  --account main \
  --title "昨日AI圈11大新动态：阿里开源低价新模型，英伟达视频显存降近8倍" \
  --content-file "article.md" \
  --theme plain \
  --cover "cover_16x9.png" \
  --category 科技 \
  --tags "AI日报,开源大模型,科技资讯,人工智能" \
  --declaration ai-assist \
  --headless

# 仅存草稿（点击「存草稿」）
sau qiehao upload-article --account main --title "..." --content-file "article.md" --cover "cover.png" --draft --headless

# 仅填表检查不发布
sau qiehao upload-article --account main --title "..." --content-file "article.md" --cover "cover.png" --prepare-only --debug --headless

# 3. 后台只读核验（纯无头）
sau qiehao verify --account main --title "昨日AI圈11大新动态" --type article
```

### 关键参数与 AI 自主判断原则

- `--cover` / `--no-cover`：指定单图封面或留空；均未传时若正文含本地图片则自动回退使用正文首图。
- `--category`：企鹅号内容分类（如 `科技`、`互联网`、`数码`、`科学` 等）。
- `--tags`：逗号分隔标签，最多 9 个，**每个标签严格 ≤ 8 字**（发前校验）。
- `--declaration`：内容自主声明（10 项官方单选），由 AI 依据稿件属性自主填写：
  - `none`（无需标注）
  - `ai`（该文章由AI生成）
  - `ai-assist`（该文章由AI辅助创作，推荐用于每日 AI 资讯整理稿）
  - `personal`（个人观点，仅供参考）
  - `fiction`（虚构演绎，仅供娱乐）
  - `repost`（内容为转载）
  - `ad`（内容包含营销广告信息）
  - `medical`（健康医疗分享，仅供参考）
  - `danger`（危险行为，请勿模仿）
  - `verifiable`（事件时间地点可考证）
- `--draft`：点击「存草稿」并等待接口保存成功；`--prepare-only`：仅填表检查不发布不存草稿。

## 安全与核验规则

- 出现短信验证/滑块/扫码验证拦截时，程序立即中止并提示人工处理，绝不绕过。
- 发布超时或状态不明时，必须先运行 `sau qiehao verify --account <name>` 核实内容管理，**严禁盲目重发**。
