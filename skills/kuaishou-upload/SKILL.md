---
name: kuaishou-upload
description: 当 agent 需要通过已安装的 `sau` CLI 完成快手登录、cookie 校验、视频上传或图文发布时使用这个 skill。该 skill 适用于已经安装 `social-auto-upload` 且可调用 `sau` 命令的环境。优先使用这个 skill 进行稳定的命令式快手工作流，而不是一开始就阅读 uploader 源码。
license: MIT-0
slug: social-auto-upload-kuaishou-upload
displayName: 快手视频与图文发布
version: 1.0.0
summary: 使用 sau 登录快手并发布视频或图文。
---

# 快手上传 Skill

优先把 `sau` 作为主接口。

不要假设当前环境一定能读取仓库源码。
不要一开始就去读 `uploader/`。
只有在命令不可用或 CLI 执行失败时，才回退到故障排查说明。

## 功能概览

| 功能 | 命令入口 | 说明 |
| --- | --- | --- |
| 快手登录 | `sau kuaishou login --account <name>` | 生成或刷新指定账号的 cookie（支持最长 10 分钟等待与自动刷新二维码） |
| cookie 校验 | `sau kuaishou check --account <name>` | 检查指定账号 cookie 是否有效 |
| 视频上传 | `sau kuaishou upload-video ...` | 上传并发布快手视频 |
| 图文上传 | `sau kuaishou upload-note ...` | 上传并发布快手图文（1–31 张图、3:4 推荐、`--notef`、500 字上限校验、`--declaration`、`--visibility`、`--prepare-only`） |
| 后台核验 | `sau kuaishou verify --account <name>` | 只读核验快手创作者平台「作品管理」中的已发布/审核中作品与 `photo_id` |

元数据约定：

- 视频使用 `title + desc + tags`
- 图文在 2026 快手发布页只有单一「作品描述」框（上限 500 字，含换行与最多 3 个 `#话题`），使用 `--note` 或 `--notef`（`--title` 可选，仅在未传 `--note`/`--notef` 时兜底作为正文）

## 默认工作流

1. 先确认 `references/runtime-requirements.md` 里的运行前提。
2. 再确认 `references/cli-contract.md` 里的命令契约。
3. 执行匹配的 `sau kuaishou ...` 命令。
4. 如果命令失败，再看 `references/troubleshooting.md`。

## 支持动作

- 使用 `sau kuaishou login --account <name>` 登录快手
- 使用 `sau kuaishou check --account <name>` 校验 cookie 是否有效
- 使用 `sau kuaishou upload-video ...` 上传快手视频
- 使用 `sau kuaishou upload-note ...` 上传快手图文（支持 `--notef`、`--declaration`、`--visibility`、`--prepare-only`）
- 使用 `sau kuaishou verify --account <name> [--title ...] [--photo-id ...]` 只读核验后台作品状态

## 命令选择建议

- 当用户需要新的 cookie，或现有 cookie 已失效时，使用 `login`
- 当用户只需要确认 cookie 状态时，使用 `check`
- 当用户要发布视频时，使用 `upload-video`
- 当用户要发布图文或预填检查时，使用 `upload-note`（预检加 `--prepare-only`）
- 当用户要核实发布结果或超时排查时，先执行 `verify`，严禁盲目重发

## 仅填写、不发布

- 图文支持原生 `--prepare-only`：会完成图片上传、`N/31` 就绪等待、描述与话题填入、作者声明与查看权限勾选，但在点击「发布」前停止（搭配 `--debug` 可在当前目录 `ks_debug/` 留存核对截图）。
- `sau kuaishou upload-video` 目前仍为立即/定时发布；如仅需预填检查视频表单且不点发布，请先向用户说明确认。
- 仅填写完成后只能报告“已填写，待人工确认”，不能报告“已发布”。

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
