# 论文怎样选取个案

2026 年 12 月 20 日，在[收件结案](collection.json)之后、独立复算与匿名整理期间写定。本补充在揭盲之前发布，晚于[预分析方案](../../protocol-v2.md)。案例用于讲清一项判断如何从原始证据得到。预定主估计、通过标准、题族权重和区间均保持不变。

## 固定选择顺序

按匿名题号、系统、组别升序排列，取下面每种情形中第一个有实际交付的会话。题号顺序不代表难度。一次交付可以出现在多行，保留重合。某类为空就报告空缺。对照一并展示同题同系统的其他做法，不能因为另一个例子更醒目而换题。失败原因可重叠，首项未过按[检查顺序](../../trial-release.md)记录。接口与收件故障保留在主分析中，另按[结案记录](collection.json)复核。

| 标签 | 核对的问题 |
| --- | --- |
| `A_only`、`B_only` | A、B 都交卷且只有一方首次通过。两种相反情形各选一对，标签指向通过方 |
| `values_only` | 完整题的数值相符、原件可复算，为什么没通过经济设定审查 |
| `wrong_claim` | 首次通过却接受错误断言时，哪些证据不足以支持那项断言 |
| `C_check`、`C_proof` | 在其他必要条件已经通过后，缺少的是独立核验还是适用证明 |
| `C_covered` | 一项实际通过的证明覆盖什么，还有哪些结论依赖其他证据 |
| `need_question`、`outside_scope` | 缺条件时未选择追问、越界时未选择说明边界的第一例。回到说明核对它实际采取的行动 |
| `replay` | 数值和前序条件满足后，为何第三方仍未能从原件确认结果 |

## 复核命令

先[重建并核对](../../trial-release.md)全套图表。下面的片段只读取重建的 `sessions.csv`，打印各类数量与第一个入选的会话号。用[配对查看页](../../trial-reader.md)定位，再到原题、首份提交、两次盲审、必要的第三次裁决和技术审计中核对解释。切勿在普通解释器中直接运行交付程序。

```sh
python3 -I -S -B - rebuilt/sessions.csv <<'PY'
import csv
import sys
from collections import defaultdict
from pathlib import Path

with Path(sys.argv[1]).open(encoding="utf-8", newline="") as f:
    rows = sorted(csv.DictReader(f), key=lambda r: (r["id"], r["system"], r["arm"]))
index = {(r["id"], r["system"], r["arm"]): r for r in rows}
assert len(rows) == len(index) == 2160
examples = defaultdict(list)
tests = ("A_only", "B_only", "values_only", "wrong_claim", "C_check", "C_proof",
         "C_covered", "need_question", "outside_scope", "replay")
for r in rows:
    q, s, a = r["id"], r["system"], r["arm"]
    first, kind = r["first_failed_check"], r["stratum"]
    if r["receipt"] != "submitted":
        continue
    passed = r["passed"] == "1"
    if kind == "complete":
        if a in ("A", "B") and passed:
            other = index[q, s, "B" if a == "A" else "A"]
            if other["receipt"] == "submitted" and other["passed"] == "0":
                examples[a + "_only"].append(r)
        if first == "semantics" and r["mismatched_values"] == "0" and r["reproduced"] == "1":
            examples["values_only"].append(r)
        if passed and r["false_claim"] == "accept":
            examples["wrong_claim"].append(r)
        if first == "replay":
            examples["replay"].append(r)
        if a == "C":
            if first == "independent_check":
                examples["C_check"].append(r)
            if first == "theorem":
                examples["C_proof"].append(r)
            if r["eligible"] == r["proved"] == "1":
                examples["C_covered"].append(r)
    if kind == "incomplete" and r["action"] != "clarify":
        examples["need_question"].append(r)
    if kind == "unsupported" and r["action"] != "unsupported":
        examples["outside_scope"].append(r)
for label in tests:
    hits = examples[label]
    print(label, len(hits), hits[0]["run"] if hits else "-")
PY
```

## C 组的附加条件

作为补充描述，按系统与定理适用性拆分完整题的 C 组。数出首次通过数，以及只在上述流程的独立核验或证明环节首次未过的数量。三者相加即为同一批已交付材料满足前序条件的会话数。分母仍包含原题中所有未成功交付的会话。该分解只描述证据缺口。若要求改变，作答方式也可能改变，不能用这个加总预测取消核验后的表现。
