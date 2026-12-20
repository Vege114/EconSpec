# 将首份提交交给两位盲审，再合并评分

[预分析方案](protocol-v2.md) · [审阅工具](../tools/trial_review.py) · [合成测试](../tests/test_trial_review.py) · [评分与制图](../tools/protocol_v2.py)

这套工具处理两套系统、三种方法、360 题共 2,160 个排定会话。协调员保管分组表、首次收件原件和复算记录。经济学评审只看匿名经济说明、题面和三项判分依据。审阅工具只读取本地 JSON，不调用模型、不执行答卷、不读取私有题库，也不会把生成的材料发给任何人。

## 收件与脱敏

按[排程步骤](protocol-v2.md#在源码目录复核)生成私有的 `allocation.json`。发题前锁定种子、排程和系统配置，按原排程收件。协调员用 `receipts.json` 保存数组，每个排程中的 `run` 恰有一行。下例使用虚构的单行数据展示字段，完整文件须覆盖全部排程。对应程序、附件、原始 API 输出及错误日志由协调员另行归档。

```json
[
  {
    "run": "0000000000000000000000000000000000000000000000000000000000000000",
    "receipt_status": "submitted",
    "received_at": "2026-01-01T12:00:00+08:00",
    "source_sha256": "1111111111111111111111111111111111111111111111111111111111111111",
    "answer": {
      "id": "H0000000000000000",
      "status": "clarify",
      "values": {},
      "claims": [],
      "assumptions": ["需要说明转移由谁领取"],
      "questions": ["哪户获得这笔转移？"],
      "limitations": ["受益户未确定"]
    },
    "summary": {
      "agents": "两户分别选择消费。",
      "constraints": "转移后预算仍需分别满足。",
      "ownership": "未指明哪户领取转移。",
      "equations": "两户净转移加总为零。",
      "information": "只有转移总额，未给出分配规则。",
      "conclusion": "请补充分配规则，暂不判定各户福利。"
    }
  }
]
```

| `receipt_status` | 如何归档 |
| --- | --- |
| `submitted` | 保留原始答卷、带时区的收件时间、首份原件的 SHA-256 及六栏匿名说明。主动弃答属于正常收件，答卷 `status` 用 `abstain` |
| `invalid` | 有原件但无法按格式读取，保留时间与摘要，`answer`、`summary` 都为 `null`。不要改写原件 |
| `timeout`、`error`、`missing` | 超时、环境或接口故障、缺交均明确登记，保留失败日志。无原件时将时间、摘要、答卷和说明四项置为 `null`。有失败附件可保留时间与摘要 |

脱敏由归档员完成。按实际参与计算的行为整理主体、约束、产权、方程、信息和结论。保留会影响判分的定量信息、追问与不确定性，不改正错误，不添加原件没有的假设。六栏均须填写，无相关内容时如实标注。删除工具名、模型供应方、文件路径、分组、运行快慢、程序语法和原始提示。复算员在匿名表分发前依照原件核对摘录。

```sh
python3 tools/trial_review.py prepare allocation.json receipts.json --output forms
```

输出目录须为新目录。工具检查排程、题号和收件完整性，按不透明的 `run` 排序，按白名单抽取统一格式。工具会拒绝一些显式标识，但无法判断任意自由文本会不会泄露身份。分发前人工复核 `forms/blind.json`。批次摘要随收件内容改变，便于发现交卷被替换。该摘要不证明原件作者身份或时间，原始文件与 `source_sha256` 还需由独立归档员逐一核对。

## 两人独立盲评与裁决

两位评审各自在隔离目录取得一份 `blind.json`，并按匿名题号向保管方取得对应题面和三项审查标准。不要给评审分组、排程、其他评审的表、提交原件或计时记录。

- 将顶层 `reviewer` 设为唯一的评审代号，允许 1 至 48 个英文字母、数字、下划线或短横线。代号须对应不同的独立人员。
- 对每个有效收件，按封存顺序将 `checks` 三项填为布尔值，成立填 `true`。用 `wrong_model` 和 `unfounded` 分别记录有无选模错误和无根据的断言。用 `evidence` 注明判分理由、对应匿名字段及冲突位置。判定完成后可填 `guess` 为 A、B、C 或 `null`，单独用于评估盲法。
- 匿名表中 `status` 为 `missing` 的空行须原样保留。系统在合并时自动把这类会话的三项判定记为失败。它们保留在首次通过率分母中，排除在评审一致率分母之外。

```sh
python3 tools/trial_review.py compare allocation.json receipts.json first.json second.json --output comparison
```

`comparison/agreement.json` 按五项判定和整行完全一致分别报告同意数、有效分母、比例。无可评行时比例为 `null`。分歧清单只给协调员。将 `comparison/adjudication.json` 单独交给第三位盲审，保管方同样提供题面和标准。该表只包含有分歧的行，不含之前的票数、原因、评审代号或具体分歧项。第三位按同一方式独立评完这五项。合并时只对有分歧的字段采纳第三位意见。前两位一致的项目仍用原判。

## 合并前的独立复算

复算员单独提供 `audits.json` 数组，每个排定会话一行。下例演示没有可运行代码的一次追问如何登记。计时单位均为秒，费用单位为美元。

```json
[
  {
    "run": "0000000000000000000000000000000000000000000000000000000000000000",
    "reproduced": false,
    "compliant": true,
    "edits": 0,
    "independent": false,
    "eligible": false,
    "proved": false,
    "evidence": "归档员记录 001，未提交可执行结果，保留原追问。",
    "cost": {
      "input_tokens": null,
      "output_tokens": null,
      "usd": null,
      "review_seconds": null,
      "replay_seconds": null,
      "lean_seconds": null
    }
  }
]
```

- `reproduced` 表示从首份原件独立复算通过。`compliant` 表示遵守分组、资源和预算。`edits` 为评价方修改次数，非零不能首次通过。未提交行的复算、独立核验和证明通过均须为假。
- `independent` 表示确有独立核验记录。`eligible` 为发题前按题确定的证书适用性，同一题的六个会话一致。`proved` 只在实际内核检查通过时填真。将独立复核的经济方程、检查结果、定理名称、实例条件、公理清单、软件版本和日志位置列入 `evidence` 或对应附件。无适用定理时注明范围。不得用证明覆盖该定理之外的数值或政策判断。
- `cost` 六项均保留，实测为零用 0，未观测用 `null`。总复算时间包含 Lean 时间。保留三次原测量日志，在表内分别填中位数。另可在同一行提供 `"timings": {"replay_seconds": [2, 3, 4], "lean_seconds": [0.4, 0.5, 0.6]}`，工具会核对中位数 3 和 0.5。未测量的序列用 `null`。

## 锁定与揭盲

```sh
python3 tools/trial_review.py merge allocation.json receipts.json first.json second.json audits.json --third third.json --output locked
```

无分歧时省略 `--third third.json`。合并会重新核对两份表、归档批次和所有争议项，拒绝重复、漏行、缺少裁决或复用评审代号。锁定收件、两份原始盲审、裁决、复算、偏离记录和 `locked` 目录的摘要后，才允许揭盲。代号检查不能证明评审人员真实独立。

```sh
python3 tools/protocol_v2.py analyze seed.bin opening locked/reviewed.json > results.json
python3 tools/protocol_v2.py analyze seed.bin opening locked/reviewed.json --format csv > main.csv
python3 tools/protocol_v2.py analyze seed.bin opening locked/reviewed.json --format svg > contrasts.svg
```

`opening` 是保管方交付的完整揭盲包。评分和制图均从同一批次开始并复核公开承诺，参见[分析口径](protocol-v2.md#分析口径和题量依据)。若评审独立性不足、真实分组泄露、程序重跑失败或出现其他偏离，在论文中逐项报告。测试仅覆盖合成的成功、失败和冲突情形。

```sh
python3 -m unittest -v tests.test_protocol_v2 tests.test_trial_review
```
