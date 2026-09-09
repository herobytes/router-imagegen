# Router ImageGen for Codex

通过 Codex 用户配置中当前选中的 OpenAI-compatible provider，生成和编辑图片。
支持 PNG、JPEG、WebP 等常见图片文件格式。项目同时提供 Codex skill、stdio MCP
server 和命令行工具；图片请求直接发送到该 provider 的 Image API。

## 功能

- 文生图、图片编辑、局部重绘、换背景和多图合成
- PNG、JPEG、WebP 输出，以及透明背景（由 provider 决定是否支持）
- PNG/JPEG/WebP 输入，支持透明 PNG mask
- 一次请求生成多个变体，或通过 JSONL 批量生成
- MCP 工具返回可在 Codex 中继续使用的本地图片
- 从 `config.toml` 的顶层 `model_provider` 动态读取 provider，不绑定某一家服务
- 自动路由 GPT Image 2.5：普通生成使用 Flare，精细生成和编辑使用 Sunburst
- GPT Image 2.5 支持 `xhigh` 和 `max` 图片质量
- 默认原样发送用户提示词，仅去除首尾空白
- CLI 支持预览参数的 `--dry-run`，不会调用图片 API

## 系统要求

- Python 3.10 或更高版本
- Codex Desktop 或 Codex CLI
- 一个提供 OpenAI-compatible Image API 的 provider
- provider 支持以下接口：
  - `POST /images/generations`
  - `POST /images/edits`
- 成功响应包含 `data[].b64_json`。只返回远程 URL 的接口目前不兼容

provider 的实际模型名称、尺寸、质量和透明背景能力由服务端决定。项目默认使用
自动路由：生成选择 `gpt-image-2.5-flare`，编辑选择
`gpt-image-2.5-sunburst`。`model_profile=speed` 固定偏向 Flare，
`model_profile=precision` 固定偏向 Sunburst；图片质量是独立参数。可以通过
`ROUTER_IMAGE_MODEL`、MCP 的 `model` 或命令行 `--model` 固定覆盖。

## 安装

先将仓库 checkout 到本地，然后在项目根目录执行安装脚本。

macOS / Linux：

```bash
python3 scripts/install.py install
```

Windows PowerShell：

```powershell
py -3 scripts/install.py install
```

安装脚本会创建或更新项目 `.venv`、安装依赖、注册 `router_image` MCP、创建用户 skill 链接，
并禁用内置的 `imagegen` skill。它只读取当前选中的 provider，不会修改 `model_provider` 或 API key。

卸载时使用：

```bash
python3 scripts/install.py uninstall
```

Windows 使用：

```powershell
py -3 scripts/install.py uninstall
```

安装完成后，也可以使用已安装的命令更新或卸载：
`router-imagegen install --image-model your-image-model`、
`router-imagegen uninstall`。

安装脚本必须从本地 checkout 执行，不使用 `curl | bash`。把仓库或 skill 链接交给 AI 后，
AI 可以发现并提出这些命令，但修改用户配置、创建链接和安装依赖仍可能需要宿主授权。

## 配置

安装前只需在用户级配置中准备 provider：

| 平台 | 默认路径 |
| --- | --- |
| macOS / Linux | `~/.codex/config.toml` |
| Windows | `$HOME\.codex\config.toml` |
| 自定义 | `$CODEX_HOME/config.toml` |

将 provider 片段合并到现有文件中；安装脚本会自动写入 MCP 和 skill 配置。

```toml
model_provider = "my_router"

[model_providers.my_router]
name = "My image-capable router"
base_url = "https://router.example.com/v1"
wire_api = "responses"
experimental_bearer_token = "replace-with-your-provider-key"
```

`model_provider` 是 Codex 的全局 provider 选择，必须与 `model_providers` 下的表名一致。
项目只读取选中 provider 的 `base_url` 和 `experimental_bearer_token`，不会从环境变量、
`auth.json`、keyring 或登录凭据回退取 key。凭据不要提交到 Git。

默认 `--image-model auto`，按操作自动选择 Flare 或 Sunburst。需要让生成和编辑都
固定使用同一模型时，在安装命令中加入：

```bash
python3 scripts/install.py install --image-model your-image-model
```

普通调用不传 `model`：先遵守安装时固定的模型，否则按 `model_profile` 路由。
调用时显式传 `model=auto` 会为该次请求绕过固定模型并强制恢复 profile 路由。

| `model_profile` | 生成 | 编辑 |
| --- | --- | --- |
| `auto` | Flare | Sunburst |
| `speed` | Flare | Flare |
| `precision` | Sunburst | Sunburst |

`model_profile` 是本地路由参数，不会发送给 provider。具体 `model`、固定环境模型、
profile 的优先级相互独立于 `quality`。生成默认质量为 `medium`，编辑默认质量为
`high`；显式传入 `quality` 时始终使用用户选择。

使用自定义 `CODEX_HOME` 时，应在启动 Codex 前设置它。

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

这段提示词会按原文发送，不会被 skill 或 CLI 静默翻译、扩写或增加负面词。模型、
质量和输出设置通过独立请求参数传递。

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

CLI 也支持 `--prompt-file`、`--model`、`--model-profile`、`--quality`、
`--background`、`--output-format`、
`--output-compression`、`--force`、`--timeout` 和 `--max-attempts`。完整参数可用
`router-imagegen generate --help` 查看。

CLI 默认原样发送提示词。`--augment` 显式启用结构化提示词；提供 `--style`、
`--scene` 等结构字段也视为显式启用。`--no-augment` 可强制忽略结构字段并保持原文。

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
- GPT Image 2.5 Sunburst 和 Flare 支持 `low`、`medium`、`high`、`xhigh`、`max`
  和 `auto`；较早的 GPT Image 模型不接受 `xhigh` 或 `max`。
- `xhigh` 和 `max` 是图片质量，不是 Codex 思维强度。图片工具不会修改 Codex 当前
  模型或 `model_reasoning_effort`，也不会额外调用 Luna 进行路由。
- 本项目保证发往 provider 的提示词除首尾空白外不变；provider 内部行为不在项目控制范围内。
- GPT Image 2 支持透明背景仍属于 preview；其他模型是否支持透明背景由 provider 决定。
- 本项目不做提示词内容审核，也不向图片接口发送 moderation 档位；provider 和 Codex
  宿主仍可能按各自策略拒绝请求，此类拒绝不由本项目控制。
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
| 内容请求被拒绝 | 查看 provider 返回的错误；本项目不执行额外内容审核，也无法更改 provider 或宿主策略 |
| 自定义 `CODEX_HOME` 未生效 | 在启动 Codex Desktop 前设置变量，并确认桌面进程继承了它 |

## 安全

凭据只放在本机用户级 `config.toml`，不要写入 README、命令历史、提示词、日志或
Git。漏洞请按 [SECURITY.md](SECURITY.md) 的私密流程报告。

## 许可证

本项目以 [MIT License](LICENSE) 发布。
