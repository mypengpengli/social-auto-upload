# social-auto-upload

![Python](https://img.shields.io/badge/Python-3.10--3.12-3776AB?logo=python&logoColor=white)
![License](https://img.shields.io/github/license/mypengpengli/social-auto-upload)
![Live Verified](https://img.shields.io/badge/Live%20Verified-9%20Platforms-16A34A)
![Agent Skills](https://img.shields.io/badge/Agent%20Skills-24-0D9488)
![Core Tests](https://img.shields.io/badge/Core%20Tests-211%20Passed-2563EB)

面向中文内容创作者与 AI Agent（Antigravity / Claude Code / Codex / OpenClaw）的**多平台内容自动化发布与核验工具**。提供统一的 `sau` 命令行接口、24 个可插拔 Agent Skills，以及开箱即用的 **9 平台日更生产与错峰并发分发引擎**。

---

## 核心特性

- **9 大中文主流平台真机全链路验证**：覆盖微信公众号、小红书、抖音、快手、百家号、今日头条、大鱼号、企鹅号、Bilibili 图文/专栏，全部经过真实账号「登录 → `check` → 发布/草稿 → 后台 `verify`」端到端闭环验证。
- **发与验闭环（Publish + Read-Only Verify）**：核心平台均内置只读后台核验命令 `sau <platform> verify`，直接抓取创作者后台官方接口并输出结构化 JSON（作品 ID、审核状态、公开链接）；任何超时或状态未知场景下先 `verify` 再决策，杜绝重复发文。
- **深度适配 2026 平台真实 DOM 与风控机制**：全自动填写原创/AI 创作声明、原文链接、封面裁剪、标签与分类；针对高风控平台采用安全半自动设计（公众号自动走完发表设置并关闭群发，仅末步等管理员扫码；小红书使用持久化浏览器配置将草稿落盘本地 IndexedDB，通过 `open-draft` 一键弹窗由本人手点发布）。
- **AI Agent 原生协作与高速并发编排**：内置 [`ai-daily-roundup`](./skills/ai-daily-roundup/SKILL.md) 端到端日更 Skill 与 [`humanizer-zh`](./skills/humanizer-zh/SKILL.md) 中文去 AI 味审稿 Skill——1 次抓取源素材、反幻觉事实层、分平台独立改写提示词、成稿后 `humanizer-zh` 独立审稿修订、Chrome/HTML 零成本高清封面与 3:4 浅底大字报套图渲染、三波错峰并发发布（全量 9 平台压至 **4–5 分钟**）及 3 天自动滚动磁盘清理。
- **原创内容增长**：新增 [`ai-content-growth`](./skills/ai-content-growth/SKILL.md)，从热点和读者问题筛题、核查原始来源、补充真实实测或独立分析，生成长短文草稿并按数据复盘。独立于日更发布流程，无需额外脚本，不自动发帖。
- **跨机零硬编码与严格隐私隔离**：账号会话（`cookies/`）与本机浏览器路径（`conf.py`）严格 `.gitignore` 不入库，克隆仓库即可无缝迁移至新机器或移交给其他 Agent。

---

## 平台支持矩阵

### 核心 9 平台（已真机全链路验证）

| 平台 | CLI 入口 | 已验证形态 | 运行模式 | 声明 / 风控与关键能力 | 后台只读 `verify` | Agent Skill |
| --- | --- | --- | --- | --- | --- | --- |
| **抖音** | `sau douyin` | 3:4 轮播图文 / 视频 | **纯无头零点击** | 6 项自主声明、全图 `N/N` 等待、`--notef`、`--prepare-only` | ✅ `verify --source creator` | [douyin-upload](./skills/douyin-upload/SKILL.md) |
| **快手** | `sau kuaishou` | 3:4 轮播图文 / 视频 | **纯无头零点击** | 4 项作者声明、500 字红线校验、`N/31` 全图等待、`--visibility` | ✅ `verify` | [kuaishou-upload](./skills/kuaishou-upload/SKILL.md) |
| **百家号** | `sau baijiahao` | 图文文章 / 视频 | **纯无头零点击** | MD/HTML/TXT、段间原位插图、4:3 单图封面、`--ai-declaration`、`--draft` | ✅ `verify` | [baijiahao-upload](./skills/baijiahao-upload/SKILL.md) |
| **今日头条** | `sau toutiao` | 图文文章 / 5 图微头条 | **有头零点击**（规避无头 `code=7050`） | 文章与 `upload-note` 多图微头条、自动清旧草稿残图、7 项作品声明、默认关闭首发 | ✅ `verify`（支持 `--type weitoutiao`） | [toutiao-upload](./skills/toutiao-upload/SKILL.md) |
| **大鱼号** | `sau dayu` | 图文文章 / 视频 | **纯无头零点击** | `wmid` 主体绑定、MD `--theme plain`、正文无损哈希校验、单/三封面、`AI生成` | ✅ `verify --result` | [dayu-upload](./skills/dayu-upload/SKILL.md) |
| **企鹅号** | `sau qiehao` | 图文文章 | **纯无头零点击** | `omtoken` 轮转自动落盘、10 项自主声明、自动确认「AI生成声明」弹窗、分类/标签 | ✅ `verify` | [qiehao-upload](./skills/qiehao-upload/SKILL.md) |
| **Bilibili** | `sau bilibili` | 新版图文专栏 / 视频 | **纯无头零点击** | 独立网页会话 `_web.json`、`read-editor` iframe、16:9 封面裁剪、`--ai-declaration` | ✅ `verify`（`opus`+`cv` 合并去重） | [bilibili-upload](./skills/bilibili-upload/SKILL.md) |
| **微信公众号** | `sau wechat` | 图文长文 / 5 图贴图（小绿书） | **半自动**（仅末步管理员扫码） | 长文（`upload-article`）与 `createType=8` 多图贴图（`upload-note`）双支持、`--no-broadcast` | ✅ 发表状态回执与后台校验 | [wechat-upload](./skills/wechat-upload/SKILL.md) |
| **小红书** | `sau xiaohongshu` | 3:4 轮播图文 / 视频 | **半自动防风控**（默认 `--draft` + `open-draft`） | Shadow DOM 穿透、原创/6 项内容声明、持久化 IndexedDB 草稿箱并复核 `草稿箱(≥1)` | ✅ `verify` | [xiaohongshu-upload](./skills/xiaohongshu-upload/SKILL.md) |

<details>
<summary><b>展开查看其余内置平台与视频/海外通道（11 个扩展平台）</b></summary>

| 平台 | CLI 入口 | 支持形态 | Agent Skill | 说明 |
| --- | --- | --- | --- | --- |
| 微信视频号 | `sau tencent` | 视频（支持定时/草稿） | [tencent-upload](./skills/tencent-upload/SKILL.md) | 浏览器自动化上传 |
| 知乎 | `sau zhihu` | 文章 / 视频 | [zhihu-upload](./skills/zhihu-upload/SKILL.md) | 原稿位置插图、视频领域与声明 |
| 雪球 | `sau xueqiu` | 长文 | [xueqiu-upload](./skills/xueqiu-upload/SKILL.md) | HTML/MD/TXT 原位配图与独立封面 |
| 微博 | `sau weibo` | 视频 | [weibo-upload](./skills/weibo-upload/SKILL.md) | 支持自定义封面 |
| 虎扑 | `sau hupu` | 视频 | [hupu-upload](./skills/hupu-upload/SKILL.md) | 支持自定义封面 |
| 支付宝生活号 | `sau alipay` | 视频 | [alipay-upload](./skills/alipay-upload/SKILL.md) | 创作账号检查与视频发布 |
| YouTube | `sau youtube` | 视频 | [youtube-upload](./skills/youtube-upload/SKILL.md) | 浏览器方案，支持公开/不列出/私享与播放列表 |
| Facebook | `sau facebook` | 视频 / 图文 | [facebook-upload](./skills/facebook-upload/SKILL.md) | 支持查询与删除 |
| Facebook Page | `sau facebook-page` | 视频 / 图文（定时） | [meta-upload](./skills/meta-upload/SKILL.md) | 支持北京时间排期与取消 |
| Instagram | `sau instagram` | Reels / 单图 / 轮播 | [instagram-upload](./skills/instagram-upload/SKILL.md) | 支持作品查询与移至最近删除 |
| TikTok | 脚本直连 | 视频 | [tiktok-upload](./skills/tiktok-upload/SKILL.md) | Patchright/Playwright Chrome 上传器 |

</details>

---

## 核心工程实现亮点

1. **微信公众号（[`uploader/wechat_uploader/`](./uploader/wechat_uploader/)）**
   - 登录后轮询等待 DOM 渲染并以 `window.wx.commonData` / `cgiData` 兜底读取昵称，自动关闭 `.education-dialog` 与合规气泡；精确隔离标题与正文两个 ProseMirror 实例。
   - 自动完成封面悬停上传与两步裁剪、摘要 `keyup` 触发、`--originality original`（自动勾选原创协议）、7 项 `--creation-source`、`--origin-url` 原文链接以及 `--no-broadcast` 群发开关复核；停在管理员扫码步时自动保存 `.qr.png`。
2. **小红书（[`uploader/xiaohongshu_uploader/`](./uploader/xiaohongshu_uploader/)）**
   - 穿透新版 `<xhs-publish-btn>` 阴影 DOM 并使用有界发布等待；支持真正意义上的 `--original` 原创声明与 6 项 `--declaration` 内容类型声明。
   - 针对小红书网页版「暂存离开」仅写入本地 `IndexedDB`（`draft-database-v1`、不同步手机 App）的特性，`--draft` 自动使用持久化目录 `cookies/xiaohongshu_<account>_profile` 同步 Cookie、校验保存成功提示并在刷新后确认 `草稿箱(≥1)`；配套 `sau xiaohongshu open-draft` 一键唤起对应桌面浏览器并展开草稿箱供本人手动发布。
3. **抖音与快手 3:4 轮播图文（[`douyin_uploader/`](./uploader/douyin_uploader/) · [`ks_uploader/`](./uploader/ks_uploader/)）**
   - 适配 2026 版抖音图文标题选择器、遮挡浮层自动清理与 6 项自主声明，新增复用浏览器 Cookie 的创作者中心只读 `verify --source creator`（也兼容官方 `douyin-open-cli`）。
   - 快手图文适配无独立标题的单 500 字 `#work-description-edit` 编辑器，发前校验字数与图片数量、等待 `N/31` 上传完成、自动展开下拉勾选作者声明，消除原无限发布循环并新增 `/rest/cp/works/v2/video/pc/photo/list` 只读 `verify`。
4. **百家号、今日头条、大鱼号、企鹅号与 B站专栏**
   - **百家号**（[`baijiahao_uploader/article.py`](./uploader/baijiahao_uploader/article.py)）：Lexical 标题 + UEditor v2 正文原位插图 + 4:3 封面兼容自动草稿恢复态 + `/pcui/article/lists` 只读核验。
   - **今日头条**（[`toutiao_uploader/`](./uploader/toutiao_uploader/)）：完整新增 `login/check/upload-article/verify`，默认有头规避无头 `code=7050`，区分自动草稿（`save=0`）与正式发布（`save=1`），`verify` 统一拉取全量作品流并按 `content_type` 过滤。
   - **大鱼号**（[`dayu_uploader/`](./uploader/dayu_uploader/)）：`wmid` 主体校验、HTML/MD 白名单预检、正文 `text_sha256` / `structure_sha256` 无损比对与后台结果查询。
   - **企鹅号**（[`qiehao_uploader/`](./uploader/qiehao_uploader/)）：完整新增 `om.qq.com` 全链路，每次操作自动持久化服务端轮转的新 `omtoken`，并自动提交 2026 版「AI生成声明」二次确认弹窗。
   - **Bilibili 图文/专栏**（[`bilibili_uploader/`](./uploader/bilibili_uploader/)）：在完整保留 `biliup` 视频投稿的基础上，独立隔离网页会话 `cookies/bilibili_<account>_web.json`（强制 `zh-CN`），适配 `read-editor` iframe、`upload_bfs` 原位插图、16:9 封面裁剪弹窗与提交成功模态识别，`verify` 合并 `creationlist` 与 `article/list` 双接口按 `opus_id`/`cv_id` 去重。

---

## 内置 AI 日更生产与 9 平台高速编排（`ai-daily-roundup`）

仓库内置完整可迁移的日更 Skill：[`skills/ai-daily-roundup/SKILL.md`](./skills/ai-daily-roundup/SKILL.md)，适合搭配定时任务或任意 Agent 每天自动完成「抓素材 → 差异化改写 → 产图 → 9 平台发布 → 核验 → 清理」：

```mermaid
flowchart LR
    A["1. fetch_daily.py<br/>抓取昨日全量素材 + 3天自动清理"] --> B["2. 统一反幻觉事实层<br/>分平台独立提示词起草"]
    B --> B2["2.5 humanizer-zh 审稿修订<br/>去 AI 味 + 事实/归因保真复核"]
    B2 --> C["3. render_cover.py + 字数机检<br/>2.35:1 / 4:3 / 16:9 / 3:4 大字报套图"]
    C --> D["4. 并发 check (~15s)<br/>活跃平台会话预检"]
    D --> E["5. 三波错峰发布<br/>W1 无头并发 -> W2 无头并发 -> W3 有头串行"]
    E --> F["6. 并发 verify (~15s)<br/>结构化回执 + Telegram 小红书推送"]
```

### 三波错峰并发策略（将多平台全量耗时压至 ~4–5 分钟）

> **现阶段定时日更实战经验建议（非能力受限）**：本仓库完整支持全部 9 平台（含公众号长文 + 贴图双发、企鹅号图文、小红书本地草稿箱半自动发布）；但基于近期实战反馈，**当前定时任务默认按 7 平台 7 发 + 每日必推小红书素材至 Telegram 执行**（品牌统一 `小汪玩Ai`）：
> - **微信公众号**：近期实测推荐流中 **5 图大字报贴图（小绿书，`upload-note`）阅读量明显优于纯长文**，定时任务默认只发贴图（`--no-broadcast`），长文在有需要时随时单独发；
> - **今日头条**：日更默认发 **5 图微头条（`upload-note`）并勾选 `--first-publish`（头条首发，要求正文 ≥ 100 字）**，搭配 `--declarations ai`；
> - **小红书**：近期机房 IP + 自动化浏览器易触发小红书创作者后台「脚本自动浏览/发布」封号风控，定时任务跳过所有 `sau xiaohongshu` 命令，改为产图与视觉复检通过后**每天必用** `sau telegram send-note --config <DATE>_telegram.json`（免 `python` 包装与引号，审批端一次「始终允许」后可按前缀自动放行；亦兼容便携脚本 `scripts/send_telegram.py`）将 5 张大字报套图与可复制标题正文标签推送至 Telegram，方便手机 App 直接存图粘贴发布；
> - **企鹅号**：近期实测自然推荐流量极低（连续零阅读）且需单独维护登录态，定时任务跳过 `sau qiehao`，完整发布与核验能力保留供有需要时随时调用。

1. **并发 `check`（~15s）**：只读会话检查并发执行（定时默认检查 7 个活跃平台，暂跳过小红书与企鹅号）。
2. **集中产图 + Python 红线机检 + 视觉抽查（~12s）**：一次性渲染 2.0 浅底大字报封面与 5 张 3:4 清爽套图（JSON 字段样板见 [`skills/ai-daily-roundup/references/deck-example.json`](./skills/ai-daily-roundup/references/deck-example.json)），由脚本校验各平台标题/正文字数与大鱼号禁用标签，再逐张看图确认无断高亮、无拆词、无孤行后立即推送 Telegram。
3. **三波错峰发布**（避免同时拉起过多 Chrome 导致 CPU 抖动超时）：
   - **Wave 1（纯无头 3 并发）**：`douyin` + `kuaishou` + `baijiahao`（按需启用小红书脚本时可加入 `xiaohongshu --draft`）
   - **Wave 2（纯无头 2 并发）**：`dayu` + `bilibili`（按需恢复企鹅号时可加入 `qiehao`）
   - **Wave 3（有头错峰串行，`DISPLAY=:10.0`）**：先 `toutiao upload-note --declarations ai --first-publish`（5 图微头条勾选首发）→ 后 `wechat upload-note --no-broadcast`（5 图贴图，停在管理员扫码步；按需发长文时可加跑 `wechat upload-article`）
4. **零等待并行 `verify`（~15s）**：等待微信扫码的同时后台并发核验 6 个全自动平台回执（按需启用小红书流时可于微信完成后执行 `sau xiaohongshu open-draft`）。

---

## 换 AI / 新 Agent 一键接手提示词（直接复制）

如果你换了一个全新的 AI 工具或会话（Antigravity / Claude Code / Codex / OpenClaw / Cursor 等），不用重新口头解释所有习惯，直接把下面这段提示词发给它，它就会**自己去探索仓库里的规则、各平台提示词和出图脚本**，保证文风、浅底大字报样式和平台开关完全一致：

### 一键自探索执行提示词（立刻跑一次）

```text
请先自己完整阅读本仓库里的以下文件，摸清我当前的全部写作风格、审稿规范、出图样式与平台设置，再执行今天的 AI 日报分发（账号 main，品牌「小汪玩Ai」，工作目录 /data/agentdesk/ai-daily）：
1. skills/ai-daily-roundup/SKILL.md（总控规则、v2.4 技术先行/去广告化、humanizer-zh 审稿闭环、当前 7 平台开关与三波编排）
2. skills/humanizer-zh/SKILL.md（中文去 AI 味与事实/归因保真审稿规范，写稿参考 + 成稿后独立审稿修订必用）
3. skills/ai-daily-roundup/references/platforms/ 下全部平台写作模板
4. skills/ai-daily-roundup/references/deck-example.json（5 张 3:4 浅底大字报字段样板）
5. skills/ai-daily-roundup/scripts/render_cover.py 与 scripts/send_telegram.py
6. 对应平台的 skills/*-upload/SKILL.md

执行时务必严守以下当前设置：
- 汇总北京时间昨天 jiazhuangai.com 全部文章，先查防重回执；
- 品牌和作者统一用「小汪玩Ai」，参考 humanizer-zh 写作（严禁伪造「实测」、保留论文自报/官方声称归因、严禁 AI 套话与机械骨架复读），标题先讲具体技术能力不砸价格促销词，末页全保留其余条目且标题不写「说人话」；
- 初稿完成后先用 humanizer-zh 独立审核全部文稿与卡片文案并按意见修改，再做事实/红线机检与出图；
- 用 render_cover.py 渲染 4:3 / 16:9 封面与 5 张 3:4 浅底大字报，并逐张看图复检（无断高亮、无拆词、无孤行、无溢出）；
- 视觉通过后每天必写入 <DATE>_telegram.json 并运行 sau telegram send-note --config <DATE>_telegram.json 把小红书 5 图与可复制文案推到我的 Telegram（严禁执行任何 sau xiaohongshu 命令）；
- 企鹅号暂停跳过；微信公众号只发 5 图贴图（--no-broadcast 不发长文）；今日头条发 5 图微头条并务必勾选 --first-publish（头条首发）；其余抖音图文、快手图文、百家号、大鱼号、B站专栏三波错峰发布并逐一 verify 核验，最后落盘防重回执。
```

### 一键配置每日 09:00 定时任务提示词（换新 AI 建定时任务）

```text
请先通读本仓库的 skills/ai-daily-roundup/SKILL.md、skills/humanizer-zh/SKILL.md、skills/ai-daily-roundup/references/platforms/ 和 skills/ai-daily-roundup/references/deck-example.json，然后严格按里面的最新规则（品牌「小汪玩Ai」、v2.4 技术先行去广告化、参考 humanizer-zh 写作并在产图前用 humanizer-zh 独立审稿修改、render_cover.py 浅底大字报与视觉复检、每天必用 sau telegram send-note --config <DATE>_telegram.json 推小红书 5 图与文案到 Telegram、7 平台 7 发含今日头条微头条勾选 --first-publish 与公众号仅发 5 图贴图 --no-broadcast、暂停小红书与企鹅号自动化、防重回执），帮我创建一个每天北京时间 09:00 准点运行的长期定时任务。
```

### 配置与样式文件地图（新 AI 自探索路径）

| 管什么 | 仓库内文件位置 | 作用 |
| --- | --- | --- |
| **总控规则 & 平台开关** | [`skills/ai-daily-roundup/SKILL.md`](./skills/ai-daily-roundup/SKILL.md) | 写作原则、禁用词表、7 平台开关、三波编排与避坑速查 |
| **中文去 AI 味审稿** | [`skills/humanizer-zh/SKILL.md`](./skills/humanizer-zh/SKILL.md) | 4 级保真约束 + A–F 31 条检查点，用于写稿参考与发前独立审稿修订 |
| **各平台独立文风** | [`skills/ai-daily-roundup/references/platforms/`](./skills/ai-daily-roundup/references/platforms/) | 公众号、小红书、抖音、快手、资讯流 5 套独立写作模板 |
| **5 卡套图 JSON 样板** | [`skills/ai-daily-roundup/references/deck-example.json`](./skills/ai-daily-roundup/references/deck-example.json) | 01 封面 + 02–04 单页精讲 + 05 末页速览完整字段范本 |
| **封面与大字报渲染器** | [`skills/ai-daily-roundup/scripts/render_cover.py`](./skills/ai-daily-roundup/scripts/render_cover.py) | HTML/CSS 像素级锁定浅奶油底配色、高亮、字体与 5 档自适应排版 |
| **素材抓取 & Telegram 推送** | [`fetch_daily.py`](./skills/ai-daily-roundup/scripts/fetch_daily.py) · [`send_telegram.py`](./skills/ai-daily-roundup/scripts/send_telegram.py) | 北京时间昨日抓取、3 天滚动清理、小红书素材每日自动推 Telegram |

---

## 快速开始（安装与跨机部署）

### 环境要求

- Python `3.10 – 3.12`（推荐使用 [`uv`](https://docs.astral.sh/uv/)）
- Google Chrome / Chromium（Patchright 复用本机浏览器）
- Node.js `22+`（仅在使用 Markdown 主题渲染 `sau article setup` 时需要）

### 1. 克隆并安装依赖

```bash
git clone https://github.com/mypengpengli/social-auto-upload.git
cd social-auto-upload
uv sync
```

### 2. 配置本机 Chrome 路径

```bash
cp conf.example.py conf.py
```

编辑 `conf.py`（已被 `.gitignore` 忽略），将 `LOCAL_CHROME_PATH` 指向本机 Chrome 可执行文件，例如：
- Linux: `/usr/bin/google-chrome`
- macOS: `/Applications/Google Chrome.app/Contents/MacOS/Google Chrome`

### 3. 将 `sau` 与 Agent Skills 接入本地环境

```bash
# 可选：将 sau 命令加入 PATH
mkdir -p ~/.local/bin
ln -sf "$(pwd)/.venv/bin/sau" ~/.local/bin/sau

# 可选：首次使用 Markdown 渲染主题时安装渲染依赖
sau article setup

# 将仓库内 24 个 Agent Skills 软链到你的 Agent 配置目录（以 Antigravity 为例）
mkdir -p ~/.gemini/config/skills
for d in "$(pwd)"/skills/*/; do
  ln -sfn "$d" ~/.gemini/config/skills/"$(basename "$d")"
done
```

> **Linux 桌面提示**：执行需要可视化界面的命令（`login`、`toutiao upload-article`、`wechat upload-article`、`xiaohongshu open-draft`）时，请确保终端已设置 `DISPLAY` 与 `XAUTHORITY`（如 `DISPLAY=:10.0`）。纯无头平台发布与全部 `check`/`verify` 无需桌面环境。

---

## 常用 CLI 速查

### 1. 首次登录与 9 平台一键并发体检

```bash
# 按需扫码/交互登录一次，会话保存于 cookies/<platform>_<account>.json
sau wechat login --account main
sau xiaohongshu login --account main
sau douyin login --account main
sau kuaishou login --account main
sau baijiahao login --account main
sau toutiao login --account main
sau dayu login --account main
sau qiehao login --account main
sau bilibili web-login --account main

# 一键并发检查全部 9 个平台会话状态（~15 秒完成）
for cmd in "wechat check" "xiaohongshu check" "douyin check" "kuaishou check" \
           "baijiahao check" "toutiao check" "dayu check" "qiehao check" "bilibili web-check"; do
  (out=$(sau $cmd --account main 2>&1); echo "=== $cmd === $(echo "$out" | tail -n 1)") &
done
wait
```

### 2. 长文 / 资讯流发布（Markdown / HTML / TXT）

```bash
# 微信公众号 5 图贴图（日更默认推荐，不群发，仅末步等待管理员扫码）
sau wechat upload-note --account main \
  --images ./cards/01_cover.png ./cards/02_top1.png ./cards/03_top2.png ./cards/04_top3.png ./cards/05_quick_roundup.png \
  --title "混元一图建3D！Kimi小模型跑平旗舰" \
  --notef ./drafts/short_note.txt \
  --tags "AI工具,人工智能,打工人效率,开源AI,科技资讯,效率神器" \
  --creation-source none --no-broadcast

# 微信公众号长文（按需单发，全自动填完所有字段并关闭群发，仅末步等扫码）
sau wechat upload-article --account main \
  --title "混元一图建可编辑3D！Kimi小模型跑平旗舰，附上手避坑" \
  --content-file ./drafts/wechat.md \
  --digest "一句话核心看点" --author "小汪玩Ai" \
  --cover ./drafts/wechat_cover.png \
  --originality original --creation-source none \
  --origin-url "https://jiazhuangai.com/" --no-broadcast

# 百家号（纯无头，4:3 封面 + AI 声明）
sau baijiahao upload-article --account main \
  --title "腾讯混元一图建可编辑3D世界！Kimi小模型跑平旗舰，81MB语音手机离线跑" \
  --content-file ./drafts/feed.md --theme simple \
  --cover ./drafts/bjh_cover.png --ai-declaration

# 今日头条 5 图微头条（日更推荐，自动有头防 code=7050，勾选 --first-publish 声明头条首发）
sau toutiao upload-note --account main \
  --images ./cards/01_cover.png ./cards/02_top1.png ./cards/03_top2.png ./cards/04_top3.png ./cards/05_quick_roundup.png \
  --title "混元一图建3D！Kimi小模型跑平旗舰" \
  --notef ./drafts/short_note.txt \
  --tags "AI工具,人工智能,打工人效率,科技资讯" \
  --declarations ai --first-publish

# 大鱼号（纯无头，正文不含反引号 code / 单星号 em 标签）
sau dayu upload-article --account main \
  --title "腾讯混元一图建可编辑3D世界！Kimi小模型跑平旗舰，81MB语音手机离线跑" \
  --content-file ./drafts/dayu.md --theme plain \
  --source "AI生成" --cover-indices 1 --headless

# 企鹅号（纯无头，按需单发，自动处理 omtoken 轮转与 AI 生成声明确认弹窗）
sau qiehao upload-article --account main \
  --title "腾讯混元一图建可编辑3D世界！Kimi小模型跑平旗舰，81MB语音手机离线跑" \
  --content-file ./drafts/feed.md --theme plain \
  --cover ./drafts/feed_cover.png --category "科技" --tags "AI工具,科技资讯,人工智能,效率神器" \
  --declaration ai-assist --headless

# Bilibili 新版图文/专栏（纯无头，标题 <=30 字，16:9 封面自动确认裁剪弹窗）
sau bilibili upload-article --account main \
  --title "混元一图建可编辑3D！Kimi小模型跑平旗舰，附3个真坑" \
  --content-file ./drafts/feed.md --theme plain \
  --cover ./drafts/feed_cover.png --ai-declaration --headless
```

### 3. 3:4 轮播图文发布（抖音 / 快手 / 小红书）

```bash
# 抖音图文（纯无头，标题 <=20 字）
sau douyin upload-note --account main \
  --images ./cards/01_cover.png ./cards/02_top1.png ./cards/03_top2.png ./cards/04_top3.png ./cards/05_quick_roundup.png \
  --title "混元一图建3D！Kimi小模型跑平旗舰" --notef ./drafts/short_note.txt \
  --tags "AI工具,人工智能,效率神器,科技资讯,开源AI" --declaration 内容为个人观点或见解 --headless

# 快手图文（纯无头，单描述框 UTF-16 <=500 字含 3 话题）
sau kuaishou upload-note --account main \
  --images ./cards/01_cover.png ./cards/02_top1.png ./cards/03_top2.png ./cards/04_top3.png ./cards/05_quick_roundup.png \
  --notef ./drafts/kuaishou_note.txt --tags "AI工具,效率神器,科技资讯" --declaration personal --headless

# 小红书素材每日推送至 Telegram（防风控推荐：单命令无引号免重复审批，手机存图粘贴手动发）
sau telegram send-note --config ./drafts/2026-12-23_telegram.json

# 小红书图文半自动草稿箱（按需启用时使用：先 --draft 落盘本地 IndexedDB，再弹窗手点发布）
sau xiaohongshu upload-note --account main \
  --images ./cards/01_cover.png ./cards/02_top1.png ./cards/03_top2.png ./cards/04_top3.png ./cards/05_quick_roundup.png \
  --title "混元一图建3D！Kimi小模型跑平旗舰" --notef ./drafts/short_note.txt \
  --tags "AI工具,人工智能,打工人效率,开源AI,科技资讯,效率神器" --original --draft
sau xiaohongshu open-draft --account main
```

### 4. 只读后台核验 `verify`

```bash
sau douyin verify --account main --source creator --title "昨日AI"
sau kuaishou verify --account main --title "昨日AI"
sau baijiahao verify --account main --title "昨日AI"
sau toutiao verify --account main --type article --title "昨日AI"
sau dayu verify --account main --result ./dayu_result.json
sau qiehao verify --account main --title "昨日AI"
sau bilibili verify --account main --title "昨日AI"
sau xiaohongshu verify --account main --title "昨日AI"
```

更多完整参数（视频发布、定时排期、代理配置、Markdown 渲染主题等）见 [`docs/CLI.md`](./docs/CLI.md) 与各平台 [`skills/*/SKILL.md`](./skills/social-auto-upload/SKILL.md)。

---

## 项目结构与测试

```text
social-auto-upload/
├── sau_cli.py                 # 统一 CLI 主入口
├── sau_commands/              # 按平台拆分的命令参数注册与分发（20 个模块）
├── uploader/                  # 各平台浏览器自动化登录、发布与只读核验实现
├── skills/                    # 24 个 Agent Skills（含总路由 + ai-daily-roundup + humanizer-zh + ai-content-growth + 20 平台 Skill）
├── utils/                     # 浏览器上下文、Markdown 主题渲染、通用工具
├── tests/                     # 单元测试套件（含 98 项核心回归单测）
├── docs/                      # 安装、CLI、排版与平台专题文档
├── conf.example.py            # 本机配置模板（复制为 conf.py，不入库）
└── cookies/                   # 本地账号会话与持久化配置目录（严格 gitignored）
```

### 运行核心回归测试

```bash
.venv/bin/python -m unittest \
  tests/test_wechat_uploader.py \
  tests/test_xiaohongshu_uploader.py \
  tests/test_douyin_declaration.py \
  tests/test_baijiahao_article.py \
  tests/test_toutiao_article.py \
  tests/test_kuaishou_note.py \
  tests/test_qiehao_article.py \
  tests/test_bilibili_article.py \
  tests/test_sau_bilibili_cli.py \
  tests/test_ai_daily_cleanup.py \
  tests/test_sau_browser_cli.py -v
```

---

## 安全与风控约定

- **凭证严格本地隔离**：`conf.py`、`cookies/*.json`、`cookies/*_profile/`、`logs/` 均在 `.gitignore` 中排除，切勿提交到仓库。
- **尊重平台验证机制**：不尝试绕过验证码、短信验证或管理员扫码确认；高风控平台优先使用 `--draft` / `--prepare-only` 预检。
- **先验后发**：当发布命令出现网络超时或状态未明时，务必先运行对应平台 `sau <platform> verify` 确认是否已入库，禁止盲目自动重试。

---

## 致谢与开源协议

- 本仓库主体遵循 [MIT License](./LICENSE) 开源；`skills/` 目录下的自研 Agent Skills 按各自 `SKILL.md` frontmatter 声明遵循 `MIT-0`，内置的 [`skills/humanizer-zh`](./skills/humanizer-zh/) 源自 [op7418/Humanizer-zh](https://github.com/op7418/Humanizer-zh) 并保留其原始 [MIT License](./skills/humanizer-zh/LICENSE)。
- 本项目基于开源仓库 [dreammis/social-auto-upload](https://github.com/dreammis/social-auto-upload) 演进开发，Bilibili 视频上传能力接入了开源项目 [biliup/biliup](https://github.com/biliup/biliup)，中文去 AI 味审稿能力集成了 [op7418/Humanizer-zh](https://github.com/op7418/Humanizer-zh)，特此致谢原作者及社区贡献者。
