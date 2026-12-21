# 运行环境与边界

## 安装与自检

在仓库根用 Python 3.10+ 创建田。执行实验需要 Linux 的 /usr/bin/python3、Bash 和 /usr/bin/bwrap，以及允许非特权用户命名空间的系统。Windows 入口使用 WSL 的 Ubuntu 默认用户。若系统禁止创建命名空间，应交由环境管理员配置。

新建田的 `doctor`、`test-queue`、`run`、`status` 和 [MCP 服务](mcp.md) 均不加载模型适配器，也不需要模型账号。

## 托管 Agent

自动演化统一由农场启动。先设置[通用 Linux 命令或内置 Codex 配置](harness.md)。不加载第三方宿主 Python 启动模块。通用进程在无外网的 Bubblewrap 命名空间内运行，可按配置启用限定接口的模型代理。[Bubblewrap 的安全边界](https://github.com/containers/bubblewrap#security) 取决于挂载和权限设置。

## 可选的 Codex 适配器

默认使用 Linux 的 ~/.local/bin/codex。需要原生 Linux 可执行文件，文件名为 codex。若使用 npm 包，请将 IDEA_FARM_CLI 设为实际 ELF 二进制文件的路径。在田内运行 `bash launch.sh check-isolation`，验证 CLI 和 `adapters/codex.toml` 是否兼容。仅 auto 和 interactive 需要事先在 Linux 用户下完成 Codex 登录并提供 ~/.codex/auth.json。联网会话使用同一登录账号，计费与速率限制可能共享。

| WSL / Linux 环境变量 | 默认行为 |
| --- | --- |
| IDEA_FARM_AGENTS | ~/.local/share/idea-farm/agents。只为通用 Agent 映射其选定的一个只读程序包 |
| IDEA_FARM_LAB_URL 和 IDEA_FARM_LAB_KEY | LAB 为可替换的代理别名。宿主服务地址和密钥不随配置导出 |
| IDEA_FARM_CLI | ~/.local/bin/codex |
| IDEA_FARM_ENV | 系统 Python。可指定独立 Python 环境根目录，须提供 bin/python |
| IDEA_FARM_MODEL | gpt-6.3-astra，按账户可用模型调整 |
| IDEA_FARM_EFFORT | xhigh，须与所选模型兼容 |

自定义环境变量时，建议直接在 WSL 的 shell 中 export 后用 python3 运行仓库脚本。从仓库或管理台运行时，在启动前设置专用环境路径。GPU 访问按 WSL /dev/dxg 设计。Linux 原生 GPU 需调整设备映射并重新验证，CPU 示例不依赖 GPU 框架。

## 单田命令

切换到生成后的田目录。下表命令前缀为 Linux 的 `bash launch.sh` 或 Windows PowerShell 的 `.\field.ps1`。

| 参数 | 行为 |
| --- | --- |
| doctor 或 worker-check | 离线检查实验工作进程 |
| check-isolation | 检查托管 Agent 的运行边界。内置 Codex 另验证命令沙箱和指令加载 |
| mcp | 为本地客户端提供单田 stdio 工具。默认只读，可显式添加 --allow-submit |
| run --name ID --idea NAME | 在离线工作进程里直接运行已准备好的候选 |
| test-queue --name ID --idea NAME | 通过离线客户端提交同一作业，验证队列 |
| status | 在只读工作进程里查看报告 |
| auto | 一次非交互研究会话，读取本田记录 |
| interactive | 交互式研究会话 |

每次提交须使用新 ID。只有包含 report.json 的运行才有完整开发报告。更改仓库不会自动改动已生成田的代码。更换协议前记录当前版本和条件。

## 谁能读什么

| 层级 | 可见内容和权限 |
| --- | --- |
| 宿主 / 管理会话 | 启动器和批次日志，具备其本身的操作系统权限。请只运行受信任的宿主脚本 |
| 通用托管 harness | 只读本田输入、运行历史和指定程序包。可写 ideas、临时区和提交队列。默认离线，可选模型代理，不挂载真实凭据或 GPU |
| 外部 MCP 客户端 | 延续其自身权限。只给研究 Agent 本田的 MCP 工具，另行禁用宿主终端和无关连接 |
| MCP 工具进程 | 单田离线运行。提交模式增加方案和临时队列写权限。不挂载模型凭据 |
| Codex CLI | 需要模型连接时在单独的命名空间挂载登录文件，模型可接收会话中读到的材料 |
| Codex 研究命令 | 只读本田 task.json、engine、data、references 和 lab 历史。可写 ideas、临时区和提交队列。权限配置拒绝网络与登录文件 |
| 离线工作进程 | 可读本田研究输入及候选，可持久写入本次新建的实验目录。无模型凭据，独立网络命名空间 |

系统 /usr 与选定的 Python 环境也会以只读方式挂载。请勿在其中放置私人资料、隐藏测试或其他田的参考实现。不要把其他田嵌套、映射或链接进当前田。日志和开发报告可能含有敏感输出。

批次并发上限只约束当前调度进程。单田锁防止两个调度器同时写同一田。作业秒数限制适用于提交给队列的进程，命令沙箱里的分析、模型调用和等待时间不计入。隔离边界没有为显存、内存或磁盘提供硬配额。

## 独立评测

评测程序与候选可能在同一个工作进程中运行。候选能读开发集，甚至可能伪造本次输出。任何用于选型的指标都应视为开发证据。请在独立环境审查并冻结候选，通过受控接口给出输入，将隐藏标签和评分逻辑保留在独立评测方。

由评测方在研究田、程序包、系统目录和共享 Python 环境之外，准备三个互不嵌套的独立目录。建议在与研究端分离的机器或账户运行。

~~~sh
python ideafarm.py blind ./frozen --inputs ./inputs --judge ./private-judge
~~~

1. `frozen/` 放审查后的模型、必要依赖与 `predict.py`。第一个离线沙箱只读挂载该目录为 /model、无标签输入为 /inputs。在 /model 执行 predict.py，标准输出仅写预测结果（最多 64 MiB）。可选 `--gpu` 仅为预测进程提供 WSL GPU。
2. `private-judge/` 放隐藏标签和评测方的 `score.py`。第二个离线沙箱只读挂载该目录为 /judge，在 /judge 执行 score.py。从标准输入接收预测结果。由评测方验证条数、样本顺序、类型与范围，把输入视为不可信数据，禁止执行或反序列化可执行对象。
3. 两个沙箱各有系统运行库、临时目录与可选 Python 环境。没有研究田、模型代理或外网。评分程序向标准输出写入形如 `{"metrics":{"score":1.5}}` 的 JSON。仅将有限数值指标打印给评测方。两进程各自默认超时 1800 秒，可传 `--seconds` 调整。

该入口不把分数写入管理台、研究田或 Agent 历史。模型目录由评测方预先冻结，运行期间请勿从宿主修改。由评测方控制盲测次数，避免将分数反复用于选型。沙箱无法收回其他宿主进程已有的读取权限。
