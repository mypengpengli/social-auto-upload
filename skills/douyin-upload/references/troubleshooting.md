# 故障排查

## 1. 误用官方 `douyin-open-cli` 发布视频/图文（或遇到 `28001056` / 找不到 upload 命令）

抖音官方 `douyin-open-cli`（已核实 `v1.0.12`）当前仅开放只读查询命令（`video list`、`video text/parse`、`user favorites`），**已移除/不支持直接视频上传和图文发布**。

- 如需发布视频或图文，请改用浏览器发布通道：
  ```bash
  sau douyin upload-video --account <account> --file <video> --title "<title>"
  sau douyin upload-note --account <account> --images <img1> --title "<title>"
  ```
- 发布完成后，如需核对是否出现在个人作品列表，再使用官方只读通道：
  ```bash
  sau douyin verify --account <account> --title "<title>"
  ```

## 2. 提示未检测到 `douyin-open-cli`

运行自动安装命令（下载官方包并执行 SHA-256 校验）：

```bash
sau douyin open-setup
```

如果系统其他目录已安装 `douyin-open-cli`，也可以设置环境变量 `SAU_DOUYIN_OPEN_CLI_BIN=/path/to/douyin-open-cli`。

## 3. 官方 CLI 返回 `AUTH_REQUIRED` 或 `token_expired`

先查看本地授权状态：

```bash
sau douyin open-status --account <account>
```

注意：**`sau douyin login`（浏览器 Cookie）与 `sau douyin open-login`（官方 CLI OAuth）是两套独立凭据**。官方 CLI 授权过期后，需执行官方登录流程（Agent 请使用 `--begin` / `--complete`）：

```bash
sau douyin open-login --account <account> --begin
# 展示返回的 qr_image_path 给用户扫码确认后：
sau douyin open-login --account <account> --complete
```

如果之前已通过 `douyin-open-cli auth login` 在全局默认位置登录过，命令可加 `--use-default-auth`。

## 4. 找不到 `sau` 命令

```bash
./.venv/bin/sau douyin --help
# 或 Windows PowerShell:
.\.venv\Scripts\sau.exe douyin --help
```

若尚未安装可编辑包：

```bash
uv pip install -e .
```

## 5. 浏览器发布 Cookie 无效或已过期

```bash
sau douyin check --account <account>
sau douyin login --account <account>
```

## 6. 无头登录二维码处理

如果用户无法使用终端二维码输出：
- 查找 CLI 打印/返回的本地二维码图片路径
- Agent 应优先直接把本地二维码图片展示/发送给用户扫码，不要只回传路径

## 7. 上传参数与素材限制

- 视频上传必填：`--account`、`--file`、`--title`
- 图文上传必填：`--account`、`--images`、`--title`；不支持 GIF，最多 35 张图片
- 定时发布时间格式：`YYYY-MM-DD HH:MM`（省略 `--schedule` 即立即发布）
- 发布触发抖音短信二次验证时：可写入项目根目录 `verify_code.txt`，或在交互终端按提示输入；验证完成后会自动清理 `verify_code.txt`。
