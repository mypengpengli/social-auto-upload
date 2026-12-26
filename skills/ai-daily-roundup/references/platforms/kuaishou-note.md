# 快手多图卡片图文写作模板（`kuaishou-note` v2.4 技术先行 · 去广告化 · `humanizer-zh` 审稿版）

适配命令：`sau kuaishou upload-note` + `sau kuaishou verify`（详见 `kuaishou-upload/SKILL.md`）。

## 平台读者与调性
- **读者画像**：快手老铁偏爱直爽大白话、实在算账（省钱/免费/提效）和“有意思的真东西 + 别踩坑的实在话”。
- **核心调性**：接地气、开门见山、克制真诚不画大饼；**首行与首图先说技术新本事**（不像卖货打广告），正文里实用类紧接着把省钱/免费/提效账算明白，纯技术新鲜事直接说好玩/厉害在哪（不硬拗）；常见词直接用不啰嗦，生僻缩写顺手翻成人话；发前随全套文案过一遍 `skills/humanizer-zh/SKILL.md` 审稿修订，保留归因且不堆叠夸张动词。

## 字段硬性约束（2026 实测）
- **无独立标题框，单一「作品描述」硬上限 `500` 字（UTF-16，含换行与 3 话题，Emoji 算 2 字）**：
  - 正文控制在 **320–390 字**，确保加上 3 个话题标签后总 UTF-16 ≤ 460（稳在 500 线内）。
  - 第一行直接充当**技术新能力钩子句**（禁用「昨日AI圈XX大新动态」模板开头，也别在开头砸「免费/两毛/只要X元」防判软广，例：`DeepSeek会点鼠标了！帮你筛出昨日AI圈最值得看的3个技术更新👇`）。
  - 紧跟 Top 3 一句话重点 + 避坑，补一句其余 N 条在末图一句话听个响，结尾让老铁**评论区扣数字 ①/②/③**。
- **配图（5 张 `1080×1440` `poster` 大字报套图）**：直接复用 `render_cover.py --cards-json` 生成的 5 张清爽大字卡片，快手默认以第 1 张超大字痛点卡作封面。
- **话题标签**：最多 **3 个**，如 `AI工具,效率神器,科技资讯`。
- **作者声明**：默认传 `--declaration personal`（个人观点，仅供参考）或 `--declaration ai`（按当篇性质自主选择；若为个人筛评与避坑推荐，优先 `--declaration personal` 或按账号约定保持一致）。

## 发布与核验命令（纯无头全自动）

```bash
sau kuaishou upload-note --account main \
  --images 01_cover.png 02_top1.png 03_top2.png 04_top3.png 05_quick_roundup.png \
  --notef note.txt \
  --tags AI工具,效率神器,科技资讯 \
  --declaration personal \
  --headless

sau kuaishou verify --account main --title "<描述首行前8-12字>" --limit 5
```
