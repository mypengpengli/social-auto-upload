# 抖音多图卡片图文写作模板（`douyin-note` v2.2 实在算账平衡版）

适配命令：`sau douyin upload-note` + `sau douyin verify --source creator`（详见 `douyin-upload/SKILL.md`）。

## 平台读者与调性
- **读者画像**：左滑图文信息流用户，停留时间极短，第一眼只看**首图超大字看点**，划屏只愿看**大字清爽结论 + 实在避坑**，不看小字说明书。
- **核心调性**：实在帮算账的朋友口吻（克制不浮夸）；实用类先给省钱/省时/免费结论、硬核新鲜事直给反常识看点（不硬拗）；标题少堆陌生英文型号，常见词直接用不啰嗦解释，生僻跑分顺手翻成人话。

## 字段与配图硬性约束
- **标题（严格 ≤ 20 字）**：痛点干货风，严禁「昨日AI新内容」模板开头！例：`AI改图8遍不毁脸！这3个新工具真香`。
- **配图（5 张 `1080×1440` `poster` 大字报套图）**：直接复用 `render_cover.py --cards-json` 生成的 5 张清爽大字报卡片（`01_cover.png` 痛点封面 + `02_top1.png`–`04_top3.png` 单页精讲 + `05_quick_roundup.png` 其余一句话听个响与扣数字互动）。
- **正文 + 5 话题**：正文控制在 **300–500 字**（正文 + 标签总字数 ≤ 1000）；**首行极简不废话**（严禁每天复读「我全翻了一遍、大半离普通人太远」等长套话），一句直切重点后列出 Top 3 实用亮点与避坑，补一句其余放末图速览，最后用「评论区扣 ① / ② / ③」拉动互动。
- **话题标签**：5 个高流量相关标签，如 `AI工具,人工智能,效率神器,科技资讯,开源AI`。
- **自主声明**：每日个人筛选与实话点评默认传 `--declaration 内容为个人观点或见解`。

## 发布与核验命令（纯无头全自动）

```bash
sau douyin upload-note --account main \
  --images 01_cover.png 02_top1.png 03_top2.png 04_top3.png 05_quick_roundup.png \
  --title "<=20字痛点干货标题" \
  --notef note.txt \
  --tags AI工具,人工智能,效率神器,科技资讯,开源AI \
  --declaration 内容为个人观点或见解 \
  --headless

sau douyin verify --account main --source creator --title "<标题关键词>" --headless
```
