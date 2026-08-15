# FineRouter ImageGen for Codex

这个项目用一套本地 skill、CLI 和 stdio MCP，把 Codex 的图片请求直接发送到
FineRouter 的 OpenAI 兼容 Image API。它不依赖宿主是否给当前账号注册原生
`image_gen`，所以 ChatGPT 免费账号也可以使用自己的 FineRouter key 和模型额度。

## 能力范围

- 生成单张图片或同一提示词的 1-10 个变体
- 编辑单图或最多 16 张输入图
- mask 局部编辑，mask 作用于第一张输入图
- 参考图生成、风格参考、身份保持、多图合成、换背景和局部重绘
- PNG、JPEG、WebP，质量、尺寸、压缩、moderation 等 Image API 参数
- JSONL 批量生成、有限并发和可配置重试
- CLI 非覆盖保存、MCP 自动生成 `-v2`、`-v3` 文件
- MCP 返回真正的 `image` content，Codex 可以直接内联显示图片
- 上传前验证真实图片内容、mask 兼容性和文件大小；multipart 文件采用流式读取

功能层面覆盖官方 imagegen 的生成、编辑、多图参考、mask、变体、批量、提示词工作流和
本地保存。宿主私有的 `image_generation_end` 事件、原生进度动画和图片 Canvas 是
Codex 内部 UI，第三方 skill/MCP 无法伪造；MCP 能提供的是最接近原生体验的内联图片结果。

具体参数最终仍受 FineRouter 开放的模型能力约束。例如直接 Image API 的
`gpt-image-2` 当前不接受 `background=transparent`；透明输出需要 FineRouter 开放一个
支持透明背景的模型，不能只靠 skill 绕过模型限制。

## 项目结构

```text
finerouter-imagegen/
├── SKILL.md                         # 自动触发和图片工作流
├── agents/openai.yaml               # UI、隐式触发和 MCP 依赖声明
├── references/prompting.md          # 提示词、编辑约束和用例分类
├── src/finerouter_imagegen/
│   ├── client.py                    # FineRouter HTTP、multipart、重试和解码
│   ├── cli.py                       # generate、edit、generate-batch
│   ├── keychain_launcher.py         # macOS Keychain MCP 启动入口
│   ├── mcp_server.py                # generate_image、edit_image MCP 工具
│   ├── outputs.py                   # 非覆盖保存和缩放副本
│   └── validation.py                # 模型、尺寸和参数校验
├── scripts/                         # 无需安装包时的入口脚本
├── tests/
└── pyproject.toml
```

## 1. 安装项目

需要 Python 3.10 或更高版本。MCP 是 stdio 进程，不需要手动启动常驻服务；Codex 会在
需要时按 `config.toml` 自动启动它。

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

`ln -sfn` 不会可靠替换已有的普通目录。上面的检查会保留该目录，避免升级时把链接
嵌套到旧目录中。

升级已有 checkout 时，更新文件后至少重新执行一次：

```bash
cd ~/projects/codex/finerouter-imagegen
.venv/bin/python -m pip install -e .
```

### Windows

1. 点击开始菜单。
2. 输入 `PowerShell`。
3. 打开“Windows PowerShell”或“终端”。
4. 执行下面的命令；把项目路径改成自己的实际路径。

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

如果最后一条提示目标已经存在，先确认它是不是本项目已有的 Junction。升级已有项目时不必
重复创建。更新文件后重新执行下面一行，以刷新包和命令入口：

```powershell
& ".\.venv\Scripts\python.exe" -m pip install -e .
```

## 2. 配置 FineRouter 凭据

不要把真实 key 发到聊天中，也不要提交到 Git。只使用 `FINEROUTER_API_KEY`；客户端
不会回退读取 `OPENAI_API_KEY` 或 `OPENAI_BASE_URL`，因此不会把其他供应商的 key
误发给 FineRouter。

### Windows 永久用户环境变量

点击开始菜单，输入 `PowerShell`，打开“Windows PowerShell”或“终端”。执行：

```powershell
$secureKey = Read-Host "请输入 FineRouter Key" -AsSecureString
$keyPointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secureKey)
try {
  $plainKey = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($keyPointer)
  [Environment]::SetEnvironmentVariable("FINEROUTER_API_KEY", $plainKey, "User")
} finally {
  [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($keyPointer)
  Remove-Variable plainKey -ErrorAction SilentlyContinue
}
[Environment]::SetEnvironmentVariable(
  "FINEROUTER_BASE_URL", "https://api.finerouter.com/v1", "User"
)
[Environment]::SetEnvironmentVariable(
  "FINEROUTER_IMAGE_MODEL", "gpt-image-2", "User"
)
```

`Read-Host -AsSecureString` 避免 key 出现在 PowerShell 历史中。Windows 用户环境变量
最终仍以当前用户可读取的形式保存在系统配置中；不要在共享 Windows 账号上使用客户 key。

设置完成后，彻底退出所有 Codex/ChatGPT 进程，再重新打开。已经运行的 PowerShell 和
Codex 进程不会自动获得新变量。在一个新开的 PowerShell 中验证，不显示 key 内容：

```powershell
$key = [Environment]::GetEnvironmentVariable("FINEROUTER_API_KEY", "User")
if ($key) { "FINEROUTER_API_KEY 已设置" } else { "FINEROUTER_API_KEY 未设置" }
[Environment]::GetEnvironmentVariable("FINEROUTER_BASE_URL", "User")
[Environment]::GetEnvironmentVariable("FINEROUTER_IMAGE_MODEL", "User")
```

### macOS Keychain（桌面 Codex 推荐）

`~/.zshrc` 只影响终端 shell，从 Finder/Dock 启动的 Codex 通常不会读取它。把 key
保存到 macOS Keychain，并使用本项目的 Keychain MCP 启动入口，可以在注销或重启后
继续工作，且不需要把 key 明文写进 `config.toml`。

在“终端”中执行；输入时 key 不会回显，也不会写入 shell 历史：

```bash
read -s "finerouter_key?请输入 FineRouter Key: "
echo
security add-generic-password -U \
  -a "$USER" \
  -s "finerouter-imagegen" \
  -w "$finerouter_key"
unset finerouter_key
security find-generic-password -a "$USER" -s "finerouter-imagegen" >/dev/null \
  && echo "FineRouter Key 已保存到 Keychain"
```

key 会在执行 `security` 时短暂作为本机进程参数存在；对这一点有更严格要求时，使用
macOS“钥匙串访问”图形界面创建服务名 `finerouter-imagegen`、账户名为当前用户名的
“通用密码”。

如果还要在终端里使用 CLI，可在 `~/.zshrc` 中加入下面三行。第一行每次从 Keychain
读取，不在文件里保存明文 key：

```bash
export FINEROUTER_API_KEY="$(security find-generic-password -a "$USER" -s finerouter-imagegen -w)"
export FINEROUTER_BASE_URL="https://api.finerouter.com/v1"
export FINEROUTER_IMAGE_MODEL="gpt-image-2"
```

`launchctl setenv` 只对当前登录会话有效，注销或重启后通常失效，因此本文不把它称为
永久配置。

### Linux shell 环境变量

Linux 没有使用上述 macOS Keychain 启动器。把变量写入所用桌面会话或 shell 的受保护
启动配置，并确保文件权限仅当前用户可读。例如终端 CLI 可写入 `~/.profile`：

```bash
export FINEROUTER_API_KEY="替换成你的FineRouterKey"
export FINEROUTER_BASE_URL="https://api.finerouter.com/v1"
export FINEROUTER_IMAGE_MODEL="gpt-image-2"
```

这会以明文保存 key。设置后重新登录桌面会话，并用
`test -n "$FINEROUTER_API_KEY"` 验证变量存在，不要打印变量值。

## 3. 配置 Codex MCP

用户配置文件位置：

- macOS / Linux：`~/.codex/config.toml`
- Windows：`$HOME\.codex\config.toml`

### macOS 示例

把用户名和路径替换为本机绝对路径：

```toml
[mcp_servers.finerouter_image]
command = "/Users/你的用户名/projects/codex/finerouter-imagegen/.venv/bin/python"
args = ["-m", "finerouter_imagegen.keychain_launcher"]
cwd = "/Users/你的用户名/projects/codex/finerouter-imagegen"
env = { FINEROUTER_BASE_URL = "https://api.finerouter.com/v1", FINEROUTER_IMAGE_MODEL = "gpt-image-2" }
env_vars = [
  "FINEROUTER_IMAGE_TIMEOUT",
  "FINEROUTER_IMAGE_MAX_ATTEMPTS",
  "FINEROUTER_IMAGE_OUTPUT_DIR",
  "FINEROUTER_KEYCHAIN_SERVICE",
  "FINEROUTER_KEYCHAIN_ACCOUNT",
  "CODEX_HOME",
]
startup_timeout_sec = 30
tool_timeout_sec = 1500
enabled_tools = ["generate_image", "edit_image", "get_image_capabilities"]
```

从旧的普通 MCP 入口迁移时，用上面的 `command`/`args` 替换原配置。Keychain 方式验证
成功后，可执行 `launchctl unsetenv FINEROUTER_API_KEY` 清掉当前登录会话中旧的临时值；
如果曾把真实 key 写进 `config.toml` 或 `~/.zshrc`，手动删除该明文并轮换 key。

### Linux 示例

把用户名和路径替换为本机绝对路径：

```toml
[mcp_servers.finerouter_image]
command = "/home/你的用户名/projects/codex/finerouter-imagegen/.venv/bin/python"
args = ["-m", "finerouter_imagegen.mcp_server"]
cwd = "/home/你的用户名/projects/codex/finerouter-imagegen"
env_vars = [
  "FINEROUTER_API_KEY",
  "FINEROUTER_BASE_URL",
  "FINEROUTER_IMAGE_MODEL",
  "FINEROUTER_IMAGE_TIMEOUT",
  "FINEROUTER_IMAGE_MAX_ATTEMPTS",
  "FINEROUTER_IMAGE_OUTPUT_DIR",
  "CODEX_HOME",
]
startup_timeout_sec = 30
tool_timeout_sec = 1500
enabled_tools = ["generate_image", "edit_image", "get_image_capabilities"]
```

### Windows 示例

TOML 中使用正斜杠最省事：

```toml
[mcp_servers.finerouter_image]
command = "C:/Users/你的用户名/projects/codex/finerouter-imagegen/.venv/Scripts/python.exe"
args = ["-m", "finerouter_imagegen.mcp_server"]
cwd = "C:/Users/你的用户名/projects/codex/finerouter-imagegen"
env_vars = [
  "FINEROUTER_API_KEY",
  "FINEROUTER_BASE_URL",
  "FINEROUTER_IMAGE_MODEL",
  "FINEROUTER_IMAGE_TIMEOUT",
  "FINEROUTER_IMAGE_MAX_ATTEMPTS",
  "FINEROUTER_IMAGE_OUTPUT_DIR",
  "CODEX_HOME",
]
startup_timeout_sec = 30
tool_timeout_sec = 1500
enabled_tools = ["generate_image", "edit_image", "get_image_capabilities"]
```

`env_vars` 只额外转发启动 Codex 时已经存在的变量，不会创建变量值。macOS 示例通过
Keychain 启动器取得 key；Linux/Windows 示例转发已有环境变量。不要把 key 直接写进
`[mcp_servers.finerouter_image.env]`，除非你明确接受它以明文保存在 `config.toml` 中。

默认只尝试一次请求，避免网络超时后重复创建和重复计费。显式把
`FINEROUTER_IMAGE_MAX_ATTEMPTS` 调高时，每次逻辑请求会携带同一个
`Idempotency-Key`，但只有 FineRouter 确认支持该键时才能保证去重。
代码只允许 1-3 次尝试；`tool_timeout_sec = 1500` 为最多 3 次、每次 360 秒的请求和
退避留出了空间。

## 4. 禁用官方 imagegen skill

先确认新 MCP 和新 skill 正常，再禁用官方 skill。不要编辑或删除 Codex 随应用分发的
`.system/imagegen` 文件；在 `config.toml` 末尾增加禁用项即可。

当前 macOS 常见路径：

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

`skills.config.path` 使用 skill 入口文件 `SKILL.md` 的绝对路径。如果本机显示的官方
`$imagegen` 路径不同，直接使用界面列出的实际 `SKILL.md` 路径。修改后必须彻底重启
Codex。

新 skill 使用不同名称 `finerouter-imagegen`，并设置了：

```yaml
policy:
  allow_implicit_invocation: true
```

因此用户既可以明确写 `$finerouter-imagegen`，也可以直接说“生一张猫”“把这张图换成
夜景”“用两张参考图做海报”。禁用官方 skill 后，不会再发生两个生图工作流竞争。

如果此前安装过旧的 `finerouter-image-curl`，先完成下一节的显式生成和编辑验证，再把
`~/.codex/skills/finerouter-image-curl`（Windows 为
`$HOME\.codex\skills\finerouter-image-curl`）移到 skills 目录之外。不要只改目录名后仍
留在 `skills` 下，因为 Codex 读取的是 `SKILL.md` 中的名称和描述。确认新版本稳定后再
删除备份。

## 5. 验证

先验证 Python、CLI 和配置，不调用付费接口：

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

随后重启 Codex：

1. 在 `/mcp` 或 MCP 设置里确认 `finerouter_image` 已连接。
2. 先说“调用 `get_image_capabilities`”，确认 `api_key_configured` 为 `true`。
3. 明确测试：`$finerouter-imagegen 生成一只猫`。
4. 隐式测试：`生成一只猫`。
5. 编辑测试：附上一张图片并说“只把背景换成夜景，主体、构图和光线保持不变”。

真实 CLI 生图测试会调用 FineRouter 并消耗对应额度：

```bash
.venv/bin/finerouter-imagegen generate \
  --prompt "Use case: photorealistic-natural
Primary request: a gray tabby cat sitting beside a sunlit window
Constraints: one cat only; no text; no watermark" \
  --size 1024x1024 \
  --quality medium \
  --out output/imagegen/cat.png
```

## 6. 常用参数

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

客户端读取以下环境变量：

| 变量 | 默认值 | 作用 |
| --- | --- | --- |
| `FINEROUTER_API_KEY` | 无 | FineRouter key；必需 |
| `FINEROUTER_BASE_URL` | `https://api.finerouter.com/v1` | HTTPS API 根地址；缺少 `/v1` 时自动补上 |
| `FINEROUTER_IMAGE_MODEL` | `gpt-image-2` | MCP 默认图片模型 |
| `FINEROUTER_IMAGE_TIMEOUT` | `360` | 单次 HTTP 超时秒数 |
| `FINEROUTER_IMAGE_MAX_ATTEMPTS` | `1` | 429、5xx、超时的最大尝试次数，范围 1-3；调高可能重复计费 |
| `FINEROUTER_IMAGE_OUTPUT_DIR` | `$CODEX_HOME/generated_images/finerouter-imagegen` | MCP 默认保存目录 |
| `FINEROUTER_KEYCHAIN_SERVICE` | `finerouter-imagegen` | macOS Keychain 服务名 |
| `FINEROUTER_KEYCHAIN_ACCOUNT` | 当前用户名 | macOS Keychain 账户名 |

`CODEX_HOME` 不是 FineRouter 变量，但 MCP 配置会转发它，以便自定义 Codex 主目录时
默认输出位置保持一致。

## 7. 故障排查

### skill 能看到，MCP 工具看不到

- skill 文件和 MCP 工具是两条独立注册链路。
- 检查 `command` 和 `cwd` 是否为绝对路径。
- 确认依赖安装在配置中那一个 `.venv`，不是系统 Python。
- 完全重启 Codex；只新开一个对话通常不够。
- 执行 `codex mcp list` 或在应用 MCP 设置中查看启动错误。

### `api_key_configured` 是 `false`

- Windows 设置用户环境变量后必须重启所有 Codex 进程。
- macOS Finder/Dock 启动不读取 `~/.zshrc`；确认使用的是 README 中的 Keychain MCP
  启动入口，而不是普通 MCP 入口。
- `env_vars` 是转发白名单，不会凭空创建变量值。

### HTTP 401 / 403

- key 无效、过期、余额不足，或该 key 没有 `gpt-image-2` 权限。
- 检查使用的是 `FINEROUTER_API_KEY`，不要误用 ChatGPT 登录 token。
- 不要在日志或聊天中粘贴完整 key；必要时到 FineRouter 后台轮换。

### HTTP 404

- 推荐 `FINEROUTER_BASE_URL=https://api.finerouter.com/v1`。
- 客户端会给未带版本的标准地址补 `/v1`，并调用
  `/v1/images/generations` 或 `/v1/images/edits`。
- 生产地址必须使用 HTTPS；HTTP 只允许本机回环地址用于测试。

### 编辑请求被本地校验拒绝

- 输入只能是真实 PNG、JPEG 或 WebP，单文件不超过 50MB；符号链接会被拒绝。
- mask 必须是带 alpha 通道的 PNG，并与第一张输入图尺寸和格式一致。
- 客户端只接受 `b64_json` 图片响应，不下载供应商返回的 URL。FineRouter 应为 GPT Image
  模型返回 Base64 图片。

### 仍然唤起官方 imagegen

- 核对 `[[skills.config]]` 的路径是否与当前官方 skill 实际路径完全一致。
- 核对 `enabled = false`，然后彻底重启 Codex。
- 确认新 skill 已链接到 `~/.agents/skills/finerouter-imagegen`。
- 明确调用一次 `$finerouter-imagegen`；确认后再测试自然语言隐式触发。

### 免费账号为什么仍然能用

请求链路是 Codex 模型 -> 本地 MCP -> FineRouter Image API。ChatGPT 账号只负责当前
Codex 会话；图片请求由 `FINEROUTER_API_KEY` 鉴权，不经过宿主原生 `image_gen` 的账号
资格判断。

## 安全

- `.env`、`.venv`、生成目录和缓存已经加入 `.gitignore`。
- 不要把 API key 写进 `SKILL.md`、README 示例、脚本、Git 或客户共享配置。
- 错误信息不会打印 Authorization header。
- Windows 用户环境变量和 Linux shell 配置对当前用户是可读明文；macOS 推荐 Keychain。
- 编辑接口会把用户指定的图片发送给 FineRouter；不要传入不应离开本机的图片。
- 如果旧配置中已经存过明文 bearer token，迁移完成后轮换它。

## 官方依据

- [Build skills](https://learn.chatgpt.com/docs/build-skills)
- [Model Context Protocol](https://learn.chatgpt.com/docs/extend/mcp)
- [Codex configuration reference](https://learn.chatgpt.com/docs/config-file/config-reference)
- [Image generation API](https://developers.openai.com/api/docs/guides/image-generation)
