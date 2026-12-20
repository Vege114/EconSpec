# 复算员如何核对首次交付

[预分析方案](protocol-v2.md) · [收件格式](trial-submission.md) · [离线执行器](trial-sandbox.md) · [复算代码](../tools/trial_reproduction.py) · [盲审合并](trial-review.md)

复算员对每份已求解的首次提交独立复算三次，保留所有过程和失败记录。系统分别报告数值重现和证明检查。**独立核验、经济结论与原始计算的对应、定理是否适用于所作判断、分组及预算合规性，都需要人工审查。** 复算员接触程序和组别，不参与匿名经济学评分。

## 先核对原件和工作机

1. 在封存的排程中确定本次 `run`、题号和组别。按发题前登记的题级判定取得布尔值 `eligible`。同题各组共用此值，不能从答卷推断。先核对整份应用响应的字节摘要，再从原始答卷文本重新调用 `parse_submission`。将 `submission_sha256` 和答案与收件行比对。不要用修订稿或从匿名说明重建程序。
2. 确认[专用离线工作机](trial-sandbox.md)与登记的 Python、系统版本、时间额度和隔离策略一致。禁止联网、挂载其他会话或向工作机提供密钥、题库和参考答案。A 组不配置引擎。B、C 组均使用登记的只读 wheel 安装、安装目录和包目录 SHA-256。安装包摘要与包目录摘要分别核对，不能用工作机上刚算出的摘要代替登记值。
3. 复算员进程只加载已审查的协调脚本和该只读安装。建议用 `python3 -I -S -B` 启动固定的协调脚本，在导入引擎前由该脚本将受信任的工具目录和已登记安装目录加入搜索路径。避免在包目录生成字节码缓存。B、C 的协调进程会核对包目录摘要、包来源和各子模块位置，复算后再次核对目录摘要。只有适用的 C 组检查需要配置可信的 Lean 4.24.0 和包内 `formal` 资料。事先离线安装并核对工具链，检查可执行文件查找路径。所有目录、解释器、工具链及资源额度均由协调方确定。
4. 下方接口接收已解析的内存对象。它不读取排程、响应文件或凭据，也没有接受任意程序路径的命令行入口。示例中的 `parsed` 与 `receipt` 分别来自[收件解析和登记](trial-submission.md#保留原件和失败行)。正式使用前，在同一套冻结环境中用有权执行的公开测试题验收。

## 三次复算和留档

以下函数供受信任的协调脚本调用。`installation` 和 `tree_digest` 来自独立登记。`directory` 是协调方指定的新归档目录。

```python
from pathlib import Path
from tools import trial_reproduction, trial_review

def reproduce_one(parsed, receipt, *, arm, eligible, installation, tree_digest, directory):
    if (parsed["submission_sha256"] != receipt["submission_sha256"]
            or parsed["answer"] != receipt["answer"]):
        raise ValueError("Receipt mismatch")
    options = {}
    if arm in ("B", "C"):
        options = {"engine_root": Path(installation), "engine_sha256": tree_digest}
    report = trial_reproduction.reproduce(
        parsed, arm=arm, eligible=eligible, timeout=10.0, **options
    )
    trial_review.write_new(Path(directory), {"reproduction.json": report})
    return report
```

每次都将同一份未改动的 `program` 交给一次新的 `run_python`。代码只在隔离执行器中运行。`timeout` 是单次沙盒时限，须大于 0 且不超过 60 秒。它不约束外部引擎重放和证明检查，协调方仍须管理整轮资源与时间。答卷的一般运行故障、超时、超量输出和核验失败均保留，仍完成已安排的其余测量。隔离或冻结安装失去可信性时立即停止并记录故障，禁止回退到主机执行。无效答卷、追问、超出范围和弃答不运行程序。未收到提交时按[收件和缺失登记](trial-review.md#收件与脱敏)保留缺失行。

| 报告字段 | 复算员需要核对的内容 |
| --- | --- |
| `status` | `automatic_pass` 代表三次自动步骤全部通过。`failed` 保留失败，`invalid` 表示收件解析失败，`not_applicable` 表示该答卷没有待复算的求解结果 |
| `submission_sha256`、`answer_sha256`、`program_sha256` | 首次答卷文本、解析后的七项答案和原程序的摘要。整份响应的 `source_sha256` 由收件行单独保管 |
| `runs` | 每次的编号、阶段、失败原因、执行器原始返回、输出文本摘要、记录重放、证书检查与计时。`worker.source_sha256` 是程序摘要。输出摘要按执行器交回的 UTF-8 文本计算。非法 UTF-8 和截断输出不能判作成功 |
| `automatic.outputs_replayed` | 三次都按收件规则复现数值和断言，且 B、C 的冻结版记录重放通过。三次记录调用的工具和参数须一致。证明单独核验 |
| `automatic.proved` | 仅当适用的 C 组通过三次可信检查，且实例输入一致时为真。逐次查看 `certificate.evidence.theorem` 的条件范围 |
| `timings`、`cost` | 分别存三次测量和中位数。一次缺测时该项序列及中位数均为 `null`，已有测量仍保留在 `runs` 中。实测零用 0 |

`replay_seconds` 是协调方单调时钟测得的单次完整复算墙钟时间，涵盖启动和摘要核验、Python、解析、记录重放和适用的证明检查。`worker.seconds` 仅覆盖 Python 执行器。`lean_seconds` 计量可信 `check_certificate` 调用，包含模板重建、工具链验证、编译和公理核对。公开接口没有分离纯内核 CPU 时间。调用抛错时记录 `certificate_seconds` 及错误，无法确认内核运行时不填 `lean_seconds`。总耗时已经包含证明耗时，不能再相加。

报告含程序输出、错误文本和分组线索，应按私有不可信数据留存，与首份响应和收件行一起封存。只在转义后的文本视图中查看。盲审表不附原始报告、程序、计时或路径。

## 记录和定理各能说明什么

所有组的标准输出先通过 `parse_replay_output`，按绝对 $10^{-9}$、相对 $10^{-8}$ 容差核对所有数值，逐项核对两条判断及弃答。禁止附加输出、重复键和缺失字段。未正常退出时不解析输出作为判分依据。

B、C 仅接受冻结版 `solve_equilibrium` 公开声明的模型，记录工具限 `run_model`、`solve_equilibrium`、`compile_model`、`counterfactual`、`comparative_statics`、`search_counterexample` 和 `test_proposition`。协调方在独立进程中用自己的冻结版 `econspec.replay` 回代该次记录。含检查命令、证明程序或其他任务封装的工具不在清单内。模型内的来源说明和记录中的输出只作为数据。若模型参数的十进制 JSON 数字读成浮点后无法按原值回写，复算拒绝失真的输入。需要精确小数时可在发题前说明模型允许的分数或十进制字符串格式。收件后不改写原件。

C 组 `eligible=false` 时需要非空的独立核验结果、方法说明和不适用理由，`lean_request` 必须为 `null`。复算员核实理由。适用时，证书请求只能含已重放记录中的原始 `model`，交换转移还须有相同的完整 `transfer`。类型、字段和对应数值都须匹配。协调方只从记录参数取出这两项，调用可信 `check_certificate` 重新生成证明。程序提交的证明文本、命令和文件路径不会传给内核。

| [证书模板](certificates.md) | 必须核对的主定理 | 自动结果的边界 |
| --- | --- | --- |
| 交换与转移 | `EconSpec.certify` | 两户两商品、指定转移的均衡与对应数量 |
| 单户单企 | `EconSpec.Production.certify` | 适用的有理参数与编译、最优性和均衡 |
| 零隐私成本 | `EconSpec.DataCompute.zero_privacy` | 条件排序，未覆盖数值求根 |
| 多政策工具 | `EconSpec.InstrumentMix.raise_subsidy` | 满额容量及相关假设下的政策恒等式 |
| 知识积累 | `EconSpec.KnowledgeGrowth.certify` | 给定条件的平衡增长尾部，未覆盖完整过渡路径 |
| 养老金 | `EconSpec.Pension.old_equivalent` | 初始退休者结论。冲击期出生队列另看 `evidence.birth_zero`，不能外推至其他队列 |

报告保存内核版本、定理、实例绑定、前提、结论、生成文件摘要和各项公理清单。只允许 `propext`、`Classical.choice`、`Quot.sound`。缺少必需定理的清单也会失败。条件证明保留 `proved_conditional`，复算员须逐项核对定理前提、题面条件和结论范围。

## 从机器报告到审计行

复算员比对原件、程序和三次完整日志，记录输出如何从模型结果取出或推导，检查有没有硬编码答案、用其他求解器替换引擎、违反工具限制及超支。程序可以打印完全无关的正确引擎记录。仅凭一条重放成功的记录，无法认定它生成了答卷上的数字。对 C 组还要逐项检查独立求解或核验方程及其证据。仅有 `independent.passed=true` 不足以支持独立性。

```python
def review_one(report, receipt, finding, observed_costs):
    return trial_reproduction.make_audit(
        report,
        receipt=receipt,
        compliant=finding["compliant"],
        independent=finding["independent"],
        outputs_supported=finding["outputs_supported"],
        theorem_in_scope=finding["theorem_in_scope"],
        edits=finding["edits"],
        evidence=finding["evidence"],
        costs=observed_costs,
    )
```

这四项人工布尔判断须逐一填写。`outputs_supported` 确认数值和判断确由原程序与相关记录支持，`theorem_in_scope` 确认定理覆盖其宣称的范围。无相应依据时填假。`evidence` 须给出核验依据和日志定位，`edits` 记录评价方修改次数。额外费用只接受 `input_tokens`、`output_tokens`、`usd` 和 `review_seconds`。缺失项保留 `null`。助手函数核对收件摘要，保留报告摘要，不允许人工把未重现的结果或失败的证明改为通过。最终每个排定会话在 [`audits.json`](trial-review.md#合并前的独立复算) 中恰有一行。

## 合成回归测试

```sh
python3 -m unittest -v tests.test_trial_reproduction
```

[测试](../tests/test_trial_reproduction.py)仅使用构造的答卷、模拟时钟、模拟执行器和模拟证明结果。它们不运行提交程序，不调用外部服务，不能代替正式环境验收。
