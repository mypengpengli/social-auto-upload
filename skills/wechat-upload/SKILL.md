---
name: wechat-upload
description: 使用 social-auto-upload 的 sau CLI 登录微信公众平台、发布图文文章，支持摘要、作者、独立封面、创作来源声明与群发通知；发表最后一步的管理员扫码验证由账号管理员本人完成。
license: MIT-0
slug: social-auto-upload-wechat-upload
displayName: 微信公众号图文发布
version: 1.0.0
summary: 使用 sau 登录微信公众号并发布图文文章。
---

# 微信公众号图文

使用仓库的 `sau wechat` 命令，不另写网页上传逻辑。

## 功能概览

| 功能 | 命令入口 | 说明 |
| --- | --- | --- |
| 登录 | `sau wechat login --account <name>` | 可见 Chrome 中管理员微信扫码登录，保存本地会话 |
| 账号检查 | `sau wechat check --account <name>` | 检查登录态与公众号昵称绑定 |
| 图文文章发布 | `sau wechat upload-article ...` | HTML/Markdown/TXT 长文，正文图片保留原稿位置 |
| 贴图（小绿书）发布 | `sau wechat upload-note ...` | 1–20 张多图短图文（`createType=8`），20 字标题 + 1000 字描述/话题，默认开启平台推荐 |

微信公众号后台 token 是会话级参数、每次登录都变化；发布时程序会从当前会话重新读取 token，不复用旧值。`--account` 是本地会话别名，无须与公众号昵称相同。

## 登录

```powershell
sau wechat login --account creator
sau wechat check --account creator
```

在打开的 Chrome 窗口中用**管理员微信扫码**登录；扫码和确认都在网页完成，账号密码不要告诉 Agent。会话保存在本地，不提交到仓库。登录态失效时重新执行 `login`。

## 图文发布

标题最多 64 字，摘要最多 120 字，作者最多 8 字。正文使用 UTF-8 HTML、Markdown 或 TXT；Markdown 首次使用先执行 `sau article setup`。图片写在原稿对应段落中，相对路径从原稿目录解析：

```markdown
第一段正文。

![配图](images/1.png)

第二段正文。
```

```powershell
sau wechat upload-article --account creator --title "文章标题" --content-file "文章.md" --digest "一句话摘要" --author "作者名" --cover "封面.png" --originality original --creation-source none --origin-url "https://example.com/" --no-broadcast
```

- `--digest`：摘要，省略则由公众号用正文开头生成。
- `--author`：署名，最多 8 字。
- `--cover`：独立封面图片；省略则用公众号默认封面策略（新图文公开发表通常要求至少有一张封面图，建议提供）。
- `--originality`：`none`（默认，不声明）或 `original`（自动打开「原创」弹窗勾选文字原创、同意协议并确定）。
- `--creation-source`：自动填写「创作来源」声明，避免点击发表后弹窗打断流程。可选值：`none`（默认，`无需声明`）、`ai`（`内容由AI生成`）、`media`（`素材来源官方媒体/网络新闻`）、`fiction`（`内容剧情演绎，仅供娱乐`）、`personal`（`个人观点，仅供参考`）、`medical`（`健康医疗分享，仅供参考`）、`investment`（`投资观点，仅供参考`）。
- `--origin-url`：可选「原文链接」（`http://` 或 `https://` 开头），自动写入底部「阅读原文」地址。
- `--no-broadcast`：发表但不群发通知（自动将发表弹窗中默认开启的「群发通知」开关关闭并复核）；不传则开启群发。群发会向全部粉丝推送，请确认后再发。
- `--prepare-only`：填写并核对（含封面与声明设置）后结束，不点击发表；会在编辑器留下远端草稿。

### AI 自主填写与判断原则

由 Agent 执行发布时，**所有可由程序自动填写的表单与声明弹窗都应由 AI 自主判断并通过参数一次填完**，不要把「原创」「创作来源」「原文链接」「群发开关」留给人类手动点击：

1. **创作来源自主判断**：根据文章实际生产方式自动选择 `--creation-source`（例如 AI 生成/改写选 `ai`，整理新闻素材选 `media`，个人专栏评论选 `personal`，理财/股票观点选 `investment`，普通原创教程无特殊声明需求选 `none`）。
2. **原创声明自主判断**：若明确属于账号主自有内容或已获授权的原创综述，传入 `--originality original`；若存在第三方搬运/版权归属不明确的情况，先向用户确认再填，切勿盲目虚报原创。
3. **仅在真正不确定或平台强制人工校验时打扰用户**：业务策略（如是否开启全员群发通知、未知来源归属）不确定时先简短询问用户一次；微信官方强制的最终「管理员微信扫码验证」则由程序停在二维码处提示管理员扫码。

提交前核对标题、正文首段、摘要和账号绑定。编辑器恢复出非空草稿时不会自动清理，请先到后台处理。

## 发表与管理验证

发表后会依次遇到创作来源声明、发表方式、群发确认弹窗，程序按参数逐项处理，每步只点一次。微信公众号在公开发表时会要求**管理员微信扫码验证身份**，这一步只能由账号管理员本人完成：程序检测到验证二维码后暂停并提示，等待你在浏览器中扫码。超时或验证未完成时，结果文件的状态为 `awaiting_admin_qr` 或 `submission_unknown`，此时**不要重发**，先到后台「已发表 / 发表记录」按标题和时间核实。

结果文件写在账号目录的 `wechat_results/`，含标题、账号、图片清单、正文校验摘要（manifest）和阶段状态。`prepared` 不表示发表成功；只有到后台核实到公开文章才算完成。响应未知时程序禁止自动重试，避免重复群发。

## 贴图（小绿书 / `createType=8`）发布

与小红书 3:4 卡片完全同规格：支持 **1–20 张图片**（第 1 张自动作封面）、标题 **1–20 字**、正文 + 话题 **≤ 1000 字**，编辑器默认开启「平台推荐」获取看一看/推荐流曝光，发表流程同样支持 `--creation-source`、`--no-broadcast` 与末步管理员扫码：

```bash
sau wechat upload-note \
  --account main \
  --images 01_cover.png 02_top1.png 03_top2.png 04_top3.png 05_quick_roundup.png \
  --title "AI改图8遍不毁脸！这3个新工具真香" \
  --notef note.txt \
  --tags AI工具,人工智能,打工人效率,AI修图,开源AI,科技资讯 \
  --creation-source none \
  --no-broadcast \
  --qr-timeout 600
```

> **实机注意**：微信公众号贴图编辑器会自动把正文中连续出现的「图一 / 图二」识别为快捷图片引用标记，写文案时请用「末图 / 最后一张 / 第 1 张」避开「图一」二字连写。

## 示例脚本

以下文件提供登录、检查、预填与发布模板；移除 `--prepare-only` 会进入真实发表流程。

- [PowerShell](scripts/examples/wechat_commands.ps1)
- [Bash](scripts/examples/wechat_commands.sh)
- [Python subprocess](scripts/examples/wechat_cli_template.py)
