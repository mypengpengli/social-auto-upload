# social-auto-upload

![Python](https://img.shields.io/badge/Python-3.10--3.12-3776AB?logo=python&logoColor=white)
![License](https://img.shields.io/github/license/dreammis/social-auto-upload)
![Release](https://img.shields.io/github/v/release/dreammis/social-auto-upload?display_name=tag)
[![Agent Skills](https://img.shields.io/badge/Agent%20Skills-19-0D9488?logo=github)](./docs/skill-distribution.md)
[![skills.sh](https://img.shields.io/badge/skills.sh-Agent%20Skills-4B32C3?logo=github)](https://www.skills.sh/dreammis/social-auto-upload/douyin-upload)

`social-auto-upload` 是一个面向内容创作者和运营者的多平台发布工具，提供统一 CLI 和供 Codex、OpenClaw、Claude Code、Antigravity 等 Agent 使用的 Skill。

## 🚀 本 Fork 增强与实机修复（对比原版 `dreammis/social-auto-upload`）

本仓库为 [`mypengpengli/social-auto-upload`](https://github.com/mypengpengli/social-auto-upload) 维护分支，基于上游 `dreammis/social-auto-upload` 持续开展**真实账号端到端联调、选择器实机修复与回归测试补齐**，重点解决上游“仅跑通纯逻辑或停在扫码前、实机上线即报错”的痛点：

### 核心优势

1. **微信公众号（`sau wechat`）已通过真机登录 → 预填 → 真实公开发表全链路验证（原版实机不可用）**
   - **修复登录后昵称读取竞态**：原版在扫码跳转到 `/cgi-bin/home?token=...` 后未等待 DOM 渲染即零等待读取昵称，实机直接报错并丢弃会话；本 Fork 增加页面加载等待、15 秒轮询、新版后台昵称选择器兼容以及 `window.wx.commonData` / `cgiData` 全局数据兜底（[session.py](./uploader/wechat_uploader/session.py)）。
   - **自动清理遮挡编辑区的弹窗**：自动关闭微信公众号编辑器首次打开时的多页新手引导弹窗（`.education-dialog`）与合规提示气泡（`.chat_tips_popover`），避免拦截表单点击。
   - **修复标题与正文 ProseMirror 选择器冲突**：原版 `TITLE_EDITOR` 误匹配不可编辑外层 `div`，且 `BODY_EDITOR` 按文档序会误选中标题编辑器导致正文覆盖标题；现已精确隔离两个 ProseMirror 实例（[article.py](./uploader/wechat_uploader/article.py)）。
   - **修复新版封面上传与两步裁剪流**：适配悬停封面区触发 `#js_cover_null a.js_imagedialog`，等待 `weui-desktop-btn_disabled` 解除后完成「下一步 → 裁剪确认」全流程并等待封面预览落盘，同时补充摘要 `keyup` 触发。
   - **全自动原创/创作来源/原文链接与真实发表弹窗（发表前零手动点击）**：
     - 新增 `--origin-url`（自动填写底部「阅读原文」链接）与 `--creation-source`（支持 7 项官方创作来源单选自动勾选并确认）。
     - 完整自动化 `--originality original`（自动勾选文字原创、精准勾选协议复选框避免误点协议链接、点击确定）。
     - 修复原版「发表」流程 4 处缺陷：耐心等待微信异步保存草稿、严格对齐并复核「群发通知」开关（`--no-broadcast` 绝不误群发）、修复编辑页 URL 误判发表完成导致提前关浏览器的问题，并在进入「微信验证」管理员扫码步时自动截存 `.qr.png`（便于后续接入远程通知）。
   - **补齐回归单测**：[test_wechat_uploader.py](./tests/test_wechat_uploader.py) 扩充至 16 项单测，覆盖延迟渲染、JS 全局兜底、HTML 实体解码、参数校验、编辑页 URL 判定与选择器隔离。
2. **小红书（`sau xiaohongshu`）已通过真机登录 → 7 张高密度 3:4 轮播卡 + 原创声明 + 无头公开发表 → 后台 `verify` 全链路验证（原版 2026 实机发布失效）**
   - **修复 2026 版 `<xhs-publish-btn>` 阴影 DOM 发布按钮与无限死循环**：新版小红书将底部「发布 / 定时发布」封装进 closed Shadow DOM Web Component，原版 `button:has-text("发布")` 易命中页面隐藏节点并在 `while True:` 中无限卡死；本 Fork 优先穿透 `xhs-publish-btn >> button`、检查 `submit-disabled` 状态并采用有界等待与安全超时提示（[main.py](./uploader/xiaohongshu_uploader/main.py)）。
   - **修复原版硬编码空白「来源转载」声明的缺陷，补齐真正的「原创声明」与 6 项「内容类型声明」**：原版 `check_original_declaration` 无论用户意图如何都会去点「来源转载」并填写空字符串；现拆分为 `--original`（自动打开「原创声明」开关、精确勾选《原创声明须知》复选框并点击「声明原创」）与 `--declaration {none,ai,fiction,ad,self-shot,repost}` + `--repost-source`，并校验互斥关系，实现零手动弹窗点击。
   - **补齐全图就绪等待、`--notef`、持久化 `--draft`、`open-draft`、`--prepare-only` 与只读后台核验 `sau xiaohongshu verify`**：修复图片上传选择器（兼容 `.jpg,.jpeg,.png,.webp`）、等待全部 `N` 张预览图加载完成再填表避免丢图；支持 `--notef` 读取多段 UTF-8 正文文件与 `--prepare-only` 预填检查；实机定位小红书网页版「暂存离开」仅写入浏览器本地 `IndexedDB`（`draft-database-v1`、不同步手机 App），因此 `--draft` 改用持久化目录 `cookies/xiaohongshu_<account>_profile` 落盘并自动刷新校验 `草稿箱(≥1)`，配套新增 `sau xiaohongshu open-draft` 一键打开该桌面窗口供本人手点发布；新增 `sau xiaohongshu verify` 只读抓取创作者后台「笔记管理」接口（`/api/galaxy/v2/creator/note/user/posted`）输出结构化 JSON。
3. **抖音（`sau douyin`）已通过真机登录 → 7 张高密度 3:4 轮播卡 + 自主声明 + 无头公开发表 → 创作者后台 `verify` 全链路验证（原版图文标题选择器失效）**
   - **修复 2026 抖音图文标题输入框选择器失效**：原版仅匹配 `input[placeholder*="填写作品标题"]`，但新版图文页 placeholder 已改为 `添加作品标题`，实机直接超时 120 秒失败；现统一兼容 `input[placeholder*="作品标题"]`（[main.py](./uploader/douyin_uploader/main.py)）。
   - **补齐图文自主声明、防遮挡与有界发布**：将 `_clear_blocking_overlays` 上提至基类，为 `upload-note` 补齐 `--declaration`（6 项实测官方单选声明自动勾选确认）、`--prepare-only`、`--note-file`、全部 `N/N` 张图片计数等待及有界提交等待（避免无限循环），并将扫码登录等待超时从 2 分钟延长至 10 分钟。
   - **新增复用浏览器 Cookie 的创作者后台核验（`sau douyin verify --source creator`）**：在不要求额外授权官方 `douyin-open-cli` 的前提下，直接只读查询创作者中心 `/janus/douyin/creator/pc/work_list`，同时支持视频与图文作品核验并返回 `aweme_id` 与审核状态（[douyin.py](./sau_commands/douyin.py)）。
4. **百家号图文文章（`sau baijiahao upload-article` + `verify`）从零补齐并通过真机全链路验证（原版仅支持视频，无图文也无核验）**
   - **全新实现 2026 版百家号图文发布（[article.py](./uploader/baijiahao_uploader/article.py)）**：适配 Lexical 标题编辑器（2–64 字）、UEditor v2 `iframe#ueditor_0` 富文本粘贴（HTML / Markdown + `--theme` / TXT）、`.edui-for-insertimage` 段间原位插图、4:3 单图封面上传（自动兼容自动草稿恢复后的「更换封面」覆盖按钮与弹窗主按钮隔离）、`--ai-declaration`（采用AI生成内容）、`--no-auto-video`/`--no-auto-podcast`、`--draft` 存草稿与 `--prepare-only`。
   - **新增只读后台核验 `sau baijiahao verify`**：拦截百家号「作品管理」前端鉴权接口 `/pcui/article/lists` 与 `/user-ui/cms/settingInfo`，同时支持图文、视频与草稿的只读核验并返回 `article_id`、状态与预览链接。
   - **补齐回归单测**：新增 [test_baijiahao_article.py](./tests/test_baijiahao_article.py)（7 项单测），并配套 `render_cover.py --preset bjh`（4:3 `1200×900` 封面，避免 16:9 封面被 4:3 预览框裁字）。
5. **今日头条（`sau toutiao`）从零新增完整平台支持并通过真机全链路验证（原版完全缺失今日头条）**
   - **全新实现 `sau toutiao` 四大命令（[session.py](./uploader/toutiao_uploader/session.py)、[article.py](./uploader/toutiao_uploader/article.py)、[toutiao.py](./sau_commands/toutiao.py)）**：支持 `login`（扫码/验证码/抖音登录 + 账号昵称绑定）、`check`、`upload-article`（2–30 字标题、ProseMirror 富文本粘贴、`.mp-ic-img-drawer` 段间插图与封面上传、7 项「作品声明」自主勾选、默认关闭「头条首发」防多平台误勾、微头条同步/广告开关、自动草稿 `--draft`、`--prepare-only` 及「预览并发布 → 确认发布」两步提交）与只读后台 `verify`。
   - **实机攻克头条 `code=7050` 保存失败、自动草稿误判与 `verify` 子页超时**：实测定位头条号 `/mp/agw/article/publish` 在无头模式下会返回 `code=7050（保存失败）`，因此 `upload-article` 默认采用有头模式（`--headed`），同时严格区分自动存草稿（`save=0`）与正式发布（`save=1`）响应；`verify` 统一抓取全量作品接口再按 `content_type` 过滤（~11s 稳定返回）；`check` 与 `verify` 保持纯无头。
   - **配套独立 Skill 与单测**：新增 [skills/toutiao-upload/SKILL.md](./skills/toutiao-upload/SKILL.md) 与 [test_toutiao_article.py](./tests/test_toutiao_article.py)（6 项单测）。
6. **快手图文（`sau kuaishou upload-note` + `verify`）已通过真机登录 → 7 张高密度 3:4 轮播卡 + 作者声明 + 纯无头公开发表 → 后台 `verify` 全链路验证（原版图文存在无限死循环与缺字段问题）**
   - **修复 2026 快手图文编辑器与无限发布死循环（[main.py](./uploader/ks_uploader/main.py)）**：实测快手图文无独立标题框、仅有一个 500 字上限的 `#work-description-edit` 作品描述区；本 Fork 补齐 `--notef` UTF-8 多段正文文件读取、`--title` 可选兜底、500 字与 31 张图发前校验、`N/31` 全图上传完成等待、`_button-primary` 发布按钮精准定位与 45 秒有界提交等待（同时过滤 `publishInfo/snapshot/save` 防止提前退出），彻底消除原版 `while True:` 死循环与重复提交风险，并去掉单次上传中的冗余二次 `cookie_auth`、将扫码等待超时延长至 10 分钟。
   - **补齐 4 项「作者声明」、查看权限与 `--prepare-only`**：新增 `--declaration {ai,entertainment,personal,network,none}`（自动失焦编辑器、居中滚动并展开 Ant Design 下拉勾选 `内容为AI生成` 等官方声明）、`--visibility {public,friends,private}` 与 `--prepare-only` 预填检查。
   - **新增只读后台核验 `sau kuaishou verify`**：只读打开快手创作者平台「作品管理」拦截官方签名接口 `/rest/cp/works/v2/video/pc/photo/list` 与 `/rest/cp/creator/pc/home/infoV2`，准确解析 `workId`、`showAtlasIcon`（`note`/`video`）、`publishStatus=4`（`已发布`）与封面/发布时间并输出结构化 JSON；新增 [test_kuaishou_note.py](./tests/test_kuaishou_note.py)（8 项单测）。
7. **大鱼号图文（`sau dayu upload-article` + `verify`）已通过真机登录主体绑定 → `--prepare-only` → 纯无头公开发表 → `sau dayu verify` 全链路验证**
   - 验证了 `sau dayu login` 主体 `wmid` 绑定、`check`、`upload-article`（Markdown `--theme plain`、UEditor 正文图原位插入、`text_sha256`/`structure_sha256` 无损校验、`--cover-indices 1` 单封面选取、`--source AI生成`）以及 `sau dayu verify --result` 后台只读查询全流程。
   - 在 [feed-articles.md](./skills/ai-daily-roundup/references/platforms/feed-articles.md) 中补充大鱼号 Markdown 白名单规范（避免 `code`/`em` 标签触发发前拦截）与已验证纯无头命令。
8. **企鹅号（`sau qiehao`，腾讯内容开放平台 `om.qq.com`）从零新增完整平台支持并通过真机全链路验证（原版完全缺失企鹅号）**
   - **全新实现 `sau qiehao` 四大命令（[session.py](./uploader/qiehao_uploader/session.py)、[article.py](./uploader/qiehao_uploader/article.py)、[qiehao.py](./sau_commands/qiehao.py)）**：支持 `login`（微信/QQ/手机号登录 + `mediaName`/`mediaId` 自动绑定）、`check`、`upload-article`（5–64 字标题、ProseMirror 富文本粘贴、`exeditor-toolbar-button[data-toolbar-item-of="imagePlugin"]` 段间插图、单图封面自动复用/更换、分类、标签清理与填入、10 项「内容自主声明」自动勾选、`--draft` 存草稿、`--prepare-only` 与纯无头正式发布）及只读后台 `verify`。
   - **实机攻克企鹅号 `omtoken` 轮转与 2026「AI生成声明」素材确认弹窗**：单会话访问 `/main` 后切编辑页并在 `check`/`verify`/`upload-article` 每次自动落盘最新 `storage_state` 防止服务端轮转旧 `omtoken` 失效；自动提交发布时弹出的《人工智能生成合成内容标识办法》素材声明弹窗（「提交」→ 再次点击「发布」），零手动点击一次发表成功。
   - **配套独立 Skill 与单测**：新增 [skills/qiehao-upload/SKILL.md](./skills/qiehao-upload/SKILL.md) 与 [test_qiehao_article.py](./tests/test_qiehao_article.py)（5 项单测）。
9. **Bilibili 新版图文/专栏（`sau bilibili web-login / web-check / upload-article / verify`）从零补齐并通过真机全链路验证（原版仅支持 `biliup` 视频投稿，无图文/专栏也无核验）**
   - **完全保留原有 `biliup` 视频链路，独立隔离网页端凭证（[web_session.py](./uploader/bilibili_uploader/web_session.py)、[article.py](./uploader/bilibili_uploader/article.py)、[bilibili.py](./sau_commands/bilibili.py)）**：网页端会话保存在 `cookies/bilibili_<account>_web.json`（强制 `locale="zh-CN"` 避免海外英文登录页），通过 `/x/web-interface/nav` 校验 UP主昵称与 `mid`，互不覆盖 `biliup` 凭证。
   - **适配 2026 版 B站创作中心 `read-editor` iframe 图文编辑器**：支持 1–50 字标题、TipTap/ProseMirror 富文本粘贴（HTML / Markdown `--theme plain` / TXT）、`upload_bfs` 正文原位插图等待、16:9 自定义封面上传并自动确认「选择封面的截取位置」裁剪弹窗、`--original`（原创声明）、`--ai-declaration`（AI辅助创作声明）、`--visibility`、`--topic`、`--draft`、`--prepare-only` 与纯无头提交（自动识别「你的专栏已提交成功」弹窗并回填 `cv_id`）。
   - **新增只读后台核验 `sau bilibili verify`**：访问创作中心「图文管理」并合并 `/x/polymer/web-dynamic/v1/opus/creationlist` 与 `/x/article/creative/article/list` 双接口按 `opus_id`/`cv_id` 去重互补，返回完整 `opus_id`、`cv_id`、发布状态、时间、阅读/点赞数与双链接；同步更新 [skills/bilibili-upload/SKILL.md](./skills/bilibili-upload/SKILL.md) 并新增 [test_bilibili_article.py](./tests/test_bilibili_article.py)（6 项单测）。
10. **内置可跨机器迁移的多平台日更写作与高速并发编排 Skill（`skills/ai-daily-roundup`）**
   - 采用「**1 次素材抓取 + 统一反幻觉事实层 + 分平台独立写作提示词 + 高密度连续编号卡片渲染 + 3 天自动滚动清理 + 9 平台错峰并发编排**」架构，覆盖全部 9 个已真机验证平台：微信公众号（2.35:1）、小红书（`--draft` 草稿）/ 抖音 / 快手 3:4 高密度轮播套图（`--cards-json`）、百家号（4:3 封面）、今日头条（16:9 封面）、大鱼号（UC/夸克，16:9 封面）、企鹅号（腾讯新闻/QQ浏览器，16:9 封面）与 B站新版图文/专栏（16:9 封面）；内置并发 `check`/产图/字数红线机检、无头分批并发 + 有头错峰 + 并发 `verify` 实战手册（把 9 平台全量发布压至 ~4–5 分钟），零硬编码路径，克隆仓库即可移交给任意 Agent 执行定时日更。
11. **修复上游测试套件失败项，全仓库核心单测 100% 通过**
   - 修正 [test_xiaohongshu_uploader.py](./tests/test_xiaohongshu_uploader.py) 中与上传器源码不同步的超时断言（`2000` → `4000`），并补齐微信（16 项）、小红书（16 项）、抖音（9 项）、百家号图文（7 项）、今日头条图文（6 项）、快手图文（8 项）、企鹅号图文（5 项）、B站图文与 CLI（11 项）、日报 3 天自动清理（3 项）及浏览器 CLI 派发（17 项）等 98 项核心回归单测，避免换机部署验收时单测红灯。
12. **跨机器迁移与团队复用友好**
   - `conf.py` 与 `cookies/` 严格忽略不入库，避免泄露账号会话和覆盖本机 Chrome 路径。
   - 完整保留 19 个原平台发布 Skill（含已扩充图文/专栏能力的 `bilibili-upload`）+ 新增 `toutiao-upload`、`qiehao-upload` 与 `ai-daily-roundup` Skill（共 22 个，位于 `skills/`），换机后可直接通过软链或复制接入 Antigravity / Claude Code / Codex / OpenClaw。

### 实机验证进度

| 平台 | 登录 & `check` | 草稿/预填验证 | 真实发布验证 | 后台 `verify` 核验 | 备注 |
| --- | --- | --- | --- | --- | --- |
| 微信公众号 (`wechat`) | ✅ 已验证 | ✅ 已验证（标题/作者/摘要/Markdown/内嵌图/封面裁剪） | ✅ 已验证（全自动原文链接/文字原创/创作来源/关闭群发，末步管理员扫码） | ✅ 后台发表记录已核实 | 已累计修复 9 处上游真机 Bug |
| 小红书 (`xiaohongshu`) | ✅ 已验证 | ✅ 已验证（7 张高密度 3:4 卡片/多段正文/6 话题/原创声明/支持 `--draft` 存草稿） | ✅ 已验证（防风控推荐默认 `--draft` 半自动存草稿由本人手点发布） | ✅ 新增 `sau xiaohongshu verify` 核验通过 | 修复阴影 DOM 发布按钮、硬编码空白转载、全图等待等 6 处 Bug，新增 `--draft` |
| 抖音 (`douyin`) | ✅ 已验证 | ✅ 已验证（7 张高密度 3:4 卡片/多段正文/5 话题/自主声明） | ✅ 已验证（**纯无头零手动点击**一次发布成功） | ✅ 新增 `sau douyin verify --source creator` 核验通过 | 修复图文标题选择器失效、延长扫码超时、补齐图文自主声明与后台核验等 6 处 Bug |
| 百家号 (`baijiahao`) | ✅ 已验证 | ✅ 已验证（Markdown 富文本/段间插图/4:3 封面/AI 声明/支持 `--draft`） | ✅ 已验证（**纯无头零手动点击**一次公开发表成功） | ✅ 新增 `sau baijiahao verify` 核验通过（状态：`已发布`） | 原仓库无图文支持，本 Fork 从零补齐 `upload-article` + `verify` |
| 今日头条 (`toutiao`) | ✅ 已验证 | ✅ 已验证（Markdown 原生排版/段间插图/16:9 封面/作品声明/支持 `--draft`） | ✅ 已验证（有头零手动点击「预览并发布 → 确认发布」一次成功） | ✅ 新增 `sau toutiao verify` 核验通过 | 原仓库无今日头条，本 Fork 从零实现完整 CLI + Skill + 避开无头 `code=7050` |
| 快手 (`kuaishou`) | ✅ 已验证 | ✅ 已验证（7 张高密度 3:4 卡片/`N/31` 等待/500 字校验/`--notef`/作者声明/`--prepare-only`） | ✅ 已验证（**纯无头零手动点击**一次公开发表成功） | ✅ 新增 `sau kuaishou verify` 核验通过（状态：`已发布`） | 修复图文无限发布死循环、补齐作者声明/权限/`--prepare-only`/后台只读核验并消除冗余双 Cookie 校验 |
| 大鱼号 (`dayu`) | ✅ 已验证（`wmid` 主体绑定） | ✅ 已验证（Markdown `--theme plain`/正文图/单封面/`AI生成`/无损哈希校验） | ✅ 已验证（**纯无头零手动点击**一次公开发表成功） | ✅ `sau dayu verify --result` 核验通过 | 实机验证 UC/夸克大鱼号全链路，补齐 `ai-daily-roundup` 无 `code`/`em` 适配规范 |
| 企鹅号 (`qiehao`) | ✅ 已验证（自动落盘轮转 `omtoken`） | ✅ 已验证（Markdown/正文插图/自动单封面/分类/标签/10 项自主声明/支持 `--draft`） | ✅ 已验证（**纯无头零手动点击**自动确认「AI生成声明」一次发布成功） | ✅ 新增 `sau qiehao verify` 核验通过（状态：`审核中`） | 原仓库无企鹅号，本 Fork 从零实现完整 CLI + Skill + 解决 `omtoken` 轮转与素材声明弹窗 |
| Bilibili 图文/专栏 (`bilibili`) | ✅ 已验证（独立 `_web.json` + UP主 `mid` 绑定） | ✅ 已验证（`read-editor` iframe / Markdown / 正文插图 / 16:9 封面裁剪 / AI 辅助创作声明） | ✅ 已验证（**纯无头零手动点击**一次公开发表成功） | ✅ 新增 `sau bilibili verify` 双接口合并核验通过（状态：`已发布`） | 原仓库仅支持 `biliup` 视频投稿，本 Fork 无侵入补齐新版图文/专栏全链路 |

### 换机快速部署（Linux / macOS）

```bash
git clone https://github.com/mypengpengli/social-auto-upload.git
cd social-auto-upload
uv sync
cp conf.example.py conf.py   # 按本机路径设置 LOCAL_CHROME_PATH（如 /usr/bin/google-chrome）
# 可选：将 sau CLI 链接到 PATH，并将 skills/* 接入本地 Agent
ln -sf "$(pwd)/.venv/bin/sau" ~/.local/bin/sau
# 运行单测确认环境正常
.venv/bin/python -m unittest discover -s tests -p "test_wechat_uploader.py" -v
```

> 提示：Linux 桌面环境下运行有头浏览器命令（如 `sau wechat login` / `upload-article`）需确保已设置 `DISPLAY` 与 `XAUTHORITY`（例如 `DISPLAY=:10.0`）。

---

支持的视频、文章、图文发布平台及对应入口见下表。

CLI 命令按平台维护在 `sau_commands/`，发布流程位于 `uploader/`。日常变更记录见 [CHANGELOG.md](./CHANGELOG.md)，稳定版本通过 GitHub Release 发布。

<img src="media/show/tkupload.gif" alt="tiktok show" width="800"/>

## 💎 赞助商

<table width="100%">
  <tr>
    <td width="25%" align="center" valign="middle">
      <a href="https://sublyx.org/" target="_blank">
        <img src="static/sublyx.jpg" alt="Sublyx Sponsor" width="180">
      </a>
    </td>
    <td width="75%" align="left" valign="middle">
      <a href="https://sublyx.org/" target="_blank">Sublyx</a> 是一家稳定高效的 AI API 聚合网关，支持 OpenAI、Claude、Gemini、Grok、gpt-image-2-2.6 等主流模型，一个 API Key 即可统一接入多模型服务，兼容 Claude Code、Codex、Dsh、Workbuddy、Trae 等常用工具，适合内容创作者、开发者、团队和 Agent 工作流使用。通过 <a href="https://api.sublyx.org/register?aff=TPPJ3ZSGGXSP" target="_blank">链接注册</a>并使用优惠码 <code>SAU</code>，可额外领取 10 刀额度。
    </td>
  </tr>
 <tr>
    <td width="25%" align="center" valign="middle">
      <a href="https://doloffer.com/">
        <img src="static/DolOffer.png" alt="DolOffer Sponsor" width="180">
      </a>
    </td>
    <td width="75%" align="left" valign="middle">
      感谢 <a href="https://doloffer.com/" target="_blank">DolOffer</a> 对本项目的支持！对于做内容矩阵、多平台分发和 AI 自动化运营的创作者来说，ChatGPT、Claude、YouTube Premium、Spotify、Apple Music、Notion、Office 等数字工具往往是长期成本。DolOffer 提供 AI、视频、音乐和效率工具相关的订阅与充值服务，帮助用户更低成本地配置常用数字产品。更多说明可查看 <a href="https://github.com/Doloffer-g/guide" target="_blank">DolOffer Guide</a>。使用优惠码 <code>AI8888</code> 可额外享受 9 折优惠，具体价格和服务规则以官网为准。  
    </td>
  </tr>
  <tr>
    <td width="25%" align="center" valign="middle">
      <a href="https://chilltion.com/?ref=1y5k5k">
        <img src="static/chilltion.png" alt="chilltion Sponsor" width="180">
      </a>
    </td>
    <td width="75%" align="left" valign="middle">
      轻现AI：一句话生产MG动画，适合知识，科普，讲解，教程，介绍等类型视频的低成本制作，视频矩阵，养号等，成本只有seedance等1%。现在<a href="https://chilltion.com/?ref=1y5k5k">注册</a>送1500积分
    </td>
  </tr>
  <tr>
    <td width="25%" align="center" valign="middle">
      <img src="static/wechat.png" alt="Sponsor Contact" width="150">
    </td>
    <td width="75%" align="left" valign="middle">
      <strong>成为赞助商</strong><br>
      如果您有意赞助本项目，请扫描左侧微信二维码（添加时请注明来意：<strong>赞助</strong>）。
    </td>
  </tr>
</table>

---


## 目录

- [🚀 本 Fork 增强与实机修复](#-本-fork-增强与实机修复对比原版-dreammissocial-auto-upload)
- [💡 功能特性](#功能特性)
- [💾 安装指南](#安装指南)
- [🤖 AI Agent](#ai-agent)
- [🏁 快速开始](#快速开始)
- [📝 更新日志](./CHANGELOG.md)
- [📃 详细文档](#详细文档)
- [🐾 交流与支持](#交流与支持)
- [🤝 贡献指南](#贡献指南)
- [📜 许可证](#许可证)
- [⭐ Star History](#star-history)

## 💡功能特性

| 平台 | 登录/账号准备 | 视频 | 文章 | 图文 | 定时发布 | CLI | Skill | 说明 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 抖音 | ✅ | ✅ | - | ✅ | ✅ | ✅ | ✅ | 视频与图文发布（浏览器）；支持官方 `douyin-open-cli` 只读作品查询、发布核验与口播文本提取 |
| Bilibili | ✅ | ✅ | - | - | ✅ | ✅ | ✅ | 视频发布；运行时自动准备 `biliup` |
| 小红书（浏览器版） | ✅ | ✅ | - | ✅ | ✅ | ✅ | ✅ | 视频与图文发布 |
| 快手 | ✅ | ✅ | - | ✅ | ✅ | ✅ | ✅ | 视频与图文发布 |
| 视频号 | ✅ | ✅ | - | - | ✅ | ✅ | ✅ | 视频发布 |
| 百家号 | ✅ | ✅ | ✅ | - | - | ✅ | ✅ | 视频与图文文章发布（HTML/Markdown/TXT、段间插图、封面、AI 声明、草稿）及 `verify` 后台核验 |
| 今日头条 | ✅ | - | ✅ | - | - | ✅ | ✅ | [图文文章发布](./skills/toutiao-upload/SKILL.md)（HTML/Markdown/TXT、段间插图、封面、7 项作品声明、草稿）及 `verify` 后台核验 |
| 大鱼号 | ✅ | ✅ | ✅ | - | ✅ | ✅ | ✅ | [视频发布](./docs/dayu.md)；[文章发布](./docs/dayu-article.md)支持 HTML/Markdown/TXT、正文图片和封面 |
| 支付宝生活号 | ✅ | ✅ | - | - | - | ✅ | ✅ | 视频发布 |
| 微博 | ✅ | ✅ | - | - | - | ✅ | ✅ | 视频标题最多 30 字 |
| 虎扑 | ✅ | ✅ | - | - | - | ✅ | ✅ | 视频标题 4–40 字 |
| TikTok | ✅ | ✅ | - | - | ✅ | - | ✅ | Chrome 版实现；没有 `sau` CLI |
| 雪球 | ✅ | - | ✅ | - | - | ✅ | ✅ | [长文与配图](./docs/xueqiu.md)：支持 HTML/Markdown/TXT、正文图片和封面 |
| YouTube | ✅ | ✅ | - | - | 开发中 | ✅ | ✅ | 视频发布 |
| 知乎 | ✅ | ✅ | ✅ | - | 实验性 | ✅ | ✅ | [文章与视频发布](./skills/zhihu-upload/SKILL.md)，文章支持正文位置配图 |
| 微信公众号 | ✅ | - | ✅ | - | - | ✅ | ✅ | [图文发布](./skills/wechat-upload/SKILL.md)：标题、摘要、封面、正文位置配图；发表末步需管理员扫码验证 |
| Facebook | ✅ | ✅ | - | ✅ | - | ✅ | ✅ | 支持作品查询、移至回收站及永久删除 |
| Facebook Page | ✅ | ✅ | - | ✅ | ✅ | ✅ | ✅ | 支持视频与图文定时发布、查询和取消定时 |
| Instagram | ✅ | ✅ | - | ✅ | - | ✅ | ✅ | 支持 Reels、单图与轮播 |

`✅` 表示支持，`-` 表示不适用或未提供；`开发中`、`实验性` 不计入稳定能力。文章正文可以包含图片，与独立图文发布分列。

### 按内容形态

| 内容形态 | 平台与入口 |
| --- | --- |
| 视频 | 抖音、快手、小红书、Bilibili、视频号、百家号、大鱼号、知乎、YouTube 等；CLI 示例见下方和[CLI 使用说明](./docs/CLI.md) |
| 文章 | 大鱼号[文章发布](./docs/dayu-article.md)、雪球[长文与配图](./docs/xueqiu.md)、知乎[文章发布](./skills/zhihu-upload/SKILL.md#文章)、微信公众号[图文发布](./skills/wechat-upload/SKILL.md#图文发布) |
| 图文 | 抖音、快手、小红书、Facebook、Facebook Page、Instagram；CLI 示例见[CLI 使用说明](./docs/CLI.md) |

文章主题预览及 Markdown 转 HTML：见 [文章文件与主题渲染](./docs/article.md)。内置 `default/grace/simple/modern/plain` 主题；大鱼号可直接接收 Markdown，并将主题转换为保留文字颜色、背景和近似字号的兼容排版，圆角和精确间距等效果可能与本地预览不同。

## 💾安装指南

### 自己上手使用
普通用户可按以下文档安装和更新：

- [安装说明](./docs/install.md)
- [更新说明](./docs/update.md)


### AI Agent

若使用 `OpenClaw`、`Codex` 或 `Claude Code` 安装和操作本项目，可将仓库与启动提示词一并交给 Agent：

- [Agent Bootstrap Prompt](./docs/agent-bootstrap.md)

它会引导 Agent：

- 优先按当前主线安装项目
- 优先使用 `uv`、`sau` CLI 和 `skills/`
- 先验证 `bilibili`、`douyin`、`kuaishou`、`xiaohongshu` 四个平台入口是否可用


相关入口：

- [CLI 使用说明](./docs/CLI.md)
- [Agent Bootstrap Prompt](./docs/agent-bootstrap.md)
- 跨平台总入口：[social-auto-upload](./skills/social-auto-upload/SKILL.md)
- 各平台 Skill：[抖音](./skills/douyin-upload/SKILL.md)、[Bilibili](./skills/bilibili-upload/SKILL.md)、[小红书](./skills/xiaohongshu-upload/SKILL.md)、[快手](./skills/kuaishou-upload/SKILL.md)、[视频号](./skills/tencent-upload/SKILL.md)、[百家号](./skills/baijiahao-upload/SKILL.md)、[大鱼号](./skills/dayu-upload/SKILL.md)、[支付宝生活号](./skills/alipay-upload/SKILL.md)、[微博](./skills/weibo-upload/SKILL.md)、[虎扑](./skills/hupu-upload/SKILL.md)、[TikTok](./skills/tiktok-upload/SKILL.md)、[雪球](./skills/xueqiu-upload/SKILL.md)、[YouTube](./skills/youtube-upload/SKILL.md)、[知乎](./skills/zhihu-upload/SKILL.md)、[微信公众号](./skills/wechat-upload/SKILL.md)、[Facebook](./skills/facebook-upload/SKILL.md)、[Facebook Page](./skills/meta-upload/SKILL.md)、[Instagram](./skills/instagram-upload/SKILL.md)
- [历史 Web 版本说明](./docs/legacy-web.md)

#### Skill 分发与市场

仓库提供跨平台总入口和各平台独立 Skill。`skills.sh` 已收录[抖音 Skill](https://www.skills.sh/dreammis/social-auto-upload/douyin-upload)；各市场收录、上架方式和新增平台检查清单见[Skill 分发渠道与发布状态](./docs/skill-distribution.md)。

Skill 目录可从 GitHub 安装到兼容 Agent。安装单个 Skill：

```bash
npx skills add dreammis/social-auto-upload --skill douyin-upload
```

将 `douyin-upload` 换成总入口或其他平台目录名。各目录对应关系、市场上架方式和状态见 [Skill 分发说明](./docs/skill-distribution.md)；`sau skill install` 不是本项目提供的命令。


## 🏁快速开始

### 方式 1：使用 CLI

先按上方平台能力表确认支持范围，再选择下面的内容类型。视频、文章和图文分别使用独立发布命令；文章中的配图仍属于文章正文。

#### 账号准备

每个平台先登录一次，再检查会话。`--account` 是你给本地会话取的名字，例如 `creator`，用于区分多个账号。

```bash
sau douyin login --account creator
sau douyin check --account creator
# 换成 dayu、xueqiu、zhihu、wechat 等平台名称即可；具体登录要求见对应文档。
```

#### 视频

按平台选择 `upload-video`：

| 平台 | 平台参数 | 发布说明 |
| --- | --- | --- |
| 抖音、快手、小红书 | `douyin`、`kuaishou`、`xiaohongshu` | [CLI 参数](./docs/CLI.md) |
| Bilibili、视频号 | `bilibili`、`tencent` | [CLI 参数](./docs/CLI.md) |
| 百家号、大鱼号 | `baijiahao`、`dayu` | [大鱼号视频](./docs/dayu.md)、[CLI 参数](./docs/CLI.md) |
| 支付宝生活号、微博、虎扑 | `alipay`、`weibo`、`hupu` | [CLI 参数](./docs/CLI.md) |
| YouTube | `youtube` | [CLI 参数](./docs/CLI.md) |
| 知乎 | `zhihu` | [文章与视频发布](./skills/zhihu-upload/SKILL.md) |
| Facebook、Facebook Page、Instagram | `facebook`、`facebook-page`、`instagram` | [CLI 参数](./docs/CLI.md) |

```bash
sau douyin upload-video --account <account_name> --file videos/demo.mp4 --title "示例标题" --desc "示例简介"
sau kuaishou upload-video --account <account_name> --file videos/demo.mp4 --title "示例标题" --desc "示例简介"
sau xiaohongshu upload-video --account <account_name> --file videos/demo.mp4 --title "示例标题" --desc "示例简介"
sau bilibili upload-video --account <account_name> --file videos/demo.mp4 --title "示例标题" --desc "示例简介" --tid 249
sau tencent upload-video --account <account_name> --file videos/demo.mp4 --title "示例标题" --desc "示例简介" --tags tag1,tag2
sau baijiahao upload-video --account <account_name> --file videos/demo.mp4 --title "示例标题" --desc "示例简介" --tags tag1,tag2
sau alipay upload-video --account <account_name> --file videos/demo.mp4 --title "示例标题" --desc "示例简介" --tags tag1,tag2
sau weibo upload-video --account <account_name> --file videos/demo.mp4 --title "示例标题" --desc "示例简介" --tags tag1,tag2
sau hupu upload-video --account <account_name> --file videos/demo.mp4 --title "示例标题" --desc "示例简介" --tags tag1,tag2
sau youtube upload-video --account <account_name> --file videos/demo.mp4 --title "示例标题" --desc "示例简介" --tags tag1,tag2 --playlist "我的系列" --visibility public
sau zhihu upload-video --account <account_name> --file videos/demo.mp4 --title "示例标题" --desc "示例简介" --originality original --category "教育" --video-mark "内容无需标注"
sau facebook upload-video --account <account_name> --file videos/demo.mp4 --title "示例标题" --desc "示例简介" --tags Facebook,测试
sau facebook-page upload-video --account <account_name> --file videos/demo.mp4 --title "示例标题" --desc "示例简介" --page "我的 Page"
```

#### 文章

文章使用 `upload-article`，正文来自文件，图片应写在原稿对应段落中。支持平台分别如下：

| 平台 | 正文与说明 |
| --- | --- |
| 大鱼号 | HTML / Markdown / TXT、正文插图及封面，见[文章发布](./docs/dayu-article.md) |
| 雪球 | HTML / Markdown / TXT、正文原位置配图及独立封面，见[长文发布](./docs/xueqiu.md) |
| 知乎 | HTML / Markdown / TXT、正文原位置配图，见[文章发布](./skills/zhihu-upload/SKILL.md#文章) |
| 微信公众号 | HTML / Markdown / TXT、摘要、作者、独立封面与正文原位置配图，见[图文发布](./skills/wechat-upload/SKILL.md#图文发布)；发表末步需管理员扫码验证 |

```bash
sau dayu upload-article --account creator --title "如何阅读作品数据面板" --content-file examples/dayu_article.html --source "无需标注" --cover-indices 1
sau xueqiu upload-article --help
sau zhihu upload-article --account creator --title "文章标题" --content-file examples/article.md
sau wechat upload-article --account creator --title "文章标题" --content-file examples/article.md --digest "一句话摘要"
```

#### 图文

图文指独立图片帖、轮播或图片笔记，使用 `upload-note`；支持抖音、快手、小红书、Facebook、Facebook Page 和 Instagram。

```bash
sau douyin upload-note --account <account_name> --images videos/1.png videos/2.png --title "图文标题" --note "图文正文"
sau kuaishou upload-note --account <account_name> --images videos/1.png videos/2.png videos/3.png --title "图文标题" --note "图文正文"
sau xiaohongshu upload-note --account <account_name> --images videos/1.png videos/2.png videos/3.png --title "图文标题" --note "图文正文"
sau facebook-page upload-note --account <account_name> --images images/1.jpg --title "Page 图文" --note "正文" --page "我的 Page" --schedule "2026-10-21 10:30" --result .local/page-result.json
sau facebook upload-note --account creator --images images/1.jpg images/2.jpg --title "图片帖" --note "正文"
sau instagram upload-note --account creator --images images/1.jpg images/2.jpg --title "图片轮播" --note "正文"
```

知乎的 `--account` 是本地会话别名，不要求和展示名一致；登录时程序直接读取页面当前身份并保存绑定信息。

Facebook、Facebook Page 和 Instagram 默认使用系统网络直连。网络环境需要代理时，给对应命令显式添加 `--proxy "代理地址"`，或设置 `SAU_FACEBOOK_PROXY`、`SAU_FACEBOOK_PAGE_PROXY`、`SAU_INSTAGRAM_PROXY`；传 `--proxy ""` 可忽略环境变量并直连。

> YouTube 说明：登录是交互式的（Google 账号，浏览器里完成，无二维码）。这里走浏览器自动化而不是官方 API，
> 是因为**未通过 Google 合规审核的 API 项目上传的视频会被强制锁为私享、无法改公开**，对个人/单频道不实用；
> 浏览器自动化没有此限制，可直接发布公开视频，也与本项目其它平台的 cookie 方案一致。
> `--playlist` 适合连载/系列追更；`--visibility` 可选 `public`/`unlisted`/`private`。
> 上传会**等进度到 100% 再点发布**（浏览器上传靠窗口开着传，传一半就发布会被掐断卡在中途）。
> youtube.com 被墙的地区：在 `conf.py` 设 `YT_PROXY = "http://127.0.0.1:7890"`（chromium 不吃系统代理，需显式指定）。

Markdown 主题文章首次使用需要 Node.js 22+，先准备渲染依赖，再发布：

```bash
sau article setup
sau article render --content-file examples/article.md --theme modern --output output/article.html
sau dayu upload-article --account <account_name> --title "如何阅读作品数据面板" --content-file examples/article.md --theme modern --source "无需标注" --cover-indices 1
```

`sau article render` 只生成本地 HTML；`sau dayu upload-article` 会实际发表，平台确认发表后即返回成功，不等待审核。HTML/TXT 输入不需要 Node.js，也不使用 `--theme`。大鱼号视频参数和文章格式限制分别见 [视频说明](./docs/dayu.md)、[文章说明](./docs/dayu-article.md)。

补充说明：

- `creator` 之类的名字只是示例值，真正含义是 `account_name`
- 一个 `account_name` 对应一个账号文件，可以准备多个账号，也可以按账号名并发执行任务
- 抖音视频发布若触发短信二次验证，程序会优先读取项目根目录下的 `verify_code.txt`；如果你是在本地交互式终端手动运行 CLI，也可以直接按终端提示输入验证码
- 浏览器平台统一约定：
- 视频使用 `title + desc + tags`
- 抖音、快手、小红书的图片笔记使用 `title + note + tags`
- 大鱼号文章使用 `title + content-file + source`，正文保存在 HTML、Markdown 或 TXT 文件中
- Bilibili CLI 不要求用户手动安装 `biliup`
- 首次运行相关命令时，程序会自动下载 `biliup`
- 后续运行会自动检查上游 release 并更新
- Bilibili 登录建议由用户自己在本地真实终端里执行；如果终端二维码显示不完整，可以直接打开当前目录下的 `qrcode.png` 扫码

### 方式 2：使用 examples

`examples/` 目录里同时存在两类脚本：

- 当前主线 CLI 包装示例
- 历史直连 uploader 示例

对抖音、快手、小红书、Bilibili 来说，当前主线优先使用上面的 `sau ...` CLI。
下面这些脚本主要是历史直连 uploader 示例或调试入口：

- `examples/upload_to_douyin.py`
- `examples/upload_video_to_bilibili.py`
- `examples/upload_to_kuaishou.py`
- `examples/upload_video_to_tencent.py`
- `examples/upload_video_to_baijiahao.py`
- `examples/get_alipay_cookie.py`
- `examples/test_alipay_upload.py`
- `examples/upload_video_to_tiktok.py`
- `examples/upload_video_to_xiaohongshu.py`

## 📃详细文档

安装、更新和平台参数见仓库内对应文档：[安装说明](./docs/install.md)、[更新说明](./docs/update.md)、[CLI 使用说明](./docs/CLI.md)。产品介绍与社区信息见 [social-auto-upload 文档站](https://sap-doc.nasdaddy.com/)。

## 🐾交流与支持

[☕ Donate as u like](https://www.buymeacoffee.com/hysn2001m) - 如果您觉得这个项目对您有帮助，可以考虑赞助。

如果您也是独立开发者、技术爱好者，对 #技术变现 #AI创业 #跨境电商 #自动化工具 #视频创作 等话题感兴趣，欢迎加入社群交流。

### Creator

<table>
    <td align="center">
        <a href="https://sap-doc.nasdaddy.com/">
            <img src="media/mp.jpg" width="200px" alt="NasDaddy公众号"/>
            <br />
            <sub><b>微信公众号</b></sub>
        </a>
        <br />
        <a href="https://github.com/dreammis/social-auto-upload/commits?author=dreammis" title="Code">💻</a>
        <br />
        关注公众号，后台回复 `上传` 获取加群方式
    </td>
    <td align="center">
        <a href="https://sap-doc.nasdaddy.com/">
            <img src="media/QR.png" width="200px" alt="赞赏码/入群引导"/>
            <br />
            <sub><b>交流群 (通过公众号获取)</b></sub>
        </a>
        <br />
        <a href="https://sap-doc.nasdaddy.com/" title="Documentation">📖</a>
        <br />
        如果您觉得项目有用，可以考虑打赏支持一下
    </td>
</table>




## 🤝贡献指南

欢迎各种形式的贡献，包括但不限于：

-   提交 Bug报告 和 Feature请求。
-   改进代码、文档。
-   分享使用经验和教程。

如果您希望贡献代码，请遵循以下步骤：

1.  Fork 本仓库。
2.  创建一个新的分支 (`git checkout -b feature/YourFeature` 或 `bugfix/YourBugfix`)。
3.  提交您的更改 (`git commit -m 'Add some feature'`)。
4.  Push到您的分支 (`git push origin feature/YourFeature`)。
5.  创建一个 Pull Request。

提交代码或常规文档前，请确认您有权提交相关内容，并同意这些贡献按照本项目的 MIT License 发布。`skills/` 下的 Skill 按各自 frontmatter 声明为 MIT-0；提交第三方内容时，请同时说明来源及其适用的许可证。

新增或修改平台时，请在同一个 PR 更新 CLI 能力表、对应平台 Skill 和分发目录；缺少 CLI 的平台也要说明实际调用入口。GitHub PR 模板包含逐项检查清单，避免实现完成后漏掉 Skill 发布材料。

## 主要贡献者

<a href="https://github.com/dreammis/social-auto-upload/graphs/contributors">
  <img src="https://contrib.rocks/image?repo=dreammis/social-auto-upload" />
</a>


## 🙏致谢

本项目的 Bilibili 上传能力基于开源项目 `biliup` 的能力进行接入与封装。
感谢 `biliup` 项目及其贡献者提供的基础能力：

- https://github.com/biliup/biliup

本项目依赖的第三方组件和运行时工具仍受其各自许可证约束。下游发行或集成本项目时，请同时检查并保留相关第三方组件要求的版权、许可证和 NOTICE 声明。

## 📜许可证

仓库主体采用 [MIT License](LICENSE)。纳入版本控制的 Agent Skills 按各自 `SKILL.md` frontmatter 中声明的许可证发布；当前 18 个产品 Skill 为 MIT-0，以便在要求该许可证的平台分发。该范围不改变仓库其余代码的 MIT License。

## ⭐Star-History

> 如果这个项目对您有帮助，请给一个 ⭐ Star 以表示支持！




[![Star History Chart](https://star-history.dera.page/svg?repos=dreammis/social-auto-upload&type=Date)](https://star-history.dera.page/#dreammis/social-auto-upload&Date)
