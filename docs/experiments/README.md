# 实验索引

[返回首页](../../README.md) · [按原顺序读手记](../field-notes.md) · [设计草案选编](../design.md)

手记按问题叙述。这一页把问题指回实验发生时的记录。读表时请先看分母是分支、请求、操作还是交付。一次请求可以返回多个操作，操作成功后还需要下一次计算才能看到回执。

## 沿着手记查记录

| 章节 | 现场和对照 | 阅读提示 |
| --- | --- | --- |
| 一 | [经验迁移](LEARNING.md) · [学会查证](META.md) · [主动提问](INQUIRY.md) | 分别看正确率、补例成本和完全没有异常的对照。 |
| 二 | [三十轮与钢琴](STREAM.md) · [五组对照](CONTROLS.md) · [同一个家，五个明天](TOMORROW.md) | 原事件是文字。模型写出的音量和节奏没有对应音频。 |
| 三 | [第三天](THIRD.md) · [物理采样](SENSORS.md) · [按需读取](ATOMS.md) | 区分合成日常、实验者定时采集和模型自己安排读取。 |
| 四 | [栖灯](DOUBT.md) · [五间工坊](NOVUM-01.md) · [渡口](NOVUM-02.md) | 查证之前，先看哪条提示已经替参与者提出了问题。 |
| 五至六 | [工坊的自由观察](CHESS-PROTOCOL.md) | 用回执还原物件的变化。相同动作可能来自不同经历。 |
| 七 | [寄存器的八种装入方式](REGISTERS.md) | 只给地址、给原文、清空现场，分别保留了什么？ |
| 八 | [静默寄存器](QUIET.md) · [身内活动](BODY-SILENCE.md) · [G0](BODY-GROUND.md) | 解析失败、沉默和主动休息分列。 |
| 九 | [工作核](CORES.md) · [翻译工作核](BODY-RELAY.md) · [三个现场](SHARED-CORES.md) · [四个连续核](FOUR.md) | 这些是多核对照。随后采用一身一核。 |
| 十至十一 | [寻址](RECALL.md) · [补上三个地址](RECALL-02.md) · [操作表](FRAMES.md) · [原生工具](NATIVE.md) | 查看哪次成功读回了原文，以及回执何时进入下一次请求。 |
| 十二和后记 | [默认苏醒与有界现场](AWAKE.md) | 对照空窗口、纸带上的 21 条经历和实际读回的四条。 |

手记之后还有两项相邻实验。[移去休息操作](NO-REST.md)考察接口变化，[空操作和定时休息](NOP.md)把继续、暂时不行动、约好时间再醒分开。定时组的两次等待使用模拟钟。

## 可以重跑的部分

在仓库根目录运行 `python3 -B check.py`。前四组使用合成输入或固定种子。下表的“输出”是原实验的统计文件，检查程序只读它们。流实验最后一行是本地进程收到停止信号前的样本数，允许随调度变化。

| 问题和预先约定 | 单独运行 | 原输出 |
| --- | --- | --- |
| [经验迁移](PROTOCOL.md) | `python3 -B experiments/learning.py` | [transfer](transfer-results.txt) |
| [何时查证](META-PROTOCOL.md) | `python3 -B experiments/meta.py` | [meta](meta-results.txt) |
| [提出可检验的问题](INQUIRY-PROTOCOL.md) | `python3 -B experiments/discover.py` | [inquiry](inquiry-results.txt) |
| [无误差与空白会话](STREAM-PROTOCOL.md) | 依次运行 `python3 -B experiments/explore.py` 和 `python3 -B experiments/stream.py` | [stream](stream-results.txt) |

下面三项使用模拟输入，检查程序本身的行为。

- [纸带与窗口](../../experiments/demo.py)用两个进程读同一份临时数据库，检查同名对象、并发旧写、撤权和中途改版。
- [有界接续](../../experiments/awake.py)使用固定答复，检查整串未命中、独立线索、跨进程恢复以及未确认时停止。
- [定时休息](../../experiments/nop.py)检查无效时长、同批跳过、到期只醒一次，以及连续空操作到达上限。

## 如何理解复验

历史模型观察保留了可见文字、统计、异常和计量口径。调用时的模型、采样、可见前缀和工具说明都可能影响结果。离线检查没有重新生成那些回答。表中的费用是当时的估算。未确认调用没有用新的请求补齐。

文中所说的“她”指各个独立实验里的小鲸鱼。模拟场景之间的经历没有合并。没有用这些观察推断稳定偏好、主观体验或意识。
