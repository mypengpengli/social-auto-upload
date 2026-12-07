---
name: ai-daily-roundup
description: 从 jiazhuangai.com 拉取昨日（北京时间）全部 AI 中文文章，按目标平台独立提示词（微信公众号、小红书图文、抖音图文、快手图文、百家号、今日头条、大鱼号、企鹅号、B站图文专栏）生成「昨日 AI 相关新内容」成稿与适配封面/卡片图，并衔接 sau CLI 发布。适用于日更定时任务、跨机器迁移或移交给其他 Agent 接手执行。
license: MIT-0
slug: social-auto-upload-ai-daily-roundup
displayName: AI 日报多平台写作与分发
version: 1.0.0
summary: 一份素材源 + 多平台差异化写作模板，从 jiazhuangai.com 抓取昨日 AI 资讯并生成各平台成稿与配图。
---

# AI 日报多平台写作与分发（`ai-daily-roundup`）

本 Skill 用于把 `https://jiazhuangai.com/` 每日更新的中文 AI 深度文章，自动汇总改写为**适配不同内容平台调性与格式规范**的「昨日 AI 相关新内容」系列稿件，并生成对应比例的封面/信息卡图片，随后交由本仓库的 `sau` CLI 完成发布。

设计原则：**1 次素材抓取 + 统一反幻觉事实层 + 分平台独立改写模板**。不要把同一篇公众号长文原封不动复制去小红书、头条或雪球。

## 目录结构（完全自包含、可跨机器迁移）

所有路径均相对于本 Skill 目录（`<SKILL_DIR>`）解析，不写死任何机器私有路径：

- `<SKILL_DIR>/scripts/fetch_daily.py`：调用 `jiazhuangai.com` 公开中文接口，按**北京时间（Asia/Shanghai）**自动翻页拉取目标日期的全部文章与完整正文，输出 JSON 与按版块分组的 `*_source.md`；默认同步触发**3 天滚动清理**（`--keep-days 3`），自动删除过期素材与草稿。
- `<SKILL_DIR>/scripts/cleanup_old.py`：按文件名中的 `YYYY-MM-DD` 日期安全清理 `<OUT_DIR>/data`、`<OUT_DIR>/drafts`、`<OUT_DIR>/runs` 下超过保留天数的历史产物（默认保留最近 3 天，支持 `--dry-run` 预览与自定义 `--keep-days`）。
- `<SKILL_DIR>/scripts/render_cover.py`：基于本机 Chrome/Patchright 与 HTML/CSS 零成本渲染高清中文封面与信息卡，支持 `wechat`（2.35:1）、`bjh`（4:3，百家号单图封面）、`feed`（16:9，头条/大鱼号/正文配图）、`xhs`（3:4 竖版卡片与 `--cards-json` 高密度轮播套图）。
- `<SKILL_DIR>/references/platforms/`：各平台独立写作提示词模板（可按平台单独迭代风格，互不干扰）：
  - [微信公众号深度日刊](references/platforms/wechat.md)（`sau wechat upload-article`）
  - [小红书 3:4 卡片图文](references/platforms/xiaohongshu.md)（`sau xiaohongshu upload-note --draft` 半自动存草稿，防风控）
  - [抖音 3:4 卡片图文](references/platforms/douyin-note.md)（`sau douyin upload-note`）
  - [快手 3:4 卡片图文](references/platforms/kuaishou-note.md)（`sau kuaishou upload-note`）
  - [头条号 / 百家号 / 大鱼号 / 企鹅号 / B站专栏资讯流](references/platforms/feed-articles.md)（`sau baijiahao upload-article` / `sau toutiao upload-article` / `sau dayu upload-article` / `sau qiehao upload-article` / `sau bilibili upload-article`）

## 标准执行工作流

### 第 1 步：拉取昨日（北京时间）全量素材

先确定工作输出目录 `<OUT_DIR>`（例如 `./ai-daily-work` 或用户指定目录，避免写入代码仓库跟踪区）：

```bash
python3 <SKILL_DIR>/scripts/fetch_daily.py --out-dir <OUT_DIR>/data
```

- 默认自动计算**北京时间昨天**（`YYYY-MM-DD`），也可显式传入 `--date 2026-12-05`。
- **自动 3 天滚动清理（防长期占盘）**：`fetch_daily.py` 默认附带 `--keep-days 3`，每次拉取完成会自动清理 `<OUT_DIR>/data` 与 `<OUT_DIR>/drafts` 下日期早于「今天（北京时间）- 3 天」的旧 `.json`/`.md`/`.txt`/封面与卡片目录（不含 `YYYY-MM-DD` 日期的文件与当前 `--date` 永不误删；传 `--keep-days 0` 可关闭）。
- **命名约定**：写草稿与渲染图片时，目录名或文件名务必包含 `YYYY-MM-DD`（如 `<OUT_DIR>/drafts/<DATE>_wechat_cover.png`、`<OUT_DIR>/drafts/cards_v2_<DATE>/`、`<OUT_DIR>/drafts/xhs_<DATE>/`），以便自动清理准确覆盖全部每日产物。
- 如需手动检查或单独清理，可执行：
  ```bash
  # 先预览将被清理的过期产物（不删除）
  python3 <SKILL_DIR>/scripts/cleanup_old.py --work-dir <OUT_DIR> --keep-days 3 --dry-run
  # 正式执行清理
  python3 <SKILL_DIR>/scripts/cleanup_old.py --work-dir <OUT_DIR> --keep-days 3
  ```
- 检查输出 JSON 中的 `count`：
  - **若 `count == 0`**：直接汇报「昨日 `jiazhuangai.com` 无新文章，跳过本次生成与发布」并停止，**严禁编造新闻或拿前天旧文顶替**。
  - **若 `count > 0`**：完整阅读 `<OUT_DIR>/data/<DATE>_source.md`（超长时分段读完），确保昨日全部文章 1 篇不漏。

### 第 2 步：按目标平台读取对应写作模板并成稿

根据用户或定时任务指定的目标平台，**必须先读取** `<SKILL_DIR>/references/platforms/` 下对应模板，再严格遵守以下**全平台通用反幻觉红线**：

1. **事实唯一来源**：所有模型名、参数量、显存要求、价格、速度、跑分、许可证（Apache 2.0 / 非商用等）及是否开源，必须 100% 出自 `<DATE>_source.md` 原文，严禁脑补或外推。
2. **完整覆盖当日动态**：昨日更新的 ≤11 篇文章应完整体现（小红书等短图文平台若受字数限制，需在卡片或正文里交代全貌并重点拆解最吸睛的 5–7 条）。
3. **务实平衡、反标题党**：每条既要说清「核心进展」，也要保留原文指出的「真实门槛 / 局限 / 避坑点」。
4. **AI 自主填写与声明判断原则（最大化自动化，不让用户手动点弹窗）**：
   - 凡是发布平台可由 AI 依据稿件属性判断并自动填写的表单（标题、摘要、标签、封面、原创声明、创作来源声明、原文链接、群发开关），**一律由 AI 自主判断并通过 `sau` 参数全自动填完**，不要留给人工在浏览器里逐个点击。
   - **明确可自判的场景直接填**：如微信公众号日更汇总，按账号约定配置 `--originality`、`--creation-source`（如 `ai` / `media` / `none`）和 `--origin-url "https://jiazhuangai.com/"`，并在文末标注素材整理自 `jiazhuangai.com` 对应日期。
   - **仅在真正拿不准时先问再填**：例如首次发布某账号未约定是否群发全员粉丝、或文章版权归属不明确能否声明原创时，先向用户确认一次并记入约定；平台官方强制风控步骤（如微信公众号末步管理员扫码验证）才停下来请人扫码。

### 第 3 步：渲染对应平台比例的封面 / 信息卡

使用仓库虚拟环境中的 Python（含 `patchright`）渲染无错字中文封面或卡片：

```bash
# 微信公众号 2.35:1 横版封面 (1800x766)
<REPO>/.venv/bin/python <SKILL_DIR>/scripts/render_cover.py \
  --preset wechat \
  --out <OUT_DIR>/drafts/<DATE>_wechat_cover.png \
  --date "2026.12.05" --count 11 \
  --title "昨日 AI 相关新内容" \
  --subtitle "一句话核心看点" \
  --brand "小汪玩Ai" \
  --tags "标签1" "标签2" "标签3" "标签4"

# 百家号 4:3 横版封面 (1200x900，精准匹配百家号 4:3 单图封面预览不裁字)
<REPO>/.venv/bin/python <SKILL_DIR>/scripts/render_cover.py \
  --preset bjh \
  --out <OUT_DIR>/drafts/<DATE>_bjh_cover.png \
  --date "2026.12.05" --count 11 \
  --title "昨日AI圈11大新动态" \
  --subtitle "一句话核心看点" \
  --brand "小汪玩Ai" \
  --tags "标签1" "标签2" "标签3" "标签4"

# 头条 / 大鱼号 / 企鹅号 / B站专栏 / 正文插图 16:9 横版封面 (1280x720)
<REPO>/.venv/bin/python <SKILL_DIR>/scripts/render_cover.py \
  --preset feed \
  --out <OUT_DIR>/drafts/<DATE>_feed_cover.png \
  --date "2026.12.05" --count 11 \
  --title "昨日AI圈11大新动态" \
  --subtitle "一句话核心看点" \
  --brand "小汪玩Ai" \
  --tags "标签1" "标签2" "标签3" "标签4"

# 多图卡片图文（小红书 / 抖音 / 快手）高密度 3:4 轮播套图（1080x1440）—— 严禁只做寥寥一行字的空卡片！
# 通过 --cards-json 一次性渲染：图1封面总览目录 + 图2..N深度条目卡（每卡2条、严格全局连续编号 01..11，
# 每条含「核心数据指标 + 进展拆解 + 怎么上手 + 避坑提醒」）+ 尾页三色行动决策清单
<REPO>/.venv/bin/python <SKILL_DIR>/scripts/render_cover.py \
  --cards-json <OUT_DIR>/drafts/<DATE>_cards/deck.json \
  --out-dir <OUT_DIR>/drafts/<DATE>_cards
```

### 第 4 步：衔接 `sau` CLI 分发与安全护栏

发布前**必须先阅读对应平台的 `*-upload/SKILL.md`**，并执行：

1. 先执行 `sau <platform> check --account <alias>` 确认会话有效；失效则提醒人工扫码重新登录，不要盲发。
2. 微信公众号公开发表默认优先核对 `--no-broadcast`（公开发表不群发）与群发策略；末步管理员扫码验证由真人完成。
3. 任意平台返回 `awaiting_admin_qr`、`submission_unknown` 或超时时，**严禁自动重发**，必须先去对应平台后台核实后再决定后续动作。

## 定时任务与移交给其他 Agent 的启动指令示例

把本仓库克隆到新机器、完成 `uv sync` 与 `conf.py` 配置后，可直接给任意支持 Skill 的 Agent 下达类似定时任务指令：

> 请按 `ai-daily-roundup` Skill 执行今日日更：从 `jiazhuangai.com` 拉取昨日（北京时间）全部中文文章，按 `wechat` 模板写出成稿并生成 2.35:1 封面，由 AI 自主填好原创声明、创作来源与原文链接（`https://jiazhuangai.com/`），校验 `sau wechat check --account main` 后使用 `--no-broadcast` 自动走完发表弹窗（仅末步等待管理员扫码确认）。若昨日无新文章则跳过并回报。
