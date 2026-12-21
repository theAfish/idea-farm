# 托管研究 Agent · Managed harness

Idea Farm launches a fresh Linux process inside Bubblewrap for each field and round. Configure an executable, arguments, and optionally a read-only program bundle and an inference provider alias. The host supplies the sandbox, credentials, queue and offline worker. A custom harness needs no Python plugin on the host.

## 从管理台开始

在 Linux 或 Windows + WSL Ubuntu 上准备 [Python 和 Bubblewrap](runtime.md)。启动 `python dashboard.py`，进入顶部“研究 Agent”。用表单填写或导入 JSON。**命令框每行一个参数**，路径中的空格不需要加引号。

- 新田默认配置保存在管理目录的 `.farm/harness.json`。新建时复制一份，不更改已有田。只放通用启动参数，不要把其他田的研究信息写在参数中。
- 在田内打开“研究 Agent”可调整本田的配置，或点击“使用本机默认”。准备好当前阶段后，在“运行”中选择“自动演化 · 托管 Agent”。每轮启动一次进程，退出码非零时该田停止后续轮次。进程成功退出不代表实验达标。
- “隔离自检”在临时空白田里检查沙箱、程序入口、程序包与可选的代理通道。它不会执行自定义命令或向模型服务请求推理。自检成功后仍需用一轮小实验核实依赖、模型权限和 Agent 行为。

## 通用命令

[下载配置模板](../profiles/command.json)。下面假设你已有一个 Linux CLI，入口是 `agent.py`，最后一个参数接收本轮任务。将模板中的命令换成实际 CLI 的非交互启动参数。

~~~json
{
  "kind": "command",
  "name": "My Agent",
  "bundle": "my-agent",
  "command": ["/usr/bin/python3", "/opt/harness/agent.py", "{prompt}"],
  "provider": "LAB",
  "stdin": false
}
~~~

| 配置 | 使用方法 |
| --- | --- |
| name | 管理台显示的名称 |
| command | 启动参数数组，直接在沙箱内执行。不会由宿主 Shell 解析。首项是程序名或沙箱内路径 |
| bundle | 可选。仅填写程序包名称。把 CLI 和依赖放在 Linux 的 `~/.local/share/idea-farm/agents/my-agent/`，农场将这个目录只读映射到 `/opt/harness`。可用 `IDEA_FARM_AGENTS` 指定其他专用程序包根目录 |
| stdin | 设为 true 时通过标准输入发送一次任务并关闭输入。也可使用参数 `{prompt}` 或读取环境变量 `IDEA_FARM_PROMPT` |
| provider | 可选。留空离线。填写本机模型服务别名时，命令可用 `{base_url}` 获取沙箱内的推理地址 |
| model | 可选。通过 `{model}` 和 `IDEA_FARM_MODEL` 提供。配置后，代理固定使用这个模型名 |

预装在 Linux `/usr` 下的 CLI 可直接使用，省略 bundle。依赖专用 Python 环境时，把宿主 `IDEA_FARM_ENV` 设为环境根目录并在 command 中使用 `python`。只有 Linux 路径可以在沙箱内使用。依赖桌面窗口、宿主守护进程、专有登录或任意外网访问的工具可能需要先改造成非交互模式。

**程序包会全部向该 Agent 开放。** 只放程序及运行依赖。不要把家目录、项目仓库、登录状态、其他田的内容或测试集打包进去。配置、命令行和日志也不要写入密钥。导入前审查命令和服务别名。

### 模型代理

在启动管理台或 CLI 之前，为别名 LAB 设置宿主环境变量。将服务地址替换成实际的 API 根路径，凭据由你的密钥管理方式注入。Windows 入口会将这些设置传到 WSL 调度器。直接在 WSL 运行管理台时，在同一 Linux 环境中设置即可。

~~~sh
export IDEA_FARM_LAB_URL=https://api.example.org/v1
export IDEA_FARM_LAB_KEY="$MY_MODEL_KEY"
python3 dashboard.py
~~~

- 通用 Agent 没有外网接口。它用本地回环地址访问代理，代理经单独的 Unix socket 与宿主通信。只允许 POST 到 `/v1/chat/completions`、`/v1/responses` 或 `/v1/messages`。将请求路径开头的 `/v1` 替换为宿主配置的 API 根路径。支持 JSON 请求和流式响应，每个代理最多并发处理 8 个连接，单个请求体上限 16 MiB，须有 Content-Length。代理不转发重定向或客户端授权头。
- 沙箱会设置 `OPENAI_BASE_URL`（含 /v1）和 `ANTHROPIC_BASE_URL`（不含 /v1），对应的 API Key 变量是占位值。宿主对前两个接口添加 Bearer 凭据，对 messages 添加 x-api-key。服务端需兼容相应接口。自带 WebSocket、模型列表查询、文件上传或设备登录的客户端需另行适配。
- HTTPS 服务需要设置 KEY。自管回环服务允许 HTTP，地址仅限 127.0.0.1 或 [::1]。所选模型服务可能收到本田资料。只配置可信的推理服务，并在服务侧设置消费限额。实验次数限制不限制模型调用次数。

### 研究程序如何提交

工作目录是 `/project/lab`。程序首先读取 AGENTS.md、`/project/task.json`、`ideas/ledger.md` 和已完成的开发实验报告。根据当前评测器要求写入 `ideas/<新方案名>/`，通过以下命令提交并等待完成。

~~~sh
python ../engine/submit.py --name r1 --idea trial1 --hypothesis "..."
~~~

读取 `runs/r1/report.json` 后，在 `ideas/ledger.md` 追加证据和下一步。遵守本田设定的停止条件。支持 MCP 的程序也可在沙箱内启动[内置 stdio 服务](mcp.md#在农场托管的进程中使用-mcp)。模型调用与决策由你自己的 harness 负责，农场不会替任意聊天接口自动实现工具循环。

## 内置 Codex 登录模式

使用 [profiles/codex.json](../profiles/codex.json)。可选字段为 model 和 effort。该模式保留原有 Linux CLI 登录流程，主进程在文件系统沙箱内使用宿主网络并只读挂载登录文件，研究命令另有一层 Codex 权限配置。仅对可信 CLI 使用这种兼容模式。未配置时不会自动授予联网或登录权限。

## 命令行与旧田

~~~sh
python ideafarm.py harness ../fields/a --config ./agent.json --check
python ideafarm.py batch ../fields/a --mode check-isolation
# 田主准备好协议并批准后
python ideafarm.py batch ../fields/a --mode auto --rounds 3
~~~

`harness --config` 会保存配置，自检失败也保留以便调整。对已有田，使用新版仓库入口或管理台，无需覆盖田内文件。新版入口使用仓库的调度器，保留田内评测程序。旧田直接运行自己的 launch.sh 仍执行旧版本。原来的 IDEA_FARM_ADAPTER 宿主插件机制已移除，请取消该环境变量，把原先要启动的程序改为 JSON 命令。
