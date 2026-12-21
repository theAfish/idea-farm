# 接入 Idea Farm · Local MCP tools

Use any local harness with an [MCP stdio client](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports). Add one server per field using the executable and argument array below. Start with `field_context`. The harness supplies the model, tools policy and agent loop. No Codex installation, login, model key or MCP library is required by the server.

## 一分钟接入

1. 准备 Python 3.10+ 和[离线运行环境](runtime.md)。服务端使用 Linux 的 Bubblewrap，Windows 入口自动转到 WSL Ubuntu。仓库与田目录都应能在该环境中访问。
2. 在仓库根运行 `python dashboard.py`，打开一块田，点击“接入 MCP → 复制配置”。在同一台机器的客户端添加本地 stdio 服务。也可以用 `python ideafarm.py new ../fields/demo` 创建空白田，照下面的格式填写绝对路径。
3. 请求客户端列出工具并调用 `field_context`。新田应返回空目标、空指标和四个只读工具。接入不需要启动网页服务，已有田请直接使用原目录。
4. 需要实验时，由田主填写任务、评测程序和预算，确认可见资料，批准当前阶段。将客户端配置换成可提交版本并重新连接。命令行用户在田内将 `task.json` 的 `approved` 设为 `true`，再把 `--allow-submit` 作为独立参数追加到数组末尾。

~~~json
{
  "mcpServers": {
    "idea-farm-demo": {
      "command": "/usr/bin/python3",
      "args": ["/opt/idea-farm/ideafarm.py", "mcp", "/srv/fields/demo"]
    }
  }
}
~~~

`mcpServers` 是配置示意。客户端若采用其他配置结构，填入等价的 command 和 args 即可。路径含空格时仍为单个参数。配置中包含本机路径，发给他人时分享这份说明即可。当前仅提供本地进程接口。通过标准输入输出交换消息，诊断在 stderr，手动启动后会等待客户端输入。

## 可用工具

| 工具 | 参数 | 用途 |
| --- | --- | --- |
| `field_context` | 无 | 当前任务、阶段、说明、工具清单和本次连接剩余提交次数 |
| `list_runs` | 可选 offset | 倒序列出运行标识与报告是否存在 |
| `list_files` | path，可选 offset | 列出目录项和文件大小 |
| `read_text` | path，可选 offset | 读取 UTF-8 文本，例如 `engine/evaluate.py` 或 `lab/ideas/ledger.md` |
| `create_idea` | idea、files | 在新方案目录一次性写入相对文件名到文本的映射 |
| `submit_experiment` | idea、run，可选 hypothesis | 提交已创建的方案，返回 queued 和剩余次数 |
| `experiment_status` | run | 查询当前连接提交的作业，返回 pending、finished 或 failed，并给出已完成作业的退出码和输出末尾 |
| `append_note` | note | 在当前田的研究记录中追加最多 8192 个字符 |

后四项仅在提交连接中提供。工具没有批准、改协议、改预算、切换田、执行宿主命令或设置模型的入口。提交使用标准目录式评测器。旧版田可使用仓库入口直接连接，仓库不会覆写田内的脚本。自定义单文件引擎缺少 `engine/evaluate.py` 时只开放查询。

**给研究 Agent 的起始说明**可直接使用下段。

> 先调用 field_context，阅读本田的任务、阶段、上轮记录和评测约定。只用本连接的工具访问研究材料。若判断标准或评测方法缺失，列出需要我决定的问题后停止。遵守本阶段限制和预算，区分已验证结果和推测。需要实验时，提交后等到终态，再读取完整报告并追加研究记录。

### 一次调用流程

下面只演示参数形状。请按本田评测函数要求选择文件名和内容。每一行分别是工具名和 arguments，客户端负责 MCP 消息封装。

~~~text
field_context       {}
read_text           {"path":"engine/evaluate.py"}
list_runs           {}
create_idea         {"idea":"trial1","files":{"plan.txt":"..."}}
submit_experiment   {"idea":"trial1","run":"r1","hypothesis":"..."}
experiment_status   {"run":"r1"}
read_text           {"path":"lab/runs/r1/report.json"}
append_note         {"note":"r1 ..."}
~~~

- 使用全新的方案名和运行名，长度为 1 到 80 个字符，以英文字母或数字开头，后续还可使用下划线和短横线。锁定阶段只传允许修改的文件，系统继承起点快照，工作进程重复检查冻结文件和田主定义的等价规则。
- 等待作业时保持连接，间隔数秒查询状态。排队成功仅表示已交给本次会话。断开后通过 `list_runs` 和报告核实结果，缺少完整报告的实验不能视为成功。
- 路径从田根开始，使用正斜杠。只开放 `data/`、`references/`、`engine/`、`lab/ideas/` 和 `lab/runs/`。不跟随符号链接。列表每页 100 条，文本每页 65536 个字符，继续时传入返回的 `next_offset`。文本文件上限 8 MiB。一次请求上限 2 MiB，单个方案最多提交 128 个文件。大文件由田主预先放入允许使用的资料目录。
- 工具成功结果在 `content[0].text` 中以 JSON 返回。支持结构化结果的协议版本还会收到 `structuredContent`。检查 JSON-RPC 错误和工具的 `isError`，实验是否成功另查 `state`。

## 权限和调度

连接只对应一块田。可并行查询，同一时间仅允许一个提交连接或主动调度器写入该田。每个提交连接最多有一个未完成实验。每次提交消耗一次预算，失败也计入。重新连接会重新计算 `max_jobs`，`job_seconds` 约束单次离线执行。若需跨连接总预算或多田 GPU 排队，由调用方统一控制。关闭提交连接后再切换阶段。

工具进程和实验进程运行在独立的离线命名空间。外部 harness 仍拥有它自身的权限，**请为研究 Agent 禁用宿主终端、其他文件工具、不相关的 MCP 服务与跨田记忆**。不要授予它修改服务启动命令或访问管理台的权限。外部模型可能收到工具读出的全部内容。把方案、文件与日志视为不可信输入。开发评测可反复观察，隐藏测试和独立评分始终放在田外。

## 如果需要由农场主动启动 harness

接入上述工具无需编写适配器。希望使用 `batch --mode auto` 让农场发起会话时，可在田内 `adapters/<name>.py` 提供受信任的启动模块，在 Linux 环境设置 `IDEA_FARM_ADAPTER=<name>`。默认实现见 [codex.py](../runtime/adapters/codex.py)。

模块导出 `command(mode, prompt, box, python, root)`。其中 mode 为 `auto`、`interactive` 或 `check-isolation`，box 是已配置当前田的 Bubblewrap 参数，python 是箱内解释器路径，root 是宿主田目录。启动时返回以 box 开头的完整 argv，拒绝不支持的模式。自检时自行验证命令隔离，失败退出，成功返回 None。启动模块在宿主进程中加载，必须由田主审查和安装。禁止从候选、参考资料或模型输出动态加载启动模块。
