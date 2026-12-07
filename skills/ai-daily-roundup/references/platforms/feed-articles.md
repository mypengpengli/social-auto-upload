# 头条号 / 百家号 / 大鱼号 / 企鹅号 / B站专栏资讯流写作模板（`feed-articles`）

适配命令：`sau baijiahao upload-article`（详见 `baijiahao-upload/SKILL.md`）、`sau toutiao upload-article`、`sau dayu upload-article`、`sau qiehao upload-article`、`sau bilibili upload-article`。

## 平台读者与调性
- **读者画像**：泛科技、泛互联网与职场普通读者，在推荐信息流中刷到标题点进来，对纯学术术语耐心有限，最关心「**大厂出了什么新招、普通人/打工人能不能用、省了多少钱或时间**」。
- **核心调性**：通俗直白、节奏明快、先抛结果再解释；所有专业黑话必须顺手翻译成大白话（如把 `KV 缓存` 解释为“模型记住前面画面的显存开销”，把 `Apache 2.0` 解释为“免费开源、能直接商用”）。

## 字段与配图约束
- **标题**：18–32 字（百家号支持 2–64 字，头条号一般 ≤ 30 字），抓大厂名 + 强体感数字 + 悬念/对比，避免堆砌一串英文型号（例：`昨日AI圈11大新动态：阿里开源低价新模型，英伟达视频显存降近8倍`）。正文原稿开头**不要重复写 `# H1` 标题**，以免在编辑器里出现双标题。
- **封面**：
  - 百家号单图封面预览为 **4:3**，推荐使用 `render_cover.py --preset bjh`（1200×900），避免 16:9 横图左右边缘文字被 4:3 裁剪框切字；
  - 头条号 / 大鱼号 / 正文插图使用 16:9 高清横图（`render_cover.py --preset feed`，1280×720）。
- **段落节奏**：每段 **不超过 3–4 行**，多用加粗小标题与短句，避免大段密密麻麻的纯文字墙。

## 正文结构（目标 1,400–2,400 字）
1. **开篇 3 行直接抛看点**：一句话概括昨天 AI 圈最热闹的 2–3 件大事，直接留住信息流读者。
2. **重点领读（挑最贴近大众/大厂的 3–4 条稍微展开）**：用生活化类比讲清为什么值得关注、普通人或中小团队用起来有什么门槛。
3. **其余版块一句话速览（保证当日全部文章覆盖，不注水）**：按「图像生成与 3D 空间」「语音与视觉开源工具」「具身机器人与生物 AI」合并为 3 个大块，每条控制在 80–130 字，说清「谁发的 + 干啥用 + 有啥限制」。
4. **结尾互动与合规**：用接地气的问题引导评论（如“这些新工具里，你最期待哪个先用进自己的工作流？”）；严禁放外部跳转链接、微信号或夸大诱导词，注明整理自 `jiazhuangai.com` 对应日期报道。

## 百家号发布与核验命令（已真机验证）

```bash
# 1. 检查登录态
sau baijiahao check --account main

# 2. 发布图文文章（自动粘贴 Markdown 排版、上传正文图、上传 4:3 封面并勾选 AI 声明）
sau baijiahao upload-article \
  --account main \
  --title "昨日AI圈11大新动态：阿里开源低价新模型，英伟达视频显存降近8倍" \
  --content-file 2026-12-05_feed_昨日AI相关新内容.md \
  --theme simple \
  --cover 2026-12-05_bjh_cover.png \
  --ai-declaration

# 3. 后台只读核验
sau baijiahao verify --account main --title "昨日AI圈11大新动态" --type news
```

## 今日头条发布与核验命令（已真机验证）

```bash
# 1. 检查登录态（无头）
sau toutiao check --account main

# 2. 发布图文文章（默认有头防 code=7050；标题 <= 30 字，--theme plain 保留头条原生排版，AI 自主勾选作品声明，不误勾「头条首发」）
DISPLAY=:10.0 XAUTHORITY=/home/agentdesk/.Xauthority sau toutiao upload-article \
  --account main \
  --title "昨日AI圈11大动态：阿里开源低价模型，英伟达显存降近8倍" \
  --content-file 2026-12-05_feed_昨日AI相关新内容.md \
  --theme plain \
  --cover 2026-12-05_feed_cover.png \
  --declarations ai

# 3. 后台只读核验（无头）
sau toutiao verify --account main --title "昨日AI圈11大动态" --type article
```

## 大鱼号发布与核验命令（已真机验证，全自动纯无头运行）

> **大鱼号 Markdown 格式白名单提醒（实机踩坑）**：`sau dayu upload-article` 发前严格校验 HTML 标签白名单，**不允许行内反引号代码（`code`）与斜体（`em`）**。写大鱼号稿件时，英文参数名/协议名请直接写纯文本或中文引号，文末来源注明用引用块 `> 注：...`（不要用 `*注：...*`）；`--theme plain` 可保留大鱼号原生竖线二级标题，且自动通过 `text_sha256` / `structure_sha256` 无损校验。

```bash
# 1. 检查登录态与主体绑定（无头）
sau dayu check --account main

# 2. 发布图文文章（纯无头，--cover-indices 1 取正文第 1 张 16:9 封面图，AI 自主选「AI生成」来源）
sau dayu upload-article \
  --account main \
  --title "昨日AI圈11大新动态：阿里开源低价新模型，英伟达视频显存降近8倍" \
  --content-file 2026-12-05_dayu_昨日AI相关新内容.md \
  --theme plain \
  --source AI生成 \
  --cover-indices 1 \
  --headless

# 3. 只读核验原作品状态（按结果文件或 content_id 查询）
sau dayu verify --account main --result <result_file.json> --timeout 60 --headless
```

## 企鹅号发布与核验命令（已真机验证，全自动纯无头运行）

```bash
# 1. 检查登录态（纯无头，自动回写轮转后的 omtoken）
sau qiehao check --account main

# 2. 发布图文文章（纯无头，自动填写标题、Markdown 正文与插图、单图封面、分类、标签与自主声明，并自动确认「AI生成声明」素材弹窗）
sau qiehao upload-article \
  --account main \
  --title "昨日AI圈11大新动态：阿里开源低价新模型，英伟达视频显存降近8倍" \
  --content-file 2026-12-05_feed_昨日AI相关新内容.md \
  --theme plain \
  --cover 2026-12-05_feed_cover.png \
  --category 科技 \
  --tags "AI日报,开源大模型,科技资讯,人工智能" \
  --declaration ai-assist \
  --headless

# 3. 后台只读核验（纯无头）
sau qiehao verify --account main --title "昨日AI圈11大新动态" --type article
```

## B站新版图文 / 专栏发布与核验命令（已真机验证，全自动纯无头运行）

> **说明**：B站网页端凭证存放在 `cookies/bilibili_<account>_web.json`（与 `biliup` 视频登录隔离）；标题 1–50 字（建议 ≤ 30 字），自定义封面使用 16:9 横图（`render_cover.py --preset feed`，1280×720），程序会自动在「选择封面的截取位置」弹窗点击「确定」并勾选「AI辅助创作声明」。

```bash
# 1. 检查网页端登录态（纯无头）
sau bilibili web-check --account main

# 2. 发布新版图文/专栏（纯无头，自动填标题、Markdown 正文与插图、16:9 自定义封面裁剪、勾选 AI 辅助创作声明）
sau bilibili upload-article \
  --account main \
  --title "昨日AI圈11大动态：阿里开源低价模型，英伟达显存降近8倍" \
  --content-file 2026-12-05_feed_昨日AI相关新内容.md \
  --theme plain \
  --cover 2026-12-05_feed_cover.png \
  --ai-declaration \
  --headless

# 3. 后台只读核验（纯无头，合并 opus_id 与 cv_id）
sau bilibili verify --account main --title "昨日AI圈11大动态"
```
