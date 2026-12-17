# 小红书图文写作模板（`xiaohongshu` v2.0 痛点大字报版）

适配命令：`sau xiaohongshu upload-note`（详见 `xiaohongshu-upload/SKILL.md`）。

> **现阶段定时日更风控建议（暂时暂停自动脚本，非能力受限）**：本仓库完整保留 `sau xiaohongshu upload-note --draft` 与 `open-draft` 的草稿箱落盘与唤起能力。但根据近期实战反馈，小红书创作者后台对**机房 IP + 自动化浏览器**风控极严，已出现提示「检测到使用脚本自动浏览查看或发布内容」导致封号的情况。因此**暂时建议每日定时任务完全跳过任何 `sau xiaohongshu` 命令（含 `check`/`upload-note`/`verify`/`open-draft`）**，仅自动把下方 5 张 3:4 浅底大字报与短正文生成保存在本地，待账号状态稳定后通过手机 App 或家用宽带普通浏览器手动选图粘贴发布。

## 平台读者与调性
- **读者画像**：重首图点击、强划屏爽感，最反感密密麻麻的小字说明书与机构 PPT；最爱看「**大字直戳痛点 + 帮我筛完只留 3 个真能用的 + 实话劝退别踩坑**」的真人笔记。
- **核心调性**：像懂行朋友私下分享，口语化、短句、少黑话、敢给结论！

## 字段与配图硬性约束
- **标题（严格 ≤ 20 字）**：**痛点干货风**，严禁再用「昨日AI新内容｜...」模板开头！
  - 示例：`AI改图8遍不毁脸！这3个新工具真香`、`写代码额度不够用？3个新工具直接省72%`
- **配图：5 张浅底高对比「大字报」3:4 套图（`1080×1440`，`render_cover.py --cards-json`，`deck.json` 设 `"theme": "poster"`）**
  - **图 1（`01_cover.png`，`type: "poster_cover"`）**：超大 82px 痛点主标题（用 `==关键词==` 荧光高亮）+ 简短副标 + Top 3 狠货剧透条 + 底部钩子「其余 N 条一句话听个响在末页 →」。
  - **图 2–4（`02_top1.png`、`03_top2.png`、`04_top3.png`，`type: "spotlight"`）**：**1 页只精讲 1 个 Top 狠货！** 包含：痛点直击 + 3 个大字核心指标块 + 2 行大白话拆解 + 「普通人怎么上手」绿框 + 「小汪说实话（避坑/劝退）」橙红框。大字清爽，手机一眼扫完。
  - **图 5（`05_quick_roundup.png`，`type: "quick_roundup"`）**：标题「顺带一提：另外 N 条一句话听个响」，每条带绿/黄/红状态小标 + 1 句纯人话（谁 + 干啥 + 劝退点），底部黑底黄字「评论区扣数字 ①/②/③」高互动收尾。
- **正文（280–480 字，正文 + 6 标签务必 ≤ 900 字）**：
  - **开篇禁废话套话**：不要每天复读「昨天 AI 圈更新了 XX 条，我全替你翻了一遍，大半离普通人太远」；首行用 1 句痛点或极简过渡（如 `帮你筛出昨日 AI 圈最值得试的 3 个重点，其余放末图一句话速览👇`）直接进入 Top 3 种草与避坑，结尾用 **扣数字 ① / ② / ③** 引导评论与收藏。
  - 严禁外链、私域导流与绝对化违禁词（如“全网最强”“第一神器”）。
- **话题标签**：5–6 个贴合当天主题 + 泛流量标签，如 `AI工具,人工智能,打工人效率,AI修图,开源AI,科技资讯`。

## 半自动本地草稿箱流程（防风控推荐 `--draft` + `open-draft`）

```bash
# 1. 存入持久化本地草稿箱（cookies/xiaohongshu_<account>_profile，自动核验 草稿箱(>=1)）
sau xiaohongshu upload-note --account main \
  --images 01_cover.png 02_top1.png 03_top2.png 04_top3.png 05_quick_roundup.png \
  --title "<=20字痛点干货标题" \
  --notef note.txt \
  --tags AI工具,人工智能,打工人效率,效率神器,开源AI,科技资讯 \
  --original --draft --headless

# 2. 桌面打开持久化草稿箱，本人点最新第一条草稿手动发布
DISPLAY=:10.0 XAUTHORITY=/home/agentdesk/.Xauthority sau xiaohongshu open-draft --account main --timeout 600
```
