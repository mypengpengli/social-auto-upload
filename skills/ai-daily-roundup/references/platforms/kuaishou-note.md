# 快手多图卡片图文写作模板（`kuaishou-note`）

适配命令：`sau kuaishou upload-note` + `sau kuaishou verify`（详见 `kuaishou-upload/SKILL.md`）。

## 平台读者与调性
- **读者画像**：快手老铁与短视频/图文信息流用户，偏好直给结论、接地气的大白话、清晰编号重点以及“普通人能不能直接上手/避什么坑”的实用信息。
- **核心调性**：直接、利落、数字先行、不堆英文术语；核心深度拆解全部放进 **3:4 竖版轮播套图**（快手官方推荐 3:4 竖版图片，可直接复用 `render_cover.py --cards-json` 生成的 `1080×1440` 高密度卡片），作品描述区精炼抓重点并引导收藏与评论互动。

## 字段硬性约束（2026 实测）
- **无独立标题框，只有一个「作品描述」输入框（硬上限 `500` 字，含换行与话题标签，且 Emoji 按 2 字符计）**：
  - 建议正文控制在 **360–440 字**，预留 3 个话题标签空间（确保编辑器计数 `≤ 500/500`，CLI 会在发前校验上限）。
  - 第一行直接充当“钩子标题”，随后点出全 11 条已在 7 张卡片里完整拆解，精选 3 条最抓眼的重点并引导左滑看全貌与评论。
- **配图（1–31 张，单张 ≤ 15MB，官方推荐 `3:4` 竖版）**：
  - 直接复用与小红书 / 抖音一致的高密度 3:4 轮播套图（如 7 张 `1080×1440` PNG：图 1 封面目录 + 图 2–6 每卡 2 条严格全局连续编号 `01`–`10` + 图 7 条目 `11` 与三色行动决策清单）。
  - 快手默认自动采用第 1 张图作为作品封面（`已使用默认封面`）。
- **话题标签**：最多 **3 个**高相关标签（CLI 自动截断至前 3 个），如 `AI日报,开源大模型,科技资讯`。
- **作者声明（AI 自主判断填写）**：2026 快手「作者声明」下拉实测 4 项官方选项：
  - `ai` → `内容为AI生成`
  - `entertainment` → `演绎情节，仅供娱乐`
  - `personal` → `个人观点，仅供参考`
  - `network` → `素材来源于网络`
  - 每日 AI 资讯整理稿默认由 AI 自主传入 `--declaration ai`（与公众号/百家号/头条保持一致）。

## 发布与核验命令（已真机验证，全自动纯无头运行）

```bash
# 1. 检查登录态
sau kuaishou check --account main

# 2. 发布前可选 --prepare-only 预填检查（不点发布）
sau kuaishou upload-note \
  --account main \
  --images 01_cover.png 02_items_01_02.png 03_items_03_04.png 04_items_05_06.png 05_items_07_08.png 06_items_09_10.png 07_item_11_action.png \
  --notef note.txt \
  --tags AI日报,开源大模型,科技资讯 \
  --declaration ai \
  --prepare-only \
  --headless

# 3. 正式无头发布多图卡片图文（去掉 --prepare-only）
sau kuaishou upload-note \
  --account main \
  --images 01_cover.png 02_items_01_02.png 03_items_03_04.png 04_items_05_06.png 05_items_07_08.png 06_items_09_10.png 07_item_11_action.png \
  --notef note.txt \
  --tags AI日报,开源大模型,科技资讯 \
  --declaration ai \
  --headless

# 4. 只读核验快手创作者平台「作品管理」
sau kuaishou verify --account main --title "昨日AI圈11大"
```
