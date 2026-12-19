# 从最优化问题推导一阶条件

`optimization.separable` 描述给定价格与资源约束时一个主体的选择。比如，产能收紧会怎样改变用工和利润？从[企业算例](../examples/optimization_firm.json)出发，修改 `constraints[0].rhs` 即可比较。若要解释为竞争均衡，还需核对价格、收入来源、利润归属和所有市场。

```sh
python3 -m econspec validate examples/optimization_firm.json
python3 -m econspec compile examples/optimization_firm.json
python3 -m econspec solve examples/optimization_firm.json
python3 -m econspec export examples/optimization_consumer.json > consumer-record.json
python3 -m econspec replay consumer-record.json
```

## 如何描述问题

`variables` 列出 1 至 4 个变量，逐个提供唯一的 `id`、数值起点 `start` 和可选的 `lower`、`upper`。省略某一侧边界表示该侧没有显式限制。起点允许违反仿射约束。模型、变量、目标项和约束都可用 `source` 标注文献页码、公式或补设假定。

`objective` 为每个变量声明一项。最大化目标是各项之和。给出下表中至少一个系数，其余系数默认为 0。数值可以写成十进制数或分数字符串。纯线性问题保留有理系数，含非线性项的问题使用浮点求解。建议先选好单位，模型中非零数的绝对值须在 $[10^{-9},10^9]$ 内。

| 系数字段 | 对目标的贡献 | 对一阶条件的贡献 |
| --- | --- | --- |
| `linear` | $a x$ | $a$ |
| `quadratic` | $b x^2$ | $2 b x$ |
| `log` | $c \ln x$ | $c/x$ |
| `sqrt` | $d \sqrt{x}$ | $d/(2\sqrt{x})$ |

非零对数项要求 $x>0$。非零根式项在 $x=0$ 有定义，但导数不存在。两类项都要求正起点。核验器对根式零点单独报告是否可行和能否求导，无法给出光滑的一阶条件证书。

`constraints` 可写 0 至 6 条仿射约束。每条包含 `id`、`coefficients`、`sense`、`rhs`。左侧按变量名给系数，未列的变量系数为 0。右侧是常数。程序只读取这些数值和名称，不执行字符串表达式。

## 如何读懂编译结果

用 $s$ 表示松弛量，拉格朗日函数取 $\mathcal L = f + \sum_j \lambda_j s_j$。编译结果的 `constraints` 保留原式、字段路径、来源、松弛量、乘子名称与符号。变量上下界自动生成 `lower.变量名` 和 `upper.变量名` 两类约束。

| 原始关系 | 编译后的松弛量 | 乘子及互补条件 |
| --- | --- | --- |
| $a x = b$ | $s=b-a x=0$ | 乘子可正可负 |
| $a x \le b$ | $s=b-a x\ge 0$ | $\lambda\ge 0$，$\lambda s=0$ |
| $a x \ge b$ | $s=a x-b\ge 0$ | $\lambda\ge 0$，$\lambda s=0$ |

`stationarity` 按变量列出导数各项系数和对应的乘子系数。将两者分别代入后相加，结果应为 0。约束为上限时，正乘子表示局部放宽一单位上限的边际收益。约束为下限时，正乘子对应降低一单位下限的边际收益。退化点的乘子可能不唯一。

## 两组解析对照

[消费算例](../examples/optimization_consumer.json)最大化 $0.6\ln x+0.4\ln y$，满足 $2x+y\le10$。预算用尽时，$0.6/x=2\lambda$，$0.4/y=\lambda$，故 $x=3$、$y=4$、$\lambda=0.1$。

[企业算例](../examples/optimization_firm.json)最大化 $2\sqrt{L}-L$，满足 $0\le L\le K$。对 $K>0$，最优用工 $L^*=\min(1,K)$，容量乘子 $\mu=1/\sqrt{L^*}-1$。

| 容量 $K$ | 用工 $L^*$ | 容量松弛量 | 容量乘子 | 利润 |
| ---: | ---: | ---: | ---: | ---: |
| 2 | 1 | 1 | 0 | 1 |
| 1 | 1 | 0 | 0 | 1 |
| 1/4 | 1/4 | 0 | 1 | 3/4 |

容量恰为 1 时，约束取等号，放宽容量的边际收益仍为 0。另一个角点例子是固定 $x+y=4$、$x,y\ge0$，最大化 $-x-3y$。此时 $y=0$，下界乘子为 2，等式乘子为 $-1$。详见[自动化测试](../tests/test_optimization.py)。

## 如何判断结果

程序按活跃不等式的数量从少到多尝试，保留全部等式。对于纯线性目标，`active_set_rational` 在每个候选活跃集上用有理数消元，检查可行点和对应的非负不等式乘子。无法用十进制数无损表示的精确量可输出为分数字符串。对于非线性问题，每个组合使用给定起点与零乘子，用阻尼牛顿法迭代至多 64 步。每步最多尝试 32 次步长。数值候选中的非零量和乘子限制在绝对值 $[10^{-48},10^{48}]$ 内。重放记录包含起点、尝试数、总迭代步数、候选值和核验结果。

- `optimal` 表示数值 KKT 核验通过，且各项满足 $b\le0$、$c,d\ge0$ 的凹性充分条件。在仿射约束下这些一阶条件足以支持最优性判断。结果有浮点误差，也未检验唯一性。
- `candidate` 表示数值 KKT 核验通过，但上述充分条件不成立。例如最大化 $x^2$，$-1\le x\le1$，内点 $x=0$ 甚至可能是最小值。
- `not_converged` 表示本次没有找到核验通过的点。应查看 `checks` 中的可行性、残差与定义域，调整尺度或起点。这个状态无法区分不可行、无界、不可导和数值失败。

核验器从原始变量值与乘子重算目标、每个约束的松弛量与违反量、对偶符号、互补乘积和一阶条件。不等式乘子不能为负。只要乘子非零，约束的绝对与相对松弛量都必须通过检查，防止极小乘子掩盖非绑定约束。数值残差容差为 $10^{-8}$。原始约束违反量与一阶条件还会除以各项绝对值之和做相对误差检查，防止把无界问题中趋近于零的梯度误判为驻点。

即使单行残差很小，也要检查约束是否共同可行、乘子能否同时支持这个点。若 `checks.reason` 为 `no_nearby_feasible_point`，表示候选附近找不到共同可行点。`inconsistent_linear_kkt` 表示线性目标无法通过有理系数的 KKT 检查，`inconsistent_active_rows` 表示要求同时绑定的约束不相容。

对于非线性目标，核验器还用原始有理系数构造方向，保持等式成立，允许绑定的不等式向松弛一侧移动。它会同时考察多个变量联动的方向。若某个方向上的正导数超过相对容差，`checks.ascent_direction` 给出该方向的分数坐标，`checks.relative_tangent_error` 给出相对误差。计算时先精确合并线性项，再用合并后线性项和各非线性项对方向导数贡献的绝对值之和作分母。非线性项的导数仍按浮点数计算。

例如，最大化 $\ln x$，满足 $x+y+(1+10^{-15})z=1$ 和 $y+z=0$。在 $(1,0,0)$ 处，逐项一阶条件的残差可以小到 $10^{-15}$。沿 $(10^{-15},1,-1)$ 移动却能一直提高目标值。核验器会拒绝该候选，求解器返回 `not_converged`。若再加上 $z\ge 0$，这个方向被排除，$x=1$ 就是可达到的最大值。一般情况下，找到局部上升方向只说明候选未通过核验。更多例子见[精度回归测试](../tests/test_optimization_precision.py)。

```python
import json
from pathlib import Path
from econspec import optimization

raw = json.loads(Path("examples/optimization_firm.json").read_text())
model = optimization.parse(raw)
candidate = optimization.solve(model)["candidate"]
assert optimization.verify(model, candidate)["valid"]
candidate["values"]["labor"] = 1
candidate["multipliers"]["capacity"] = 0
checks = optimization.verify(model, candidate)
assert checks["stationarity"]["labor"] == 0
assert checks["primal_violations"]["capacity"] == 0.75
assert not checks["valid"]
```

## 带容量上限的竞争均衡

[均衡文件](../examples/capacity.json)将消费者与企业连接起来。家庭禀赋时间 $T$，独占企业利润，效用为 $a\ln c+(1-a)\ln t$。企业以 $L$ 单位时间生产 $A\sqrt L$ 单位食品，且 $L\le K$。食品价格为 1。输入的时间、生产率和容量均在 $[0.001,1000]$ 内，食品份额在 $[0.001,0.999]$ 内。

1. 将食品出清代回效用，去掉常数项。生成目标 $(a/2)\ln L+(1-a)\ln t$ 和约束 $L+t=T$、$L\le K$。先用同一 KKT 求解器得到用工和两项乘子。若两个分支在容差内难以区分，按解析阈值选择分支并精算乘子，再回代原 KKT。此时记录 `solver.refinement = analytic_capacity_kkt`。
2. 以 $a/c$ 把时间和容量的效用乘子换算成食品单位，恢复工资与影子价格。
3. 在该价格下重新构造两份独立的优化问题。家庭受 $c+wt\le wT+\pi$ 约束，企业最大化 $A\sqrt L-wL$。核验器检查双方的 KKT、利润、家庭支出、时间和食品市场，另根据容量与无约束用工的大小关系检查容量和影子价格，详见 `checks.problems`。

解析解是 $L=\min(K,aT/(2-a))$，工资为 $(1-a)c/(at)$，影子价格为 $A/(2\sqrt L)-w$。示例中 $T=3,A=2,a=1/2$，容量从 2 收紧到 1 时，用工仍为 1，影子价格为 0。再收紧到 0.5 时，工资为 0.565685，影子价格为 0.848528，二者之和等于劳动边际产出。用下列命令重放。

```sh
python3 -m econspec export examples/capacity.json > capacity-record.json
python3 -m econspec replay capacity-record.json
python3 -m unittest tests.test_capacity tests.test_optimization
```

## 论文中的分支

`audit_branches` 单列等式、价格和分支限制。表 1 参数下，[转售](resale.md)中仅向生产商销售的候选满足等式却不能通过价格检验。[合成](synthesis.md)在 $\beta=\zeta_1=\zeta_2=0.5$ 时，表 1 下算力单独绑定的候选违反数量条件。若两项单位成本都改为 0.5，两项均紧的候选满足等式和文中分支判据，价格却超过可行上限。输出里的 `null` 表示该项不适用，`passed_checks` 只覆盖列出的条件。
