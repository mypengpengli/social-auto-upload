---
name: toutiao-upload
description: 使用 social-auto-upload 的 `sau toutiao` 登录今日头条创作者平台（mp.toutiao.com）、检查账号、发布图文文章（HTML/Markdown/TXT、段间插图、封面、多选作品声明、草稿）并只读核验后台作品管理。Use when 用户要向今日头条发布图文文章或核验头条号登录态与已发布作品。
license: MIT-0
slug: social-auto-upload-toutiao-upload
displayName: 今日头条图文文章发布
version: 1.0.0
summary: 登录今日头条并发布图文文章，支持封面、正文插图、作品声明、微头条同步、草稿及只读后台 verify 核验。
---

# 今日头条图文文章发布

调用仓库现有 `sau toutiao` CLI，不另写网页上传流程。账号名是本地会话别名；发布前可查看 `sau toutiao upload-article --help` 或 `sau toutiao verify --help`。

## 功能概览

| 功能 | 命令入口 | 说明 |
| --- | --- | --- |
| 登录 | `sau toutiao login --account <name> [--headed]` | 在可见浏览器中通过今日头条 App 扫码/手机验证码/抖音登录并保存本地会话 |
| 账号校验 | `sau toutiao check --account <name>` | 检查本地 cookie 是否有效 |
| 图文文章发布 | `sau toutiao upload-article ...` | 支持 HTML/Markdown/TXT 长文、段间插图、单图/无封面、`--declarations`、`--draft`、`--prepare-only` |
| 微头条多图发布 | `sau toutiao upload-note ...` | 1–18 张图片 + 最多 2000 字短文案 + `#话题#` + `--declarations`（自动清理旧草稿残留图片） |
| 后台核验 | `sau toutiao verify --account <name> [--type all\|article\|weitoutiao]` | 只读拦截「作品管理 / 草稿箱」接口确认作品 ID 与审核状态 |

## 图文文章发布示例

标题支持 **2–30 字**（超 30 字会被校验拦截）；Markdown 原稿首次使用需确认已执行 `sau article setup`。正文开头不要重复写 `# H1` 标题。

```bash
# 1. 校验登录态（支持无头）
sau toutiao check --account main

# 2. 发布图文文章（默认有头 --headed，Linux 桌面需设 DISPLAY；标题 <= 30 字，AI 自主勾选作品声明，默认不误勾「头条首发」）
DISPLAY=:10.0 XAUTHORITY=/home/agentdesk/.Xauthority sau toutiao upload-article \
  --account main \
  --title "昨日AI圈11大动态：阿里开源低价模型，英伟达显存降近8倍" \
  --content-file "article.md" \
  --theme plain \
  --cover "cover_16x9.png" \
  --declarations ai

# 仅等待自动草稿保存（不发布）
DISPLAY=:10.0 XAUTHORITY=/home/agentdesk/.Xauthority sau toutiao upload-article --account main --title "..." --content-file "article.md" --cover "cover.png" --draft

# 3. 后台只读核验（支持无头）
sau toutiao verify --account main --title "昨日AI圈11大动态" --type article
```

> **实机注意**：
> - 头条号 `/mp/agw/article/publish` 在无头浏览器模式下会返回 `code=7050（保存失败）`，因此 `upload-article` 已默认使用有头模式（`--headed`）；`check` 与 `verify` 仍可纯无头运行。
> - 多平台批量发文时，头条 `upload-article` 建议避开与多个无头 Chrome 高负载同时抢占资源（也勿与微信公众号同时开有头窗口抢桌面焦点），错峰单跑可避免正文插图超时。
> - `sau toutiao verify` 已统一访问「全部作品」接口再按 `--type` 过滤（`article`/`video`/`all` 均约 11 秒稳定返回，不再受 `/manage/content/article` 子页接口延迟影响）。
> - Markdown 推荐使用 `--theme plain`，能保留头条原生红斜杠大标题排版。

### 关键参数与 AI 自主判断原则

- `--cover` / `--no-cover`：指定单图封面或选择「无封面」；两者均未传时若正文含本地图片则自动回退使用正文首图，纯文本无图则自动选「无封面」。
- `--declarations`：逗号分隔的「作品声明」多选键值，由 AI 依据内容来源自主判断填写：
  - `network`（取材网络）、`in-site`（引用站内）、`personal`（个人观点，仅供参考）、`ai`（引用AI）、`fiction`（虚构演绎，故事经历）、`investment`（投资观点，仅供参考）、`medical`（健康医疗分享，仅供参考）。
- `--first-publish`：勾选「声明首发 → 头条首发」（72 小时内仅在头条发布方可享受激励）；**多平台分发时默认关闭，严禁误勾**。
- `--no-weitoutiao`：关闭默认勾选的「同时发布微头条」；`--no-ads`：切换为「不投放广告」。
- `--draft`：填表后等待头条号自动草稿落盘即退出；`--prepare-only`：仅填表检查不发布。

## 安全与核验规则

- 出现短信验证/安全验证拦截时，程序立即中止并提示人工处理，绝不绕过。
- 发布超时或状态不明时，必须先运行 `sau toutiao verify --account <name>` 核实「作品管理」，**严禁盲目重发**。

## 微头条多图短图文发布示例（推荐复用 3:4 浅底大字报）

微头条无独立标题框，传入 `--title` 时会自动作为首行钩子句并空行衔接正文，`--tags` 自动转为 `#话题#` 附在文末；支持 **1–18 张图片**（上传前自动清空上次自动草稿可能残留的旧图，并在上传后强校验「共 N 张」防叠图）：

```bash
DISPLAY=:10.0 XAUTHORITY=/home/agentdesk/.Xauthority sau toutiao upload-note \
  --account main \
  --images 01_cover.png 02_top1.png 03_top2.png 04_top3.png 05_quick_roundup.png \
  --title "AI改图8遍不毁脸！这3个新工具真香" \
  --notef note.txt \
  --tags AI工具,人工智能,打工人效率,科技资讯 \
  --declarations ai

# 只读核验微头条作品管理状态（支持无头）
sau toutiao verify --account main --type weitoutiao --title "AI改图8遍不毁脸"
```
