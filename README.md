# ai-launchers

**一条命令，拉起一个已经配好模型与路由的 AI CLI。**

```bash
claude-glm-sub        # Claude Code + 智谱 GLM Coding Plan（国内直连）
claude-stepfun-sub-cn # Claude Code + 阶跃 Step Plan（国内直连）
codex-kimi-sub-cn     # Codex + Kimi Coding Plan（独立 CODEX_HOME）
agy-arkc-sub          # Antigravity + 火山方舟 Coding Plan（独立账号态）
opencode-qwen-api-cn  # OpenCode + 通义百炼（provider 已整合进宿主配置）
zcode                 # ZCode 客户端（provider 已整合进宿主配置）
```

配置由一个 **Python 向导**生成，密钥留在你自己机器上的 `security.env`，
**仓库里永远不含任何密钥**。

---

## 目录

- [为什么需要它](#为什么需要它)
- [快速开始](#快速开始)
- [命令命名规范](#命令命名规范)
- [Provider 目录](#provider-目录)
- [隔离策略：哪些隔离，哪些共享](#隔离策略哪些隔离哪些共享)
- [向导用法](#向导用法)
- [机密管理](#机密管理)
- [代理策略](#代理策略)
- [模型清单联机刷新](#模型清单联机刷新)
- [生成物布局](#生成物布局)
- [扩展：新增一个 provider](#扩展新增一个-provider)
- [隐私与安全](#隐私与安全)
- [常见问题](#常见问题)
- [已知限制](#已知限制)

---

## 为什么需要它

同一台机器上往往同时装着 Claude Code、Codex、OpenCode、Antigravity、ZCode，
每家厂商又分「订阅套餐端点」和「按量开放平台端点」，国内还分 CN / Global 两套
域名、账号和账单。手工配一次要动五六个环境变量、两份配置文件和一串代理开关，
换一把 Key 就要重来一遍。

ai-launchers 把这堆组合收敛成 **一条命令一个组合**：

- 端点、模型梯度、上下文窗口、认证头、代理路由，全部由 provider 目录统一描述；
- 向导负责多选与生成，生成结果幂等，重跑一次即可覆盖；
- 同一厂商可以配多把 Key，命令名自动加顺序号（`claude-glm-sub`、`claude-glm-sub-1`）。

---

## 快速开始

### Linux / macOS

```bash
# 方式一：远程脚本
curl -fsSL https://raw.githubusercontent.com/janssenkm/ai-launchers/main/install.sh | bash

# 方式二：克隆后安装
git clone https://github.com/janssenkm/ai-launchers.git
cd ai-launchers && ./install.sh
```

安装器会把仓库副本放到 `~/.local/share/ai-launchers/repo`，把运行时底座放到
`~/.bashrc.d/`，在 `~/.bashrc` 里幂等注入一个带标记的装载块，然后进入向导。

### Windows

```powershell
# PowerShell
irm https://raw.githubusercontent.com/janssenkm/ai-launchers/main/install.ps1 | iex

# 或 CMD
install.cmd
```

Windows 侧会生成 `.ps1` 启动函数并写入 PowerShell profile，
用 `ai-launchers-secret` / `ai-launchers-status` 管理机密与状态。

### 常用命令

```bash
ai-status              # 状态看板：运行时、密钥就绪情况、已生成的命令
ai-secret list         # 列出已配置的密钥（掩码显示）
ai-secret set APIKEY_GLM_SUB   # 交互式录入密钥（不回显）
ai-models              # 列出各 provider 的模型清单
ai-models 刷新          # 联机刷新模型清单
```

---

## 命令命名规范

```
<tool>-<provider>[-<plan>][-<region>][-<序号>]
```

| 片段 | 取值 | 说明 |
|:---|:---|:---|
| `tool` | `claude` `codex` `agy` `opencode` `zcode` | 目标 CLI |
| `provider` | `glm` `zai` `kimi` `stepfun` `arkc` `arka` `minimax` `deepseek` `qwen` `anthropic` `gptplus` `openai` | 厂商产品族，纯小写字母 |
| `plan` | `sub` \| `api` | `sub` = 订阅/套餐端点；`api` = 按量开放平台端点 |
| `region` | `cn` \| `global` | **仅当同一厂商同时存在 CN 与 Global 两套产品时才出现** |
| `序号` | `1` `2` … | 同一厂商 + 同一形态 + 不同 API Key |

举例：

```
claude-glm-sub            # 智谱 GLM Coding Plan（只有 CN 一个区域，故省略 region）
claude-glm-api            # 智谱开放平台按量
claude-stepfun-sub-cn     # 阶跃 Step Plan 国内版
claude-stepfun-sub-global # 阶跃 Step Plan 国际版
claude-kimi-api-global    # Kimi 开放平台国际版
claude-glm-sub-1          # 第二把 GLM Coding Plan 密钥
codex-gptplus-sub         # ChatGPT Plus/Team（设备授权登录，不需要密钥）
```

> `sub` 与 `api` 是**两套独立的计费体系，密钥互不通用**（厂商各自单独签发）。
> 同理，CN 与 Global 通常也是不同域名、不同账号、不同账单。

---

## Provider 目录

下表是 `catalog/providers.json` 的摘要。完整内容（含每个工具的端点、模型梯度、
上下文窗口、认证方式、官方文档链接）以该文件为准。

### 智谱 GLM

| 形态 | 区域 | Anthropic 端点 | OpenAI 端点 | 密钥变量 | 官方文档 |
|:---|:---|:---|:---|:---|:---|
| `sub` | cn | `https://open.bigmodel.cn/api/anthropic` | `https://open.bigmodel.cn/api/coding/paas/v4` | `APIKEY_GLM_SUB` | [Coding Plan 接入 Claude Code](https://docs.bigmodel.cn/cn/coding-plan/tool/claude) |
| `api` | cn | `https://open.bigmodel.cn/api/anthropic` | `https://open.bigmodel.cn/api/paas/v4` | `APIKEY_GLM_API` | [模型总览](https://docs.bigmodel.cn/cn/guide/start/model-overview) |
| `sub` | global | `https://api.z.ai/api/anthropic` | `https://api.z.ai/api/coding/paas/v4` | `APIKEY_ZAI_SUB` | [Z.AI Claude Code](https://docs.z.ai/devpack/tool/claude) |
| `api` | global | `https://api.z.ai/api/anthropic` | `https://api.z.ai/api/paas/v4` | `APIKEY_ZAI_API` | [Z.AI API](https://docs.z.ai/api-reference/introduction) |

模型：`glm-5.4` `glm-5.3` `glm-5.3-flash`（1M）；按量另有 `glm-5.2` `glm-5.1`
`glm-5-turbo` `glm-4.7` `glm-4.6` `glm-4.5-air` `glm-4-long`。

> GLM 国际版是 **Z.AI**，独立账号与账单，所以在目录里单列为 `zai` 而不是 `glm-global`。
> 套餐页：[GLM Coding Plan](https://www.bigmodel.cn/glm-coding) ·
> [Z.AI Subscribe](https://z.ai/subscribe)

### 月之暗面 Kimi

| 形态 | 区域 | Anthropic 端点 | OpenAI 端点 | 密钥变量 |
|:---|:---|:---|:---|:---|
| `sub` | cn | `https://api.kimi.com/coding` | `https://api.kimi.com/coding/v1` | `APIKEY_KIMI_SUB_CN` |
| `sub` | global | `https://api.kimi.ai/coding` | `https://api.kimi.ai/coding/v1` | `APIKEY_KIMI_SUB_GLOBAL` |
| `api` | cn | `https://api.moonshot.cn/anthropic` | `https://api.moonshot.cn/v1` | `APIKEY_KIMI_API_CN` |
| `api` | global | `https://api.moonshot.ai/anthropic` | `https://api.moonshot.ai/v1` | `APIKEY_KIMI_API_GLOBAL` |

模型：`k3.1-pro` `k3.1-pro-highspeed`（1M）、`k3` `k3-256k`（1M / 256K，
**2026-12-18 退订**）、`kimi-for-coding`；按量另有 `kimi-k3.1-pro` `kimi-k2.7-code` `kimi-k2.6`。

文档：[Kimi Code - Claude Code](https://www.kimi.com/code/docs/third-party-tools/claude-code) ·
[开放平台](https://platform.kimi.com/docs/api/overview)

### 阶跃星辰 StepFun

| 形态 | 区域 | Anthropic 端点 | OpenAI 端点 | 密钥变量 |
|:---|:---|:---|:---|:---|
| `sub` | cn | `https://api.stepfun.com/step_plan` | `https://api.stepfun.com/step_plan/v1` | `APIKEY_STEPFUN_SUB_CN` |
| `sub` | global | `https://api.stepfun.ai/step_plan` | `https://api.stepfun.ai/step_plan/v1` | `APIKEY_STEPFUN_SUB_GLOBAL` |
| `api` | cn | `https://api.stepfun.com` | `https://api.stepfun.com/v1` | `APIKEY_STEPFUN_API_CN` |
| `api` | global | `https://api.stepfun.ai` | `https://api.stepfun.ai/v1` | `APIKEY_STEPFUN_API_GLOBAL` |

模型：`step-5` `step-5-preview`（1M）、`step-3.7-flash` `step-3.5-flash` `step-3.5-flash-2603`（256K）。

文档：[Step Plan - Claude Code](https://platform.stepfun.com/docs/zh/guides/developer/integrations/claude-code) ·
[按量计费](https://platform.stepfun.com/docs/zh/guides/pricing/details)

> ⚠ 阶跃**没有**官方 Codex 集成文档，目录中 `codex` 条目标记为「兼容性未验证」。

### 火山引擎方舟

| 形态 | Anthropic 端点 | OpenAI 端点 | 密钥变量 |
|:---|:---|:---|:---|
| `arkc` `sub` | `https://ark.cn-beijing.volces.com/api/coding` | `.../api/coding/v3` | `APIKEY_ARKC_SUB` |
| `arka` `sub` | `https://ark.cn-beijing.volces.com/api/plan` | `.../api/plan/v3` | `APIKEY_ARKA_SUB` |

Coding Plan 可选模型：`ark-code-latest`（路由模型）`doubao-seed-evolving`
`doubao-seed-2.1-pro` `doubao-seed-2.1-lite` `doubao-seed-2.0-mini`
`glm-5.4` `glm-5.3` `glm-5.3-flash` `deepseek-v4.1-flash` `deepseek-v4-pro`
`kimi-k3.1-pro` `kimi-k3` `kimi-k2.8-preview`；Agent Plan 另有 `minimax-m4`。

文档：[Ark Coding Plan](https://ark.volcengine.com/region:cn-beijing/docs/coding-plan-personal-ai-claude-code) ·
[Ark Agent Plan](https://ark.volcengine.com/region:cn-beijing/docs/agent-plan-personal-claude-code)

### MiniMax

| 形态 | 区域 | Anthropic 端点 | OpenAI 端点 | 密钥变量 |
|:---|:---|:---|:---|:---|
| `sub` | cn | `https://api.minimax.cn/anthropic` | `https://api.minimax.cn/v1` | `APIKEY_MINIMAX_SUB_CN` |
| `sub` | global | `https://api.minimax.io/anthropic` | `https://api.minimax.io/v1` | `APIKEY_MINIMAX_SUB_GLOBAL` |
| `api` | cn / global | 同上 | 同上 | `APIKEY_MINIMAX_API_CN` / `_GLOBAL` |

模型：`MiniMax-M4` `MiniMax-M3.1-Flash` `MiniMax-M3`（1M）。

文档：[M Plan - Claude Code](https://platform.minimax.cn/docs/m-plan/claude-code) ·
[Anthropic API](https://platform.minimax.cn/docs/api-reference/text-anthropic-api)

> MiniMax 的**模型清单接口**要求 `X-Api-Key`，而 messages 路由文档写的是
> `Authorization: Bearer`，因此目录里按 provider 单独记录认证方式，不做全局开关。

### 其余 provider

| provider | 形态 | 端点 | 模型 | 文档 |
|:---|:---|:---|:---|:---|
| `deepseek` | `api` | `https://api.deepseek.com/anthropic` | `deepseek-flash` `deepseek-v4-pro`（1M） | [定价](https://api-docs.deepseek.com/quick_start/pricing) |
| `qwen` | `api` cn / global | `https://dashscope.aliyuncs.com/apps/anthropic` | `qwen4-max` `qwen3.8-max` `qwen3.8-flash` `qwen3.7-plus` `qwen3.7-max` `qwen-long`（10M） | [Base URL](https://docs.bailian.console.aliyun.com/zh/model-studio/base-url) |
| `anthropic` | `api` / `sub` | `https://api.anthropic.com` | `claude-opus-5-5` `claude-sonnet-5-5` `claude-haiku-5-5` `claude-fable-5-2` … | [模型总览](https://platform.claude.com/docs/en/about-claude/models/overview) |
| `gptplus` | `sub` | 设备授权，无需端点 | `gpt-6.2-sol` `gpt-6.1-sol` … | [Codex 认证](https://learn.chatgpt.com/docs/auth) |
| `openai` | `api` | `https://api.openai.com/v1` | `gpt-6.2-astra` `gpt-6.2-sol` `gpt-5.5` … | [模型](https://developers.openai.com/api/docs/models) |

### Codex 的硬约束

**Codex CLI 的 `wire_api` 只支持 `responses`。** 因此：

- 只有 Anthropic 兼容端点、没有 `/responses` 能力的 provider，**不能**直接配给 Codex；
- Anthropic 官方 API 没有 OpenAI 兼容面，因此 `anthropic` / `anthropic-sub`
  在目录里 `codex` 字段为 `null`，向导不会为其生成 Codex 命令；
- `gptplus`（设备授权）无法指向第三方 base_url，只对 Codex 原生有效。

向导会自动按 `supports` 过滤，不会让你配出跑不通的组合。

---

## 隔离策略：哪些隔离，哪些共享

不同 CLI 的状态存放位置完全不同，隔离手段也不同：

| CLI | 状态目录 | 隔离手段 | 结论 |
|:---|:---|:---|:---|
| **Claude Code** | `~/.claude/`（settings、projects、history） | 全部通过环境变量（`ANTHROPIC_BASE_URL` / `ANTHROPIC_*_MODEL`）在子 shell 内注入 | **provider 之间不隔离目录**。环境变量天然隔离，共享会话与设置反而更顺手 |
| **Codex** | `~/.codex/<HOME>/`（`config.toml`、`auth.json`、sessions、sqlite） | `CODEX_HOME` | **必须隔离**。每个 provider 一个 `~/.codex/ai/<provider>-<plan>-<region>/`，否则 provider 配置与凭据互相覆盖 |
| **Antigravity** | `~/.gemini/antigravity-cli-N/`（OAuth token） | `--app_data_dir=` + `XDG_CONFIG_HOME` + `AGY_CLI_FORCE_FILE_TOKEN_STORAGE=true` | **必须隔离**。OAuth token 会落盘，串号等于串账号 |
| **OpenCode** | `~/.config/opencode/opencode.json`、`~/.local/share/opencode/auth.json` | **不隔离**，把 provider 合并进宿主的全局配置 | 见下方说明 |
| **ZCode** | `~/.zcode/v2/provider_config.json`、`~/.zcode/cli/config.json` | **不隔离**，按其原生规则格式合并 | 见下方说明 |

**Codex 的两个细节**：

- 设备授权订阅（`codex-gptplus-sub`）复用已有的 `~/.codex/plus` 工作区，
  但**不写任何配置文件**——那会覆盖用户已有的 `config.toml`
  （里面常有 MCP 配置与项目信任设置）。模型改用命令行 `--model` 指定。
- API 型 provider 除了 `config.toml`，还会生成一份 `models.json`
  并通过 `model_catalog_json` 引用。Codex 只认识自家模型目录里的 slug，
  第三方模型不在目录里时它会退回猜测的元数据（上下文窗口、输出上限都是错的）；
  这份目录让 Codex 拿到正确的窗口信息。

另外，**所有生成命令都在子 shell 中执行并 `exec` 目标二进制**，
宿主终端的代理变量、模型变量、密钥变量一律不受影响。

### 为什么 opencode 与 zcode 不隔离

这两个客户端各自只有**一份**全局配置，用户在 GUI / TUI 里已经习惯了那份配置里的
provider 列表与会话历史。按 provider 拆目录会让它们失去宿主里已有的 provider、
登录态与 MCP 配置，收益远小于代价。

所以这里采取**整合**策略：

- **OpenCode**：把 provider 条目合并进 `~/.config/opencode/opencode.json`
  （合并前自动备份，权限收敛 0600，只增改我们自己的条目，同名条目直接替换，
  最终按显示名排序），启动命令 `opencode-{provider}` 用 `--model "<Provider>/<model>"` 选定模型。
  - `--model` 的位置随版本而变：新版本是全局 flag，v2.4.x 是 `run` 子命令的 flag。
    运行时底座会做一次能力探测，两种都能用。
  - 密钥有两种放法，由配置项 `opencode_secret_mode` 控制：
    - `literal`（默认）：明文写进 `opencode.json`，与该文件里既有的 provider 一致，
      **共享后台服务可直接使用**；
    - `env`：写成 `{env:VAR}` 占位，密钥不进配置文件。
      但 opencode 的共享后台服务是独立进程，拿不到 CLI 的环境变量，
      因此这种方式下启动命令会自动加 `--standalone` 起独立实例。

- **ZCode**：按其原生格式合并进 `~/.zcode/v2/provider_config.json`
  （`providerConfigRules.providerRules` + `modelConfigRules.providerModelRules`）。
  启动命令始终是裸的 `zcode`，provider 在 GUI 里选。
  ⚠️ ZCode 的配置格式**不支持环境变量插值**，密钥会以明文写入该文件（已设为 0600）。

---

## 向导用法

```bash
python3 wizard.py            # 交互式
python3 wizard.py list       # 列出全部可用组合
python3 wizard.py status     # 当前配置与分发状态
python3 wizard.py apply      # 按已保存配置非交互重新分发
python3 wizard.py models list    # 模型清单
python3 wizard.py models refresh # 联机刷新模型清单
python3 wizard.py uninstall      # 移除生成的命令（保留密钥与配置）
```

向导流程：

1. **选择工具**（多选）：Claude Code / Codex / Antigravity / OpenCode / ZCode
2. **选择 provider 组合**（多选）：按厂商分组列出，只显示该工具真正支持的组合
3. **全局设置**：默认路由（沿用目录 / 全直连 / 全代理）、是否自动跳过权限确认、
   opencode 是否拆数据目录
4. **密钥**：列出缺失的密钥变量，可当场录入（不回显）或稍后用 `ai-secret set` 补齐
5. **模型**：可选逐个确认默认模型
6. **预览确认** → 写入 `config.json` → 幂等分发

向导保存的配置文件 `~/.config/ai-launchers/config.json` **不含密钥**，只有密钥的
变量名，因此可以安全地提交到 dotfiles 仓库。

---

## 机密管理

机密统一放在 `~/.config/ai-launchers/security.env`，权限强制 `0600`：

```bash
APIKEY_GLM_SUB="sk-xxxx"
APIKEY_KIMI_SUB_CN="sk-kimi-xxxx"
```

三种录入方式：

```bash
ai-secret set APIKEY_GLM_SUB          # 交互式，不回显（推荐）
vi ~/.config/ai-launchers/security.env # 手工编辑
cp security.env.example ~/.config/ai-launchers/security.env && chmod 600 ...
```

命名规则：`APIKEY_{PROVIDER}_{PLAN}[_{REGION}][_{序号}]`。
同一厂商多把 Key 时，命令名与变量名同步加序号：

```
claude-glm-sub     → APIKEY_GLM_SUB
claude-glm-sub-1   → APIKEY_GLM_SUB_1
```

运行时只做**解析**，绝不 `source` 整个文件，也不会把密钥写进命令行
（避免出现在 `ps` 输出里）。

---

## 代理策略

每个 provider 在目录里带一个 `proxy_default`：

- 国内端点（智谱、阶跃、Kimi 国内、MiniMax 国内、方舟、百炼国内）→ `direct`
- 国际端点（Z.AI、Kimi 国际、阶跃国际、MiniMax 国际、DeepSeek、Anthropic、OpenAI）→ `proxy`

生成脚本里直接写死路由，运行时通过 `with_proxy` / `without_proxy` 语义在子 shell 内
挂载或剥离 `http_proxy` / `https_proxy` / `all_proxy` / `npm_config_*` /
`CARGO_HTTP_PROXY` / `MAVEN_OPTS` / `GRADLE_OPTS` 等变量。

代理端点默认为 `http://127.0.0.1:65210`，可通过 `AI_LAUNCHERS_PROXY` 覆盖。
向导第 3 步可以对全部 provider 统一改成直连或代理，也可以逐个覆盖。

---

## 模型清单联机刷新

```bash
python3 wizard.py models refresh              # 全部 provider
python3 wizard.py models refresh --target glm-sub-cn
```

刷新逻辑：用 `security.env` 里的密钥请求各 provider 的模型清单接口，兼容
OpenAI 风格（`{"data":[{"id":...}]}`）、Anthropic 风格与部分网关的
`{"models": [...]}` 形态。结果写入 `~/.cache/ai-launchers/models-cache.json`，
**不修改仓库内的 `catalog/providers.json`**，也不污染 git。

网络失败时保留旧缓存，不会把清单清空。

> 目录里的静态清单是**基线**，联机缓存覆盖它。厂商改名、下线模型时，
> 以联机结果为准（例如 Kimi 的 `k3` / `k3-256k` 已标注 2026-12-18 退订）。

---

## 生成物布局

```
~/.bashrc.d/
├── ai-launchers.sh          # 运行时底座（受管）
├── ai-launchers.list         # 生成的启动脚本清单（受管）
├── claude-glm-sub.sh        # 生成的启动脚本（受管）
├── claude-glm-sub-1.sh
├── codex-kimi-sub-cn.sh
├── agy-arkc-sub.sh
├── opencode-qwen-api-cn.sh
└── zcode.sh

~/.config/ai-launchers/
├── config.json               # 向导配置（无密钥，可提交）
└── security.env              # 密钥（0600，禁止提交）

~/.codex/ai/<provider>-<plan>-<region>/config.toml   # Codex provider 配置
~/.codex/ai/<provider>-<plan>-<region>/models.json    # Codex 模型目录（model_catalog_json）

# 以下两个是宿主的全局配置，我们只做"合并"，不接管：
~/.config/opencode/opencode.json                   # 合并 opencode provider 条目
~/.zcode/v2/provider_config.json                   # 合并 ZCode provider 规则

~/.bashrc                    # 装载块：
# >>> AI-LAUNCHERS LOADER >>>
...
# <<< AI-LAUNCHERS LOADER <<<
```

所有受管文件都带 `# >>> AI-LAUNCHERS MANAGED FILE >>>` 头，清理时**只删带标记的文件**，
不会误伤你自己放在 `~/.bashrc.d/` 里的其它脚本。重新运行向导会移除本轮不再需要的
旧命令。

---

## 扩展：新增一个 provider

编辑 `catalog/providers.json`，往 `targets` 里加一条：

```json
{
  "id": "myvendor-sub-cn",
  "provider": "myvendor",
  "provider_label": "MyVendor",
  "vendor_label": "某厂商",
  "plan": "sub",
  "region": "cn",
  "title": "MyVendor-CodingPlan(CN)",
  "docs_url": "https://example.com/docs",
  "plan_url": "https://example.com/pricing",
  "proxy_default": "direct",
  "secret": "APIKEY_MYVENDOR_SUB",
  "claude": {
    "base_url": "https://api.example.com/anthropic",
    "auth_env": "ANTHROPIC_AUTH_TOKEN",
    "auth_style": "bearer",
    "model": "my-model",
    "sonnet": "my-model",
    "opus": "my-model",
    "haiku": "my-model-fast",
    "fable": "my-model",
    "max_context": 200000,
    "auto_compact": 160000,
    "extra_env": {}
  },
  "codex": null,
  "opencode": {
    "package": "@opencode/ai/providers/anthropic-compatible",
    "base_url": "https://api.example.com/anthropic/v1"
  },
  "zcode": {
    "base_url": "https://api.example.com/anthropic"
  },
  "agy": null,
  "models": [
    {"id": "my-model", "context": 200000}
  ],
  "models_endpoint": {
    "url": "https://api.example.com/v1/models",
    "auth_env": "APIKEY_MYVENDOR_SUB",
    "auth_style": "bearer"
  }
}
```

要点：

- `id` 固定为 `{provider}-{plan}-{region}`；
- `codex` 填 `null` 表示该 provider 不支持 Codex，向导会自动排除；
- `codex.verified: false` 会在 `wizard.py list` 里标出「兼容性未验证」；
- `max_context ≥ 1000000` 时，模型名会自动加 `[1m]` 后缀（Claude Code 的百万上下文声明）。

改完直接 `python3 wizard.py` 重新生成即可。

---

## 隐私与安全

- **仓库里没有任何密钥。** `.gitignore` 屏蔽 `security.env`、`*.env`、`*.bak`。
  模板文件是 `security.env.example`，只有占位符。
- **生成的脚本里也没有密钥。** 脚本只写「去 `security.env` 读哪个变量名」，
  运行时才解析；密钥既不进命令行（不进 `ps`），也不进进程环境之外的任何落盘文件。
- **OpenCode 的密钥存放方式可切换。** 默认 `literal`（写进 `opencode.json`，
  与该文件里既有 provider 一致，文件权限 0600）；改成 `env` 后用 `{env:VAR}` 占位，
  密钥不进配置文件，代价是每次调用要起独立实例。
- **ZCode 例外**：它的配置格式不支持环境变量插值，密钥只能明文写入
  `~/.zcode/v2/provider_config.json`（已强制 0600，改动前自动备份）。
  如果你不想让密钥落在那里，就不要在向导里为 ZCode 选 provider。
- **机密文件权限 0600**，写入时强制收紧。
- **`--dangerously-skip-permissions` 默认开启**（与国内 Coding Plan 的常见用法一致），
  可在向导第 3 步一键关闭。开启意味着 CLI 不会在执行工具前逐条询问，
  **请只在可信目录下使用**。
- 向导配置 `config.json` 不含密钥，可以放心提交到 dotfiles 仓库。

---

## 常见问题

**Q：执行 `claude-glm-sub` 提示「缺少密钥」**
A：`ai-secret set APIKEY_GLM_SUB` 录入；变量名可以从 `ai-secret list` 或
`wizard.py status` 查到。

**Q：命令提示「command not found」**
A：装载块只在新开的终端生效。当前窗口执行 `source ~/.bashrc`。

**Q：换了终端就失效？**
A：不会。装载块写在 `~/.bashrc`，每个新终端都会加载。

**Q：国内 provider 走代理会变慢**
A：向导第 3 步可以统一改成「全部直连」，或单独覆盖某个 provider。

**Q：能不能和现有的 `~/.bashrc.d/` 脚本共存**
A：可以。装载块用显式清单加载，不会 glob 到你的其它文件；清理时也只删带
`AI-LAUNCHERS MANAGED FILE` 标记的文件。

**Q：模型名报 `model_context_window_exceeded`**
A：目录里的模型清单可能过期了。跑 `ai-models 刷新` 或 `wizard.py models refresh`，
  然后重新生成。

---

## 已知限制

- **Windows 侧只覆盖 bash 版的等价能力**，不包含 agy 的完整 XDG 隔离
  （Windows 上 agy 本就不是主要场景），也不包含 opencode / zcode 的配置整合。
- **Codex + 阶跃（stepfun）** 未经厂商文档确认，向导会标注但仍允许生成。
- **Antigravity 的第三方 provider 支持** 官方文档不完整，目录里给出的是
  按 Claude Code 兼容约定推导的配置，使用前请自行验证。
- **OpenCode 的 provider 配置** 使用 v2 的 `providers` / `package` / `settings` 结构，
  与 v1 的 `provider` / `npm` / `options` 结构不通用。
- **OpenCode v2 的共享后台服务**会缓存配置，改完 provider 后若未生效，
  用 `opencode --standalone` 起独立实例。
- **不负责安装 CLI 本身。** Claude Code / Codex / OpenCode / Antigravity / ZCode
  需要自行安装，ai-launchers 只负责把它们接到正确的端点与模型上。

---

## License

MIT
