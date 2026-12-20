# 用目标、约束和市场写一个经济模型

想研究企业用工上限怎样改变工资，可以从[家庭和企业示例](../examples/economic_system.json)开始。在本机启动 `python3 -m econspec serve`，打开[自定义方程](http://127.0.0.1:8765/models#economic_system)，将「用工上限」从 0.25 提到 0.8。先看家庭选择多少劳动，再看企业愿意为多一个单位的雇用许可支付多少。

不启动网站也能跑同一份模型。在仓库根目录执行

```sh
python3 -m econspec validate examples/economic_system.json
python3 -m econspec compile examples/economic_system.json
python3 -m econspec solve examples/economic_system.json
python3 -m econspec export examples/economic_system.json > labor.json
python3 -m econspec replay labor.json
```

## 八个未知量是怎样来的

家庭拥有企业的全部利润，选择消费 $c$ 和劳动 $l$，将工资和利润视为给定。企业以价格 $p$ 出售产品，以工资 $w$ 雇用 $h$，受到上限 $H$ 的约束。令 $p=1$。模型中有六个内生变量 $c,l,h,p,w,\pi$。编译器从两条私有约束生成两个乘子 $\lambda,\mu$。

| 条件 | 模型提供的内容 | 编译后用于求解 |
| --- | --- | --- |
| 家庭选择 | $\log c+\psi\log(T-l)$，预算为 $pc=wl+\pi$ | $1/c=\lambda p$，$\psi/(T-l)=\lambda w$，预算 |
| 企业选择 | $pA\sqrt h-wh$，$h\le H$ | $pA/(2\sqrt h)-w=\mu$，$0\le\mu\perp H-h\ge0$ |
| 分红、劳动、计价 | 分红等于利润，劳动供需相等，消费品计价 | $\pi=pA\sqrt h-wh$，$l=h$，$p=1$ |
| 额外检查 | $c=A\sqrt h$ | 设为 `check_only`，求解后仍须满足 |

手算时把预算、分红和劳动出清合并，得到 $c=A\sqrt{h}$。没有用工上限时，企业支付的边际产出等于家庭要求的工资，给出 $h=T/(1+2\psi)$。若上限更低，则 $h=H$，工资为 $\psi A\sqrt h/(T-h)$。默认 $A=2,T=1,\psi=1/2$。

| 上限 | 用工 | 消费 | 工资 | 利润 | 上限乘子 |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 0.25 | 0.25 | 1 | 2/3 | 5/6 | 4/3 |
| 0.5 | 0.5 | √2 | √2 | 1/√2 | 0 |
| 0.8 | 0.5 | √2 | √2 | 1/√2 | 0 |

在边界 0.5，约束取等号且乘子为零。若误把利润的 20% 漏掉，求解方程即使收敛，商品市场的额外检查也能发现支出和产量不符。[原始结果与残差](evidence/v1.3/economic_system.json)可以直接复算。

## 同一个语言可以写策略互动

在[双寡头示例](../examples/cournot.json)中，市场价格为 $14-x-y$。两家企业的边际成本分别为 2 和 5。第一家知道多卖一件会降低所有产品的售价，故把逆需求直接写进目标 `(a - b * (x + y) - mcA) * x`。计算对 $x$ 的偏导时 $y$ 保持不变。如果只在目标里写 `(P-mcA)*x`，再在市场方程定义 $P$，企业就会把价格视为给定。这两种行为假设会产生不同的模型。

```sh
python3 -m econspec solve examples/cournot.json
```

企业 A 的产能上限为 3 时，$x=y=3$，价格 8，上限乘子为 3。改到 6 后，$x=5,y=2$，价格 7。两家企业的私有目标在给定对手产量时严格凹，这一点可以从二阶导数 $-2b<0$ 单独确认。通用程序仍使用一阶候选标签。这个例子是局部均衡，完整经济中的收入去向和其他市场需要另行建模。

## 自己写 JSON 时要决定什么

| 字段 | 规则 |
| --- | --- |
| `kind` | 固定为 `economy.system`。其他选项见下方专用模型 |
| `parameters` | 可选对象，每项须给 `value` 和 `domain`。允许正数 `positive`、非负数 `nonnegative`、闭单位区间 `unit_interval`、实数 `real`。例 `"A":{"value":"3/2","domain":"positive"}` |
| `variables` | 数组。每项有 `id`、`domain` 与 `initial`。严格正值用 `positive`，可取零或负值用 `real`。允许零的经济边界要显式写成不等式 |
| `agents` | 每个主体列出 `id`、所选变量 `controls`、最大化的 `objective`，可附 `constraints`。两个主体不能共同控制一个变量。成本最小化可写成负成本最大化 |
| `constraints` | 每条有 `id`、`expression`，含一个 `=`、`<=` 或 `>=`。不等式须涉及自身决策。等式也是私有约束时有自由乘子 |
| `equations` | 预算之外的定义、利润归属和出清条件等，每条含 `id` 和一个等式 `expression`。可用 `check_only: true` 保留额外核验。没有系统方程时写空数组 |
| `numeraire` | 可选，选择一项严格为正且不受私人控制的价格，自动生成价格等于 1 的等式。每个非控制变量须对应一个系统求解方程，计价式计入总数 |
| `starts` | 可选，额外的初始值字典列表，每个字典只覆盖指定的变量或乘子。第一组默认从 `initial` 出发，乘子从 1 出发，松弛分支的不等式乘子从 0 出发 |
| `source` | 可以写在模型、参数、变量、主体、约束或方程上。建议注明假设出处、单位和额外的归一化。缺省时给出字段路径，便于定位 |

变量名和参数名使用英文字母开头，后接字母、数字或下划线，至多 40 个字符。保留 Python 关键字、函数名和前缀 `mu_`。主体名称 `system` 为系统方程保留。目标和约束只引用原始变量和参数。系统等式还可以引用自动生成的 `mu_主体_约束`。例 `mu_firm_cap`。

算式接受十进制常数、括号、正负号、`+`、`-`、`*`、`/`、`**`、`log`、`sqrt` 和 `exp`。指数只允许常数与参数的组合，绝对值不超过 64。不能把程序、属性访问或外部函数放入公式。每条公式限 400 个字符，解析树至多 96 个节点、表达式嵌套深度至多 20。参数中的分数和十进制按书写形式保存在记录中，数值求解使用双精度。

## 如何判断结果能否使用

每条私有约束定义一个余量 $g$。对 `=` 和 `<=` 取右减左，对 `>=` 取左减右。最大化目标加上乘子乘余量后，对每个控制变量求偏导。编译结果给出带来源的方程、参与求解的行数以及变量与方程的最大匹配数。即使结构满秩，系数相消或经济条件缺失仍可能使系统退化。

逐一尝试不等式的绑定组合和初值，用带步长回退的牛顿法求解。默认目标残差为 $2\times10^{-11}$，最多 60 次更新。核验器用原始函数的前向自动微分重新计算梯度，不读取编译出的一阶条件值。它核对预算、原始方程、定义域、乘子方向、互补、约束切空间上的目标方向导数和未参与求解的市场。切空间以浮点梯度对应的精确分数做消元，仍受原始函数浮点计算精度限制。各等式用两边绝对值与 1 的最大值归一，驻点条件按边际贡献的绝对值之和及变量尺度归一，核验容差为 $10^{-8}$。极小数量或单位差异很大时，应换单位并增加独立检查。

- `candidate` 表示本次只找到一组通过核验的数值。非凹问题的极小值也可能通过。一阶条件的充分性、经济闭合和所有权需要人审查。
- `multiple_candidates` 保留不同起点和分支的候选，顶层的 `candidate` 为空。对各变量和乘子用相对 $10^{-7}$ 或绝对 $10^{-9}$ 的近似相等判据合并。程序不替用户选择均衡。
- `not_converged` 记录失败原因。检查 `solver.attempts` 的初值、绑定约束和失败项，不能据此断定无解。

单次运行支持至多 12 个主体，每个主体 12 个控制变量，48 个参数，32 个原始变量，含乘子总计 40 个未知量，64 条显式系统等式，6 条不等式，4 组额外起点。分支数乘起点数至多 128，生成公式总长度受限，迭代计算累计至多遍历 300 万个表达式节点。超限会报错，不根据部分成功分支替代整个结果。

## 谁还能找到更好的选择？

`checks.valid` 表示原方程和一阶条件的数值检查通过。随后读 `checks.optimality.agents`。逐主体检查保持其他人的选择和价格不变，允许自己的控制变量一起变动。双寡头示例中能核实给定对方产量时的目标凹性与可行集凸性。浮点解仍带有数值误差。

```sh
python3 -m econspec solve examples/deviation.json
python3 -m econspec solve examples/multiple.json
python3 -m econspec replay docs/evidence/v2.3/cournot.json
```

第一个例子最大化 $x^2$，驻点 0 通过一阶检查，改成 1 让目标提高 1。第二个例子最大化 $-(x^2-1)^2$，三组初值给出三个驻点。每个候选旁分别保存核验，找不到改善选择的两个点保留“尚未判定”。[最优性说明](optimality.md)列出曲率规则、证据边界和偏离搜索的范围。

## 在程序中独立检查一个候选

```python
import json
from pathlib import Path
from econspec import call_tool

model = json.loads(Path("examples/economic_system.json").read_text())
candidate = call_tool("solve_equilibrium", {"model": model})["candidate"]
candidate["values"]["c"] = 0.9
report = call_tool("verify_system", {"model": model, "candidate": candidate})
print(report["valid"], report["residuals"]["system.goods"])  # False，约 -0.1
```

若模型适合已有模板，可以直接选用[生产网络](network.md)、[要素贸易](heckscher.md)、[算力与数据贸易](trade.md)、[品种与进入](varieties.md)。这些模板还会检查特定的经济约束与参照情景。[网页操作](models-web.md) · [六份可重放记录](evidence/v1.3/) · [MCP](mcp.md)
