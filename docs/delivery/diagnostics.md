# 预检私人决策与目标的联系

在 [`economy.system`](../system.md) 中，求每个主体的一阶条件时，只有它自己的 `controls` 可以变化。求解器会联立公共 `equations`，但不会把这些方程自动代回私人目标求导。把家庭预算放错位置，可能出现可复算的错误决策。

在[构建交付](README.md)前可对具名模型调用 `warnings(models)`。它返回一组中文提示，不求解、不改模型，也不决定答卷是否通过。

```python
from econspec.delivery_diagnostics import warnings

household = {
    "id": "household",
    "controls": ["s"],
    "objective": "log(c) + log(d)",
    "constraints": [{"id": "floor", "expression": "s >= 0"}],
}
model = {
    "kind": "economy.system",
    "variables": [
        {"id": "s", "initial": 2, "domain": "real"},
        {"id": "c", "initial": 8, "domain": "positive"},
        {"id": "d", "initial": 2, "domain": "positive"},
    ],
    "agents": [household],
    "equations": [
        {"id": "today", "expression": "c + s = 10"},
        {"id": "tomorrow", "expression": "d = s"},
    ],
}
print(warnings({"base": model}))
household["objective"] = "log(10 - s) + log(s)"
print(warnings({"base": model}))
```

第一次预检会提示 `c`、`d` 在家庭求导时保持固定。此时储蓄 `s` 只有非负约束，初值 2 也能满足模型的一阶条件。第二次预检把预算代入效用，不再有这条提示。按 $1/s = 1/(10-s)$ 可独立算出最优储蓄为 5。

另一种改法是保留最初的效用，把 `c`、`d` 与 `s` 一起列入家庭的 `controls`，并把两条预算从 `equations` 移到该家庭的 `constraints`。对于接受市场价格的家庭或企业，价格通常仍由市场出清决定。只有该主体决策时本应考虑的关系才需要移入私人问题。

检查使用正式模型解析器和符号偏导，沿同一主体的私人约束追踪间接联系。仅用于复核的 `check_only` 方程不参与判断。为减少误报，对常数目标、可能被足够多私人等式固定的控制变量组以及明显相同的上下界保留判断。无提示不能证明目标、约束或市场结构正确。其他模型类型和未通过解析的输入仍由正式构建流程检查。

## 目标中已经有控制变量，也可能漏掉未来回报

家庭以粮食 `food` 和留种 `seed` 为控制量，预算为 `food + seed = 15`，效用为 `log(food) + log(later)`。若把 `later = 2 + 1.3*seed` 只写在公共方程中，私人求导仍把未来收成 `later` 当作给定。预算已使粮食和留种直接相连，原来的检查不会提示整组与效用脱节。新版还会指出 `later` 对 `seed` 的这条依赖。可在效用中直接写 `log(food) + log(2 + 1.3*seed)`，也可把未来收成和相应定义一起放进私人决策。

同样的风险也出现在私人收支里。若 `duty = 0.12 * scale**2` 只出现在公共方程中，商户在私人预算 `cash + scale + duty = 40` 中将看不到扩大规模带来的新增税费。如果税费实际是决策前已知的固定总额，则保持给定有经济依据。

这项检查只追踪一条显式公共定义，使用符号导数，排除已固定的选择、其他主体使用的共享量和常见的价格乘数量项。它会忽略部分隐式、多步或含有其他控制量的关系。举例中的修正仍需对照原始经济条件验算。[留出答卷的事后诊断](../evidence/compact/diagnosis/README.md)列出已识别和未识别的错误。
