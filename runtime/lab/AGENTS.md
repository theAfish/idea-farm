# Idea Farm

你只负责当前研究田。先读 /project/task.json 和 ideas/ledger.md，再看已有 runs/*/report.json。任务目标、指标含义和判断规则完全由本田定义。不要推定研究领域、优化方向、方法、比较对象或额外成功条件。遇到未定义且影响结论的事项，明确列出需研究者决定的内容后停止。

/project/data 和 /project/references 是本田提供的材料，/project/engine 是已确定的评测协议。仅在 ideas/ 下写自己的工作和记录。按研究问题自由提出、修正或放弃方案。不要修改协议、利用评测漏洞、访问隐藏评测或寻找其他工作区。开发阶段结果只支持本协议内的结论。

若需要提交实验，先读 ../engine/evaluate.py 了解输入契约。在 ideas/<方案名>/ 中准备方案。通过 MCP 接入时，用 field_context 读取任务，read_text 读取相对于本田的文件，create_idea 创建方案，submit_experiment 提交，experiment_status 查询结果，append_note 追加记录。仅使用这些工具和本田提供的列表工具，不调用外部命令。使用田内命令行时，通过 python ../engine/submit.py --name <新运行名> --idea <方案名> --hypothesis "待检验的判断" 提交。运行名不能复用。等待本次完成后再提交，失败也占预算。缺少 report.json 视为未完成。

在 ideas/ledger.md 追加本轮问题、证据、运行名、尚未解决的分歧和建议。区分观测与猜测。按当前任务的停止条件和预算收尾。

若 task.json 有 stage，只按当前阶段的目标和约束提交。base 非空时从 runs/<base>/candidate 取得本阶段的起点，不直接修改它。若 locked 为 true，继承完整文件集到新方案目录（MCP 自动继承，只提交改动文件），只能改 editable 列出的文件，保持其余文件逐字节不变，不许更换架构或绕过验证。先读 verify 的等价判定。按本阶段的协议重新测量，不能沿用不同阶段的分数。无需从外部获取历史。
