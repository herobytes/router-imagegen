# Router ImageGen for Codex

通过 Codex 用户配置中当前选中的 OpenAI-compatible provider，生成和编辑
光栅图片。项目同时提供 Codex skill、stdio MCP server 和命令行工具；图片请求
直接发送到该 provider 的 Image API。

## 功能

- 文生图、图片编辑、局部重绘、换背景和多图合成
- PNG、JPEG、WebP 输出，以及透明背景（由 provider 决定是否支持）
- PNG/JPEG/WebP 输入，支持透明 PNG mask
- 一次请求生成多个变体，或通过 JSONL 批量生成
- MCP 工具返回可在 Codex 中继续使用的本地图片
- 从 `config.toml` 的顶层 `model_provider` 动态读取 provider，不绑定某一家服务
- CLI 支持预览参数的 `--dry-run`，不会调用图片 API

## 系统要求

- Python 3.10 或更高版本
- Codex Desktop 或 Codex CLI
- 一个提供 OpenAI-compatible Image API 的 provider
- provider 支持以下接口：
  - `POST /images/generations`
  - `POST /images/edits`
- 成功响应包含 `data[].b64_json`。只返回远程 URL 的接口目前不兼容

provider 的实际模型名称、尺寸、质量和透明背景能力由服务端决定。项目默认请求
模型为 `gpt-image-2`，可以通过 `ROUTER_IMAGE_MODEL` 或命令行的 `--model` 覆盖。

## 安装

从仓库页面选择 Code → Clone，将项目 checkout 到本地；以下命令从项目根目录执行。

### macOS 和 Linux

```bash
# 完成仓库 checkout 后，从项目根目录执行
cd router-imagegen
python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -e .

mkdir -p "$HOME/.agents/skills"
ln -s "$PWD" "$HOME/.agents/skills/router-imagegen"
```

### Windows PowerShell

```powershell
# 完成仓库 checkout 后，从项目根目录执行
Set-Location .\router-imagegen
py -3 -m venv .venv
& ".\.venv\Scripts\python.exe" -m pip install --upgrade pip
& ".\.venv\Scripts\python.exe" -m pip install -e .

New-Item -ItemType Directory -Force "$HOME\.agents\skills" | Out-Null
New-Item -ItemType Junction `
  -Path "$HOME\.agents\skills\router-imagegen" `
  -Target (Get-Location).Path | Out-Null
```

上面的链接路径已经存在时，先按 [安装与诊断指南](docs/setup.md) 检查它指向的
checkout，再决定是否更新。完整的 Windows Junction、虚拟环境和自定义
`CODEX_HOME` 处理也放在该文档中。

当前 Codex Desktop 使用 `~/.agents/skills` 作为用户 skill 根目录；若你的安装使用
`$CODEX_HOME/skills`，将下面的链接路径替换为对应目录。

安装后，skill 的目录应包含：

```text
router-imagegen/
├── SKILL.md
├── pyproject.toml
├── src/router_imagegen/
└── .venv/
```

## 配置

Codex 从用户级配置读取 provider：

| 平台 | 默认路径 |
| --- | --- |
| macOS / Linux | `~/.codex/config.toml` |
| Windows | `$HOME\.codex\config.toml` |
| 自定义 | `$CODEX_HOME/config.toml` |

将下面的片段合并到现有文件中，并替换 provider、凭据和项目路径。不要覆盖
文件中已有的其他 provider 或 MCP 配置。
`model_provider` 放在文件中第一个 TOML table 之前；其余字段合并到对应的 table。

```toml
model_provider = "my_router"

[model_providers.my_router]
name = "My image-capable router"
base_url = "https://router.example.com/v1"
wire_api = "responses"
experimental_bearer_token = "replace-with-your-provider-key"

[mcp_servers.router_image]
enabled = true
command = "/absolute/path/to/router-imagegen/.venv/bin/python"
args = ["-m", "router_imagegen.mcp_server"]
cwd = "/absolute/path/to/router-imagegen"
env_vars = [
  "CODEX_HOME",
  "ROUTER_IMAGE_MODEL",
  "ROUTER_IMAGE_TIMEOUT",
  "ROUTER_IMAGE_MAX_ATTEMPTS",
  "ROUTER_IMAGE_OUTPUT_DIR",
]
startup_timeout_sec = 30
tool_timeout_sec = 1500
enabled_tools = ["generate_image", "edit_image", "get_image_capabilities"]

[[skills.config]]
path = "/absolute/path/to/.codex/skills/.system/imagegen"
enabled = false
```

### Provider 选择

`model_provider` 是 Codex 全局使用的 provider。项目读取这个值，再查找
`[model_providers.<id>]`，因此两处 ID 必须完全一致；如果 ID 含点号，需要把表名
写成 `[model_providers."my.router"]`。

图片客户端只读取选中 provider 表中的：

- `base_url`
- `experimental_bearer_token`

它不会从 `OPENAI_API_KEY`、`env_key`、`auth`、`auth.json`、系统 keyring 或
ChatGPT 登录凭据回退取值。凭据请保存在本机用户配置中，并确保该文件不会进入 Git。

`model_provider` 是 Codex 的全局选择，不是只针对图片的开关；切换它也会改变主对话
使用的 provider。会话级 profile 或 `--config` 覆盖不会传递给本地 MCP 进程。

### MCP 注册

MCP 使用 stdio 传输。`command` 和 `cwd` 使用绝对路径，`command` 指向项目虚拟环境
中的 Python。`env_vars` 只是允许 MCP 继承已经存在的环境变量，不会替变量赋值。

Windows 的 TOML 路径可写成 `C:/path/to/router-imagegen/.venv/Scripts/python.exe`
和 `C:/path/to/router-imagegen`，使用正斜杠可以避免 TOML 转义问题。

如果已有同名 MCP 表，合并字段即可；不要同时保留 stdio 的 `command` 和旧 HTTP
传输的 `url`。迁移旧图片服务时，先清理指向已删除模块的 MCP 表，详见
[迁移指南](docs/migration.md)。

### 禁用内置 ImageGen skill

为了让自然语言图片请求进入本项目，配置中的 `skills.config.path` 应指向包含
`SKILL.md` 的内置 `imagegen` 目录，并设置 `enabled = false`。不要删除 Codex
安装目录里的系统文件。保存配置后完全退出并重新打开 Codex，新的会话才会加载
skill 和 MCP 变更。

如果找不到该目录，可在本机的 Codex skill 根目录搜索：

```bash
CODEX_HOME_DIR="$HOME/.codex"
if [ -n "${CODEX_HOME:-}" ]; then CODEX_HOME_DIR="$CODEX_HOME"; fi
find "$CODEX_HOME_DIR" \
  -path '*/skills/.system/imagegen/SKILL.md' -print
```

Windows PowerShell 可使用：

```powershell
$CodexHome = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { Join-Path $HOME ".codex" }
Get-ChildItem -Path $CodexHome -Filter SKILL.md -Recurse -ErrorAction SilentlyContinue |
  Where-Object { $_.FullName -match '[\\/]skills[\/]\.system[\/]imagegen[\/]SKILL\.md$' } |
  Select-Object -ExpandProperty FullName
```

自定义 `CODEX_HOME` 时，应在启动 Codex Desktop 之前设置它。把 `CODEX_HOME` 写进
MCP 的 `env_vars` 不会改变已经运行的桌面进程读取的配置位置。

### 可选运行参数

可通过 MCP 的 `env_vars` 转发下列变量：

| 变量 | 作用 | 默认值 |
| --- | --- | --- |
| `ROUTER_IMAGE_MODEL` | 默认图片模型 | `gpt-image-2` |
| `ROUTER_IMAGE_TIMEOUT` | 单次 HTTP 超时（秒） | 360 |
| `ROUTER_IMAGE_MAX_ATTEMPTS` | 最大请求次数，范围 1-3 | 1 |
| `ROUTER_IMAGE_OUTPUT_DIR` | 默认输出目录 | `${CODEX_HOME:-$HOME/.codex}/generated_images/router-imagegen` |

重试可能产生重复计费；只有确认 provider 支持幂等或接受重复请求时，才提高
`ROUTER_IMAGE_MAX_ATTEMPTS`。

## 验证

在项目根目录运行以下命令。两条命令只读取配置，不发送图片请求：

macOS / Linux：

```bash
.venv/bin/router-imagegen capabilities
.venv/bin/router-imagegen generate --prompt "test" --dry-run
```

Windows PowerShell：

```powershell
& ".\.venv\Scripts\router-imagegen.exe" capabilities
& ".\.venv\Scripts\router-imagegen.exe" generate --prompt "test" --dry-run
```

检查输出中的 `provider`、`base_url`、`credential_configured` 和 endpoint。重启
Codex 后，确认 `/mcp` 中存在 `router_image`，再调用 `get_image_capabilities`。

自然语言测试（例如“生成一只猫”）会真实请求 provider 并可能产生费用。显式调用
`$router-imagegen` 可在内置 skill 仍未禁用时验证路由是否正确。

## 用法

### 在 Codex 中

直接描述目标即可：

```text
生成一张 1024x1024 的灰色虎斑猫插画，窗边自然光，不要文字和水印。
```

需要编辑时附上图片并说明保留项，例如：

```text
保留主体、裁切和光线，只把背景改成浅色工作室背景。
```

显式调用 skill：

```text
$router-imagegen 生成一张没有文字的产品背景图
```

MCP 提供三个工具：

| 工具 | 用途 |
| --- | --- |
| `generate_image` | 从提示词生成一个或多个变体 |
| `edit_image` | 编辑、局部重绘、mask 编辑和多图合成 |
| `get_image_capabilities` | 查看当前 provider、模型和输入限制 |

### 命令行

生成图片：

```bash
.venv/bin/router-imagegen generate \
  --prompt "A gray tabby cat by a window, no text, no watermark" \
  --size 1024x1024 \
  --out output/router-imagegen/tabby-cat.png
```

编辑图片和 mask：

```bash
.venv/bin/router-imagegen edit \
  --image /absolute/path/base.png \
  --mask /absolute/path/mask.png \
  --prompt "Change only the masked background; preserve the subject and lighting" \
  --out output/router-imagegen/base-edited.png
```

同一提示词生成多个变体时使用 `--n`（1-10）。不同提示词的批量任务使用
`generate-batch`：

```bash
.venv/bin/router-imagegen generate-batch \
  --input examples/prompts.jsonl \
  --out-dir output/router-imagegen/batch \
  --concurrency 5
```

CLI 也支持 `--prompt-file`、`--quality`、`--background`、`--output-format`、
`--output-compression`、`--force`、`--timeout` 和 `--max-attempts`。完整参数可用
`router-imagegen generate --help` 查看。

Windows PowerShell 使用 `.\.venv\Scripts\router-imagegen.exe` 替换
`.venv/bin/router-imagegen`，其余参数相同。
PowerShell 可将示例写成单行，或用反引号换行。

## 兼容性与限制

- 图片接口必须兼容 OpenAI 风格的 generations/edits 路径，且使用 HTTPS；本机回环测试可使用 HTTP。
- 响应必须在 `data` 数组中提供合法的 base64 图片；为避免泄露凭据，客户端不跟随
  重定向，也不下载响应中的远程 URL。
- 编辑最多接收 16 张输入图；单次最多返回 10 张图片。
- mask 必须是与第一张输入图尺寸匹配的透明 PNG。透明区域表示允许编辑的区域。
- provider 可能不支持所有模型参数。遇到 400 时，先从默认尺寸、质量和背景参数开始。
- 本项目复刻的是图片请求、文件保存和 Codex skill 工作流；Codex 宿主的私有图片
  UI、账号额度和模型注册策略不在本项目控制范围内。

## 故障排查

| 现象 | 检查项 |
| --- | --- |
| 找不到 provider | `model_provider` 是否存在，且对应表名完全一致 |
| `credential_configured=false` | 选中 provider 是否有非空 `experimental_bearer_token` |
| MCP 未连接 | `command`、`cwd` 和虚拟环境路径是否为绝对路径；修改后是否重启 Codex |
| 仍由内置 skill 处理 | `skills.config.path` 是否指向目录而非 `SKILL.md` 文件，并确认 `enabled=false` |
| 返回 404 | `base_url` 是否已经包含正确的 `/v1`，provider 是否开放 Image API |
| 响应没有图片 | provider 是否返回 `data[].b64_json`，而不是 URL 或其他字段 |
| 编辑被拒绝 | 输入格式、mask 的 alpha 通道和尺寸是否符合限制 |
| 自定义 `CODEX_HOME` 未生效 | 在启动 Codex Desktop 前设置变量，并确认桌面进程继承了它 |

更完整的平台诊断见 [docs/setup.md](docs/setup.md)；替换旧图片 skill 或 MCP 时，
按 [docs/migration.md](docs/migration.md) 清理重复注册。

## 开发

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[dev]'
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python -m compileall -q src scripts tests
```

Windows PowerShell：

```powershell
py -3 -m venv .venv
& ".\.venv\Scripts\python.exe" -m pip install -e ".[dev]"
& ".\.venv\Scripts\python.exe" -m unittest discover -s tests -v
& ".\.venv\Scripts\python.exe" -m compileall -q src scripts tests
```

测试使用本地 stub，不会调用真实图片服务。提交前请运行 `git diff --check`，并阅读
[CONTRIBUTING.md](CONTRIBUTING.md)。提示词组织建议见
[references/prompting.md](references/prompting.md)。

## 安全

凭据只放在本机用户级 `config.toml`，不要写入 README、命令历史、提示词、日志或
Git。漏洞请按 [SECURITY.md](SECURITY.md) 的私密流程报告。

## 许可证

本项目以 [MIT License](LICENSE) 发布。
