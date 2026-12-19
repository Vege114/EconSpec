# 六题盲测资料

[试验报告](../../trials.md) · [冻结方案](../../experiment-protocol.md) · [题面](public/questions.md) · [参考答案与评分项](sealed/reference.json) · [原表核对及机器评分](trials.json) · [独立计算程序](../../../econspec/controls/holdout.py)

## 复核顺序

1. 先看题面。若要自己解题，暂时跳过 `sealed`、提交和评分。题目公开后只能用于练习和回归。
2. [封存清单](sealed/freeze.json)记录题面、答案、参考程序的 SHA-256 及准备时间。原暂存路径 `sealed/holdout.py` 在发行时移至 `econspec/controls/holdout.py`，保留原字节。时间来自本机时钟。先发布的 [v1.3.0 标签](https://github.com/Vege114/EconSpec/tree/v1.3.0)可以独立定位方案和引擎。该清单不提供第三方时间戳或作者认证。
3. 每组只收到题面、分配的目录、允许的方法和交付要求。六个独立会话没有继承前一会话的对话。每组可以在交付前测试。全程不发答案或评分反馈，不替参加者修改文件。第二轮有些提交与第一轮使用相近的方法，应把两次结果视为相关观察。
4. 首份提交在下表中。A、B 的部分模型用 Python 字典构造，阅读时要连同代码一起查看。C 还保存了 Lean 的输入、源码和公理报告。证书文件只用于审计。调用程序时重新生成并核验适用的证书。
5. 打开[数据文件](../../../econspec/trial_data.json)的 `runs.<组号>.reviews`。各列表按参考答案中的三项设定排列，每项标明是否体现及对应源文件或行号。判断以参与计算的代码与输入为准。按 `runs.<组号>.cost` 查原始时间、材料字节数。

| 条件 | 第一轮 | 第二轮 |
| --- | --- | --- |
| A 直接编程 | [程序](submissions/A1/run.py) · [输出](submissions/A1/submission.json) | [程序](submissions/A2/run.py) · [输出](submissions/A2/submission.json) |
| B 声明建模 | [程序](submissions/B1/run.py) · [输出](submissions/B1/submission.json) | [程序](submissions/B2/run.py) · [输出](submissions/B2/submission.json) |
| C 声明、独立检查与 Lean | [程序](submissions/C1/run.py) · [输入及证明](submissions/C1/) · [输出](submissions/C1/submission.json) | [程序](submissions/C2/run.py) · [输入及证明](submissions/C2/) · [输出](submissions/C2/submission.json) |

## 参加者获得的条件

所有组被要求只查看自己的目录与公共题面，不查历史、不联网、不联系其他参加者、不使用 Git、不询问答案。允许使用给定的 Python 3 环境，提交的 `run.py` 在其目录内无参数运行，标准输出为 `submission.json`。各组分别按下列任务描述执行。这里汇总发给各组的方法要求。完整的经济设定、字段和判断以[原始英文题面](public/questions.md)为准。

- A 可从原理推导并用 Python 标准库求解和核验，自行负责所有市场与目标的计算。
- B、C 可以查看固定版手册、接口和示例，在 Python 中构造声明，调用引擎并整理结果。禁止修改引擎或用额外的专用求解器替代声明。
- B 只使用现有求解器与内置核验。C 须在引擎之外检验经济条件，在有适用证书的题目实际执行 `check_certificate`，并说明形式证明的覆盖范围。

## 用原版引擎重新执行

从完整的可信源码仓库运行。建议先阅读上表程序。重跑程序需要 Python 3.11 或以上版本以及 [Lean 4.24.0](../../../formal/README.md)。下方用新临时目录提取冻结版本，不会切换当前分支。

```sh
python3 -m econspec replay docs/evidence/v1.4/trials.json
archive=$(mktemp -d)
git archive v1.3.0 econspec formal examples | tar -x -C "$archive"
python3 tools/check_trials.py --engine "$archive" --three
```

[复算脚本](../../../tools/check_trials.py)先检查六份已审阅程序及附件的文件指纹，再将固定文件复制到临时工作区，跳过原输出。每次都用新进程执行，再逐题比较状态、判断、字段与数值。评测时间从进程启动前到其返回原始输出为止，含 Python 启动、求解、核验与序列化。计时不含本次研究设计、模型推理、人工阅读、参考答案计算、建立工作区和事后对照。三轮依次移动起始组，原时长与机器信息见封存数据。机器和缓存会影响重跑时长。

只有源码包时可以省略 `--engine` 使用当前版本做兼容性测试。不要指定未经信任的 Python 源码树。只运行 `python3 -m econspec trials` 会重新推导参考解和评分，不会运行提交程序、执行任何附件或测量本机耗时。
