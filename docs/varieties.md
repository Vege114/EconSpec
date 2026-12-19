# 相同的进入成本，为什么会留下不同的品种数？

让企业交两单位许可费并把收入全部返还家庭，或让它直接投入两单位合规劳动。在工资为一的经济里，两种规则给单个企业带来相同的成本。前一种规则下，家庭能用返还款购买商品。后一种规则下，这部分劳动已用于合规。示例中每个品种售价都是 1，每家企业都生产 12 单位，但市场分别容纳 60 和 55 个品种。

## 复算示例

在仓库根目录运行以下命令。编译结果列出每条方程的变量、参数、来源及是否参与求解。

```sh
python3 -m econspec compile examples/varieties.json
python3 -m econspec solve examples/varieties.json
python3 -m econspec export examples/varieties.json > varieties-run.json
python3 -m econspec replay varieties-run.json
```

[示例](../examples/varieties.json) 的 `kind` 为 `varieties.dixit_stiglitz`。所有参数都在 `parameters` 下。可直接输入数值或使用 `"2/3"` 一类分数字符串。

| 参数 | 含义 | 取值范围 | 示例 |
|---|---|---|---:|
| `labor`，$L$ | 家庭劳动禀赋 | 正数 | 1320 |
| `share`，$s$ | 差异化商品支出份额 | $0<s<1$ | 1/2 |
| `sigma`，$\sigma$ | 品种间替代弹性 | 大于 1 | 3 |
| `fixed_labor`，$F$ | 每家企业固定生产用工 | 正数 | 2 |
| `marginal_labor`，$c$ | 每单位产出的边际用工 | 正数 | 2/3 |
| `entry_fee`，$f$ | 每家企业缴纳的许可费，以计价物计 | 非负，默认 0 | 2 |
| `compliance_labor`，$B$ | 每家企业额外的合规用工 | 非负，默认 0 | 0 |

| 配置 | 品种数 $n$ | 单厂产量 $x$ | 计价物消费 $X$ | 行业用工 | 返还 | 行业价格指数 $P$ | 对数福利 $W$ |
|---|---:|---:|---:|---:|---:|---:|---:|
| `baseline`，取消两类壁垒 | 110 | 6 | 660 | 660 | 0 | 0.095346 | 7.667360 |
| `candidate`，按输入收费并返还 | 60 | 12 | 720 | 600 | 120 | 0.129099 | 7.602837 |
| `labor_barrier`，把收费改为合规劳动 | 55 | 12 | 660 | 660 | 0 | 0.134840 | 7.494073 |
| `planner`，保留输入中的实际用工 | 132 | 6 | 528 | 792 | — | — | 7.692529 |

`comparison.vs_baseline` 和 `comparison.vs_labor_barrier` 用输入市场减去对应参照，分别得到 $\Delta W=-0.064523$ 和 $0.108764$。`planner_minus_market.W` 用规划者减去输入市场，得到 $0.089692$。对数福利差等于效用比值的自然对数。规划者只分配实物，不报告市场交易或返还。

## 与原文的对应

模型取自 [Dixit 与 Stiglitz（1977），*Monopolistic Competition and Optimum Product Diversity*，AER 67(3)，297–308](https://www.jstor.org/stable/1831401) 第 I 节的对称 CES 情形。原文的上层偏好允许更一般的同位似形式。这里选用 Cobb–Douglas，因而行业支出份额固定。原文的 $\rho=1-1/\sigma$、$\beta=1/(\sigma-1)$，其式 (6) 另用 $\sigma(q)$ 代表部门间替代弹性，在这里恒为 1。[原文式 (2)–(6)](https://matthewturner.org/ec2410/readings/Dixit_Stiglitz_AER_1977.pdf#page=3)

EconSpec 另设劳动禀赋 $L$、竞争性计价物部门、收费返还和实际合规用工。示例数字用于手算，未按实际行业校准。$n$ 是可连续变化的品种规模，允许非整数值。单家企业不考虑自身价格对行业指数和总支出的影响，适用于原文的大群体假定。研究少数企业间的策略互动或整数进入需要另建模型。

## 家庭需求和垄断定价

一单位劳动生产一单位计价物，计价物售价和工资均为 1。家庭拥有全部企业，劳动供给固定。记 $Y$ 为行业复合品，$I$ 为家庭收入。采用未按品种数归一化的 CES 聚合。

$$
U=X^{1-s}Y^s,\qquad W=\ln U,\qquad
Y=\left(\int_0^n x_i^{(\sigma-1)/\sigma}\,di\right)^{\sigma/(\sigma-1)}.
$$

固定 $Y$ 使行业支出最小，品种需求比满足 $x_i/x_j=(p_i/p_j)^{-\sigma}$。代回聚合式并用 $X+PY=I$ 最大化效用，得到

$$
P=\left(\int_0^n p_i^{1-\sigma}\,di\right)^{1/(1-\sigma)},\quad
x_i=Y(P/p_i)^\sigma,\quad E=PY=sI,\quad X=(1-s)I.
$$

各品种相同时，$P=p n^{-1/(\sigma-1)}$，$Y=x n^{\sigma/(\sigma-1)}$，因而 $E=npx$。这些关系对应[原文式 (7)–(11)](https://matthewturner.org/ec2410/readings/Dixit_Stiglitz_AER_1977.pdf#page=4)。

每家企业生产一个品种，实际用工为 $F+B+cx_i$。记私人固定成本 $A=F+B+f$。企业以给定的 $Y,P$ 选择价格，利润及导数为

$$
\pi_i=(p_i-c)x_i-A,\qquad
\frac{d\pi_i}{dp_i}=x_i\left(1-\sigma\frac{p_i-c}{p_i}\right).
$$

导数在 $p=\sigma c/(\sigma-1)$ 两侧由正变负。自由进入使营业利润恰好覆盖固定成本，即 $(p-c)x=A$。因此

$$
\frac{p}{c}=\frac{\sigma}{\sigma-1},\qquad
x=\frac{(\sigma-1)A}{c},\qquad px=\sigma A.
$$

`markup` 存的是价格与边际成本之比。没有壁垒时，$A=F$ 对应原文的固定成本 $a$。见[定价式 (15)](https://matthewturner.org/ec2410/readings/Dixit_Stiglitz_AER_1977.pdf#page=4)和[自由进入式 (16)、(18)](https://matthewturner.org/ec2410/readings/Dixit_Stiglitz_AER_1977.pdf#page=5)。

## 核对资金流和实物约束

政府把许可费收入 $nf$ 全额返还给家庭，家庭收入 $I=L+n\pi+nf=L+nf$。代入 $npx=sI$ 得到唯一的正品种规模和劳动出清式

$$
n=\frac{sL}{\sigma A-sf},\qquad X+n(F+B+cx)=L.
$$

因为 $\sigma A-sf=\sigma(F+B)+(\sigma-s)f>0$，分母始终为正。许可费只在企业账、政府账与家庭收入中流转。合规用工占用实物资源，已经计入行业用工。

手算收费情景时，$A=4$，$p=1$，$x=12$。每家卖得 12，付工资 10，交费 2，利润为零。由 $12n=(1320+2n)/2$ 得 $n=60$。家庭收入是 1440，两个部门各花 720。行业用工 600，加上计价物部门的 720 正好用完 1320 单位劳动。由此 $P=1/\sqrt{60}$，$Y=720\sqrt{60}$，$U=720\cdot60^{1/4}$。

令 $B'=B+f$、$f'=0$，保持 $A$ 不变。此时单厂产量和价格相同，品种数的比值为 $n/n'=\sigma A/(\sigma A-sf)$。由于 $X$ 与 $n$ 成正比，$Y$ 与 $n^{\sigma/(\sigma-1)}$ 成正比，因此

$$
\frac{U}{U'}=\left(\frac{n}{n'}\right)^{1+s/(\sigma-1)}.
$$

只要 $f>0$，全额返还的福利高于同额合规用工的福利。这个结论依赖返还不消耗资源、合规劳动没有额外社会收益的设定。

## 规划者基准

采用[原文第 I.D 节式 (23)–(27)](https://matthewturner.org/ec2410/readings/Dixit_Stiglitz_AER_1977.pdf#page=6)的社会最优问题，允许统筹固定成本，不要求每家企业依靠销售收入收支平衡。给定品种数与总产量 $Q=nx$，CES 聚合中的幂函数严格凹，平均分配产量最大化 $Y$。保留原始 $B$，许可费作为转移不消耗资源。规划者选择正的 $X,Q,n$ 以最大化

$$
(1-s)\ln X+s\ln Q+\frac{s}{\sigma-1}\ln n,\qquad
X+cQ+(F+B)n=L.
$$

目标严格凹，任一变量趋近零时目标趋向负无穷，线性约束下的内点一阶条件给出唯一最优解。

$$
sX=(1-s)cQ=(1-s)(\sigma-1)(F+B)n,\quad
n^*=\frac{sL}{(\sigma-1+s)(F+B)},\quad
x^*=\frac{(\sigma-1)(F+B)}{c}.
$$

当 $f=B=0$ 时，市场和规划者的单厂产量相同，市场提供的品种更少。原文第 I.C 节还讨论了受收支平衡约束的最优问题，此处仅报告第 I.D 节的配置。

## 单独核验

`verify` 读取市场候选值，逐项检查 20 条方程及 4 条额外恒等式。后四条对应劳动出清、家庭预算、行业支出与单品需求。`verify_planner` 检查实物可行性、聚合、福利和两条一阶条件。两者都不调用求解器。

```python
import json
from pathlib import Path
from econspec import varieties

spec = json.loads(Path("examples/varieties.json").read_text(encoding="utf-8"))
model = varieties.parse(spec)
result = varieties.solve(model)
market = result["candidate"]
assert varieties.verify(model, market)["valid"]
assert varieties.verify_planner(model, result["planner"])["valid"]
invalid = varieties.verify(model, {**market, "rebate": 0})
assert not invalid["valid"]
print(invalid["residuals"]["government"])
```

规模、价格和收入先按有理数求解，聚合与福利用 60 位十进制精度计算，再把结果转为浮点数。普通等式残差为两侧之差除以两侧绝对值的较大者，两侧全零时记零。聚合、价格指数、单品需求和效用用对数等式，$W$ 直接与 $\ln U$ 比较。最大绝对残差不超过 $10^{-10}$ 才通过核验。弹性过于接近 1 或数值尺度无法可靠表示时会报告 `numeric_range`。这些检查仅支持上述模型内的数值判断。
