---
name: ai-daily-roundup
description: 从 jiazhuangai.com 拉取昨日（北京时间）全部 AI 中文文章，按目标平台独立提示词（微信公众号、小红书图文、抖音图文、快手图文、百家号、今日头条、大鱼号、企鹅号、B站图文专栏）生成「2.0 痛点干货风 · Top 3 精讲 + 其余一句话听个响」成稿与高点击大字报封面/卡片图，并衔接 sau CLI 发布。适用于日更定时任务、跨机器迁移或移交给其他 Agent 接手执行。
license: MIT-0
slug: social-auto-upload-ai-daily-roundup
displayName: AI 日报多平台写作与分发（2.0 提流版）
version: 2.4.0
summary: 一份素材源 + 反幻觉事实层 + v2.4「技术能力先行 · 价值账紧跟 · 标题去广告化 · humanizer-zh 审稿修订闭环」多平台模板与大字报渲染器。
---

# AI 日报多平台写作与分发（`ai-daily-roundup` v2.4）

本 Skill 用于把 `https://jiazhuangai.com/` 每日更新的中文 AI 深度文章，提炼改写为**高点击、高完读、实在帮算账的朋友口吻**的多平台内容，并生成浅底高对比大字报封面与清爽 3:4 轮播卡片，随后交由 `sau` CLI 完成多平台发布与核验。

核心升级原则（v2.3 技术先行 · 价值紧跟 · 去广告化）：
- **标题与封面主标题铁律（技术先行、去广告化、过推荐流风控）**：
  - 严禁再用「昨日AI相关新内容」「昨日AI圈XX大新动态」「昨日AI新内容」等机器人前缀，也拒绝「震惊/全网疯传/打工人哭了」式营销号腔；
  - **必须先讲具体「技术动作 / 新能力」（有画面感），严禁在标题开头或封面大字砸「免费」「两毛」「0元」「只要X元」「省XX%」「直降」等价格/促销词！** 实测把「免费」「两毛」放标题最前面极易被平台推荐算法判成卖货/软广限流，也会让读者误以为打广告直接划走。
  - **好坏对照**：❌ `免费AI帮你打电话比价！` / `2K图两毛出透明底！` → ✅ `DeepSeek会点鼠标！3个AI更新真香` / `腾讯混元生图直出透明底！Meta能拍30秒带声片` / `谷歌AI开始帮你打电话了！单卡还能跑开源数字人`。
  - **成本/性价比账放哪里？** 短标题（≤ 20 字）专注具体技术动作（最多中性带「开源/本地」）；长标题前半句立住技术主角，后半句再克制带出性价比；具体的「免费/加量不加价/单价/提效」账本统一放在**封面副标题、卡片数据格、卡片正文与正文第二句**里自然展开。
- **正文「先技术、再价值账」且分两类自然写、绝不硬拗**：
  - **实用落地类**：先用 1 句讲清**技术上多出了什么新本事/解决什么具体麻烦**（立住科技干货定位），**紧接着把价值账算明白**（加量不加价 / 本地免月费 / 真实单价与省时对比），再落到上手路径与避坑；
  - **硬核新鲜事 / 前沿突破类**（好玩、反常识、行业风向，哪怕普通人暂时用不上）：**不要强行硬扯省钱/提效**，直接聊清「反常识看点在哪、为什么有意思、意味着什么」，再实话补一句离普通人落地还差哪一步。
- **结构做减法：Top 3 精讲 + 其余一句话听个响**：站在「实在帮算账、替你排雷的朋友（小汪玩Ai）」视角，按当天素材自然挑出最值得花 3 分钟看的 **3 条重点**（常见为 2 条高实用价值 + 1 条高含金量或有意思的新鲜技术，不僵化硬凑），其余条目全部折叠为文末或尾卡「顺带一提：一句话听个响」，兼顾全貌覆盖与高完读率。
- **开场极简 + 术语翻译克制不臃肿**：严禁每天复读冗长模板开场白，开场**最多 1 句 15–30 字极简导语**直切正题；禁止机械重复固定口头禅或 11 遍「核心进展/避坑提醒」。**术语处理拿捏好度**：大众已熟悉的词（如 `API`、`开源`、`Token`、`显存`、`ComfyUI`、`Agent`）**直接用、别多嘴解释**，防臃肿惹人嫌烦；仅对生僻跑分/小众缩写尽量直译成体感或用半句顺口带过；标题和第一句少堆陌生英文型号（大牌如 DeepSeek/谷歌/腾讯混元可保留，小众型号放正文自然交代）。结尾用低门槛扣数字互动。
- **内置 `humanizer-zh` 写作参考与「写稿 → 审核 → 修改」闭环**：所有初稿起草前先参考 [`../humanizer-zh/SKILL.md`](../humanizer-zh/SKILL.md) 的 4 级约束优先级与 A–F 31 条检查点；成稿后、产图前必须经过一轮独立的 `humanizer-zh` 审稿与针对性修订——**严禁把二手报道写成「替你实测」「实测真香」**（论文自报/官方宣称在首次提及处直接写清归因），打破每节固定 `**避坑提醒**：`、末页清一色 `；但……`、高频破折号 `——`、修辞假对比（「不在 X 而在 Y」）与堆叠夸张词（「横扫/狂吐/猛砍/狠货」），同时不强改已通顺的句子、不破坏事实与受保护格式。
- **高点击大字报视觉**：`render_cover.py` 默认启用 `poster`（浅奶油底 + 粗红橙边条 + `==关键词==` 荧光高亮 + 5 张清爽大字报卡片），告别千篇一律的深蓝 PPT 模板。

## 目录结构（完全自包含、可跨机器迁移）

所有路径均相对于本 Skill 目录（`<SKILL_DIR>`）解析：

- `<SKILL_DIR>/scripts/fetch_daily.py`：按**北京时间（Asia/Shanghai）**自动拉取目标日期全部文章，输出 JSON 与 `*_source.md`，并默认执行 3 天滚动清理（`--keep-days 3`）。
- `<SKILL_DIR>/scripts/cleanup_old.py`：按文件名中 `YYYY-MM-DD` 安全清理过期历史产物。
- `<SKILL_DIR>/scripts/render_cover.py`：基于 Patchright/Chrome 零成本渲染高清中文封面与卡片，默认 `poster` 浅底大字报风格（保留 `--theme tech` 兼容）：
  - 单图封面：`wechat`（2.35:1）、`bjh`（4:3）、`feed`（16:9），支持 `==关键词==` 荧光高亮与 `--kicker` 痛点短标；
  - 5 张清爽 3:4 轮播套图（`--cards-json`，`"theme": "poster"`）：图 1 `poster_cover`（大字痛点封面 + Top 3 剧透）+ 图 2–4 `spotlight`（1 页只讲 1 个 Top 狠货）+ 图 5 `quick_roundup`（其余全部条目**不删减**，统一按「**到底是干啥的 + 能做啥 + 值不值得碰/门槛在哪**」三步大白话写清，去黑话跑分，标题保持干净的「顺带一提：另外 N 条一句话听个响」，**不要**在标题里自夸写「说人话」；渲染器内置 **5 档自适应排版**：≤4 条大卡片 75–90 字、5 条中卡片 65–85 字、6–8 条标准 55–75 字、9–10 条紧凑 55–72 字、≥11 条高密 50–68 字，条数少字体大、条数多字体微缩，不裁切不留巨洞 + 扣数字互动卡）。
- `sau telegram send-note --config <OUT_DIR>/drafts/<DATE>_telegram.json`（推荐，直接走独立 `sau` 子命令 + 无引号单路径参数，审批端「始终允许」一次后可按前缀永久自动放行；兼容独立便携脚本 `<SKILL_DIR>/scripts/send_telegram.py`）：将每日产出的 5 张 3:4 浅底大字报相册（`sendMediaGroup`）与可直接复制的「小红书标题 + 正文 + 6 话题标签」（`sendMessage`）推送到本机已配置的 Telegram 私聊（自动读取环境变量或 `~/.hermes/.env`，严禁输出 Token），方便手机端 10 秒存图粘贴手动发小红书。
- `<SKILL_DIR>/references/deck-example.json`：5 张 3:4 浅底大字报套图标准 JSON 样板（换新 Agent 时直接照此字段结构生成当日 `deck.json`，零试错对齐渲染样式）。
- `<SKILL_DIR>/../humanizer-zh/SKILL.md`：中文去 AI 味与事实保真审稿 Skill（源自 `op7418/Humanizer-zh` MIT），用于成稿后的独立审稿与修订闸门。
- `<SKILL_DIR>/references/platforms/`：各平台独立写作提示词模板：
  - [微信公众号长文 + 贴图（小绿书）](references/platforms/wechat.md)（`sau wechat upload-article` + `sau wechat upload-note`，均默认 `--no-broadcast` 不群发）
  - [小红书 5 张大字报清爽图文](references/platforms/xiaohongshu.md)（`sau xiaohongshu upload-note --draft` + `open-draft`）
  - [抖音 5 张大字报清爽图文](references/platforms/douyin-note.md)（`sau douyin upload-note`）
  - [快手 5 张大字报清爽图文](references/platforms/kuaishou-note.md)（`sau kuaishou upload-note`）
  - [头条号（微头条多图） / 百家号 / 大鱼号 / 企鹅号 / B站专栏](references/platforms/feed-articles.md)

## 标准执行工作流

### 第 1 步：拉取昨日（北京时间）全量素材

```bash
python3 <SKILL_DIR>/scripts/fetch_daily.py --out-dir <OUT_DIR>/data
```

- 默认自动计算**北京时间昨天**（`YYYY-MM-DD`），并自动清理 `<OUT_DIR>/data`、`<OUT_DIR>/drafts`、`<OUT_DIR>/runs` 超过 3 天的过期产物。
- **命名约定**：所有草稿与图片文件名/目录名务必包含 `YYYY-MM-DD`，便于滚动清理。
- **若 `count == 0`**：直接汇报昨日无新文章并停止，**严禁编造或重发旧文**。
- **若 `count > 0`**：完整通读 `<OUT_DIR>/data/<DATE>_source.md`（超长必须分段补读完），先建立事实层，再筛出 Top 3 + 其余一句话要点。

### 第 2 步：反幻觉红线与 2.4 选题写作法（参考 `humanizer-zh`）

必须先读取 `<SKILL_DIR>/../humanizer-zh/SKILL.md` 与 `<SKILL_DIR>/references/platforms/` 下对应模板，并严格遵守：

1. **事实唯一来源与确定度保真（零幻觉、不伪造实测）**：所有模型名、参数、显存、价格、速度、跑分、协议（Apache 2.0 / 非商用 / 无 License 等）与局限，100% 出自 `<DATE>_source.md` 原文。遵守 `humanizer-zh` 第一优先级：绝不把二手追踪包装成「替你实测排雷」「我跑了一遍」；论文自报/官方宣称的数据在首次提及处直接保留归因（如「论文自报」「官方称」），不把「可能/计划/预览」写成确定已完成。
2. **Top 3 挑选与「先技术、再价值」写法（不硬拗、像科技干货不像广告）**：从当日全部文章中挑出最值得花 3 分钟看的 3 篇深讲（常见为 2 条高实用价值 + 1 条高含金量或很有意思的技术新鲜事，随当天素材自然调整）。实用类先讲清具体新本事/解决啥麻烦，紧接着把成本与效率账算透；纯技术/风向类直接讲反常识看点与现实落差；其余文章全部浓缩进「一句话听个响」，做到**全貌不漏、重点极透、篇幅克制**。
3. **标题去广告化、零 AI 腔禁用词、去模板节奏与术语克制铁律**：
   - **作者与品牌统一锁定为 `小汪玩Ai`**（切勿简写为「小汪」）；
   - **零 AI 腔 / 禁废话红线**：严禁出现「先说一句大实话」「说句大实话」「全文不……」「说句掏心窝的」「讲真」「实话实说」「听我一句劝」「导读」「不是……而是……」「不在……而在……」「震撼」「震惊」「全网疯传」「惊掉下巴」「稳如老狗」「昨日AI相关新内容」「昨日AI圈XX大新动态」「昨日AI新内容」等套话与营销腔；
   - **打破机械模板节奏**：Top 3 各节不要千篇一律套用「以前要么……→ 某日发布 → `**避坑提醒**：`」固定骨架，自然变化切入角度与收尾句式；末页「一句话听个响」避免 8 条里大半都机械以「；但……」结尾；控制破折号 `——`（千字长文一般 ≤ 1–2 处）和夸张动词（「横扫/暴涨/猛砍/狂吐/狠货」）；
   - **标题开头和封面主标题必须先说技术/新能力**（如「DeepSeek会点鼠标」「混元生图直出透明底」），**严禁把「免费」「两毛」「0元」「只要X元」「省XX%」放标题最前面**，避免平台推荐流判成软广限流；
   - 标题尽量说人话、少堆陌生英文型号（大牌名可留，小众型号放正文交代）；
   - 常见术语（`API`、`开源`、`Token`、`显存`、`ComfyUI`、`Agent` 等）**直接用、别多嘴科普**以免臃肿惹烦，仅对生僻跑分/小众缩写顺手翻成体感或半句带过。
4. **AI 自主填全所有可判字段**：标题、摘要、标签、封面、原创声明、创作来源、原文链接（`https://jiazhuangai.com/`）一律由 AI 自主填完；微信公众号继续默认 `--no-broadcast`（不群发，仅末步等管理员扫码）。

### 第 2.5 步：用 `humanizer-zh` 独立审核并修订全部初稿（产图前必过闸门）

初稿（`*_feed.md`、`*_dayu.md`、`*_short_note.txt`、`*_kuaishou_note.txt`、`deck.json` 文案及按需 `*_wechat.md`）完成后，**不要直接产图发布**，必须先走一轮「审稿 → 修改」：

1. **独立审稿**：
   - 若当前运行环境支持子代理（如 Antigravity 的 `research` 子代理 / Claude Code 子代理），**优先派发一个只读独立审稿子代理**，让它同时读取 `<SKILL_DIR>/../humanizer-zh/SKILL.md`、`<OUT_DIR>/data/<DATE>_source.md` 与当日全部初稿，按 `humanizer-zh` 的 4 级优先级与 A–F 31 条检查点挑出具体问题（原句、命中原因、建议改法；不打分、不空谈）；
   - 若当前环境不支持子代理，则主动切换为独立文字编辑视角，严格对照 `<SKILL_DIR>/../humanizer-zh/SKILL.md` 与 `<DATE>_source.md` 逐稿核查。
2. **主写作 Agent 逐条修订**：
   - 根据审稿清单修改真正存在的问题：重点修掉**虚假「实测」声明、数值/倍数与单位失真（如把「超过三倍」写成「翻三倍」）、丢失计价前提或限定范围、把有冲突的外媒爆料或作者自报写成已确认官方事实、动机臆测词（如「悄悄」）、文末信源注过度归因**，以及重复标签骨架、同质 `；但……` 句式、多余破折号与夸张词；**已经清楚自然的句子保持原样，不为了显得改过而强改**。
3. **交付前保真与格式复核**：
   - 确认修订未引入原文没有的新事实、未把推测/自报改成确定结论、未破坏 `==高亮==`、大鱼号禁 `` ` ``/`*em*` 白名单、Markdown 标题层级或各平台字数红线；最终仅交付干净定稿，审稿记录不混入发布正文。

### 第 3 步：渲染 2.0 高点击大字报封面与 5 张 3:4 套图

```bash
# 微信公众号 2.35:1 浅底大字报封面 (1800x766，支持 ==关键词== 高亮，建议 3 个短标签；按需发长文时才渲染)
<REPO>/.venv/bin/python <SKILL_DIR>/scripts/render_cover.py \
  --preset wechat --theme poster \
  --kicker "小汪玩Ai · 替你排雷" \
  --out <OUT_DIR>/drafts/<DATE>_wechat_cover.png \
  --date "2026.12.23" --count 11 \
  --title "混元一图建==可编辑3D==！Kimi小模型跑平旗舰" \
  --subtitle "还有 81MB 离线语音手机 19 毫秒开口，其余 8 条放文末一句话听个响" \
  --brand "小汪玩Ai" \
  --tags "混元3D可挪家具" "Kimi账单实算" "81MB手机语音"

# 百家号 4:3 封面 (1200x900)
<REPO>/.venv/bin/python <SKILL_DIR>/scripts/render_cover.py \
  --preset bjh --theme poster \
  --kicker "小汪玩Ai · 替你排雷" \
  --out <OUT_DIR>/drafts/<DATE>_bjh_cover.png \
  --date "2026.12.23" --count 11 \
  --title "腾讯混元一图建==可编辑3D==！Kimi小模型跑平旗舰" \
  --subtitle "还有 81MB 离线语音手机 19 毫秒开口，其余 8 条放文末一句话听个响" \
  --brand "小汪玩Ai" \
  --tags "混元3D可挪家具" "Kimi账单实算" "81MB手机语音"

# 头条 / 大鱼号 / 企鹅号 / B站专栏 / 正文配图 16:9 封面 (1280x720)
<REPO>/.venv/bin/python <SKILL_DIR>/scripts/render_cover.py \
  --preset feed --theme poster \
  --kicker "小汪玩Ai · 替你排雷" \
  --out <OUT_DIR>/drafts/<DATE>_feed_cover.png \
  --date "2026.12.23" --count 11 \
  --title "混元一图建==3D世界==！Kimi小模型跑平旗舰" \
  --subtitle "筛完 11 篇更新：3 个重点带真实避坑 + 8 条一句话听个响" \
  --brand "小汪玩Ai" \
  --tags "混元3D可挪家具" "Kimi账单实算" "81MB手机语音"

# 5 张高点击大字报 3:4 套图 (1080x1440，完整 JSON 样板见 references/deck-example.json)
<REPO>/.venv/bin/python <SKILL_DIR>/scripts/render_cover.py \
  --cards-json <OUT_DIR>/drafts/cards_v2_<DATE>/deck.json \
  --out-dir <OUT_DIR>/drafts/cards_v2_<DATE>
```

> **渲染后必做视觉复检清单（全部 7 张图必须逐张看图确认通过再推送 Telegram / 发布）**：
> 1. 严禁 `==荧光高亮==` 跨行断裂（例：`8K 可逛` / `3D` 断在两行必须立刻调字数修正）；
> 2. 严禁完整词语被折行劈成两半（例：`小模` / `型`、`不` / `用显卡`）；
> 3. 消除段尾单字孤行（例：末行只剩 `起。`、`价。`、`用。`）；
> 4. 末页 `05_quick_roundup.png` 标题保持「顺带一提：另外 ==N 条==一句话听个响」（**严禁写「说人话」**），确认全条目无裁切溢出且底部黑底互动条排版工整。

### 第 4 步：发前红线机检与三波错峰发布

> **现阶段定时日更实战建议（重要：基于近期经验的默认策略，非能力受限）**
> 本仓库与 `sau` CLI 完整保留全部 **9 平台（10 发布项）**的自动/半自动发布与核验能力；但结合近期实测数据与风控反馈，**暂时建议「每日定时任务」按以下 7 平台 7 发精简执行**（有需要时随时可单独点名调用完整能力）：
> 1. **微信公众号：定时任务暂只发 5 图贴图（不发长文）**——实测近期公众号推荐流中「5 图大字报贴图（小绿书，`upload-note`）」阅读量明显优于纯长文，且每天只需管理员扫码一次。长文（`upload-article`）能力完整保留，遇到重点选题或有需要时单独再发即可。
> 2. **小红书：定时任务暂时暂停自动化脚本，改为自动推 Telegram 方便手机手动发**——实测近期小红书创作者后台对机房 IP + 自动化浏览器风控极严，已出现提示「检测到使用脚本自动浏览查看或发布内容」导致封号的情况。暂时建议定时任务**完全跳过任何 `sau xiaohongshu` 命令**（含 `check`/`upload-note`/`verify`/`open-draft`），在产图与视觉抽查完成后写入 `<OUT_DIR>/drafts/<DATE>_telegram.json` 并直接运行 `/data/agentdesk/social-auto-upload/.venv/bin/sau telegram send-note --config <OUT_DIR>/drafts/<DATE>_telegram.json`（不经 `python` 包装、不带引号，方便一次「始终允许」后永久自动放行；跨机独立使用仍支持 `scripts/send_telegram.py --config ...`），将 5 张 3:4 浅底大字报套图 + 可直接复制的标题、正文和话题标签推送至 Telegram，手机存图粘贴即可在小红书 App 手动发布。
> 3. **企鹅号：定时任务暂时暂停发布**——实测近期企鹅号自然推荐流量极低（连续零阅读），且会话失效需单独扫码维护，投入产出比偏低。暂时建议定时任务跳过 `sau qiehao`（`check`/`upload-article`/`verify`），保留全部 CLI 能力供有需要时随时单发。

发布前务必用 Python 校验全部平台硬上限，并视觉抽查渲染图片无裁切/无孤行：

| 平台 | 标题上限 | 正文 / 摘要 / 特殊红线 |
| --- | --- | --- |
| 微信公众号长文 (`wechat upload-article`) | ≤ 64 字 | 摘要 80–118 字、作者 ≤ 8 字；正文 1,500–2,200 字不含外链（放 `--origin-url`）；默认 `--no-broadcast` |
| 微信公众号贴图 (`wechat upload-note`) | **≤ 20 字** | 复用 5 张 `poster` 卡片；正文 + 6 标签 ≤ 1000 字（避开连续「图一」防被自动转引用标）；默认 `--no-broadcast` |
| 小红书图文 (`xiaohongshu`) | **≤ 20 字** | 5 张 `poster` 清爽卡；正文 280–480 字（正文 + 6 标签 ≤ 900）；默认 `--original --draft` + `open-draft` |
| 抖音图文 (`douyin`) | **≤ 20 字** | 5 张 `poster` 清爽卡；正文 300–500 字（正文 + 5 标签 ≤ 1000） |
| 快手图文 (`kuaishou`) | **无独立标题** | 5 张 `poster` 清爽卡；作品描述 + 3 标签 UTF-16 **≤ 500 字**（Emoji 算 2 字，建议文案 ≤ 380 字） |
| 今日头条微头条 (`toutiao upload-note`) | 首行钩子句 | 复用 5 张 `poster` 卡片；正文 + `#话题#` ≤ 2000 字（勾选首发需 ≥ 100 字）；有头防 `code=7050`；日更默认勾选 `--first-publish`；`verify --type weitoutiao` |
| B站图文/专栏 (`bilibili`) | 建议 **≤ 30 字** | 16:9 `poster` 封面；正文无 `# H1`；凭证 `bilibili_<account>_web.json` |
| 百家号 (`baijiahao`) | 2–64 字 | 4:3 `poster` 封面防裁字；正文无 `# H1`；默认无头（不传 `--headless`） |
| 大鱼号 (`dayu`) | 5–64 字（加权 ≤ 50） | **严禁行内反引号 `` ` `` 与单星号斜体 `*em*`**；文末来源用引用块 `> 注：...`；不传 `--result` |
| 企鹅号 (`qiehao`) | 5–64 字 | 16:9 `poster` 封面 + 分类 `科技` + 4 标签（单标签 ≤ 8 字）；严格单会话不并发 |

#### 三波错峰并发编排（默认推荐 7 平台 7 发；按需可扩展至全量 9 平台 10 发）
1. **并发 `check`**：默认同步体检 7 个活跃平台 `--account main`（**定时任务暂跳过 `xiaohongshu` 与 `qiehao`**，不执行对应 `check`）；若 `wechat` 失效，在有头阶段直接拉起桌面扫码登录，无需先问许可。
2. **Wave 1（纯无头 3 并发）**：`douyin` + `kuaishou` + `baijiahao`（仅当用户明确要求恢复小红书脚本时才加入 `xiaohongshu --original --draft`）。
3. **Wave 2（滑动窗口补位，保持 ≤4 无头 Chrome）**：`bilibili` + `dayu`（等 Wave 1 结束 ≥2 个再起 `dayu`；按需恢复企鹅号时可补位 `qiehao`）。
4. **Wave 3（有头严格串行，`DISPLAY=:10.0 XAUTHORITY=/home/agentdesk/.Xauthority`）**：
   - 先跑 `toutiao upload-note`（5 张大字报微头条，`--declarations ai --first-publish` 勾选「头条首发」）；
   - 并发只读 `verify` 全 6 个自动平台（`douyin`/`baijiahao`/`toutiao --type weitoutiao` 不传 `--limit`）；
   - 执行 **微信公众号 5 图贴图**（`sau wechat upload-note --no-broadcast`，需管理员扫码一次）；**定时任务默认不发长文**（仅在用户明确要求发长文时才先跑 `sau wechat upload-article --no-broadcast` 再跑贴图）；
   - **定时任务默认不执行 `sau xiaohongshu open-draft`**（仅在明确启用小红书脚本流时调用）。
5. **防重落盘**：写入 `<OUT_DIR>/runs/<DATE>_published.json`（自动纳入 3 天滚动清理；定时默认模式下可标注 `wechat_article: skipped`、`xiaohongshu: paused`、`qiehao: paused`）；每次任务启动第 0 步先检查该文件是否已存在，防止同日重复发布。

#### 换新智能体零试错避坑速查
- **登录命令差异**：`sau wechat login --account main --timeout 600` **不接受** `--headed`（默认即有头）；`sau qiehao login --account main --timeout 600 --headed` 接受 `--headed`。
- **核验参数差异**：`douyin`、`baijiahao`、`toutiao` 的 `verify` **不传** `--limit`；`kuaishou`、`qiehao`、`bilibili` 的 `verify` 传 `--limit 5`；`dayu upload-article` **不传** `--result`，取 stdout 返回的 `result_file` 传给 `sau dayu verify --result <path> --timeout 60 --headless`。
- **快手并发核验超时**：多平台同时 `verify` 时若快手偶发 `list_api_timeout`，单独重跑一次只读 `sau kuaishou verify` 即可通过，切勿重发。
- **2.0 `poster` 5 卡 JSON 字段**：`deck.json` 顶层设 `"theme": "poster"`，5 张卡类型为 `01_cover.png`（`poster_cover`）、`02_top1.png`–`04_top3.png`（`spotlight`）、`05_quick_roundup.png`（`quick_roundup`）；状态色字段（`verdict_tone` / `tone`）仅接受 `"green"` / `"amber"` / `"rose"`，标题/摘要/末页正文中均可使用 `==关键词==` 渲染荧光高亮。末页 `quick_roundup` **全部保留当日剩余条目**，标题保持「顺带一提：另外 ==N 条==一句话听个响」（不要自夸写「说人话」），每条正文严格用大白话写清「**到底是干啥的 + 能做啥 + 值不值得碰/门槛在哪**」（避开难懂跑分与黑话）；渲染器按条数自动 5 档缩放（≤4 条大卡片可写 75–90 字、5 条中卡片 65–85 字、6–8 条 55–75 字、9–10 条 55–72 字、≥11 条 50–68 字），条数少字更大、条数多字微缩且不溢出。
- **无人值守防连环超时**：若首个桌面扫码窗因管理员不在电脑旁超时，保存阶段回执并等待用户回复后再继续，不要连续弹出后续交互窗口空等超时。

## 移交给其他 Agent 的直接启动指令示例

换任何新 AI / 新会话（Antigravity / Claude Code / Codex / OpenClaw 等），克隆本仓库并完成登录配置后，直接发送下面任意一段**一键自探索提示词**即可——新 AI 会自动按索引通读本仓库的全部写作模板、出图样板与当前平台规则，保持文章风格、大字报视觉和平台开关 100% 一致：

### 1. 单次立刻执行（一键自探索提示词）

```text
请先自己完整阅读仓库 /data/agentdesk/social-auto-upload 里的以下文件，摸清我当前的全部写作风格、审稿规范、图片样式与平台设置，然后再执行今天的 AI 日报分发（账号 main，品牌「小汪玩Ai」，工作目录 /data/agentdesk/ai-daily）：
1. skills/ai-daily-roundup/SKILL.md（总控规则、v2.4 技术先行/去广告化、humanizer-zh 审稿闭环、当前 7 平台开关与三波编排）
2. skills/humanizer-zh/SKILL.md（中文去 AI 味与事实/归因保真审稿规范，写稿参考 + 成稿后独立审稿修订必用）
3. skills/ai-daily-roundup/references/platforms/ 下全部平台模板
4. skills/ai-daily-roundup/references/deck-example.json（5 张 3:4 浅底大字报套图字段样板）与 scripts/render_cover.py / scripts/send_telegram.py
5. 对应各平台的 skills/*-upload/SKILL.md

关键设置务必对齐：
- 汇总北京时间昨天 jiazhuangai.com 全部文章，先做防重回执检查；
- 品牌与作者统一用「小汪玩Ai」，写作时参考 humanizer-zh（严禁伪造「实测」、保留论文自报/官方声称归因、禁用 AI 套话与机械骨架复读），标题先讲具体技术能力不砸价格促销词，末页全保留其余条目且标题不写「说人话」；
- 初稿完成后，必须先用 humanizer-zh 独立审核全部文稿与卡片文案并按意见修改，再做事实/红线机检与出图；
- 用 render_cover.py 渲染 4:3 / 16:9 封面与 5 张 3:4 浅底大字报，并逐张看图复检（无断高亮、无拆词、无孤行、无溢出）；
- 视觉通过后每天必写入 <DATE>_telegram.json 并运行 sau telegram send-note --config <DATE>_telegram.json 把小红书 5 图与可复制文案推到我的 Telegram（严禁调用任何 sau xiaohongshu 命令）；
- 企鹅号暂停跳过；微信公众号只发 5 图贴图（--no-broadcast 不发长文）；今日头条发 5 图微头条并务必勾选 --first-publish（头条首发）；其余抖音图文、快手图文、百家号、大鱼号、B站专栏三波错峰发布并逐一 verify 核验，最后落盘防重回执。
```

### 2. 配置每日 09:00 定时任务（换新 AI 直接复制）

```text
请先通读 /data/agentdesk/social-auto-upload/skills/ai-daily-roundup/SKILL.md、skills/humanizer-zh/SKILL.md、references/platforms/ 与 references/deck-example.json，然后按其中的全部最新规范（品牌「小汪玩Ai」、v2.4 技术先行去广告化、参考 humanizer-zh 写作并在产图前用 humanizer-zh 独立审稿修改、render_cover.py 浅底大字报 + 视觉复检、每天必用 sau telegram send-note --config <DATE>_telegram.json 推小红书 5 图与文案到 Telegram、7 平台 7 发含今日头条微头条勾选 --first-publish 与公众号仅发 5 图贴图 --no-broadcast、暂停小红书与企鹅号自动化、防重回执），帮我建一个每天北京时间 09:00 准点运行的长期定时任务。
```

