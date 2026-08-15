# FineRouter ImageGen for Codex

这个项目用本地 skill、CLI 和 stdio MCP，把 Codex 的图片请求发送到 FineRouter 的
OpenAI 兼容 Image API。它不依赖宿主是否给当前账号注册原生 `image_gen`，因此
ChatGPT 免费账号也可以使用 Codex 当前 FineRouter provider 中已经配置的 key 和模型额度。

默认连接信息只有一个来源：Codex 用户级 `config.toml`。项目读取当前
`model_provider` 对应的 `base_url` 和 bearer 凭据，不要求额外配置
`FINEROUTER_API_KEY` 或 `FINEROUTER_BASE_URL`。

## 能力范围

- 生成单张图片或同一提示词的 1-10 个变体
- 编辑单图或最多 16 张输入图
- mask 局部编辑，mask 作用于第一张输入图
- 参考图生成、风格参考、身份保持、多图合成、换背景和局部重绘
- PNG、JPEG、WebP，质量、尺寸、压缩、moderation 等 Image API 参数
- JSONL 批量生成、有限并发和可配置重试
- CLI 非覆盖保存；MCP 自动生成 `-v2`、`-v3` 文件
- MCP 返回真正的 `image` content，Codex 可以直接内联显示图片
- 上传前验证真实图片内容、mask 兼容性和文件大小；multipart 文件采用流式读取

功能层面覆盖官方 imagegen 的生成、编辑、多图参考、mask、变体、批量、提示词工作流和
本地保存。宿主私有的进度事件、原生动画和图片 Canvas 属于 Codex 内部 UI，第三方
skill/MCP 无法伪造；MCP 提供的是最接近原生体验的内联图片结果。

具体参数仍受 FineRouter 开放的模型能力约束。例如直接 Image API 的
`gpt-image-2` 当前不接受 `background=transparent`。

## 项目结构

```text
finerouter-imagegen/
├── SKILL.md                         # 自动触发和图片工作流
├── agents/openai.yaml               # UI、隐式触发和 MCP 依赖声明
├── references/prompting.md          # 提示词、编辑约束和用例分类
├── src/finerouter_imagegen/
│   ├── codex_config.py              # Codex provider 与凭据读取
│   ├── client.py                    # FineRouter HTTP、multipart、重试和解码
│   ├── cli.py                       # generate、edit、generate-batch
│   ├── mcp_server.py                # generate_image、edit_image MCP 工具
│   ├── outputs.py                   # 非覆盖保存和缩放副本
│   └── validation.py                # 模型、尺寸和参数校验
├── scripts/
├── tests/
└── pyproject.toml
```

## 1. 安装项目

需要 Python 3.10 或更高版本。MCP 是 stdio 子进程，不需要手动启动常驻服务；Codex
会在需要时启动它。

### macOS / Linux

打开“终端”，执行：

```bash
cd ~/projects/codex/finerouter-imagegen
python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -e .
mkdir -p ~/.agents/skills
skill_link="$HOME/.agents/skills/finerouter-imagegen"
if [ -e "$skill_link" ] && [ ! -L "$skill_link" ]; then
  echo "目标已是普通目录，请先备份或改名：$skill_link"
else
  ln -sfn "$PWD" "$skill_link"
fi
```

升级已有 checkout 时，更新文件后重新执行：

```bash
cd ~/projects/codex/finerouter-imagegen
.venv/bin/python -m pip install -e .
```

### Windows

1. 点击开始菜单。
2. 输入 `PowerShell`。
3. 打开“Windows PowerShell”或“终端”。
4. 执行下面的命令，把项目路径改成自己的实际路径。

```powershell
cd "$HOME\projects\codex\finerouter-imagegen"
py -3 -m venv .venv
& ".\.venv\Scripts\python.exe" -m pip install --upgrade pip
& ".\.venv\Scripts\python.exe" -m pip install -e .
New-Item -ItemType Directory -Force "$HOME\.agents\skills" | Out-Null
New-Item -ItemType Junction `
  -Path "$HOME\.agents\skills\finerouter-imagegen" `
  -Target (Get-Location).Path
```

如果 Junction 已存在，先确认它指向本项目，不要直接覆盖未知目录。升级后重新执行：

```powershell
& ".\.venv\Scripts\python.exe" -m pip install -e .
```

## 2. 配置 Codex 的 FineRouter provider

用户级配置文件位置：

- macOS / Linux：`~/.codex/config.toml`
- Windows：`$HOME\.codex\config.toml`
- 自定义 `CODEX_HOME` 时：`CODEX_HOME/config.toml`

provider 和认证必须放在用户级配置，项目内的 `.codex/config.toml` 不能覆盖这些字段。

把下面字段合并到已有配置。`model_provider` 是顶层字段，已有时修改原值，不要重复写；
已有 `[model_providers.finerouter]` 时编辑原表，也不要创建第二张同名表。

```toml
model_provider = "finerouter"

[model_providers.finerouter]
name = "FineRouter"
base_url = "https://api.finerouter.com/v1"
wire_api = "responses"
requires_openai_auth = true
experimental_bearer_token = "替换成你的FineRouterKey"
```

本项目只读取同一 provider 表内的 `experimental_bearer_token`，不会读取 `env_key`、
`OPENAI_API_KEY`、`auth.json`、系统 keyring 或 ChatGPT 登录 token。因此 FineRouter
图片凭据不需要、也不能通过独立环境变量配置。`requires_openai_auth = true` 可以保留给
Codex 宿主使用，但它本身不是 FineRouter 图片请求的 key。

`experimental_bearer_token` 会以明文存放在用户配置中，这是“只用配置文件”方案的
安全代价。不要把真实 key 发到聊天、截图或提交到 Git。macOS/Linux 可限制文件权限：

```bash
chmod 600 "${CODEX_HOME:-$HOME/.codex}/config.toml"
```

## 3. 配置 Codex MCP

以下配置不包含任何凭据环境变量。`env_vars` 只允许 MCP 子进程看到 Codex 主目录和
可选图片运行参数；它不会创建变量值，也不包含 key 或 API 地址。MCP 启动后自行读取
上一节的同一份 `config.toml`。

### macOS

把用户名和路径替换成实际绝对路径：

```toml
[mcp_servers.finerouter_image]
command = "/Users/你的用户名/projects/codex/finerouter-imagegen/.venv/bin/python"
args = ["-m", "finerouter_imagegen.mcp_server"]
cwd = "/Users/你的用户名/projects/codex/finerouter-imagegen"
env_vars = [
  "CODEX_HOME",
  "FINEROUTER_IMAGE_MODEL",
  "FINEROUTER_IMAGE_TIMEOUT",
  "FINEROUTER_IMAGE_MAX_ATTEMPTS",
  "FINEROUTER_IMAGE_OUTPUT_DIR",
]
startup_timeout_sec = 30
tool_timeout_sec = 1500
enabled_tools = ["generate_image", "edit_image", "get_image_capabilities"]
```

### Linux

```toml
[mcp_servers.finerouter_image]
command = "/home/你的用户名/projects/codex/finerouter-imagegen/.venv/bin/python"
args = ["-m", "finerouter_imagegen.mcp_server"]
cwd = "/home/你的用户名/projects/codex/finerouter-imagegen"
env_vars = [
  "CODEX_HOME",
  "FINEROUTER_IMAGE_MODEL",
  "FINEROUTER_IMAGE_TIMEOUT",
  "FINEROUTER_IMAGE_MAX_ATTEMPTS",
  "FINEROUTER_IMAGE_OUTPUT_DIR",
]
startup_timeout_sec = 30
tool_timeout_sec = 1500
enabled_tools = ["generate_image", "edit_image", "get_image_capabilities"]
```

### Windows

TOML 中使用正斜杠：

```toml
[mcp_servers.finerouter_image]
command = "C:/Users/你的用户名/projects/codex/finerouter-imagegen/.venv/Scripts/python.exe"
args = ["-m", "finerouter_imagegen.mcp_server"]
cwd = "C:/Users/你的用户名/projects/codex/finerouter-imagegen"
env_vars = [
  "CODEX_HOME",
  "FINEROUTER_IMAGE_MODEL",
  "FINEROUTER_IMAGE_TIMEOUT",
  "FINEROUTER_IMAGE_MAX_ATTEMPTS",
  "FINEROUTER_IMAGE_OUTPUT_DIR",
]
startup_timeout_sec = 30
tool_timeout_sec = 1500
enabled_tools = ["generate_image", "edit_image", "get_image_capabilities"]
```

修改后彻底退出并重新打开 Codex。只新开一个对话可能不会重载 MCP。

从旧版本升级时，把 `finerouter_imagegen.keychain_launcher` 或旧普通入口统一改为
`finerouter_imagegen.mcp_server`，删除 MCP 表里的 `FINEROUTER_API_KEY` 和
`FINEROUTER_BASE_URL` 转发项。重新执行 `pip install -e .` 后，旧 Keychain console
入口也不再属于本项目。

默认只尝试一次请求，避免网络超时后重复创建和计费。最大允许 3 次尝试；
`tool_timeout_sec = 1500` 已为 3 次、每次 360 秒和退避留出空间。

## 4. 禁用官方 imagegen skill

先确认新 MCP 和 skill 正常，再禁用官方 skill。不要编辑或删除 Codex 随应用分发的
`.system/imagegen` 文件，在用户级 `config.toml` 末尾增加禁用项。

macOS 常见路径：

```toml
[[skills.config]]
path = "/Users/你的用户名/.codex/skills/.system/imagegen/SKILL.md"
enabled = false
```

Linux 常见路径：

```toml
[[skills.config]]
path = "/home/你的用户名/.codex/skills/.system/imagegen/SKILL.md"
enabled = false
```

Windows 常见路径：

```toml
[[skills.config]]
path = "C:/Users/你的用户名/.codex/skills/.system/imagegen/SKILL.md"
enabled = false
```

`skills.config.path` 必须是实际 `SKILL.md` 的绝对路径。新 skill 名为
`finerouter-imagegen`，允许隐式触发，因此可以明确写
`$finerouter-imagegen 生成一只猫`，也可以直接说“生成一只猫”。

如果以前安装过 `finerouter-image-curl`，确认新版本生成和编辑都正常后，把旧目录移出
skills 目录。仅改目录名但仍留在 skills 下，Codex 仍可能加载它。

## 5. 验证

先做不调用付费接口的验证。

macOS / Linux：

```bash
cd ~/projects/codex/finerouter-imagegen
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/finerouter-imagegen capabilities
.venv/bin/finerouter-imagegen generate \
  --prompt "一只猫" \
  --size 1024x1024 \
  --out output/imagegen/cat.png \
  --dry-run
```

Windows PowerShell：

```powershell
cd "$HOME\projects\codex\finerouter-imagegen"
& ".\.venv\Scripts\python.exe" -m unittest discover -s tests -v
& ".\.venv\Scripts\finerouter-imagegen.exe" capabilities
& ".\.venv\Scripts\finerouter-imagegen.exe" generate `
  --prompt "一只猫" `
  --size 1024x1024 `
  --out "output/imagegen/cat.png" `
  --dry-run
```

`capabilities` 和 `--dry-run` 只显示 provider、API 地址和凭据来源路径，例如
`codex_config:model_providers.finerouter.experimental_bearer_token`，不会显示 key 值。

随后重启 Codex：

1. 在 `/mcp` 或 MCP 设置中确认 `finerouter_image` 已连接。
2. 说“调用 `get_image_capabilities`”，确认 `credential_configured` 为 `true`。
3. 明确测试：`$finerouter-imagegen 生成一只猫`。
4. 隐式测试：`生成一只猫`。
5. 编辑测试：附图并说“只把背景换成夜景，主体、构图和光线保持不变”。

第 3-5 步会真实调用 FineRouter 并消耗相应额度。

## 6. CLI 用法

生成：

```bash
.venv/bin/finerouter-imagegen generate \
  --prompt "A gray tabby cat beside a sunlit window, no text, no watermark" \
  --size 1024x1024 \
  --quality medium \
  --out output/imagegen/cat.png
```

编辑：

```bash
.venv/bin/finerouter-imagegen edit \
  --image /absolute/path/base.png \
  --image /absolute/path/style.png \
  --mask /absolute/path/mask.png \
  --prompt "Image 1 is the edit target; Image 2 is the style reference. Change only the masked background; preserve the subject and crop." \
  --out output/imagegen/base-edited.png
```

批量：

```bash
.venv/bin/finerouter-imagegen generate-batch \
  --input examples/prompts.jsonl \
  --out-dir output/imagegen/batch \
  --concurrency 5
```

常用参数：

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
  --input-fidelity（gpt-image-2 不接受显式设置）

generate-batch
  --input JSONL
  --out-dir
  --concurrency 1..25
  --fail-fast
```

`gpt-image-2` 尺寸规则：最长边不超过 3840，两边必须是 16 的倍数，宽高比不超过
3:1，总像素在 655,360 到 8,294,400 之间。

以下环境变量都是可选运行参数，不包含 FineRouter 凭据：

| 变量 | 默认值 | 作用 |
| --- | --- | --- |
| `FINEROUTER_IMAGE_MODEL` | `gpt-image-2` | MCP 默认图片模型 |
| `FINEROUTER_IMAGE_TIMEOUT` | `360` | 单次 HTTP 超时秒数 |
| `FINEROUTER_IMAGE_MAX_ATTEMPTS` | `1` | 最大尝试次数，范围 1-3；调高可能重复计费 |
| `FINEROUTER_IMAGE_OUTPUT_DIR` | Codex 生成图片目录 | MCP 默认保存目录 |
| `CODEX_HOME` | `~/.codex` | Codex 配置和默认输出根目录 |

CLI 会读取启动它的 shell 中已有的可选运行变量。上面的 MCP 示例已将这些非凭据变量名
加入 `env_vars`；未设置的变量不会产生值。不要加入 `FINEROUTER_API_KEY` 或
`FINEROUTER_BASE_URL`。

## 7. 故障排查

### 提示找不到 Codex provider 配置

- 确认编辑的是用户级 `config.toml`，不是项目内 `.codex/config.toml`。
- 确认顶层 `model_provider = "finerouter"`。
- 确认 `[model_providers.finerouter]` 存在并包含 `base_url`。
- 如果只配置 `requires_openai_auth`，本地 MCP 不会读取宿主登录 token；必须让同一
  provider 定义 `experimental_bearer_token`。
- 如果 provider 仍有 `env_key`，请删除它；本项目不会从环境读取 FineRouter 凭据。
- 当前版本不会执行 provider 的命令式 `auth` 配置，也不会读取 `auth.json` 或系统 keyring。

### skill 能看到，MCP 工具看不到

- skill 文件和 MCP 工具是两条独立注册链路。
- 检查 `command` 和 `cwd` 是否为绝对路径。
- 确认依赖安装在配置中的那一个 `.venv`。
- 完全重启 Codex，并在 `/mcp` 或 MCP 设置中查看启动错误。

### HTTP 401 / 403

- 检查当前 provider 的 FineRouter key 是否无效、过期、余额不足或没有图片模型权限。
- `get_image_capabilities` 应显示 FineRouter provider 和非空凭据来源，但不会显示 key。
- 不要在日志或聊天中粘贴完整 key；必要时到 FineRouter 后台轮换。

### HTTP 404

- 推荐 provider 的 `base_url = "https://api.finerouter.com/v1"`。
- 缺少 `/v1` 时客户端会自动补上，并调用 `/images/generations` 或 `/images/edits`。
- 生产地址必须使用 HTTPS；HTTP 只允许本机回环地址用于测试。

### 编辑请求被本地校验拒绝

- 输入只能是真实 PNG、JPEG 或 WebP，单文件不超过 50MB；符号链接会被拒绝。
- mask 必须是带 alpha 通道的 PNG，并与第一张输入图尺寸和格式一致。
- 客户端只接受 `b64_json` 图片响应，不下载供应商返回的 URL。

### 仍然唤起官方 imagegen

- 核对 `[[skills.config]]` 路径是否与官方 skill 的实际 `SKILL.md` 路径完全一致。
- 核对 `enabled = false`，然后彻底重启 Codex。
- 确认新 skill 链接位于 `~/.agents/skills/finerouter-imagegen`。
- 先明确调用一次 `$finerouter-imagegen`，再测试自然语言触发。

### 免费账号为什么仍然能用

链路是 Codex 会话模型 -> 本地 MCP -> FineRouter Image API。ChatGPT 账号只负责当前
Codex 会话；图片请求使用当前 FineRouter provider 的 bearer 鉴权，不经过宿主原生
`image_gen` 的账号资格判断。

## 安全边界

- `.env`、`.venv`、生成目录和缓存已加入 `.gitignore`。
- key 只在内存中用于 `Authorization: Bearer`，capabilities、dry-run 和异常会脱敏。
- `config.toml` 中的 inline bearer 是当前用户可读明文；不要用于共享系统账号。
- 客户端拒绝把凭据跟随 HTTP 重定向发送到其他地址。
- 编辑接口会把指定图片发送给 FineRouter；不要传入不应离开本机的图片。

## 官方依据

- [Build skills](https://learn.chatgpt.com/docs/build-skills)
- [Model Context Protocol](https://learn.chatgpt.com/docs/extend/mcp)
- [Codex configuration reference](https://learn.chatgpt.com/docs/config-file/config-reference)
- [Advanced Codex configuration](https://learn.chatgpt.com/docs/config-file/config-advanced)
- [Image generation API](https://developers.openai.com/api/docs/guides/image-generation)
