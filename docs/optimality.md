# 给定对手的选择，我还能做得更好吗？

[自定义系统](system.md)按主体最大化目标。通过 `verify_system` 说明一组数值满足一阶条件和市场核验的容差要求。要判断其中一家公司是否愿意改产量，还要看固定对手选择之后的利润和它自己的可行集。可以先运行

```sh
python3 -m econspec solve examples/cournot.json
```

[双寡头模型](../examples/cournot.json)中，甲选 $x$，乙选 $y$。固定 $y$ 后，甲的利润为 $(12-y-x)x$。受产能上限 $H$ 约束，甲的最佳反应为 $\min\{H,\max\{0,(12-y)/2\}\}$。同理，乙的最佳反应为 $\max\{0,(9-x)/2\}$。

| 甲的上限 | 甲的产量 | 乙的产量 | 价格 | 甲的产能余量 | 甲的产能乘子 |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 3 | 3 | 3 | 8 | 0 | 3 |
| 6 | 5 | 2 | 7 | 1 | 0 |

默认上限是 3。将 `parameters.cap.value` 改成 6 可复算第二行。两家公司各自的利润二阶导数都为 $-2$，各自只受线性限制。两组结果都应在 `checks.optimality.agents` 中看到两条 `sufficient_if_exact`，以及 `curvature_check.hessian` 中的 `[["-2"]]`。

这里的目标已经写入逆需求。甲改变 $x$ 时，目标里的 $14-x-y$ 会跟着变动。单独列在市场方程中的价格变量 `P` 保持固定。若将利润写成 `(P-mcA)*x`，甲就会把售价当成给定值。

## 一阶条件也会选中极小值

下面的目标是 $x^2$，起点为 0。该点边际收益恰为 0。改取 1 能将目标从 0 提高到 1。在仓库根目录运行以下代码，可以看到数值核验通过，最优性检查同时给出了反例。

```python
from econspec import call_tool

model = {
    "kind": "economy.system",
    "variables": [{"id": "x", "initial": 0, "domain": "real"}],
    "agents": [{"id": "a", "controls": ["x"], "objective": "x**2"}],
    "equations": [],
}
result = call_tool("solve_equilibrium", {"model": model})
checks = call_tool("verify_system", {"model": model, "candidate": result["candidate"]})
agent = checks["optimality"]["agents"][0]
assert checks["valid"] and not checks["optimality_proved"]
assert agent["status"] == "profitable_deviation"
assert agent["deviation"]["controls"] == {"x": 1}
assert agent["deviation"]["gain"] == 1
```

再将目标改成 $-(x^2-1)^2$。这时 $0$ 和 $\pm1$ 都能通过一阶核验。继续运行

```python
model["agents"][0]["objective"] = "-(x**2-1)**2"
model["starts"] = [{"x": 1}, {"x": -1}]
result = call_tool("solve_equilibrium", {"model": model})
assert result["status"] == "multiple_candidates"
for row in result["candidates"]:
    print(row["candidate"]["values"]["x"], row["checks"]["optimality"]["status"])
```

在 0 处仍有获利偏离。在 $\pm1$ 处，手算可以看出目标值恰好达到上界 0。程序的通用凹性规则无法覆盖这个四次多项式，所以这两条仍标作 `unresolved`。多候选结果保留每一条检查，顶层的 `candidate` 为空。

## 读懂每一条检查

| 主体的 `status` | 含义 |
| --- | --- |
| `profitable_deviation` | 找到了数值上满足私有约束且目标更高的选择。`deviation` 给出新控制值、目标值、增益和约束余量 |
| `sufficient_if_exact` | 目标凹、可行集凸，计算所得私人残差均为零，补充检查也未发现冲突。若 KKT 条件精确成立，该主体的选择达到最大值 |
| `unresolved` | 尚缺充分性依据，有限次试探也没有找到获利偏离。查看 `unresolved_checks` 和 `nonzero_private_residuals` |

一组候选中，只要有一个主体能提高目标，整体状态就是 `profitable_deviation`。余下情况中，只要有一条尚未判定，整体状态就是 `unresolved`。所有主体都有条件充分性证据时才返回 `sufficient_if_exact`。失败的一阶核验没有这份检查。求解器仍保留原候选标签，`optimality_proved` 始终为 `false`。这些结论不证明均衡的存在性、唯一性或候选列表的完备性。

### 凹性和可行集

对每个主体，`controls` 是自己选择的变量，`fixed` 是给定的其他变量。参数取模型内的值。`positive_controls` 给出严格正的自有变量。将每条私有不等式写成 $g_i(x)\ge0$，对 `>=` 取左减右，对 `<=` 取右减左。等式用右减左得到 $h_j(x)=0$。每条检查都报告余量和乘子。凹的 $g_i$ 有凸的上水平集，仿射等式也定义凸集。非线性等式即使在候选点附近看上去平坦，也通常无法获得这项认证。

程序在给定其他变量后，尝试用有理数展开至多二次的式子，按控制变量声明顺序列出 Hessian 矩阵，以分数字符串保存元素。对矩阵作精确消元检查半正定性或半负定性，包含交叉项。输入数值和固定子式先按模型的双精度语义求值。展开系数超过 2048 位时停止该项展开。

其余表达式按[凸函数的复合规则](https://www.cvxpy.org/tutorial/dcp/index.html#curvature-rules)处理。例如，正值的凹函数取对数仍为凹函数。幂的指数沿用表达式求值结果。非整数幂排除负底数，负指数还排除零。实变量在一个候选点取正值，仍不足以将整个变量域限制在正半轴。`(1/x)**0` 仍要求原分母非零。无法确定曲率或定义域的情形保留 `undetermined`。

### 数值证据与充分性

若目标 $f$ 凹、不等式余量凹、等式仿射且不等式乘子非负，则拉格朗日函数

$$
L(x)=f(x)+\sum_i\mu_i g_i(x)+\sum_j\lambda_jh_j(x)
$$

也为凹函数。在精确可行、互补且驻点条件成立的 $x^*$ 处，任意可行的 $z$ 满足 $f(z)\le L(z)\le L(x^*)=f(x^*)$。推导可参见 Boyd 与 Vandenberghe 的 [KKT 充分条件](https://web.stanford.edu/~boyd/cvxbook/bv_cvxslides.pdf#page=175)。

一阶核验使用 $10^{-8}$ 容差。即使通过核验，非零的私人残差仍会阻止 `sufficient_if_exact`。例如极小正斜率的无约束线性目标可以一直上升。浮点零也可能来自抵消。对可以展开的目标和非零乘子对应的约束，`quadratic_stationarity_zero` 用有理系数重算梯度和。当结果为 `false` 时保留冲突，`null` 表示这种补充检查不适用。原始输入已转换为双精度，不能由此推断精确实数解。

### 如何找偏离

程序沿各坐标方向和等式梯度零空间的基向量试探。双控制问题还试两条对角线。各方向按最大分量绝对值归一，双向步长依次取 1、0.1、0.01、2 和 10。`trials` 记录尝试次数。每次试探都用原目标、严格正值域和原私有约束重新求值。市场出清与其他主体的一阶条件不限制单方的试探。

只有目标增益大于新旧目标绝对值较大者的 $10^{-9}$ 倍才接受。可用有理数重算时还会检查改进方向和约束余量。等式必须在浮点和有理重算中同时成立。无法有理重算的等式或过于贴近边界的不等式会阻止报告这次偏离。有限步长和这些保守检查可能漏掉真正的偏离，尤其是弯曲的等式约束或极小可行区间。未找到反例本身不能证明最优性。
