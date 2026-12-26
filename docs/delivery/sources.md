# 数值从哪里来

[构建和复算交付](README.md)时，`sources` 为每个字段保留从模型解到报告值的计算。EconSpec 先按原算式求值，再单独检查哪些引用仍有作用。数值是否恰好等于零不决定引用是否有效。

例如幸存者的消费满足 $d = y + g s$。若年金本金 $s$ 为正且其他收入 $y$ 为 3，可以从同一情景的消费和本金算出兑现率 $g$。

```json
{
  "base_gross": {
    "op": "div",
    "args": [
      {"op": "sub", "args": ["base.solution.candidate.values.d", 3]},
      "base.solution.candidate.values.s"
    ]
  }
}
```

本金为零时，这个比值没有定义。此时需要在模型中明确年金定价方程，直接读取解中的费率。若费率只是题面给定的外生参数，可在说明中列出其出处。把预先算好的费率加上零倍本金，无法证明费率的来源。

## 有效引用

| 取数方式 | 如何处理 |
| --- | --- |
| 求解得到的 `x` 为零，报告 `0.2 × x` | 保留引用。税基为零时税额可以是零 |
| 两个不同路径 `x`、`y` 的值相等，报告 `x − y` 或 `x > y` | 保留两个引用。比较的结果可以为零 |
| `k + 0 × x`、`x − x`、`x / x`、`x` 的零次方 | 化简后只剩常数，报 `missing_source`。除零等未定义运算优先报错 |
| `base_` 字段写成 `alt` 的解加零倍 `base` 的解 | 有效引用只剩另一情景，报 `wrong_scenario` |
| 某条记录仅在抵消项内出现，其他字段均不用它 | 报 `unused_record` |
| 读取求解器初值、迭代次数或 `checks.tolerance` | 报 `invalid_source`。请改用求解得到的经济量 |

按路径区分变量，数组的 `[0]` 和 `.0` 视为同一位置。检查会合并同类项、约去相同的乘除因子并识别部分常量幂和相同的子表达式。原算式的每个参数都必须能正常求值，不能用零乘法掩盖无效路径或越界计算。

这一检查不会展开任意多项式或证明所有非线性恒等式，也不能判定模型是否把答案写成了约束，或题面是否真的给定某个外生参数。审阅时仍须对照题面、模型和首次程序检查经济含义。旧研究结果依照各自冻结的版本复现。

## 一个情景有多个备选制度

若题目要求对两个政策情景分别比较旧制度和新制度，可以提交四份具名记录。下面用已有的[用工模型](plan.json)演示。假设更换制度使工资从 4 降至 2，另须支付一次性成本。企业比较两种制度的最优利润，只有净收益严格为正才更换。两种成本为 2 和 5。

```python
import json
from pathlib import Path
from econspec.delivery import build_delivery, verify_delivery

plans = json.loads(Path("docs/delivery/plan.json").read_text(encoding="utf-8"))["models"]
models, sources = {}, {}
for group, cost in (("base", 2), ("alt", 5)):
    old, new = group + "_old", group + "_new"
    models[old], models[new] = plans["alt"], plans["base"]
    profit = ".solution.checks.objective"
    extra = {"op": "sub", "args": [new + profit, old + profit]}
    gain = {"op": "sub", "args": [extra, cost]}
    sources[group + "_gain"] = gain
    sources[group + "_accept"] = {"op": "gt", "args": [gain, 0]}

d = build_delivery(models, sources)
verify_delivery(d)
print(json.dumps(d, allow_nan=False))
```

两档净收益约为 1.8564 和 −1.1436，采纳指标依次为 1 和 0。`gt`、`ge`、`lt`、`le` 各取两个参数，分别表示大于、大于等于、小于、小于等于。比较直接使用重算数值，成立输出数字 `1.0`，否则输出 `0.0`。接近阈值时须检查模型精度和题面约定。独立的 `claims` 数组仍填写布尔值或 `null`。

`base_` 字段优先要求精确名 `base` 的记录。没有 `base` 记录时，必须用到至少一条以 `base_` 开头且后缀非空的记录。`alt_` 同理。每条记录仍须实际用于某个字段。[单一联合模型](README.md)继续使用 `joint`。
