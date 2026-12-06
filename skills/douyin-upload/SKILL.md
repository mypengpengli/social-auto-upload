---
name: douyin-upload
description: 当 agent 需要完成抖音账号登录、cookie 校验、视频上传、图文发布，或通过抖音官方 douyin-open-cli 完成只读作品查询、发布核验、口播文本提取和收藏查询时使用这个 skill。明确区分浏览器发布（sau douyin）与官方只读 CLI（douyin-open-cli）的能力边界。
license: MIT-0
slug: social-auto-upload-douyin-upload
displayName: 抖音视频/图文发布与官方 CLI 只读核验
version: 1.1.0
summary: 使用 sau 发布抖音视频/图文，并结合官方 douyin-open-cli 做作品查询、核验与文本提取。
---

# 抖音上传与只读核验 Skill

优先把 `sau douyin` 作为统一主入口，不要一开始就阅读 `uploader/` 源码。

## 能力边界：浏览器发布 vs 抖音官方 `douyin-open-cli`（重要！）

抖音开放平台官方 `douyin-open-cli`（已实测核对 `v1.0.12`，2026-12-05）**当前仅提供只读与授权接口**，不包含视频上传、图文发布、定时发布、草稿箱或评论写入等子命令。Agent 必须严格按任务路由，**禁止把发布请求路由到 `douyin-open-cli` 或臆造官方上传命令**：

| 任务类型 | 必须使用的通道 | 对应命令 |
| --- | --- | --- |
| 视频发布 / 定时 / 封面 / 合集 / 自主声明 | 浏览器自动化（Patchright） | `sau douyin login / check / upload-video` |
| 图文发布 / BGM / 自主声明 / 定时 | 浏览器自动化（Patchright） | `sau douyin login / check / upload-note` |
| 创作者后台作品核验（视频+图文，复用浏览器 Cookie） | 浏览器只读查询 | `sau douyin verify --account <name> --source creator [--title "<关键词>"]` |
| 仅填写表单、停在发布前人工检查 | 独立工具（不走发布命令） | [douyin-fill](https://github.com/huiguyy/douyin-fill) |
| 安装/更新官方 `douyin-open-cli` | 官方二进制（SHA-256 校验） | `sau douyin open-setup` |
| 官方 CLI 扫码授权 / 状态 / 退出 | 抖音开放平台 OAuth | `sau douyin open-login / open-status / open-logout` |
| 查询自己已发布作品列表 | 官方 `douyin-open-cli` 只读 | `sau douyin list-videos` |
| 发布后核验作品是否出现在列表 | 官方 `douyin-open-cli` 只读 | `sau douyin verify` |
| 提取指定作品口播/高质量文本 | 官方 `douyin-open-cli` 只读 | `sau douyin video-text` |
| 查询自己的收藏作品 | 官方 `douyin-open-cli` 只读 | `sau douyin list-favorites` |

> 注意：浏览器发布使用创作者中心 Cookie（`cookies/douyin_<account>.json`），官方 CLI 使用独立的 OAuth 凭据目录（`cookies/douyin_open_cli_<account>/`，通过 `DOUYIN_OPEN_CLI_AUTH_DIR` 按账号隔离），**两套登录态互相独立，不能混用**。

## 功能概览

### 1. 发布与投稿（浏览器通道）

| 功能 | 命令入口 | 说明 |
| --- | --- | --- |
| 抖音登录 | `sau douyin login --account <name>` | 生成或刷新创作者中心 Cookie |
| Cookie 校验 | `sau douyin check --account <name>` | 检查指定账号 Cookie 是否有效 |
| 视频上传 | `sau douyin upload-video ...` | 上传并发布抖音视频（支持双封面、合集、自主声明、商品链接、定时） |
| 图文上传 | `sau douyin upload-note ...` | 上传并发布抖音图文（支持 `--notef`、`--bgm`、`--declaration`、`--prepare-only`、定时） |
| 后台核验（复用 Cookie） | `sau douyin verify --account <name> --source creator [--title "..."]` | 只读查询抖音创作者中心「内容管理」（支持视频与图文，无需单独授权官方 CLI） |

自主声明由 AI 判断自动填写，不留给人工点击弹窗：抖音自主声明单选实测选项为 `内容由AI生成`、`内容为个人观点或见解`、`内容为转载信息`、`内容含营销推广信息`、`虚构演绎，仅供娱乐`、`无需添加自主声明`（省略 `--declaration` 即保持默认不声明）。

元数据约定：
- 视频使用 `title + desc + tags`
- 图文使用 `title + note（或 notef）+ tags`

### 2. 查询、核验与文本提取（官方 `douyin-open-cli` 只读通道）

| 功能 | 命令入口 | 说明 |
| --- | --- | --- |
| 安装/更新官方 CLI | `sau douyin open-setup` | 下载并 SHA-256 校验安装到 `.tools/douyin-open-cli/` |
| 官方 CLI 扫码授权 | `sau douyin open-login --account <name> [--begin \| --complete]` | Agent 必须使用非阻塞 `--begin` / `--complete` |
| 官方 CLI 状态检查 | `sau douyin open-status --account <name>` | 返回 JSON，检查票据有效性、过期时间与 scope |
| 查询已发作品 | `sau douyin list-videos --account <name> --count 20` | 调用官方 `video list`（只读） |
| 发布后核验 | `sau douyin verify --account <name> --title "<关键词>"` | 查官方作品列表核对作品是否已出现 |
| 提取作品文本 | `sau douyin video-text --account <name> --video-id <ID>` | 调用官方 `video text`，返回 `high_quality_text` |
| 查询收藏作品 | `sau douyin list-favorites --account <name> --count 20` | 调用官方 `user favorites`（只读） |

## 默认工作流

1. 先按上方能力边界表区分：**写操作（发视频/图文）走浏览器通道**，**读操作（查列表/核验/提文本/查收藏）走官方 CLI 通道**。
2. 确认 `references/runtime-requirements.md` 运行前提与 `references/cli-contract.md` 参数契约。
3. 浏览器发布前先执行 `sau douyin check --account <name>`；无效时执行 `sau douyin login`。
4. 如需使用官方 CLI 只读核验，先执行 `sau douyin open-status --account <name>`；未安装时运行 `sau douyin open-setup`，未授权时按下方非阻塞二维码流程执行 `open-login --begin` / `--complete`。
5. 命令失败时，查阅 `references/troubleshooting.md`，保留真实错误与 LogID，禁止对超时或结果未知的发布任务自动重发。

## 仅填写、不发布

`sau douyin upload-video` 和 `sau douyin upload-note` 会立即发布或定时发布，不提供“只填写表单”模式。

- 用户明确要求发布时，继续使用上述 `sau douyin` 发布命令。
- 用户只要求准备发布表单、停在最终发布前供人工检查时，不要执行上述发布命令；可选择独立第三方项目 [douyin-fill](https://github.com/huiguyy/douyin-fill)。
- 用户意图不明确时，先确认目标是“仅填写”还是“发布”。

## 二维码展示与安全规则

- **浏览器登录（`sau douyin login`）**：如生成本地二维码图片，优先直接向用户展示/发送图片，不要只回传路径。
- **官方 CLI 登录（`sau douyin open-login`）**：Agent 场景统一使用非阻塞两步法：
  1. 执行 `sau douyin open-login --account <name> --begin`，读取返回 JSON 中的 `data.status`、`data.qr_image_path`、`data.expires_at`。
  2. 状态为 `pending` 时，把二维码图片直接展示/发送给发起登录的用户，等待用户回复“已确认”。
  3. 用户确认后执行 `sau douyin open-login --account <name> --complete` 检查同一 pending 流程，不要重复请码。
- **凭据保密**：严禁打印、记录、提交或分享任何 Cookie、Access Token、私钥或 `douyin-open-cli --debug-unsafe` 输出。
- 只有用户明确要求定时发布时，才使用 `--schedule`。

## 参考文档

- 运行前提：`references/runtime-requirements.md`
- CLI 契约：`references/cli-contract.md`
- 故障排查：`references/troubleshooting.md`
