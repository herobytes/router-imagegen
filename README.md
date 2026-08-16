# Router ImageGen for Codex

`router-imagegen` 是一个本地 Codex skill、命令行工具和 stdio MCP
服务，用于生成、编辑和合成图片。它把图片请求发送给用户级
`config.toml` 顶层选中的 OpenAI-compatible 自定义 provider，不依赖宿主是否注册内置 `image_gen`
工具，也不绑定某个供应商品牌或 ChatGPT 订阅等级。

项目只有一个凭据来源：
`${CODEX_HOME:-~/.codex}/config.toml`。运行时先读取顶层
`model_provider`，再查找对应的 `model_providers.<id>` 配置，并使用其中的
`base_url` 和 `experimental_bearer_token`。项目不会从环境变量读取 API key。

> **先看这里：** 需要编辑的是用户级 `${CODEX_HOME:-~/.codex}/config.toml`，不是
> 项目目录里的 `.codex/config.toml`。完整配置需要完成三件事：配置图片 provider、
> 注册 `router_image` MCP、禁用官方 `imagegen` skill。不要删除官方 skill 文件，
> 只在配置中将它设为 disabled。

## 快速开始

适用于已经拥有一个 OpenAI-compatible 图片 API provider 的用户。下面的安装部分同时
覆盖“从 GitHub 克隆”和“已有 checkout”两种情况。

1. **安装项目**：按[安装](#安装)中的平台命令创建虚拟环境，并把项目链接到
   `~/.agents/skills/router-imagegen`（Windows 使用 Junction）。
2. **配置凭据**：打开[用户级 `config.toml`](#配置用户级-configtoml)，填写
   `model_provider`、对应 provider table、`base_url` 和
   `experimental_bearer_token`。
3. **注册 MCP**：按[配置 MCP](#配置-mcp)添加 `[mcp_servers.router_image]`，
   `command` 和 `cwd` 必须是本机的绝对路径。
4. **先做本地验证**：运行 `capabilities` 和 `--dry-run`，确认配置可读且不会产生
   图片请求。
5. **重启并显式验证**：彻底退出并重新打开 Codex，确认 MCP 已连接，然后调用
   `$router-imagegen 生成一只猫`。
6. **屏蔽官方生图 skill**：按[禁用内置 ImageGen Skill](#禁用内置-imagegen-skill)
   添加 `[[skills.config]]`，将官方 `.system/imagegen` 目录设为 `enabled = false`，
   再次彻底重启 Codex。
7. **测试自然语言触发**：输入“生成一只猫”，确认请求由 `router-imagegen` 处理。

第 4 步不会产生图片请求；第 5 步和第 7 步以及后续的编辑、mask 测试会真实调用
provider，可能消耗额度。

### `config.toml` 最小结构

下面展示的是同一份用户级配置文件中需要出现的四个部分。`my_router`、URL、token、
`command` 和 `cwd` 都必须替换成你的实际值；不同系统的完整 MCP 路径见下文。

> **重要：** `model_provider` 是 Codex 的全局当前 provider 选择，不是只给图片
> MCP 使用的开关。修改它会同时改变 Codex 对话和其他请求使用的 provider。这个项目
> 会读取该全局选择，不能在 MCP 内偷偷切换到另一 provider；编辑前请确认这是你希望
> Codex 全局使用的 provider。

```toml
# 必须位于第一个 TOML table 之前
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
env_vars = ["CODEX_HOME", "ROUTER_IMAGE_MODEL", "ROUTER_IMAGE_TIMEOUT", "ROUTER_IMAGE_MAX_ATTEMPTS", "ROUTER_IMAGE_OUTPUT_DIR"]
startup_timeout_sec = 30
tool_timeout_sec = 1500
enabled_tools = ["generate_image", "edit_image", "get_image_capabilities"]

[[skills.config]]
path = "/absolute/path/to/.codex/skills/.system/imagegen"
enabled = false
```

不要机械地复制这段示例覆盖原文件。保留已有配置，把对应部分合并进去；同一个
table 只能定义一次。

provider ID 如果包含点号或其他 TOML 特殊字符，必须引用 table 名，并让顶层值保持
完全相同。例如：

```toml
model_provider = "my.router"

[model_providers."my.router"]
name = "My image-capable router"
base_url = "https://router.example.com/v1"
experimental_bearer_token = "replace-with-your-provider-key"
```

## 文档导航

- [功能范围](#功能范围)
- [系统要求](#系统要求)
- [安装](#安装)
- [从旧安装迁移](#从旧安装迁移)
- [配置用户级 `config.toml`](#配置用户级-configtoml)
- [配置 MCP](#配置-mcp)
- [禁用内置 ImageGen Skill](#禁用内置-imagegen-skill)
- [验证](#验证)
- [CLI 用法](#cli-用法)
- [故障排查](#故障排查)
- [开发与贡献](#开发与贡献)

## 功能范围

- 生成单张图片，或为同一提示词生成 1-10 个变体
- 编辑、局部重绘或合成最多 16 张输入图
- 使用透明 PNG mask 编辑第一张输入图
- 支持风格、构图、身份、产品和多图合成等参考图工作流
- 输出 PNG、JPEG 或 WebP
- 支持模型允许的质量、尺寸、压缩、背景和 moderation 参数
- 使用 JSONL 执行批量生成，并限制并发和重试次数
- 上传前校验真实图片内容、mask 兼容性和文件大小
- 采用流式 multipart 上传，不把所有源文件一次性读入内存
- 默认不覆盖已有文件
- MCP 返回真正的 `image` content，Codex 可以直接内联显示

功能层面覆盖内置图片 skill 的生成、编辑、多图参考、mask、变体、批量、提示词
整理和本地保存流程。宿主私有的进度事件、原生动画和图片 Canvas 属于 Codex
内部 UI，第三方 skill 或 MCP 无法复刻。

最终兼容性由当前 provider 决定。客户端会请求
`POST <base_url>/images/generations` 和
`POST <base_url>/images/edits`；`base_url` 必须写成 provider 的完整 API 根地址
（通常以 `/v1` 结尾）。接口还必须以 `b64_json` 返回图片。不同 provider
可能只支持部分模型或请求参数。

## 工作原理

```text
Codex 对话
    |
    +-- router-imagegen skill
            |
            +-- router_image MCP（优先）
            |       |
            |       +-- 当前 model_provider
            |
            +-- router-imagegen CLI（回退）
```

```text
router-imagegen/
├── SKILL.md
├── agents/openai.yaml
├── references/prompting.md
├── src/router_imagegen/
│   ├── codex_config.py
│   ├── client.py
│   ├── cli.py
│   ├── mcp_server.py
│   ├── outputs.py
│   └── validation.py
├── scripts/
├── examples/
├── tests/
└── pyproject.toml
```

## 系统要求

- Python 3.10 或更高版本
- 一个支持图片 API 的 OpenAI-compatible Codex 自定义 provider
- 用户级 Codex `config.toml`
- 当前 provider 配置中存在内联 `experimental_bearer_token`

MCP 采用 stdio。Codex 会在需要时启动子进程，不需要手动运行常驻服务。

## 安装

### macOS / Linux

打开“终端”，执行：

下面的 `YOUR_GITHUB_USERNAME` 是 GitHub 用户名占位符，只有需要自动克隆时才需要
替换。已有 checkout 时，把 `PROJECT_ROOT` 改成实际目录；脚本会检测并复用它。

```bash
set -euo pipefail
PROJECT_ROOT="$HOME/projects/codex/router-imagegen" # 已有 checkout 时改成实际路径
REPOSITORY_URL="https://github.com/YOUR_GITHUB_USERNAME/router-imagegen.git"
if [ -f "$PROJECT_ROOT/pyproject.toml" ] && [ -f "$PROJECT_ROOT/SKILL.md" ] && [ -d "$PROJECT_ROOT/src/router_imagegen" ]; then
  echo "使用已有项目目录：$PROJECT_ROOT"
elif [ ! -e "$PROJECT_ROOT" ]; then
  git clone "$REPOSITORY_URL" "$PROJECT_ROOT"
else
  echo "目标不是 router-imagegen 项目目录，请先备份或改名：$PROJECT_ROOT" >&2
  exit 1
fi
cd "$PROJECT_ROOT"
python3 -c 'import sys; assert sys.version_info >= (3, 10), "Python 3.10+ is required"'
python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -e .
mkdir -p "$HOME/.agents/skills"
skill_link="$HOME/.agents/skills/router-imagegen"
if [ -e "$skill_link" ] && [ ! -L "$skill_link" ]; then
  echo "目标已是普通目录，请先备份或改名：$skill_link" >&2
  exit 1
elif [ -L "$skill_link" ]; then
  project_real="$(pwd -P)"
  link_real="$(cd "$skill_link" 2>/dev/null && pwd -P || true)"
  if [ "$link_real" = "$project_real" ]; then
    echo "符号链接已指向当前 checkout：$skill_link"
  else
    echo "符号链接指向其他目录或已失效，请先处理：$skill_link" >&2
    exit 1
  fi
else
  ln -s "$PWD" "$skill_link"
fi
```

不要把两个不同的图片 skill 同时留在 Codex 的 skills 根目录中。

升级已有 checkout 时，重新安装 editable package：

```bash
set -euo pipefail
PROJECT_ROOT="/absolute/path/to/router-imagegen" # 改成实际 checkout
cd "$PROJECT_ROOT"
.venv/bin/python -m pip install -e .
```

### Windows

1. 点击开始菜单。
2. 输入 `PowerShell`。
3. 打开“Windows PowerShell”或“终端”。
4. 执行下面的命令，并按实际位置修改项目路径。

下面的 `YOUR_GITHUB_USERNAME` 是 GitHub 用户名占位符，只有需要自动克隆时才需要
替换。已有 checkout 时，把 `$ProjectRoot` 改成实际目录；脚本会检测并复用它。

```powershell
$ErrorActionPreference = "Stop"
$ProjectRoot = Join-Path $HOME "projects\codex\router-imagegen" # 已有 checkout 时改成实际路径
$RepositoryUrl = "https://github.com/YOUR_GITHUB_USERNAME/router-imagegen.git"
if ((Test-Path (Join-Path $ProjectRoot "pyproject.toml")) -and
    (Test-Path (Join-Path $ProjectRoot "SKILL.md")) -and
    (Test-Path (Join-Path $ProjectRoot "src\router_imagegen"))) {
  Write-Host "使用已有项目目录：$ProjectRoot"
} elseif (-not (Test-Path $ProjectRoot)) {
  git clone $RepositoryUrl $ProjectRoot
} else {
  throw "目标不是 router-imagegen 项目目录，请先备份或改名：$ProjectRoot"
}
Set-Location $ProjectRoot
& py -3 -c "import sys; assert sys.version_info >= (3, 10), 'Python 3.10+ is required'"
py -3 -m venv .venv
& ".\.venv\Scripts\python.exe" -m pip install --upgrade pip
& ".\.venv\Scripts\python.exe" -m pip install -e .
New-Item -ItemType Directory -Force "$HOME\.agents\skills" | Out-Null
$SkillLink = "$HOME\.agents\skills\router-imagegen"
if (Test-Path -LiteralPath $SkillLink) {
  $SkillItem = Get-Item -LiteralPath $SkillLink -Force
  $ProjectPath = (Resolve-Path -LiteralPath (Get-Location).Path).Path
  $SkillPath = (Resolve-Path -LiteralPath $SkillLink).Path
  if (($SkillItem.Attributes -band [IO.FileAttributes]::ReparsePoint) -and ($SkillPath -eq $ProjectPath)) {
    Write-Host "Junction 已指向当前 checkout：$SkillLink"
  } else {
    throw "目标已存在且不是指向当前 checkout 的 Junction，请先确认、备份或改名：$SkillLink"
  }
} else {
  New-Item -ItemType Junction -Path $SkillLink -Target (Get-Location).Path | Out-Null
}
```

如果 `$SkillLink` 指向别处或是普通目录，脚本会停止，不会自动删除已有内容。

升级已有 checkout 后重新执行：

```powershell
$ErrorActionPreference = "Stop"
$ProjectRoot = "C:\absolute\path\to\router-imagegen" # 改成实际 checkout
Set-Location $ProjectRoot
& ".\.venv\Scripts\python.exe" -m pip install -e .
```

## 从旧安装迁移

如果这台机器以前配置过其他本地图片 skill 或图片 MCP，请先清理旧注册，再启用
`router-imagegen`：

1. 在用户级 `config.toml` 中删除所有指向已删除项目、旧虚拟环境或旧模块的
   `[mcp_servers.<旧服务名>]` table；不要只改 table 名。最终只保留本项目的
   `[mcp_servers.router_image]` 作为图片相关 MCP 条目，其他无关 MCP 服务不要动。
2. 删除或移出 `~/.agents/skills`（Windows 为 `$HOME\.agents\skills`）下的旧图片
   skill 目录或链接。不要仅仅改目录名后继续留在 skills 根目录中。
3. 按[配置 MCP](#配置-mcp)重新检查 `command`、`cwd`、`enabled = true`，再按
   [禁用内置 ImageGen Skill](#禁用内置-imagegen-skill)完成官方 skill 的禁用。

不要为了迁移而删除官方 `.system/imagegen` 文件；它只应通过用户级配置覆盖来禁用。

## 配置用户级 `config.toml`

这是唯一需要填写 provider 地址和 bearer token 的文件。Codex 官方文档也规定，
`model_provider`、`model_providers` 和 skill enablement 属于用户级配置；项目级
`.codex/config.toml` 不能覆盖 provider 选择。参考官方
[配置文件说明](https://learn.chatgpt.com/docs/config-file/config-reference) 和
[自定义 model provider](https://learn.chatgpt.com/docs/config-file/config-advanced#custom-model-providers)。

### 1. 打开正确的文件

默认路径如下：

- macOS / Linux 默认路径：`~/.codex/config.toml`
- Windows 默认路径：`$HOME\.codex\config.toml`
- 自定义 Codex 主目录：macOS / Linux 为 `$CODEX_HOME/config.toml`，Windows
  PowerShell 为 `$env:CODEX_HOME\config.toml`

如果选择自定义 `CODEX_HOME`，先完成下方“自定义 `CODEX_HOME`”设置，再运行打开文件
命令；否则命令会按当前环境打开默认的 `~/.codex/config.toml`。

最短设置方式：macOS / Linux 在当前终端执行
`export CODEX_HOME="$HOME/.codex-router"`；Windows PowerShell 执行
`$env:CODEX_HOME = (Join-Path $HOME ".codex-router")`。若要让桌面应用在新进程中也
继承 Windows 的值，请使用下方的永久用户级设置并重启 Codex。

macOS / Linux 可以在终端执行：

```bash
CODEX_HOME_DIR="${CODEX_HOME:-$HOME/.codex}"
umask 077
mkdir -p "$CODEX_HOME_DIR"
touch "$CODEX_HOME_DIR/config.toml"
chmod 600 "$CODEX_HOME_DIR/config.toml"
${EDITOR:-nano} "$CODEX_HOME_DIR/config.toml"
```

Windows PowerShell 可以执行：

```powershell
$CodexHome = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { Join-Path $HOME ".codex" }
New-Item -ItemType Directory -Force $CodexHome | Out-Null
notepad (Join-Path $CodexHome "config.toml")
```

如果文件已经存在，先备份一份再编辑。不要把整个示例覆盖到现有配置上；只合并
下面缺少的顶层键和 table。

如果使用自定义 `CODEX_HOME`，必须让**启动 Codex 的桌面进程和 MCP 子进程都继承同一
个值**。MCP 配置里的 `env_vars = ["CODEX_HOME", ...]` 只是把父进程中已经存在的
变量转发给 MCP，不会创建或设置它；如果 Codex 没有继承该变量，客户端会回退到
`~/.codex/config.toml`，从而读到另一份配置。

macOS / Linux 可在启动 Codex 的同一个终端会话中设置：

```bash
export CODEX_HOME="$HOME/.codex-router"
```

需要长期使用时，把这行加入实际启动环境（例如 shell profile），然后彻底退出并重新
打开 Codex。由 Finder、Dock 或其他图形启动器打开的桌面应用不一定读取你的 shell
profile；这种情况下优先使用默认 `~/.codex`，或按操作系统的应用启动环境方式设置
`CODEX_HOME`。

Windows PowerShell 的永久用户级设置如下。设置后关闭已有 PowerShell 和 Codex，再
重新打开它们：

```powershell
$CustomCodexHome = Join-Path $HOME ".codex-router"
[Environment]::SetEnvironmentVariable("CODEX_HOME", $CustomCodexHome, "User")
$env:CODEX_HOME = $CustomCodexHome  # 让当前 PowerShell 立即可用
```

配置文件含 bearer token。macOS / Linux 请保持 Unix 权限 `600`（上面的命令已强制
设置）；Windows 请保存在当前用户私有目录并使用默认用户 ACL，不要放进共享项目或
Git 仓库。

### 2. 配置图片 provider

provider ID 没有写死。下面的 `my_router` 只是示例，可以换成任意非保留的自定义
ID；URL 和 token 必须换成实际 provider 提供的值。包含点号的 ID 要按上面的引用
写法配置。`openai`、`ollama` 和
`lmstudio` 是 Codex 保留 ID，不能用于自定义 provider：

```toml
model_provider = "my_router"

[model_providers.my_router]
name = "My image-capable router"
base_url = "https://router.example.com/v1"
wire_api = "responses"
experimental_bearer_token = "replace-with-your-provider-key"
```

必须替换的字段：

| 字段 | 填写内容 |
| --- | --- |
| `model_provider` | 当前要使用的 provider ID |
| `[model_providers.<id>]` | 与 `model_provider` 完全相同的 ID |
| `base_url` | provider 的完整 API 根地址，通常包含 `/v1` |
| `experimental_bearer_token` | provider 发放的 key，直接写在该 table 中 |

`wire_api` 等 Codex 宿主字段可以保留，但本项目只使用该 table 内的
`experimental_bearer_token`。`env_key` 一旦存在会被明确拒绝；`OPENAI_API_KEY`、命令式
`auth`、`auth.json`、系统 keyring 和 ChatGPT 登录 token 都不会被 MCP 读取或回退使用。
如果同时存在 inline token，inline token 优先且不会执行 `auth`；如果只有这些其他凭据
方式而没有 inline token，`capabilities` 会失败。不要把 token 写进 MCP 的 `env`、
`env_vars`、命令行、skill 或 Git。

把示例合并到已有配置时：

- 顶层只保留一个 `model_provider`；已有该键时修改它，不要再追加第二个。
- 把 `model_provider` 放在第一个 TOML table 之前，避免它误入其他 table。
- `[model_providers.<id>]` 中的 ID 必须与 `model_provider` 完全一致。
- 已有同名 `[model_providers.<id>]` table 时直接补齐字段，不要重复声明同一个 table。
- 可以保留 Codex 宿主需要的 `wire_api`、`requires_openai_auth` 等字段；
  图片客户端会忽略它们。
- 当前 provider table 必须同时包含非空 `base_url` 和
  `experimental_bearer_token`。
- provider ID 不得带首尾空格；token 必须是非空、无空白的可见 ASCII 字符串，复制
  token 时不要把换行或引号一并粘进去。

运行时查找链路固定为：

```text
config.toml:model_provider
        |
        v
config.toml:model_providers.<当前 ID>
        |
        +-- base_url
        +-- experimental_bearer_token
```

这里的“当前 provider”只指用户级基础 `config.toml` 顶层的
`model_provider`。Codex 不会把 `--profile`、`--config/-c` 或其他会话临时覆盖
暴露给本地 MCP，因此图片客户端不会尝试猜测或合并这些覆盖，也不会读取项目级
provider 配置。若当前 Codex 会话使用了这类覆盖，请先把期望的图片 provider
同步到基础配置并调用 `get_image_capabilities` 核对；在两者不一致时不要上传敏感
图片。

图片客户端只认 inline token，不会悄悄选择另一份凭据；`env_key` 会直接报配置错误，
而只配置命令式 `auth`、`requires_openai_auth`、环境变量、`auth.json`、系统 keyring
或 ChatGPT 登录 token 时，会报缺少 `experimental_bearer_token`。

`experimental_bearer_token` 会以明文保存在用户配置中。不要把真实 token
粘贴到聊天、截图、日志或 Git。若需要重新收紧 macOS / Linux 的权限，下面的写法会
正确处理自定义 `CODEX_HOME`：

```bash
if [ -n "${CODEX_HOME:-}" ]; then
  chmod 600 "$CODEX_HOME/config.toml"
else
  chmod 600 "$HOME/.codex/config.toml"
fi
```

## 配置 MCP

把下面**对应操作系统的一段**追加到同一份用户级 `config.toml`。如果已有
`[mcp_servers.router_image]`，请修改已有 table，不要重复声明；如果同一路径的
`[[skills.config]]` 已经存在，也应修改原条目的 `enabled`，不要追加重复项。把
`enabled = true`、`command`、`args`、`cwd` 和 `env_vars` 校正为下面的 stdio 配置。
如果已有 table 来自 HTTP MCP，必须删除旧的 `url`、HTTP-only `auth`/headers 等字段，
stdio 配置不能同时保留 `url` 和 `command`。同时删除其他已经失效的图片 MCP table，
图片相关条目最终只保留 `router_image` 这一条，其他无关 MCP 服务不要动，避免 Codex
启动不存在的服务或出现重复工具。

下面的示例只转发 `CODEX_HOME` 和可选的非凭据运行参数，不包含 key 或 API 地址；MCP
启动后会读取上一节的同一份用户级 `config.toml`。`env_vars` 是环境变量白名单，
不会给变量赋值；自定义 `CODEX_HOME` 的继承要求见上一节。

`command`、`cwd` 和 Python 模块路径都必须是实际存在的绝对路径。MCP 使用 stdio，
不需要手动运行常驻服务器；Codex 会在启动时拉起它。

### macOS

```toml
[mcp_servers.router_image]
enabled = true
command = "/Users/你的用户名/projects/codex/router-imagegen/.venv/bin/python"
args = ["-m", "router_imagegen.mcp_server"]
cwd = "/Users/你的用户名/projects/codex/router-imagegen"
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
```

### Linux

```toml
[mcp_servers.router_image]
enabled = true
command = "/home/你的用户名/projects/codex/router-imagegen/.venv/bin/python"
args = ["-m", "router_imagegen.mcp_server"]
cwd = "/home/你的用户名/projects/codex/router-imagegen"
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
```

### Windows

TOML 字符串中建议使用正斜杠：

```toml
[mcp_servers.router_image]
enabled = true
command = "C:/Users/你的用户名/projects/codex/router-imagegen/.venv/Scripts/python.exe"
args = ["-m", "router_imagegen.mcp_server"]
cwd = "C:/Users/你的用户名/projects/codex/router-imagegen"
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
```

修改后彻底退出并重新打开 Codex。只新建一个对话可能不会重新加载 MCP 子进程。

默认只尝试一次请求，避免网络超时后重复创建图片和计费。最大允许 3 次；
`tool_timeout_sec = 1500` 为 3 次、每次 360 秒和退避时间留出了空间。

## 禁用内置 ImageGen Skill

先确认新 skill 和 MCP 正常，再禁用内置 `imagegen`，让自然语言生图请求只匹配
一个工作流。不要编辑或删除 Codex 随应用分发的 `.system/imagegen` 文件；只修改
用户级 `config.toml`。

在用户级 `config.toml` 顶层增加一项。根据 Codex 官方配置定义，
`skills.config.path` 必须指向**包含 `SKILL.md` 的 skill 目录**，不能指向
`SKILL.md` 文件本身。官方字段说明见
[config reference](https://learn.chatgpt.com/docs/config-file/config-reference#configtoml)。

先确认官方目录确实存在：

macOS / Linux：

```bash
CODEX_HOME_DIR="${CODEX_HOME:-$HOME/.codex}"
IMAGEGEN_SKILL_DIR="$CODEX_HOME_DIR/skills/.system/imagegen"
if [ -f "$IMAGEGEN_SKILL_DIR/SKILL.md" ]; then
  echo "官方 imagegen skill 已找到：$IMAGEGEN_SKILL_DIR"
else
  echo "找不到官方 imagegen skill，请不要猜路径；正在搜索：$CODEX_HOME_DIR" >&2
  find "$CODEX_HOME_DIR" -path '*/skills/.system/imagegen/SKILL.md' -print >&2
  exit 1
fi
```

Windows PowerShell：

```powershell
$CodexHome = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { Join-Path $HOME ".codex" }
$ImagegenSkillDir = Join-Path $CodexHome "skills\.system\imagegen"
if (Test-Path (Join-Path $ImagegenSkillDir "SKILL.md")) {
  Write-Host "官方 imagegen skill 已找到：$ImagegenSkillDir"
} else {
  Write-Host "找不到官方 imagegen skill，正在搜索：$CodexHome"
  Get-ChildItem -Path $CodexHome -Filter "SKILL.md" -Recurse -ErrorAction SilentlyContinue |
    Where-Object { $_.FullName -match "[\\/]skills[\\/]\.system[\\/]imagegen[\\/]SKILL\.md$" } |
    Select-Object -ExpandProperty FullName
  throw "请使用实际包含 SKILL.md 的官方 imagegen 目录，不要猜路径"
}
```

如果配置中已经有其他 `[[skills.config]]` 项，继续追加一项即可；如果已经存在同一
官方目录的条目，直接把它改为 `enabled = false`，不要重复追加。不要把它嵌套到
`[mcp_servers.router_image]` 或 `[model_providers.<id>]` 中。

macOS：

```toml
[[skills.config]]
path = "/Users/你的用户名/.codex/skills/.system/imagegen"
enabled = false
```

Linux：

```toml
[[skills.config]]
path = "/home/你的用户名/.codex/skills/.system/imagegen"
enabled = false
```

Windows：

```toml
[[skills.config]]
path = "C:/Users/你的用户名/.codex/skills/.system/imagegen"
enabled = false
```

如果使用自定义 `CODEX_HOME`，把示例中的 `.codex` 换成实际绝对目录，并确认 Codex
桌面进程继承了这个变量。保存后彻底退出并重新打开 Codex；先明确调用一次
`$router-imagegen`，再用“生成一只猫”等自然语言测试隐式触发。

重启必须是**彻底退出并重新打开 Codex**，因为只新建对话通常不会重新加载 skill
目录或 MCP 子进程。验证顺序建议是：先确认 `/mcp` 中有 `router_image`，再调用
`$router-imagegen`，最后测试不带 skill 名称的自然语言请求。

确认替代方案正常后，把任何旧的自定义生图 skill 移出所有 skills 根目录。只改目录
名称但仍留在 skills 目录下，Codex 仍可能发现它。

## 验证

先执行不会调用图片 API 的本地验证。下面的命令会读取并校验当前 provider 配置，
但不会发出图片请求。

macOS / Linux：

```bash
set -euo pipefail
PROJECT_ROOT="/absolute/path/to/router-imagegen" # 改成实际 checkout
cd "$PROJECT_ROOT"
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/router-imagegen capabilities
.venv/bin/router-imagegen generate \
  --prompt "一只灰色虎斑猫" \
  --size 1024x1024 \
  --out output/router-imagegen/cat.png \
  --dry-run
```

Windows PowerShell：

```powershell
$ErrorActionPreference = "Stop"
$ProjectRoot = "C:\absolute\path\to\router-imagegen" # 改成实际 checkout
Set-Location $ProjectRoot
& ".\.venv\Scripts\python.exe" -m unittest discover -s tests -v
& ".\.venv\Scripts\router-imagegen.exe" capabilities
& ".\.venv\Scripts\router-imagegen.exe" generate `
  --prompt "一只灰色虎斑猫" `
  --size 1024x1024 `
  --out "output/router-imagegen/cat.png" `
  --dry-run
```

`capabilities` 会显示 provider ID 和 `base_url`；`--dry-run` 还会显示完整
endpoint。两者都会显示类似
`codex_config:model_providers.my_router.experimental_bearer_token` 的凭据来源，但
不会显示 token 值。

重启 Codex 后：

1. 在 `/mcp` 或 MCP 设置中确认 `router_image` 已连接。
2. 让 Codex 调用 `get_image_capabilities`，确认
   `credential_configured` 为 `true`。
3. 明确测试：`$router-imagegen 生成一只猫`。
4. 隐式测试：`生成一只猫`。
5. 附加一张图片并说：“只把背景换成夜景，主体、构图和光线保持不变”。

第 3-5 步会真实调用当前 provider，并可能消耗额度。

## CLI 用法

生成：

```bash
.venv/bin/router-imagegen generate \
  --prompt "A gray tabby cat beside a sunlit window, no text, no watermark" \
  --size 1024x1024 \
  --quality medium \
  --out output/router-imagegen/cat.png
```

使用多张参考图和 mask 编辑：

```bash
.venv/bin/router-imagegen edit \
  --image /absolute/path/base.png \
  --image /absolute/path/style.png \
  --mask /absolute/path/mask.png \
  --prompt "Image 1 is the edit target; Image 2 is the style reference. Change only the masked background; preserve the subject and crop." \
  --out output/router-imagegen/base-edited.png
```

执行 JSONL 批量生成：

```bash
.venv/bin/router-imagegen generate-batch \
  --input examples/prompts.jsonl \
  --out-dir output/router-imagegen/batch \
  --concurrency 5
```

主要参数：

```text
generate
  --prompt / --prompt-file
  --model --n --size --quality --background
  --output-format --output-compression --moderation
  --out / --out-dir --force --dry-run

edit
  包含 generate 参数
  --image 可重复最多 16 次
  --mask
  --input-fidelity

generate-batch
  --input JSONL
  --out-dir
  --concurrency 1..25
  --fail-fast
```

默认模型是 `gpt-image-2`。可以用 `--model` 覆盖单次 CLI 请求，或使用
`ROUTER_IMAGE_MODEL` 修改 MCP 默认值。尺寸、透明背景、fidelity 和 moderation
等模型级能力以当前 provider 的实际支持为准。

## 可选运行环境变量

以下变量不包含 provider 凭据：

| 变量 | 默认值 | 作用 |
| --- | --- | --- |
| `ROUTER_IMAGE_MODEL` | `gpt-image-2` | MCP / CLI 默认图片模型 |
| `ROUTER_IMAGE_TIMEOUT` | `360` | 单次 HTTP 超时秒数 |
| `ROUTER_IMAGE_MAX_ATTEMPTS` | `1` | 尝试次数 1-3；重试可能重复计费 |
| `ROUTER_IMAGE_OUTPUT_DIR` | Codex 生成图片目录 | MCP 默认保存目录 |
| `CODEX_HOME` | `~/.codex` | 用户配置和默认图片目录根路径 |

不要把凭据变量加入 MCP 的 `env_vars`。客户端不会读取它。

## 故障排查

### 找不到当前 Provider

- 确认编辑的是用户级 `config.toml`。
- 确认顶层 `model_provider` 是非空 provider ID。
- 确认 `[model_providers.<当前 ID>]` 存在。
- 确认当前 table 包含 `base_url` 和 `experimental_bearer_token`。
- 删除 `env_key`；它会被图片客户端明确拒绝，即使同时存在 inline token。
- 只使用 `requires_openai_auth`、命令式 `auth`、登录 token 或 keyring
  的 provider 无法为这个本地 MCP 提供凭据。
- 如果配置了自定义 `CODEX_HOME`，在启动 Codex 的环境中运行
  `echo "$CODEX_HOME"`（PowerShell 使用 `$env:CODEX_HOME`），确认它与实际编辑的
  `config.toml` 属于同一目录。

### Skill 能看到，但 MCP 工具看不到

- skill 发现和 MCP 注册是两条独立链路。
- 检查 `command` 和 `cwd` 是否为绝对路径。
- 确认依赖安装在 MCP 配置所指向的 `.venv`。
- 完全重启 Codex，并检查 `router_image` 的启动错误。

### HTTP 401 / 403

- 检查当前 provider 的 inline token、余额和图片模型权限。
- 调用 `get_image_capabilities`，确认 provider 和凭据来源。
- 如果 token 泄露，请到 provider 后台轮换；不要把完整 token 粘贴到日志或聊天。

### HTTP 404

- 确认当前 provider 提供 OpenAI-compatible Image API。
- 客户端只会去掉 `base_url` 末尾的斜杠，不会猜测或补写版本路径，然后再追加
  `/images/generations` 或 `/images/edits`。
- 生产 provider 必须使用 HTTPS；HTTP 只允许本机回环地址用于测试。

### 编辑请求被本地校验拒绝

- 输入必须是真实 PNG、JPEG 或 WebP，单文件不超过 50 MB。
- 不接受符号链接图片。
- mask 必须是带 alpha 通道、与第一张输入图兼容的 PNG。
- 客户端只接受 `b64_json` 图片数据，不下载响应中的 URL。

### 仍然唤起内置 ImageGen

- 核对 `[[skills.config]]` 中的绝对目录。
- 核对 `enabled = false`，然后彻底重启 Codex。
- 确认替代 skill 链接位于 `~/.agents/skills/router-imagegen`。
- 先明确调用一次 `$router-imagegen`，再测试隐式触发。

## 安全

- `.env`、`.venv`、生成目录、缓存和构建产物应由 `.gitignore` 排除。
- bearer token 只用于内存中的 `Authorization` header。
- capabilities、dry-run、异常和对象表示不会暴露 token。
- HTTP 客户端拒绝把 bearer 跟随重定向发送到其他地址。
- 编辑操作会把指定图片上传到当前 provider；不要使用必须留在本机的文件。
- inline bearer 是用户配置中的明文；请保护本机账号和配置文件。

报告安全问题时，不要在公开 issue 中附带 token、私密图片或敏感日志。只提供经过
脱敏的最小复现，并使用仓库维护者提供的私密安全渠道。

## 开发与贡献

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[dev]'
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python -m compileall -q src tests
```

提交变更前运行完整测试和 `git diff --check`。行为改动应增加对应回归测试，
用户可见的改动应同步更新文档。单元测试不得调用真实 provider，也不得提交凭据或
生成图片。

贡献应包含清晰的问题说明、聚焦的补丁，以及与风险相称的测试覆盖。请避免把无关
重构和格式化混入同一个变更。

完整开发流程见 [CONTRIBUTING.md](CONTRIBUTING.md)，私密漏洞报告方式见
[SECURITY.md](SECURITY.md)。

## 许可证

本项目使用 MIT License，详见 [LICENSE](LICENSE)。

## 官方参考

- [Build skills](https://learn.chatgpt.com/docs/build-skills)
- [Codex configuration reference](https://learn.chatgpt.com/docs/config-file/config-reference)
- [Custom model providers](https://learn.chatgpt.com/docs/config-file/config-advanced#custom-model-providers)
- [Model Context Protocol](https://learn.chatgpt.com/docs/extend/mcp)
- [Image generation API](https://developers.openai.com/api/docs/guides/image-generation)
