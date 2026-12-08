---
name: xiaohongshu-upload
description: 当 agent 需要通过已安装的 `sau` CLI 完成小红书登录、cookie 校验、视频上传或图文发布时使用这个 skill。该 skill 适用于已经安装 `social-auto-upload` 且可调用 `sau` 命令的环境。优先使用这个 skill 进行稳定的命令式小红书工作流，而不是一开始就阅读 uploader 源码。
license: MIT-0
slug: social-auto-upload-xiaohongshu-upload
displayName: 小红书视频与图文发布
version: 1.0.0
summary: 使用 sau 登录小红书并发布视频或图文。
---

# 小红书上传 Skill

优先把 `sau` 作为主接口。

不要假设当前环境一定能读取仓库源码。
不要一开始就去读 `uploader/`。
只有在命令不可用或 CLI 执行失败时，才回退到故障排查说明。

## 功能概览

| 功能 | 命令入口 | 说明 |
| --- | --- | --- |
| 小红书登录 | `sau xiaohongshu login --account <name>` | 生成或刷新指定账号的 cookie（支持 `--headed` / `--headless`） |
| cookie 校验 | `sau xiaohongshu check --account <name>` | 检查指定账号 cookie 是否有效 |
| 视频上传 | `sau xiaohongshu upload-video ...` | 上传并发布/存草稿小红书视频（支持 `--original`、`--declaration`、`--draft`、`--prepare-only`） |
| 图文上传 | `sau xiaohongshu upload-note ...` | 上传并发布/存草稿小红书多图图文（支持 `--notef`、`--original`、`--declaration`、`--draft`、`--prepare-only`） |
| 打开草稿箱 | `sau xiaohongshu open-draft --account <name>` | 用同一持久化 Chrome 配置目录打开桌面浏览器并自动展开「草稿箱(N)」，供本人手动点发布 |
| 后台核验 | `sau xiaohongshu verify --account <name> [--title "<关键词>"]` | 只读查询「笔记管理」，核验作品是否进入已发布/审核中列表 |

> **风控与草稿箱持久化提示（2026 实测）**：
> - 小红书对云端脚本直接点击「发布」风控极严，主号强烈建议默认加 `--draft`（自动填完图片、正文、标签与声明后点击「暂存离开」存入草稿箱，由本人手动点发布）。
> - **极其重要**：小红书网页版创作者中心的「草稿箱」**只存在浏览器本地 `IndexedDB`（`draft-database-v1`），不同步到手机 App 也不与其他 Chrome 配置互通**。因此 `--draft` 会自动把草稿持久化写入 `cookies/xiaohongshu_<account>_profile` 并刷新校验 `草稿箱(≥1)`；本人需要发布时请运行 `DISPLAY=:10.0 sau xiaohongshu open-draft --account <name>` 打开该持久化窗口直接点发布，切勿在普通浏览器或手机 App 里找网页版草稿。

元数据与 AI 自主填表约定：

- 视频使用 `title + desc + tags`
- 图文使用 `title + note（或 --notef 文件）+ tags`（标题 ≤ 20 字，标签 ≤ 10 个）
- **声明选项由 AI 自主判断填写，不留给用户手动点击**：
  - 原创总结/原创图文卡片：传 `--original`（程序自动打开「原创声明」开关、勾选《原创声明须知》并点击「声明原创」）。
  - 内容类型声明（`--declaration`）：按内容性质自主选择 `none`（默认不填）、`ai`（笔记含AI合成内容）、`fiction`（虚构演绎）、`ad`（营销广告）、`self-shot`（自主拍摄）、`repost`（来源转载，需同时传 `--repost-source "<媒体名>"`）；`--original` 与 `--declaration repost` 互斥。
  - 若某账号首次发布不确定是否要开原创/定时，先询问用户一次并沿用约定；超时或状态不明时必须先运行 `sau xiaohongshu verify` 核验后台，**严禁盲目重发**。

## 默认工作流

1. 先确认 `references/runtime-requirements.md` 里的运行前提。
2. 再确认 `references/cli-contract.md` 里的命令契约。
3. 执行匹配的 `sau xiaohongshu ...` 命令。
4. 如果命令失败，再看 `references/troubleshooting.md`。

## 支持动作

- 使用 `sau xiaohongshu login --account <name>` 登录小红书
- 使用 `sau xiaohongshu check --account <name>` 校验 cookie 是否有效
- 使用 `sau xiaohongshu upload-video ...` 上传小红书视频
- 使用 `sau xiaohongshu upload-note ...` 上传小红书图文

## 命令选择建议

- 当用户需要新的 cookie，或现有 cookie 已失效时，使用 `login`
- 当用户只需要确认 cookie 状态时，使用 `check`
- 当用户要发布视频时，使用 `upload-video`
- 当用户要发布图文时，使用 `upload-note`

## 执行前检查

- 先确认当前 shell 里是否可以调用 `sau`
- 如果 `sau` 不可用，按 `references/runtime-requirements.md` 里的回退方式处理
- 当用户明确指定无头或有头模式时，显式传 `--headless` 或 `--headed`
- 只有用户明确要求定时发布时，才使用 `--schedule`
- 如果登录流程生成了本地二维码图片，不要只把图片路径告诉用户
- 二维码图片本身就是给用户扫码的，优先直接把本地图片展示/发送给用户

## 参考文档

- 运行前提：`references/runtime-requirements.md`
- CLI 契约：`references/cli-contract.md`
- 故障排查：`references/troubleshooting.md`
