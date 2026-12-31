# Aviary Substep Audit · 多机仿真子步核对器

我用这个 Python 命令行工具检查共享物理世界的事件顺序。它回答一个问题：每次世界向前推进时，是否每架飞机都恰好完成了一次更新？

下面两条记录都包含每机两次更新和两次推进。第二条记录中，1 号机在第一个子步缺席，在第二个子步出现了两次。

```text
正常    2 0 1 |   1 0 2 |
错序    2 0   | 1 1 0 2 |
```

竖线表示一次世界推进。工具能标出第二条记录的第 3 个事件提前推进、第 5 个事件重复更新。

## 快速试用

在仓库根目录运行，使用 Python 3.10+ 标准库即可。

```sh
python -B audit.py examples/valid.jsonl
python -B audit.py examples/shifted.jsonl
python -B -m unittest -v
```

第一条命令退出码为 0。第二条按设计返回 1，输出 `early_advance` 和 `duplicate`。无法读取文件或格式不合法时返回 2，错误写到标准错误流。

## ✨ 改进点 (My Contributions)

- 我设计了按控制拍存储的 JSONL 格式。每遇到一次 `advance` 就核对本子步的机号集合，允许任意合法顺序。
- 我把漏机、重复机号、越界机号、未闭合的子步、推进次数异常、拍号错位和拍数不符分开报告。缺少完整尾行时，预定拍数仍能发现截断。
- 我编写了独立的仿真对照脚本，比较开启与关闭记录时的观测，再对同一批事件做保持总数的错序测试。

## 输入与输出

每个 UTF-8 文件记录一次仿真。首行给出机数、物理和控制频率（Hz）、计划控制拍数，均为正整数。物理频率必须是控制频率的整数倍，即 `pyb_hz % ctrl_hz == 0`。后续每行一拍，字段固定，不接受空行、重复键或额外字段。

```jsonl
{"drones":3,"pyb_hz":240,"ctrl_hz":120,"steps":1}
{"step":1,"events":[2,0,"advance",1,1,0,2,"advance"]}
```

- 机号从 0 开始。整数表示对应飞机完成一次物理更新，`"advance"` 表示世界推进一次。拍号从 1 开始连续递增。
- 输出的 `steps`、`updates`、`advances` 分别统计记录行数（不含首行）、整数事件数（含异常机号）和推进次数。`issues` 统计诊断条数，一处错序可触发多条诊断。
- `details` 保留前 20 条诊断。文件行、拍、子步和拍内事件位置从 1 起算。缺席机号最多列出前 20 个，`missing_count` 给出总数。
- [audit.py](audit.py) 逐行读取，内存主要取决于最长一行和当下子步的机号集合。正常记录只需扫描一次。发生漏机时，按机号从小到大枚举缺席者。

## 仿真验证

[check_aviary.py](check_aviary.py) 是可选集成检查。需要能导入上游 `CtrlAviary` 的 Python 环境。已在 Windows、Python 3.11.18、NumPy 2.4.6 和 PyBullet DIRECT 下从上游源码运行，使用零动作、固定种子 0、物理频率 240 Hz，每组 20 拍。上游 2.2.0 的完整安装声明要求 Python 3.12 到 3.14。

```sh
python -B check_aviary.py
python -B check_aviary.py --save trace-local.jsonl
python -B audit.py trace-local.jsonl
```

`--save` 只新建三机记录，已有同名文件时请另取文件名。脚本临时监听环境的 `_physics` 和进程内的 `pybullet.stepSimulation`，在独立单进程中运行，避免与其他仿真共享进程。

| 场景 | 更新次数 | 推进次数 | 观测与无采集运行逐元素相同 | 告警 |
|---|---:|---:|---|---:|
| 1 机、240 Hz 控制 | 20 | 20 | 是 | 0 |
| 3 机、48 Hz 控制 | 300 | 100 | 是 | 0 |

三机每拍有 5 次推进。对每拍前 4 次推进分别做一次独立改动，将推进标记前移一位，共 20 × 4 = 80 份故障样本。按拍统计每机更新数和推进数检出 **0/80**，逐子步核对检出 **80/80**。[单元测试](test_audit.py) 还穷举了三机连续两个子步的 36 种合法排列组合。

这些数字只描述上述合成错序。检查对象是记录中的调用顺序，日志漏记也可能导致告警。工具不判断动力学精度、飞行安全或控制效果。使用显式积分且不调用 `stepSimulation` 的 `Physics.DYN` 不适用。

## 来源与许可

本项目由 hft25 独立编写，按 [MIT](LICENSE) 发布。仿真参考 Jacopo Panerati 等人的 [gym-pybullet-drones 6e0904b](https://github.com/learnsyslab/gym-pybullet-drones/tree/6e0904b9f99d3d8b05f3221c03d833bdcb5156d8)，版权归 Jacopo Panerati（2020），见[上游 MIT 许可](https://github.com/learnsyslab/gym-pybullet-drones/blob/6e0904b9f99d3d8b05f3221c03d833bdcb5156d8/LICENSE)。仓库不包含上游实现、模型或素材。
