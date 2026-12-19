# 现收现付养老金，哪一代受益？

[两期代际交叠算例](../examples/generations.json)从相同的初始资本出发，比较两种永久制度。基准下没有养老金。改革从第 0 期起按工资的 25% 缴费，收入当期全部交给退休者。第 0 期已经退休的人消费从 10 增至 12.5。第 0 期开始工作的年轻人退休时也会多消费一些，但他们年轻时少消费带来的效用损失更大。

| 人群 | 效用变化 | 消费等价变化 |
|---|---:|---:|
| 第 0 期初已经退休 | +0.223144 | +25.0000% |
| 第 0 期出生 | −0.088247 | −4.3164% |
| 第 1 期出生 | −0.275410 | −12.8644% |
| 第 7 期出生 | −0.380180 | −17.3115% |
| 两个稳态中的代表性一代 | −0.380391 | −17.3203% |

对完整的一生，消费等价变化是把基准下年轻和退休时的消费按同一比例调整，使这一代达到改革下的效用。初代老人的年轻期已经过去，只比较剩余消费。表中各行不加总为社会福利。

```sh
python3 -m econspec compile examples/generations.json
python3 -m econspec solve examples/generations.json
python3 -m econspec export examples/generations.json > generations-run.json
python3 -m econspec replay generations-run.json
```

## 原文与本算例

Peter A. Diamond（1965），[《National Debt in a Neoclassical Growth Model》](https://assets.aeaweb.org/asset-server/files/9443.pdf)，*American Economic Review* 55(5)，1126–1150。[第 1127 页第 1 节](https://assets.aeaweb.org/asset-server/files/9443.pdf#page=2)设劳动人口按固定比例增长，每人年轻时工作、退休后消费，资本和产出可以互相转换，资本无折旧。[第 1130–1132 页第 5–8 节](https://assets.aeaweb.org/asset-server/files/9443.pdf#page=5)给出竞争性要素价格、两期消费储蓄选择及资本市场出清，特别见[式 (8)–(9)](https://assets.aeaweb.org/asset-server/files/9443.pdf#page=6)及[式 (10)](https://assets.aeaweb.org/asset-server/files/9443.pdf#page=7)。

本模型保留这个竞争框架，用 Cobb–Douglas 技术、对数效用和可调的折旧率，政府不发行债务。现收现付的两期预算可对照 [MIT 14.451 的 OLG 讲义，第 11 页](https://web.mit.edu/14.451/OldFiles/www/OLG_Handout.pdf#page=11)。讲义采用固定金额缴费、完全折旧。这里按当期工资的固定比例缴费，下一期养老金取决于下一期工资。两种税率、初期资产分配及下列参数均为 EconSpec 自设的反事实。数值用于手算和方法核验，未按某国养老金制度或人口数据校准。

## 参数和时间

顶层 `kind` 为 `olg.diamond`，`periods` 是显示的出生队列数，取整数 1 至 80。每个模型期对应一个生命阶段。下表中的率均按模型期计算。其余输入放在 `parameters` 下，支持整数、十进制及 `"1/3"` 一类分数。

| 字段 | 含义 | 范围 | 示例 |
|---|---|---|---:|
| `productivity`，$A$ | 全要素生产率 | 正 | 6 |
| `alpha`，$\alpha$ | 资本产出弹性 | 严格介于 0 与 1 | 1/3 |
| `beta`，$\beta$ | 退休消费的对数效用权重 | 正 | 1 |
| `depreciation`，$\delta$ | 资本折旧率 | 0 到 1，含端点 | 1/2 |
| `population_growth`，$n$ | 相邻两代的人口增长率 | 大于 −1 | 1/4 |
| `initial_capital`，$k_0$ | 第 0 期每名劳动者对应的资本 | 正 | 8 |
| `baseline_tax` | 基准工资缴费率 | $[0,1)$，省略时为 0 | 0 |
| `payroll_tax` | 政策工资缴费率 | $[0,1)$ | 1/4 |

两套制度各自从第 0 期起永久实行。初代老人持有相同的既有资产，年轻时的消费视为给定。第 0 期及以后出生的家庭完全预见各自制度的未来价格，个人选择不改变这些价格。

结果中的 `tax_rate` 标识给定的缴费率。能用 JSON 浮点数往返保留原值时输出数字，否则输出精确分数字符串。例如输入 `"0.99999999999999998"` 和 `"0.99999999999999999"`，年轻人实际留下的工资比例分别为 $2\times 10^{-17}$ 和 $10^{-17}$。若都舍入为 1，就会丢失两套制度的区别。用 Python 读取这两种输出时，可用 `Fraction(str(rate))`。

令 $G=1+n$，当期劳动者人数 $L_t=G^t$，退休者人数 $L_t/G$。令 $k_t=K_t/L_t$，并用当期消费品计价。生产、工资、资本租金和储蓄的总回报率为

$$
y_t=A k_t^\alpha,\quad w_t=(1-\alpha)y_t,\quad
r_t=\alpha y_t/k_t,\quad R_t=1-\delta+r_t.
$$

一名劳动者缴纳 $\tau w_t$，一名退休者领取 $b_t=G\tau w_t$，故 $L_t\tau w_t=(L_t/G)b_t$。这里 $r_t$ 只含资本租金，计算储蓄回报时另计未折旧的资本。

## 家庭选择及资本转移

一名第 $t$ 期出生的家庭选择储蓄 $s_t$，最大化 $W_t=\ln c^y_t+\beta\ln c^o_{t+1}$，满足

$$
c^y_t+s_t=(1-\tau)w_t,\qquad
c^o_{t+1}=R_{t+1}s_t+b_{t+1}.
$$

两期消费严格为正时，目标对储蓄严格凹，内点一阶条件为 $c^o_{t+1}=\beta R_{t+1}c^y_t$。储蓄购买下一期全部资本，$K_{t+1}=L_ts_t$，所以 $s_t=Gk_{t+1}$。初代每名老人的既有资产为 $K_0/(L_0/G)=Gk_0$。

同一时期的资源约束同时计算当期的两代人。

$$
c^y_t+\frac{c^o_t}{G}+Gk_{t+1}=y_t+(1-\delta)k_t.
$$

总投资 `gross_investment` 为 $Gk_{t+1}-(1-\delta)k_t$，净投资 `net_investment` 为 $Gk_{t+1}-k_t$，都按第 $t$ 期劳动人数折算。资本可转为消费，因此允许总投资为负。例如政策初期，未折旧资本为 4，年轻人只买入约 2.545921，剩余资本可供消费。

令 $B=(1-\alpha)A$、$D=\alpha A$、$q=1-\delta$。将退休预算和一阶条件代入储蓄出清式，得到关于 $x=k_{t+1}$ 的一元方程

$$
x\left[1+\beta+\frac{\tau B}{D+qx^{1-\alpha}}\right]
=\frac{\beta(1-\tau)w_t}{G}=H_t .
$$

左侧在零处为零，导数为 $1+\beta+\tau B(D+\alpha qx^{1-\alpha})/(D+qx^{1-\alpha})^2>0$，并随 $x$ 趋于无穷。因此存在唯一正解，位于 $[H_t/(1+\beta+\tau B/D),H_t/(1+\beta)]$。正储蓄保证退休消费为正，一阶条件保证年轻消费为正。当 $\tau=0$ 或 $\delta=1$ 时可直接求解，其他情形用带区间保护的牛顿法。

## 稳态与有限窗口

令 $z=k^{1-\alpha}$。正稳态满足

$$
z\left[1+\beta+\frac{\tau B}{D+qz}\right]=\frac{\beta(1-\tau)B}{G}.
$$

左侧从零严格增加到无穷。展开得到二次方程，$q=0$ 时退化为一次方程。程序单独求其正根。资本转移函数随当期资本严格递增。比较当期的 $k_t^{1-\alpha}$ 和上式的解，低于稳态时资本上升且不会超过稳态，高于稳态时资本下降且不会跌破稳态。于是从任一正初始资本出发，路径单调收敛。

`baseline.path[t]` 与 `policy.path[t]` 分别记录当期状态。`old_consumption` 是当期老人的消费，`retirement_consumption` 是当期年轻人下一期的消费。最后一个可见队列也会用真实的下一期资本计算工资、回报与养老金。延长 `periods` 会显示更多代，已有各代的结果保持不变。`steady` 只报告按劳动人数或按个人计量的稳态值，人口总量仍可改变。

## 手算及不同队列的得失

初始 $k_0=8$，得到 $y_0=12$、$w_0=8$、$R_0=1$。每名老人原有 $Gk_0=10$ 单位资产。政策下每名年轻人缴 2，每名老人领 $1.25\times2=2.5$。当期年轻人储蓄由 4 降至约 2.545921，年轻消费由 4 降至约 3.454079。该代下一期退休消费从约 5.684031 升至 6.026418。

政策稳态取 $k=1$，则 $w=4$、$R=2.5$、$b=1.25$，储蓄为 $Gk=1.25$。年轻消费为 $4-1-1.25=1.75$，退休消费为 $2.5\times1.25+1.25=4.375$，恰好满足一阶条件。基准稳态 $k=1.6^{3/2}$，两期消费的乘积为 11.2。此处 $\beta=1$，长期消费等价变化为 $\sqrt{1.75\times4.375/11.2}-1$。

`comparison.cohorts[t]` 和 `comparison.steady` 均以政策减基准，`delta_W` 为效用差，`consumption_equivalent` 为 $\exp(\Delta W/(1+\beta))-1$。`comparison.initial_old` 的年轻期消费已固定，故只报告退休消费差、$\beta\ln(c^o_{0,\mathrm{政策}}/c^o_{0,\mathrm{基准}})$ 及退休消费变动比例。

只改资本弹性就能改变受益人群。将 $\alpha$ 设为 $1/5$ 后，第 0 代消费等价变化为 +4.9017%，第 1 代为 −0.4691%，长期为 −2.2119%。进一步取 $\alpha=1/6$ 时，长期变为 +2.2813%。只看稳态会遗漏过渡期的代际差异。

```python
import json
from pathlib import Path
from econspec import olg

spec = json.loads(Path("examples/generations.json").read_text(encoding="utf-8"))
for alpha in ("1/3", "1/5", "1/6"):
    spec["parameters"]["alpha"] = alpha
    model = olg.parse(spec)
    candidate = olg.solve(model)["candidate"]
    assert olg.verify(model, candidate)["valid"]
    comparison = candidate["comparison"]
    groups = [comparison["initial_old"], *comparison["cohorts"][:2], comparison["steady"]]
    print(alpha, [round(100 * row["consumption_equivalent"], 4) for row in groups])
```

## 怎样核验

`verify_olg` 接收 `model` 与完整 `candidate`。核验器直接检查两套制度的初始条件、日期衔接、人口、竞争定价、政府收支、个人预算、储蓄最优性、资源出清以及全部福利比较。它不调用资本转移求根器和稳态求解器。`checks.residuals` 按制度、日期和条件列出误差。

核验器要求所报缴费率在 $[0,1)$ 内且与输入精确相等，并单独核对 $1-\tau$。缴费接近工资总额时，`net_budget` 用本期资本重算净收入 $(1-\tau)w(k)$，直接与年轻消费加储蓄比较，避免从已舍入的工资中扣除缴费。

当储蓄远小于养老金时，仅按退休消费的大小衡量一阶条件误差，可能漏掉储蓄的显著偏差。`saving_euler` 用本期资本 $k$ 和下期资本 $x$ 重算工资、回报和养老金，检查

$$
E=\frac{R(x)Gx+b(x)-\beta R(x)((1-\tau)w(k)-Gx)}
{R(x)Gx(1+\beta)}.
$$

记资本转移方程左侧为 $F(x)$。则 $E=(F(x)-H_t)/(x(1+\beta))$。由于 $F'(x)\ge 1+\beta$，给定所报的 $k$，在精确运算下对应的真实下期资本 $x^*$ 满足 $|x-x^*|/x\le |E|$。例如 $A=\beta=k_0=1$、$\alpha=10^{-17}$、$\delta=n=0$、$\tau=1/2$ 时，把首期储蓄和下期资本同时提高 1%，常规预算与一阶条件的相对误差仍小于 $10^{-10}$，而 $E$ 约为 0.0197。

当 $\alpha$ 接近 1，单看 $k_{t+1}-k_t$ 容易误判稳态。把稳态方程左侧减去右侧记为 $T(z)$，则 $T'(z)\ge 1+\beta$。核验器只用所报资本重建价格和稳态消费，计算

$$
\frac{c^o-\beta R c^y}{RGk(1+\beta)(1-\alpha)}
=\frac{T(z)}{z(1+\beta)(1-\alpha)}.
$$

这一项单独检查稳态误差，避免近线性生产掩盖明显错误的资本水平。[测试](../tests/test_olg.py)中，$\alpha=1-10^{-17}$ 时，把真实稳态资本 1 替换成 2，普通误差仍约为 $10^{-16}$，本项误差约为 0.693。

### 两种制度的效用几乎相等时

退休消费权重 $\beta$ 很大时，直接相减两个已舍入的效用水平，可能看不出改革使谁受益。核验器对初代老人从给定的 $k_0$ 重算工资和资产收入。两套制度的初始资产相同，故退休消费差为 $\Delta c^o_0=G(\tau_1-\tau_0)w(k_0)$，效用差为 $\beta\ln(1+\Delta c^o_0/c^o_{0,\mathrm{基准}})$。例如 $A=k_0=1$、$\alpha=1/3$、$\delta=n=0$、$\beta=10^{17}$ 时，缴费率从 $0.5$ 升到 $0.5000000000000001$，初代退休消费只增加 $4\times10^{-17}$ 的比例，效用差却约为 $+4$。把它改为 $-4$ 会被拒绝。

对每个完整队列，用申报的下期资本 $x$ 从退休预算和一阶条件恢复年轻消费与储蓄之比

$$
\rho_t=\frac{c^y_t}{s_t}=\frac{1+b(x)/(R(x)Gx)}{\beta}.
$$

从同一个给定的 $k_0$ 出发，按预算取 $\hat s_t=(1-\tau)w(\hat k_t)/(1+\rho_t)$、$\hat k_{t+1}=\hat s_t/G$。稳态用 $\hat k^{1-\alpha}=(1-\tau)B/[G(1+\rho)]$。由此重建 $\hat c^y_t=\rho_t\hat s_t$ 和 $\hat c^o_{t+1}=R(\hat k_{t+1})\hat s_t+b(\hat k_{t+1})$，再按两期对数效用核对各自水平和制度差。每个 $\rho_t$ 都取自该期候选值，全程不迭代求根。

效用差和完整队列的 $(1+\beta)\ln(1+\mathrm{CE})$ 用同一个效用差尺度核验，初代老人对应 $\beta\ln(1+\mathrm{CE})$。分母取计算值、申报值的绝对值和 1 中的最大值。同一税率要求所有政策差值恰为零。不同税率下，绝对值接近 $10^{-10}$ 或更小的效用差仍可能无法区分正负。核验范围是初代老人、所列的全部出生队列和稳态，不涵盖未列出的其他过渡期队列。

数值求解先在 64 位十进制有效数字下进行，内生量再输出为浮点数。一般等式按两侧绝对值较大者缩放，投资和差值另考虑被减项的量级。最大归一化残差不超过 $10^{-10}$ 才通过。如果消费等价舍入为 $-1$，或极小的储蓄使浮点资本的舍入误差在一阶条件中被放大到超过容差，程序会报告 `numeric_range`。此时只能判断当前精度不足以核验该结果。
