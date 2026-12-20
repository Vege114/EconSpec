# 从首次交付到匿名收件

[预分析方案](protocol-v2.md) · [收件解析器](../tools/trial_submission.py) · [盲评与裁决](trial-review.md) · [合成测试](../tests/test_trial_submission.py)

协调员在开始前锁定统一格式、分组说明和归档方式。收到首份交付后，先按排程编号保留应用返回的原始字节、收件时间和 SHA-256，再解析其中的答卷文本。评分和复算人员均应能追溯到同一份原件。解析失败、程序报错和拒答都要保留。不得依据结果要求重交或替交卷者修正模型。

以下函数只处理内存中的数据。它们不访问服务、凭据或私有材料，不执行答卷里的程序或证明。

## 三组使用同一份格式

```python
from tools import protocol_v2, trial_submission

arm = "B"
brief = protocol_v2.brief(arm)
instructions = brief["instructions"] + "\n" + trial_submission.submission_instructions(arm)
text = {"format": trial_submission.response_format()}
```

`response_format()` 给出可放入 Responses 请求 `text.format` 的普通字典。三组都使用同一个严格 JSON Schema，每个对象的字段全部必填，禁止附加属性。各组允许的工具和复算证据按原方案区分。下表说明**传输格式**和**归档格式**如何对应。

| 字段 | 传输与归档 |
| --- | --- |
| `id`、`status` | 原题匿名标识。状态为 `solved`、`clarify`、`unsupported` 或 `abstain` |
| `values` | 传输时写成 `[{"name":"x","value":1.25}]`，解析后交给评分器的值为 `{"x":1.25}`。每个字段名只出现一次。空数组转为空字典 |
| `claims` | 求解时按原顺序填两项。每项可为 `true`、`false` 或 `null`，最后一种表示对该断言弃答 |
| `assumptions`、`questions`、`limitations` | 字符串数组。无相应内容时使用空数组 |
| `summary` | 六栏字符串对象，依次为 `agents` 主体、`constraints` 约束、`ownership` 产权、`equations` 方程、`information` 信息集和 `conclusion` 结论及追问。无相关项须如实注明。留给经济学评审核对 |
| `program`、`replay_instructions` | 求解时提供离线 Python 程序和复算步骤，不适用时填空字符串。原样存档，不能直接交给盲审 |
| `independent_method`、`lean_scope` | 独立核验方法和证书覆盖范围或不适用理由，C 组需在求解时提供。其他无适用内容时填空字符串 |

`solved` 需要非空数值、两条判断、程序和复算说明。另三种状态在传输时都要求 `values` 和 `claims` 为空数组。`clarify` 需要具体追问，`unsupported` 需要具体限制。解析器仅检验答卷内部是否一致。选模是否正确、是否问到了关键假设、所给数值和断言是否正确，留给盲审及揭盲后的独立比较。

## 保留原件和失败行

```python
import hashlib
from tools import trial_submission

def receive(assignment, original_bytes, raw_json_string, received_at):
    parsed = trial_submission.parse_submission(raw_json_string, assignment["id"])
    receipt = trial_submission.make_receipt(
        parsed,
        run=assignment["run"],
        received_at=received_at,
        source_sha256=hashlib.sha256(original_bytes).hexdigest(),
    )
    return parsed, receipt
```

`original_bytes` 是已归档的完整应用响应，`raw_json_string` 是从中抽取、未经修剪或重新序列化的首份交付文本。不得先将原文解析为字典再交给收件器，以免重复键在检查前消失。`received_at` 使用带时区的 ISO 时间。两份摘要分别是完整原件的 `source_sha256` 和原始答卷文本按 UTF-8 计算的 `submission_sha256`。保持原件及程序与盲审表物理分离。

- 收件成功时，`receipt_status` 为 `submitted`。即使回答者主动选择 `abstain`，仍属于已提交。`answer` 只含原方案的七个判分字段，程序和额外说明保留在解析结果及原件中。
- 标识不符、重复 JSON 键、同名数值、布尔数值、非有限数、格式损坏和状态冲突会生成 `invalid` 行。保留 `error` 和两份摘要，答卷及匿名摘要设为 `null`。未收到答卷、超时和环境失败按[收件规则](trial-review.md#收件与脱敏)分别登记。每个排定会话始终只留一行。
- `needs_redaction` 为真表示 `redaction_fields` 中存在明显身份线索，原交卷仍为 `submitted`。归档员核对原件，以同一组参数另加 `redacted_summary=六栏匿名说明` 重新生成收件行，分别保留原说明和人工修改日志。两份摘要、原始答案、程序和评分不得被修改。遮蔽前，`trial_review.prepare` 会拒绝分发带明显标识的行。即使无提示，仍须人工核查间接线索和经济内容。
- 将最终的收件行数组保存为 `receipts.json`，由[盲审流程](trial-review.md)核对每个排程编号、批次、评审和裁决。评分器在全部裁决锁定后才需要参考答案。

## 复算时只检查外部交回的文本

程序必须在指定的隔离环境中独立复算。程序退出失败、超时或输出截断按失败归档。协调员只把成功运行时完整的标准输出文本传给 `parse_replay_output(stdout, parsed, arm, eligible=适用性)`。其中 `eligible` 按冻结版本和预先判定的证书范围指定。省略时仅检查证书请求的格式。

| 组别 | 标准输出中的唯一 JSON 对象 |
| --- | --- |
| A | `values` 采用原始字典形式，`claims` 保留原顺序和弃答 |
| B | A 的字段加 `record`，其中要有 `tool`、`arguments` 和 `result`。保留完整引擎记录和版本字段 |
| C | B 的字段加 `independent` 非空核验结果字典和 `lean_request`。适用时请求为 `{"model":{…}}`，转移模型可附 `transfer` 对象。不适用时请求为 `null` |

外层解析拒绝附加文本、多个 JSON 对象、字段不符和判断被改写。数值与首份答卷按预定绝对容差 $10^{-9}$ 或相对容差 $10^{-8}$ 比对。通过这一层只表示字段和答卷能对应。复算员仍须用冻结引擎校验记录及其与输出的对应关系，检查独立结果是否真的支持结论。证书请求只能作为数据，可信协调员核对模型和参数后用固定的证明模板生成并运行内核检查。不得执行提交者提供的证明源码、命令或路径。按[复算记录](trial-review.md#合并前的独立复算)保存原始日志、错误、判定和耗时。

```sh
python3 -m unittest -v tests.test_trial_submission
```
