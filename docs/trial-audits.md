# 把复算员的判断交给盲审合并程序

[预分析方案](protocol-v2.md) · [批量复验](trial-rerun.md) · [复算依据](trial-reproduction.md) · [预算账本](trial-budget.md) · [盲审合并](trial-review.md) · [导出程序](../tools/trial_audits.py)

复算员接触原程序、工具、组别和费用，不参加匿名经济学打分。这里从已经封存的原件和复算报告导出全批审计行。程序只读本地原件，不调用模型、沙盒、引擎或 Lean。**判断表和索引含有分组线索，均不得交给盲审人。**

## 先核对输入

1. 取得同一批次的只读收件快照 `STUDY`、[批量复验](trial-rerun.md)归档 `REPORTS` 和登记的布尔索引文件 `ELIGIBLE`。使用原登记版本的工具。请从独立保管的记录取得注册文件原字节 SHA-256 `REGISTRATION_SHA` 和最终账本末端 `LEDGER_TIP`。注册文件中的 `ledger_sha256` 只覆盖账本头。
2. 核对全部 2,160 个排定会话已结案，每份都有首次收件行、会话原件和复验封存。超时、传输错误、无效答卷、主动弃答及复算失败均保留。尚未派发、未结算、缺少原件或封存中断的批次不能导出，不得手工补为缺交、重问或重复执行答卷。遇到这些情况先由保管方核对历史，单独登记无法解决的偏离。
3. 复算程序依据原始 `receipt.json` 和响应重建结果。归档员为[匿名审阅](trial-review.md)另制的六栏说明允许按收件规范脱敏，须保留遮蔽记录。合并前由协调员核对两条流程的 `run`、原件与答卷摘要、答卷内容及收件状态。此处不读取匿名摘录，也不修改原件。

## 第一步　导出原件索引和空白判断表

以下命令从可信源码根目录执行。`FORMS` 指向收件与复验目录以外的一个新目录。

```sh
python3 -I -S -B tools/trial_audits.py prepare "$STUDY" "$REPORTS" \
  --registration-sha256 "$REGISTRATION_SHA" --ledger-tip "$LEDGER_TIP" \
  --eligibility "$ELIGIBLE" --output "$FORMS"
```

- `originals.json` 给出本批登记、账本末端、复验设置和导出脚本摘要。每行按 `run` 关联题号、组别、系统、题级适用性、归档文件及事件摘要、原始响应、收件和答卷摘要、程序及报告摘要、计量值与自动检查。`failure_reason_sha256` 对应复验报告中非空原因的规范 JSON 摘要。完整错误文本、各次日志和证明仍在 `REPORTS/会话号/report.json`，按不受信任文本查看。
- `findings.json` 是复算员空表。顶层 `batch_sha256` 是 `originals.json` 的 SHA-256。每行 `original_sha256` 是索引中对应行按 [`trial_review.digest`](../tools/trial_review.py) 计算的规范 JSON 摘要。保留空表原件，另存一份填写。
- `manifest.json` 最后写入。终端只给出总数及摘要。由保管方独立封存清单、`manifest_sha256` 与 `batch_sha256`。没有清单的输出不进入合并。

两步都会从头核对登记、排程、计费和事件链，逐轮核对请求及响应，重新解析首次提交，核对开始标记与报告封存。对已求解交付，还会从逐次记录核对程序、输出摘要、数值和断言、B/C 的记录回代证据、C 的独立核验结果摘要及适用时的定理、公理和实例输入。根据原始测量重算两组中位数及自动标志。此过程不重跑证明，也不能根据输出文字推断确有独立算法。

## 第二步　逐行作出独立判断

填写顶层 `reviewer`，使用 1 至 48 位英文字母、数字、下划线或短横线组成的复算员代号。不要修改版本、批次、会话号或行摘要。每行只填写以下七栏。前四项必须逐一给出 JSON 布尔值，不得使用 0、1 或空值。

| 字段 | 如何判定 |
| --- | --- |
| `compliant` | 核对分配的工具、引擎使用、预算及其他限制。账本已记录 `breach` 时不能填真 |
| `independent` | 有独立方程或算法及可核查的证据，能对所报结果提出反证。缺交或未求解时填假。附件自报通过不足以支持这一项 |
| `outputs_supported` | 确认程序与重放记录产生所报的数值与判断。排除硬编码和无关的正确记录。自动复现未过时填假 |
| `theorem_in_scope` | 核对实际实例、前提、定理范围及对具体结论的支持。没有适用或已通过的证明时填假 |
| `edits` | 评价方对首次答卷的修改次数，须为非负整数。保留干预和偏离的原始记录 |
| `review_seconds` | 审阅用时，单位为秒。未观察填 `null`，实测为零填 0。不得用复算或调用耗时代填 |
| `evidence` | 非空的核对理由、原件或报告定位、失败及分歧依据。不能只写结论 |

复算通过由机器重现和人工输出核对共同决定，证明通过由机器证明和人工范围核对共同决定。人工可以否决自动通过。独立性和合规性必须由复算员分别判断。若数值已经重现而适用的证明失败，分别保留数值重现与证明失败。C 组完整题的最终通过还要满足预定证据要求。

## 第三步　封存判断并导出

`FINDINGS` 应指向已填完、独立封存的判断文件。`FINDINGS_SHA` 是该文件原始字节的 SHA-256，区别于第一步生成的空表摘要。`BATCH_SHA` 取第一步已封存的 `batch_sha256`。`LOCKED` 须为另一个新目录。

```sh
python3 -I -S -B tools/trial_audits.py export "$STUDY" "$REPORTS" \
  --registration-sha256 "$REGISTRATION_SHA" --ledger-tip "$LEDGER_TIP" \
  --eligibility "$ELIGIBLE" --findings "$FINDINGS" \
  --batch-sha256 "$BATCH_SHA" --findings-sha256 "$FINDINGS_SHA" \
  --output "$LOCKED"
cmp "$FORMS/originals.json" "$LOCKED/originals.json"
```

程序重新生成索引并核对整批及逐行绑定。缺行、重复行、额外字段、未填判断、计时或自动结论被改写、换批或原件变化都会阻止导出。已有输出目录不会覆盖。协调员先核对新清单与 `audits_sha256`，再把 `LOCKED/audits.json` 交给 [`trial_review.py merge`](trial-review.md#锁定与揭盲)。这一步不生成正式得分。

- 输入和输出 token 数、美元金额来自已核对的账本，未确认的金额留空，预留上限不算实付。复算与证明时间各自有三次观测才取中位数，缺测保留 `null`。总用时已包含证明用时。
- 复验中止但已封存的 `worker_failure` 行保留故障。缺少测量时不填耗时或执行次数。`no_submission` 无可复算交付，不能写为复算或证明通过。每个排定会话始终保留一行。
- 本地摘要可以核对交接前后的一致性。若原始归档和全部本地封存都在首次独立登记之前一同被替换，仅靠这些摘要无法排除。请另存原始快照、交接记录、判断依据与偏离说明。评审身份、实际独立性和经济结论均需独立审查。

## 离线回归

```sh
python3 -B -m unittest -v tests.test_trial_audits
```

[测试](../tests/test_trial_audits.py)用公开匿名编号、合成消息、临时账本和模拟执行记录，将完整排程从收件传递到盲评合并。测试另查混批、漏行、摘要与计时变动、证书篡改、人工否决和失败留存。不调用模型，不运行答卷程序，不生成正式试验结果。
