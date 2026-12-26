# 头条号 / 百家号 / 大鱼号 / 企鹅号 / B站专栏资讯流写作模板（`feed-articles` v2.4 技术先行 · 去广告化 · `humanizer-zh` 审稿版）

适配命令：`sau baijiahao upload-article`、`sau toutiao upload-article`、`sau dayu upload-article`、`sau qiehao upload-article`、`sau bilibili upload-article`。

## 平台读者与调性
- **读者画像**：泛科技、职场打工人、效率工具爱好者与数码玩家，刷信息流决定点不点开只要 **0.5 秒**；喜欢既能看清「**省多少钱/省多少事**」，也能刷到「**真有意思的前沿新技术**」的实在干货。
- **核心调性**：实在帮算账的朋友口吻（克制不浮夸）、短段分明（每段不超过 3 行）；**标题与首图先亮具体技术动作/新能力**（防平台推荐算法把「免费/两毛/省XX%」判成软广卖货），**正文里实用类紧接着算清价值账，硬核新鲜事直聊看点与落差、不强行硬拗**；**常见术语（API、开源、Token、显存、ComfyUI 等）直接用、别多嘴解释防臃肿**，仅生僻指标顺手翻成人话，正文照常保留完整型号与关键参数方便检索复现。**严禁把 11–12 篇铺成 4,000 字流水账**！

## 标题与封面约束（v2.3 技术先行 · 去广告化）
- **彻底禁用旧前缀与卖货促销开头**：严禁以「昨日AI圈XX大新动态」开头，**严禁在标题开头或封面大字砸「免费」「两毛」「0元」「只要X元」「省XX%」**！前半句先把技术主角与具体新能力立住，后半句或正文再克制补性价比与成本账。
- **标题长度**：
  - 百家号 / 大鱼号 / 企鹅号（5–50 加权字）：约 24–38 字，例：`DeepSeek正式会点鼠标操作电脑！商汤8轮改图不换脸，昨天这3个AI进展太实用`
  - 今日头条 / B站专栏（**严格 ≤ 30 字**）：例：`DeepSeek会点鼠标了！商汤8轮改图不换脸，附上手避坑`
- **正文开头禁止 `# H1`**：防止信息流编辑器出现双标题。
- **封面（`--theme poster` 浅底大字报风）**：
  - 百家号：`render_cover.py --preset bjh --theme poster`（4:3 1200×900，防裁字）
  - 头条 / 大鱼 / 企鹅 / B站 / 正文首图：`render_cover.py --preset feed --theme poster`（16:9 1280×720）

## 正文结构（目标 1,100–1,600 字，极速高完读！）
1. **开篇 1 句直切重点（15–35 字，严禁冗长套话）**：不要每天复读「昨天 AI 圈连发 N 条，大半离普通人太远……」，直接一句干净领起（例：`帮你筛了昨日 AI 圈最值得关注的 3 个实用更新，其余动态放文末一句话速览。`）或直接抛出头号看点。
2. **文首 16:9 痛点大字报封面**：`![封面图](<DATE>_feed_cover.png)`
3. **Top 3 重点精讲（每条 230–320 字）**：用生活化大白话讲透「以前多烦 → 现在怎么解决（带关键体感数字与来源归因）→ 怎么免费/低成本上手 → 哪些人别踩坑」。不要每条机械贴同一套 `**避坑提醒**：` 粗体模板，自然换句式过渡；没亲手跑过不写「实测」。
4. **顺带一提：另外 N 条一句话听个响（每条 1 句，45–70 字）**：保证当日全部文章 1 篇不漏，直给「谁 + 干啥 + 真实门槛/劝退点」，句式按内容自然变化，避免全篇清一色 `；但……`。
5. **低门槛扣数字互动 + 合规说明**：用「① / ② / ③ 你最想先试哪个？评论区扣个数字」拉动评论；不放任何外链和违禁词，文末注明整理自 `jiazhuangai.com` 对应日期追踪（如实写明信源涵盖官方文档、论文、代码仓库或媒体报道，各项数据为官方/作者/媒体披露，未经独立实测，切勿把媒体爆料笼统写成「均源自官方发布说明」）。
6. **发前 `humanizer-zh` 审稿修订**：完成 `*_feed.md` 与 `*_dayu.md` 初稿后，对照 `skills/humanizer-zh/SKILL.md` 做一轮去 AI 味与事实/归因复核，修订后再走发布命令。

## 大鱼号独立合规稿提醒（必守白名单）
写完 `*_feed_*.md` 后同步派生 `*_dayu_*.md`：
- **严禁任何反引号 `` ` `` 与单星号斜体 `*em*`**（英文型号/参数直接写纯文本或中文引号）；
- 文末来源说明必须用引用块 `> 注：...`；
- 文中第 1 张图为 16:9 `*_feed_cover.png`（配合 `--cover-indices 1`）。

## 五大平台发布与核验命令（已真机验证）

```bash
# 1. 百家号（默认无头，不传 --headless；4:3 封面）
sau baijiahao upload-article --account main \
  --title "<24-38字痛点干货标题>" \
  --content-file <DATE>_feed_昨日AI相关新内容.md \
  --theme simple --cover <DATE>_bjh_cover.png --ai-declaration
sau baijiahao verify --account main --title "<标题前8-12字关键词>" --type news

# 2. 今日头条（日更推荐改用 5 张大字报微头条 `upload-note`；默认有头防 code=7050；按当前偏好勾选 `--first-publish` 声明头条首发，正文需 ≥ 100 字）
DISPLAY=:10.0 XAUTHORITY=/home/agentdesk/.Xauthority sau toutiao upload-note --account main \
  --images 01_cover.png 02_top1.png 03_top2.png 04_top3.png 05_quick_roundup.png \
  --title "<=20字痛点干货标题" \
  --notef note.txt \
  --tags AI工具,人工智能,打工人效率,科技资讯 \
  --declarations ai \
  --first-publish
sau toutiao verify --account main --type weitoutiao --title "<标题前8-12字关键词>"

# （如个别场景需发今日头条长文，仍可用 sau toutiao upload-article --theme plain --cover <DATE>_feed_cover.png --declarations ai）

# 3. 大鱼号（纯无头；不传 --result，取 stdout result_file 做 verify）
sau dayu upload-article --account main \
  --title "<24-38字痛点干货标题>" \
  --content-file <DATE>_dayu_昨日AI相关新内容.md \
  --theme plain --source AI生成 --cover-indices 1 --headless
sau dayu verify --account main --result <result_file.json> --timeout 60 --headless

# 4. 企鹅号（纯无头；单会话不可并发；4 标签各 <= 8 字；注：现阶段定时日更因零阅读暂跳过，CLI 全能力完整保留供按需单发）
sau qiehao upload-article --account main \
  --title "<24-38字痛点干货标题>" \
  --content-file <DATE>_feed_昨日AI相关新内容.md \
  --theme plain --cover <DATE>_feed_cover.png \
  --category 科技 --tags "AI工具,科技资讯,人工智能,效率神器" \
  --declaration ai-assist --headless
sau qiehao verify --account main --title "<标题关键词>" --type article --limit 5

# 5. B站图文/专栏（纯无头；标题建议 <= 30 字；16:9 封面）
sau bilibili upload-article --account main \
  --title "<=30字痛点干货标题" \
  --content-file <DATE>_feed_昨日AI相关新内容.md \
  --theme plain --cover <DATE>_feed_cover.png --ai-declaration --headless
sau bilibili verify --account main --title "<标题关键词>" --limit 5
```
