# 抖音多图卡片图文写作模板（`douyin-note`）

适配命令：`sau douyin upload-note` + `sau douyin verify --source creator`（详见 `douyin-upload/SKILL.md`）。

## 平台读者与调性
- **读者画像**：短视频/左滑图文信息流用户，停留时间短、决策快，喜欢「一句抓眼结论 + 清晰编号要点 + 明确避坑提醒」。
- **核心调性**：短句、口语化、数字先行、不堆术语；核心信息放进 5 张 **3:4 竖版卡片**（可直接复用 `render_cover.py --preset xhs` 生成的 `1080×1440` 卡片），正文用简洁编号点出重点并引导评论互动。

## 字段硬性约束
- **标题**：**严格 ≤ 20 字**（抖音图文标题硬上限 20 字），例：`昨日AI新内容｜11条更新3个能直接用`。
- **配图**：3–6 张 3:4 竖版卡片（`1080×1440`，PNG/JPG，不支持 GIF）。
- **正文 + 话题**：总字数 **≤ 1000 字**（建议正文控制在 500–750 字，预留 5 个话题标签空间）。
- **话题标签**：4–6 个高相关标签，如 `AI日报,人工智能,开源大模型,科技资讯,AI工具`。
- **自主声明（AI 自主判断填写）**：抖音图文自主声明单选实测选项包括 `内容由AI生成`、`内容为个人观点或见解`、`内容为转载信息`、`内容含营销推广信息`、`虚构演绎，仅供娱乐`、`无需添加自主声明`。针对每日 AI 盘点与点评，通常选用 `--declaration 内容为个人观点或见解`（或省略保持默认不声明）。

## 发布与核验命令（已真机验证，全自动无头运行）

```bash
# 1. 检查登录态
sau douyin check --account main

# 2. 发布多图卡片图文（全自动填写标题、正文文件、话题、自主声明）
sau douyin upload-note \
  --account main \
  --images 01_cover.png 02_models.png 03_visual.png 04_tools_hw.png 05_action.png \
  --title "昨日AI新内容｜11条更新3个能直接用" \
  --notef note.txt \
  --tags AI日报,人工智能,开源大模型,科技资讯,AI工具 \
  --declaration 内容为个人观点或见解 \
  --headless

# 3. 复用浏览器 Cookie 只读核验创作者中心「内容管理」
sau douyin verify --account main --source creator --title "昨日AI新内容" --headless
```
