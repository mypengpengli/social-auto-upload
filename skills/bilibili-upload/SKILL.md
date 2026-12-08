---
name: bilibili-upload
description: 当 agent 需要通过已安装的 `sau` CLI 完成 Bilibili 视频上传（自动准备 `biliup`）或新版图文/专栏发布与只读核验（`web-login` / `web-check` / `upload-article` / `verify`）时使用这个 skill。
license: MIT-0
slug: social-auto-upload-bilibili-upload
displayName: Bilibili 视频与图文专栏发布
version: 1.1.0
summary: 登录哔哩哔哩发布视频（biliup）或新版图文/专栏（浏览器会话），并支持图文管理只读核验。
---

# Bilibili 上传 Skill

优先把 `sau` 作为主接口。

Bilibili 支持两套互不干扰的发布链路：
1. **视频链路（`biliup`）**：`login` / `check` / `upload-video`，凭证存放在 `cookies/bilibili_<account>.json`，程序自动准备和更新 `biliup`，不要求用户手动安装。
2. **新版图文/专栏链路（网页创作中心）**：`web-login` / `web-check` / `upload-article` / `verify`，凭证存放在 `cookies/bilibili_<account>_web.json`（与视频凭证物理隔离，互不覆盖）。

## 功能概览

| 功能 | 命令入口 | 说明 |
| --- | --- | --- |
| 视频登录（biliup） | `sau bilibili login --account <name>` | 需要用户自己在本地真实终端里执行，用于视频投稿登录 |
| 视频校验 | `sau bilibili check --account <name>` | 检查 `biliup` 视频登录态是否有效 |
| 视频上传 | `sau bilibili upload-video ...` | 上传一条 Bilibili 视频 |
| 网页图文登录 | `sau bilibili web-login --account <name>` | 打开有头浏览器访问 `passport.bilibili.com` 扫码登录并绑定 UP主昵称/mid |
| 网页图文校验 | `sau bilibili web-check --account <name>` | 无头校验网页端 Cookie 与 `/x/web-interface/nav` 登录态 |
| 新版图文/专栏发布 | `sau bilibili upload-article ...` | 适配 2026 新版 `read-editor` iframe：HTML/Markdown/TXT、段间插图、16:9 自定义封面裁剪、原创/AI 声明、可见范围、话题、草稿与预填检查 |
| 图文管理只读核验 | `sau bilibili verify --account <name>` | 只读访问创作中心「图文管理」并合并 `opus/creationlist` 与 `article/list`，输出 `opus_id`、`cv_id`、状态与链接 |

## 默认工作流

1. 先确认 `references/runtime-requirements.md`
2. 再确认 `references/cli-contract.md`
3. 执行匹配的 `sau bilibili ...` 命令：
   - 发视频：`check` → `upload-video`
   - 发图文/专栏：`web-check` →（可选 `--prepare-only`）→ `upload-article` → `verify`
4. 若发布遇到超时、网络抖动或未收到明确成功回执，**严禁盲目重发**，务必先执行 `sau bilibili verify --account <name> --title "..."` 确认后台是否已提交。
5. 如果命令失败，再看 `references/troubleshooting.md`

## 图文/专栏常用命令

```bash
# 1. 首次扫码登录网页端（Linux 远程桌面可加 DISPLAY=:10.0）
DISPLAY=:10.0 sau bilibili web-login --account main --timeout 600

# 2. 纯无头检查网页登录态
sau bilibili web-check --account main

# 3. 纯无头发布新版图文/专栏（Markdown + 正文插图 + 16:9 自定义封面 + AI 辅助创作声明）
sau bilibili upload-article \
  --account main \
  --title "昨日AI圈11大动态：阿里开源低价模型，英伟达显存降近8倍" \
  --content-file 2026-12-05_feed_昨日AI相关新内容.md \
  --theme plain \
  --cover 2026-12-05_feed_cover.png \
  --ai-declaration \
  --headless

# 4. 纯无头只读核验已发布图文/专栏
sau bilibili verify --account main --title "昨日AI圈11大动态"
```

## 执行前检查

- 优先确认当前环境能运行 `sau`（不在 PATH 中时用仓库 `.venv/bin/sau` 或 `sau_cli.py`）
- 视频链路不要要求用户手动下载 `biliup`，也不要在非交互环境里硬跑 `sau bilibili login`
- 图文标题限制 1–50 字（建议 ≤ 30 字展示完整），自定义封面推荐 16:9（≥ 600×336px，如 `1280×720`）
- 如需先核对编辑器渲染效果但不发布，使用 `--prepare-only --debug`；如需存为草稿箱，使用 `--draft`
- 已内置勾选声明后 1.5s 防抖、「你的专栏已提交成功」弹窗识别（直出 `cv_id`，约 35s 完成）与双接口合并 `verify` 去重

## 参考文档

- 运行前提：`references/runtime-requirements.md`
- CLI 契约：`references/cli-contract.md`
- 故障排查：`references/troubleshooting.md`
