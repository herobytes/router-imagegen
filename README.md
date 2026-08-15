# Router ImageGen for Codex

`router-imagegen` 是一个本地 Codex skill、命令行工具和 stdio MCP
服务，用于生成、编辑和合成图片。它把图片请求发送给用户级
`config.toml` 顶层选中的 OpenAI-compatible 自定义 provider，不依赖宿主是否注册内置 `image_gen`
工具，也不绑定某个供应商品牌或 ChatGPT 订阅等级。

项目只有一个凭据来源：
`${CODEX_HOME:-~/.codex}/config.toml`。运行时先读取顶层
`model_provider`，再查找对应的 `model_providers.<id>` 配置，并使用其中的
`base_url` 和 `experimental_bearer_token`。项目不会从环境变量读取 API key。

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

```bash
cd ~/projects/codex/router-imagegen
python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -e .
mkdir -p "$HOME/.agents/skills"
skill_link="$HOME/.agents/skills/router-imagegen"
if [ -e "$skill_link" ] && [ ! -L "$skill_link" ]; then
  echo "目标已是普通目录，请先备份或改名：$skill_link"
else
  ln -sfn "$PWD" "$skill_link"
fi
```

升级已有 checkout 时，重新安装 editable package：

```bash
cd ~/projects/codex/router-imagegen
.venv/bin/python -m pip install -e .
```

### Windows

1. 点击开始菜单。
2. 输入 `PowerShell`。
3. 打开“Windows PowerShell”或“终端”。
4. 执行下面的命令，并按实际位置修改项目路径。

```powershell
cd "$HOME\projects\codex\router-imagegen"
py -3 -m venv .venv
& ".\.venv\Scripts\python.exe" -m pip install --upgrade pip
& ".\.venv\Scripts\python.exe" -m pip install -e .
New-Item -ItemType Directory -Force "$HOME\.agents\skills" | Out-Null
$SkillLink = "$HOME\.agents\skills\router-imagegen"
if (Test-Path -LiteralPath $SkillLink) {
  Write-Warning "目标已存在，请先确认、备份或改名：$SkillLink"
} else {
  New-Item -ItemType Junction -Path $SkillLink -Target (Get-Location).Path | Out-Null
}
```

升级已有 checkout 后重新执行：

```powershell
& ".\.venv\Scripts\python.exe" -m pip install -e .
```

### 从旧项目名迁移

Python 会把重命名前后的项目视为两个独立 distribution。复用旧 `.venv` 时，先卸载
旧包，再安装新包；否则会残留失效的旧命令。

macOS / Linux：

```bash
.venv/bin/python -m pip uninstall -y finerouter-imagegen
.venv/bin/python -m pip install -e .
old_skill="$HOME/.agents/skills/finerouter-imagegen"
if [ -L "$old_skill" ]; then
  unlink "$old_skill"
fi
```

Windows PowerShell：

```powershell
& ".\.venv\Scripts\python.exe" -m pip uninstall -y finerouter-imagegen
& ".\.venv\Scripts\python.exe" -m pip install -e .
$OldSkill = "$HOME\.agents\skills\finerouter-imagegen"
if ((Test-Path -LiteralPath $OldSkill) -and
    (Get-Item -LiteralPath $OldSkill -Force).LinkType) {
  Remove-Item -LiteralPath $OldSkill
}
```

这些命令只自动移除旧的链接。若旧路径是普通目录，不要直接删除；先检查并备份其中
属于用户的文件。

还必须编辑用户级 `config.toml`，删除旧的
`[mcp_servers.finerouter_image]` 整个 table（从该标题到下一个 TOML table 之前的
所有字段），再按下文添加 `[mcp_servers.router_image]`。不要同时保留新旧两个 MCP
注册；旧注册会继续尝试启动已移除的 `finerouter_imagegen.mcp_server`，导致 Codex
重启后报告启动失败或出现重复工具。删除时只改这个 MCP table，不要误删
`model_providers` 中仍在使用的 provider 配置。

## 配置当前 Provider

编辑用户级配置文件：

- macOS / Linux 默认路径：`~/.codex/config.toml`
- Windows 默认路径：`$HOME\.codex\config.toml`
- 自定义 Codex 主目录：macOS / Linux 为 `$CODEX_HOME/config.toml`，Windows
  PowerShell 为 `$env:CODEX_HOME\config.toml`

provider 和认证设置必须放在用户级配置。项目内的
`.codex/config.toml` 不能覆盖这些字段。

provider ID 没有写死。下面的 `my_router` 只是示例，可以换成任意非保留的自定义
ID；URL 和 token 必须换成实际 provider 提供的值。`openai`、`ollama` 和
`lmstudio` 是 Codex 保留 ID，不能用于自定义 provider：

```toml
model_provider = "my_router"

[model_providers.my_router]
name = "My image-capable router"
base_url = "https://router.example.com/v1"
wire_api = "responses"
experimental_bearer_token = "replace-with-your-provider-key"
```

把示例合并到已有配置时：

- 顶层只保留一个 `model_provider`。
- 把 `model_provider` 放在第一个 TOML table 之前，避免它误入其他 table。
- `[model_providers.<id>]` 中的 ID 必须与 `model_provider` 完全一致。
- 可以保留 Codex 宿主需要的 `wire_api`、`requires_openai_auth` 等字段；
  图片客户端会忽略它们。
- 当前 provider table 必须同时包含非空 `base_url` 和
  `experimental_bearer_token`。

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

图片客户端还会明确拒绝 `env_key`、命令式 `auth`、`OPENAI_API_KEY`、
`auth.json`、系统 keyring 和 ChatGPT 登录 token。这样可以保证 MCP 子进程不会
悄悄选择另一份凭据。

`experimental_bearer_token` 会以明文保存在用户配置中。不要把真实 token
粘贴到聊天、截图、日志或 Git。macOS / Linux 可以限制实际配置文件的权限。
下面的写法会正确处理自定义 `CODEX_HOME`：

```bash
if [ -n "${CODEX_HOME:-}" ]; then
  chmod 600 "$CODEX_HOME/config.toml"
else
  chmod 600 "$HOME/.codex/config.toml"
fi
```

## 配置 MCP

下面的示例只转发 `CODEX_HOME` 和可选的非凭据运行参数，不包含 key 或 API
地址。MCP 启动后会读取上一节的同一份用户级 `config.toml`。

### macOS

```toml
[mcp_servers.router_image]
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
一个工作流。不要编辑或删除 Codex 随应用分发的 `.system/imagegen` 文件。

在用户级 `config.toml` 中增加一项。根据 Codex 官方配置定义，
`skills.config.path` 必须指向**包含 `SKILL.md` 的 skill 目录**，不能指向
`SKILL.md` 文件本身。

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

如果使用自定义 `CODEX_HOME`，把示例中的 `.codex` 换成实际绝对目录。重启
Codex 后先明确调用一次 `$router-imagegen`，再用“生成一只猫”等自然语言测试
隐式触发。

确认替代方案正常后，把任何旧的自定义生图 skill 移出所有 skills 根目录。只改目录
名称但仍留在 skills 目录下，Codex 仍可能发现它。

## 验证

先执行不会调用图片 API 的本地验证。下面的命令会读取并校验当前 provider 配置，
但不会发出图片请求。

macOS / Linux：

```bash
cd ~/projects/codex/router-imagegen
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
cd "$HOME\projects\codex\router-imagegen"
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
- 删除 `env_key`；即使同时存在 inline token，图片客户端也会拒绝凭据环境变量。
- 只使用 `requires_openai_auth`、命令式 `auth`、登录 token 或 keyring
  的 provider 无法为这个本地 MCP 提供凭据。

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
