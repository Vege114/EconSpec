# 揭盲后核对逐次复算和审阅判定

[预分析方案](protocol-v2.md) · [复算依据](trial-reproduction.md) · [审计交接](trial-audits.md) · [提取与核对](../tools/trial_replay_log.py) · [合成测试](../tests/test_trial_replay_log.py)

归档方在全部审计和盲审结束后生成[锁定记录](trial-release.md)，揭盲后才公开。日志含组别和测量值，不得交给盲审人。两个入口都只处理数据，不联网，不调用模型、执行器、引擎或 Lean。禁止自动执行答卷、解释其中的命令或导入附件。原始程序、收件和评语另行审查分发权限及敏感信息。本轮复算员由独立 AI 会话担任，需与人类研究者复核区别记录。

## 输入和使用

从可信的登记版源码根目录调用。归档方先按[审计交接](trial-audits.md)核对原件、登记、账本末端和已填判断表，完成 `trial_audits.export`，独立保管清单摘要。此处的 `reports` 是已通过该步骤的只读复验目录，含 `batch.json` 与各会话子目录。`findings` 是同次导出的已填判断表对象。公开核对不需要这两项私有输入。

| 参数 | 所需数据 |
| --- | --- |
| `plan` | 原始顺序的分配数组，须另行核对登记排程与题号覆盖。正式批次共 2,160 行 |
| `receipts` | 每个 `run` 的完整收件行。仅有效答卷可替换六栏 `summary`，遮蔽标志可沿用原值或按 `make_receipt` 重建 |
| `audits` | 原版 `audits.json` 数组，保留原顺序、用时和完整判定证据 |
| `submissions` | 以 `run` 为键的字典。值逐字取自 `session.json` 的 `raw_submission` 字符串或 `None`，不得重排 JSON 或略去失败行 |

```python
from pathlib import Path
from tools import trial_replay_log as replay

inputs = dict(plan=plan, receipts=receipts, audits=audits, submissions=submissions)
data = replay.export(Path(reports), findings, **inputs)  # 归档方
stats = replay.verify(data, **inputs)                   # 公开核对
```

两者都返回字典，不写文件。归档方将 `data` 按 UTF-8 JSON 保存，另行封存发布文件字节摘要。公开核对方先核对发布清单，再从文件严格解码，拒绝重复键和非有限数，调用 `verify`。在 `python3 -I -S -B` 中可由受信任的入口脚本将仓库的 `tools` 目录加入模块搜索路径，使用 `import trial_replay_log as replay`。不要把答卷目录加入搜索路径。出错时停止交接，保留原归档并单独登记偏离。终端只显示错误类别，避免打印未审查文本。

## 如何逐行核对

- 顶层 `schema` 为 `econspec.trial.replay_log.v2`。`receipts_sha256` 对应按 `run` 索引的遮蔽后收件，`audits_sha256` 对应审计数组。`sha256` 是去掉该字段后的规范 JSON 摘要。规范摘要沿用 [trial_review.digest](../tools/trial_review.py)，原答卷、程序、独立方法、范围说明与输出流使用原文 UTF-8 摘要。
- `rows` 按原排程逐一对应匿名 `run`。检查程序重新解析首份答卷，核对题号、状态、答案及未遮蔽收件摘要，保留归档、会话、事件、开始标记、报告和复算结果摘要。超时等原因导致已留存文本未被接收时，`late_submission_sha256` 绑定该文本，仍按 `no_submission` 处理。
- `attempts` 按编号列出阶段、执行器状态及退出码、程序和输出流摘要、数值复现与证明标志、时间和可用的失败原因摘要。B、C 记录引擎参数与记录摘要、成功回代的工具名。C 另保留独立核验结果摘要、方法和 Lean 范围说明摘要。没有原始输出流、路径、服务商信息、任意错误文本或评语。
- 未交付、无效和未求解且未运行的行用 `[]`。外层 `worker_failure` 的尝试次数未知，用 `null`。隔离失败是最后一次，保留中断前的观测。总复算与 Lean 各自有三次有效观测才计算中位数，缺测留空，零值计入。总时间已含证明时间。仅有 `certificate_seconds` 说明检查调用曾计时，不能补填 `lean_seconds`。
- 每个 `certificate_sha256` 指向顶层 `certificates` 中去重的公开证书摘要对象。可查 Lean 工具链、库、主定理、条件范围 `verdict`、逐定理公理清单、实例及库源码摘要，以及绑定、假设和结论的规范摘要。养老金模板保留独立的 `birth_zero`。只接受[六种登记模板](trial-reproduction.md#记录和定理各能说明什么)的固定定理名及允许的公理。隔离失败后即使已有证书也不计通过。
- `automatic` 从逐次证据重算。若引擎输入不同，两项均为假。适用的证明失败时，数值复现可单独通过。`finding` 保存 `compliant`、`independent`、`outputs_supported`、`theorem_in_scope`、`edits`、`review_seconds`，第七项用 `evidence_sha256` 绑定审计行中去掉固定前缀后的原始理由。程序按原审计规则核对人工否决、适用性、合规和计量，禁止人工提升失败的自动项。
- 复算员表的 `original_sha256` 绑定完整原件索引行。提取时分别尝试账本 `breach` 的两个布尔值，只接受与原摘要相符的一项。分批复验的开始标记可含不同账本末端，按锁定的 `batch_sha256` 匹配最终末端。公开核对重建原件索引及整批摘要，要求登记版 `trial_audits.py` 和 `trial_rerun.py` 的字节一致。

`verify` 返回 `runs`、有记录的逐次观测数 `attempts` 和按报告状态计数的 `statuses`。未知次数仍可由 `worker_failure` 行识别。通过核对只说明给定材料在上述范围内一致。日志自身的摘要可以重算，不能替代独立保管的发布摘要。公开摘录无法独立证明原始日志真实、计时准确、程序确曾执行、账本真实或审阅者独立，也无法仅凭摘要重新判断数值、证明前提和经济结论。需要进一步复核时，由获授权的独立人员核对封存原件和逐次日志。

```sh
python3 -B -m unittest -v tests.test_trial_replay_log
```
