![Idea Farm](docs/idea-farm.svg)

# Idea Farm

**一块田，一个独立的研究问题。** 你定义目标、判断标准和可用资料，你选择的 Agent 在田里提出方案、运行实验、读结果，再决定下一步。多块田可以分批并行，各自保留记录，下一次会话从上一次的证据继续。

Idea Farm runs your agent **inside a per-field sandbox**. Bring a Linux CLI and a [JSON profile](docs/harness.md), choose an optional inference gateway, or explicitly select the built-in Codex login profile. Experiment workers run offline. External MCP clients retain their own permissions.

| 概念 | 在项目里是什么 |
| --- | --- |
| 田 Field | 仓库外的独立目录。一次创建，多次接续 |
| 生长条件 | 这块田的目标、指标、约束和评测程序 |
| 养料 | 你明确提供的数据与参考资料，研究时只读 |
| 一轮 | 每块参与的田运行一次会话，田内可以依次提交多个实验 |
| 一批 | 选定的田按照并发上限执行若干轮，轮与轮之间同步 |

## 本机管理台

在仓库根运行以下命令，然后打开 [Idea Farm](http://127.0.0.1:18765/)。

~~~sh
python dashboard.py
~~~

管理台默认只监听本机，将新田放在仓库旁的 `idea-fields/`。可在网页上创建田、设置目标与指标、上传数据和参考文件、导入评测程序、分批调度并查看实验曲线。首次运行默认只做环境自检。开启自动演化需要显式批准，使用在线模型时会消耗额度。

每块田可以划分多个**培养阶段**。从任意完成的实验创建新阶段，保留上一阶段的评测协议和结果。可以自由调整目标，也可以指定只允许修改的文件，配合自定义等价检查约束改动。详见[阶段管理与安全边界](docs/dashboard.md)。

## 配好一次 Agent，在多块田独立演化

1. 顶部打开 **研究 Agent**，填写 Linux 命令或导入 [通用配置](profiles/command.json)。程序包只需放在自己的机器上。已使用 Codex 的人可直接选择 [内置 Codex](profiles/codex.json)。
2. 点击 **隔离自检**，再保存为新田默认配置。已有田可以单独切换 Agent。自检不运行自定义程序、不发送模型请求。
3. 开田，填写你的目标、指标、资料和评测方法。选择 **运行 → 自动演化 · 托管 Agent**，核对研究田和预算，再批准。每轮结束后，下一轮继续读取本田笔记和实验记录。

通用命令默认离线。指定模型代理后，真实密钥留在宿主。内置 Codex 兼容现有登录方式，CLI 主进程能联网并读取登录文件。两者都从农场的沙箱内启动。[配置命令与模型代理](docs/harness.md) · [运行环境和隔离边界](docs/runtime.md)

如需由现有客户端自行发起请求，在田内的“研究 Agent”页选择 [外部 MCP 配置](docs/mcp.md)。外部客户端保持其自身权限，农场无法限制它原有的终端或文件工具。

## 从两块空白田开始

仓库脚本使用 Python 3.10+ 标准库。创建田和运行单元测试不需要登录。MCP 和实验执行需要 Linux 或 Windows 的 WSL Ubuntu 及 Bubblewrap。只有选用 Codex 适配器时才需要 Linux 原生 Codex CLI，详见[运行环境](docs/runtime.md)。

~~~sh
git clone https://github.com/theAfish/idea-farm.git
cd idea-farm
python ideafarm.py new ../fields/a
python ideafarm.py new ../fields/b
python ideafarm.py batch ../fields/a ../fields/b --parallel 2
~~~

最后一行默认只做离线自检。它检查离线工作进程的权限和网络隔离，不连接模型。命令会打印各田日志路径。首次创建后的目标为空、指标为空、没有候选或评测实现。两块田可以研究完全不同的问题。

## 让一块田开始研究

1. 在田内填写 `task.json`。用自己的话写 `goal`，用 `metrics` 把指标名映射到定义、单位和判断规则，把限制写入 `constraints`。不要求所有指标都越小越好，也不会自动把它们合成一个分数。
2. 放入允许研究 Agent 阅读的 `data/` 和 `references/`。不需要资料时可以留空。独立盲测始终留在田外。
3. 在 `engine/evaluate.py` 中定义 `evaluate(candidate, output, task)`。前两个参数是候选快照目录和本次输出目录，第三个参数是任务配置。返回包含 `metrics` 字典的 JSON 可序列化对象，覆盖已声明的指标。候选文件格式、执行方式和评判方法由你决定。把输入约定写清楚供 Agent 阅读。
4. 确认协议和计算预算后，设置 `approved` 为 `true`。先用小规模实验校验接口。同一问题更换目标或评测口径时，可以在管理台创建新阶段。独立问题请另开一块田。

有现成候选时，放到本田的 `lab/ideas/trial/`，下列命令可以离线跑一次。没有现成方案时，可由已获授权的外部 Agent 或自动会话提出第一版。

~~~sh
python ideafarm.py batch ../fields/a --mode test-queue --idea trial
python ideafarm.py status ../fields/a
~~~

## 分批并行

命令行创建的田需单独指定研究 Agent。将下方的 agent.json 换成自己准备的配置，或使用 profiles/codex.json。未配置的田拒绝自动启动。

~~~sh
python ideafarm.py harness ../fields/a --config agent.json --check
python ideafarm.py harness ../fields/b --config agent.json --check
python ideafarm.py batch ../fields/a ../fields/b --mode auto --parallel 2 --rounds 3
python ideafarm.py status ../fields/a ../fields/b
~~~

- 每轮最多两个并行会话。当前轮全部退出后，再开始下一轮。同一批标记 `gpu: true` 的田共用一个 GPU 执行名额。不同批次的 GPU 使用需自行错峰。
- 同一田内串行提交，单次会话默认最多 3 个作业，每作业默认 1,800 秒。上面的配置最多 6 个会话、18 次提交，失败也占提交次数。这里没有模型 token 或整个会话的硬时限。
- 某个会话退出码非零时，该田退出本批后续轮次，其他田继续。某次实验失败后 Agent 仍可以分析原因并继续提交。进程退出成功只说明调度完成。
- 每个实验保留候选快照、协议与报告。运行日志留在各自的 `.farm/`，跨会话笔记在 `lab/ideas/ledger.md`。默认没有跨田排行榜或方案共享。

## 换一个管理会话

把下方文字中的路径替换为本机实际位置，即可交接给具备本地管理权限的外层 Agent。

> 读取 <Idea Farm 仓库>/AGENTS.md。若是新任务，先建一块空白田，和我确认问题、证据标准和预算，不要猜测技术路线。若要接续 <已有田路径>，先看 task.json、status 和 ledger，说明目前的证据和待解决的问题。遵循原有隔离边界，等我授权后再运行实验。

## 隔离与案例

- [运行环境和信任边界](docs/runtime.md) 说明挂载、联网方式、可见数据和离线验收。仅在自己信任的工作区运行宿主脚本。
- [独立案例](examples/carbon/README.md) 只在显式选择时复制。空白田不会带入案例、参考模型、旧研究笔记或其他田的数据。外层会话也应避免将案例内容注入研究提示。
- 开发评测可被反复观察。最终评测请将冻结模型交给田外的 [blind 命令](docs/runtime.md#独立评测)。预测和评分分别运行，结果不回流到研究田。

~~~sh
python -B -m unittest discover -s tests
# Linux / WSL + Bubblewrap, local simulation without an API key
python3 -B tests/managed_smoke.py
~~~
