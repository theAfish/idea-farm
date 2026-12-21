# 可选案例 · 纯碳势

这是一个独立的任务适配器，演示如何把专用训练循环、物理检查、同设备测速和分组评测接入调度器。选择后使用专用的单文件候选接口。研究协议见 [lab/AGENTS.md](lab/AGENTS.md)。

在仓库根执行以下命令创建独立案例田。

~~~sh
python ideafarm.py new ../fields/carbon --example carbon
~~~

只复制程序与研究说明。仓库不提供数据、权重或参考分数。原实验使用 WSL NVIDIA GPU、PyTorch、NumPy 和 Vesin。设置 IDEA_FARM_ENV 指向带有这些依赖的 Linux 环境，在新田内单独准备下列文件。

- data/index.json 需要 family_names 和 train、dev 各自的 frames。家族名称须与评测脚本一致。
- data/train.npz 和 data/dev.npz 包含 n、family、cell、pos、energy、force、virial。坐标与力沿原子轴拼接，晶胞行向量，坐标单位 Å，能量与维里单位 eV，力单位 eV/Å。详见 [frames.py](engine/frames.py)。
- engine/official-reference.json 需要 DPA4C-Plus-240k 的 model、steps、frames、family_mean 和 families。engine/benchmarks.json 以相同模型名索引设备、协议版本及 dev20、cell512 的 ms_frame。格式见 [standings.py](engine/standings.py)。只有设备与协议一致时才能使用加速比。

确认条件和预算后将 task.json 中的 approved 设为 true。在新田运行以下命令。

~~~sh
bash launch.sh doctor
bash launch.sh run --name b01-start --idea bridge --steps 100 --per-family 16
~~~

以上用于检查接口。完整开发评测需使用 --per-family 0。开发集参与了架构选择，独立验证需单独准备。

## 只读历史档案

如果本机另有早期四批格式的开发报告，可显式载入只读档案。参数指向含有 lab/runs、official-reference.json 和 engine/benchmarks.json 的原始工作区。可用 --highlight 指定你选定的运行名。该适配器只读评测摘要与协议，不导入候选或加载训练数据。启动时生成档案快照，重启后重新读取。

~~~sh
python dashboard.py --carbon /path/to/old-workspace --highlight RUN_ID
~~~

档案只供本机浏览。研究田和工作进程均不挂载这个目录，不能把档案实验直接选为可编辑田的起点。
