# 预告创新算力补贴，家庭会提前改变投资吗？

在[知识积累算例](../examples/knowledge_growth.json)中，政府在第 0 期宣布，未来第 3 至 6 期将补贴 25% 的创新算力支出。家庭在第 0 期就会减少投资，消费从 0.25295 升到 0.25424。第 3 期开始补贴，企业扩大研发。第 7 期补贴结束时，经济中的知识存量为 1.24436，高于无补贴的 1.12567。此后两者都按每期约 1.705% 增长，知识水平的差距保留下来。

这个例子中，临时政策能改变长期水平，永久政策还能改变长期增长率。两种效应都来自家庭对未来专利租金、转售价和消费的权衡。

`growth.knowledge_compute` 是 EconSpec 自拟的离散时间模型，参数均为教学假设。[原论文的附录增长复算](growth.md)保留人口增长和数据留存条件。这里改用知识外部性推动人均增长。[静态创新补贴](policy.md)中的数据交易、隐私损失和产品线进入没有引入本模型。比较结果限于此处的技术、产权和税收安排。

## 运行和读数

在项目根目录运行以下命令。记录包含输入、按时期标注的原始方程、各情景路径和核验结果。

```sh
python3 -m econspec validate examples/knowledge_growth.json
python3 -m econspec compile examples/knowledge_growth.json
python3 -m econspec solve examples/knowledge_growth.json
python3 -m econspec export examples/knowledge_growth.json > growth-record.json
python3 -m econspec replay growth-record.json
```

所有安排在第 0 期决策前公布，承诺完全可信。`delay` 表示从公布到生效相隔的期数。`duration` 是补贴持续期数。下表的长期增长率为每期净增长率，等价消费变化以无补贴为比较对象。

| 结果 | 算例中的补贴期 | 首期消费 | 第 7 期知识 | 长期增长率 | 终身福利 | 等价消费变化 |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| `baseline` | 从不补贴 | 0.25295 | 1.12567 | 1.705% | −45.4737 | 0 |
| `candidate` | 预告后第 3 至 6 期 | 0.25424 | 1.24436 | 1.705% | −41.9648 | +5.240% |
| `temporary` | 第 0 至 3 期 | 0.22657 | 1.25042 | 1.705% | −41.0476 | +6.701% |
| `announced` | 第 3 期起永久执行 | 0.25532 | 1.22704 | 4.154% | −33.5447 | +20.376% |
| `permanent` | 第 0 期起永久执行 | 0.22846 | 1.32961 | 4.154% | −30.9118 | +26.044% |
| `corrective` | 第 0 期起永久补贴 55% | 0.16583 | 2.00107 | 10.417% | −21.1847 | +52.591% |

`candidate` 使用输入指定的时序。对照情景保留相同的初始知识、技术和偏好。每条路径的 `path[t]` 记录当期决策，`tail` 描述政策不再变化后的平衡增长路径。`W` 包含未来所有时期的效用。效用以消费 1 为零点，因此负值本身没有损失含义。

`comparison.vs_baseline` 给出候选减无补贴的差值。`comparison.vs_corrective` 改用内部化外部性的政策作对照，`temporary_vs_baseline` 等比较项则各自与无补贴比较。`delta_growth` 的单位是增长率差，例如永久补贴的差值约 0.02448，即提高 2.448 个百分点。`equivalent_gain` 为等价消费之比减一。候选的 0.05240 表示将无补贴路径中每一期的消费同时提高约 5.24%，可以获得与候选相同的终身效用。

## 可调参数

数值可用十进制或 `"1/4"` 一类分数字符串。`source` 可标注取值依据。下表各项位于 `parameters`。

| 字段 | 记号和范围 | 含义 |
| --- | --- | --- |
| `beta` | $0<\beta<1$ | 家庭每期贴现因子 |
| `sigma` | $\sigma>0$ | 相对风险厌恶系数，跨期替代弹性为 $1/\sigma$ |
| `alpha` | $0<\alpha<1$ | 专利在个体生产函数中的份额 |
| `productivity` | $A>0$ | 对称均衡下每单位知识对应的产出 |
| `innovation_efficiency` | $\xi>0$ | 每单位研发算力产生的下一期新专利 |
| `depreciation` | $0\le\delta\le1$ | 每期专利折旧比例 |
| `initial_knowledge` | $K_0>0$ | 初始人均知识存量 |

`policy.rate` 是补贴率 $0\le\tau<1$。`delay` 为非负整数，`duration` 为正整数。`timing` 省略时采用 `announced_temporary`，在第 `delay` 期起连续补贴 `duration` 期。也可选 `temporary`、`permanent` 或 `announced`，含义与表中同名对照相同。所有安排都从第 0 期开始求解，未设突发或未预料的政策变化。

顶层 `periods` 是展示期数，允许 2 到 80。日期从 0 开始，必须包含各情景最后一次政策切换。默认时序要求 `periods > delay + duration`，其余时序要求 `periods > max(delay, duration)`。延长展示窗口不会改变此前的决策或终身福利。

## 一期之内谁付钱、谁获得回报

家庭总量和劳动供给都归一为 1。大量相同的微小家庭各自持有专利。单个家庭在改变持仓时，将市场价格、平均知识和政府定额税视为给定。政府按全体家庭均衡形成的研发投资核定税额。若家庭能用自己的选择改变当期税单，下面的跨期条件也会改变。

**第一步，生产和出租。** 期初知识为 $K_t$。竞争性生产企业租用专利 $k_t$，雇用劳动 $L_t$。当期专利服务由租用方独占，平均知识 $\bar K_t$ 又能免费提高所有企业的劳动效率。企业取 $\bar K_t$ 为给定，生产函数为

$$
Y_t=A k_t^\alpha(\bar K_t L_t)^{1-\alpha}.
$$

在对称均衡中，$k_t=\bar K_t=K_t$，$L_t=1$，所以 $Y_t=A K_t$。专利租金 $r_t=\alpha A$，工资 $w_t=(1-\alpha)Y_t$，企业付完两者后经济利润为零。平均知识随专利存量一起增长，社会边际产出为 $A$。私人租金未包含的 $(1-\alpha)A$ 正是知识外部性。

**第二步，研发和发放补贴。** 一单位最终品可以转换为一单位算力，故算力毛价为 1。研发企业购买 $I_t$ 单位创新算力，得到 $Z_t=\xi I_t$ 单位新专利。新专利从下一期起赚取租金。政府向研发部门补贴 $\tau_t I_t$，同期向家庭征收定额税 $T_t=\tau_t I_t$，无债务和额外征收成本。

令 $q_t=1-\tau_t$，以 $p_t$ 表示本期租金支付完之后，一单位下期可用专利的交易价。研发企业最大化 $(p_t\xi-q_t)I_t$。自由进入和非负投资要求

$$
I_t\ge0,\qquad q_t-\xi p_t\ge0,\qquad I_t(q_t-\xi p_t)=0.
$$

企业投资时，专利价格等于重置成本 $q_t/\xi$。停止投资时，存续专利仍可转手，价格允许低于重置成本。规模报酬不变时，单个企业的研发规模可以不唯一，家庭储蓄和资产市场出清共同决定总投资。

**第三步，消费和购买下期专利。** 记 $\omega=1-\delta$。家庭收到工资与专利租金，还可出售仍然有效的专利。用小写 $k$ 表示个体持仓，预算为

$$
C_t+T_t+p_t k_{t+1}=w_t+(r_t+\omega p_t)k_t,\qquad k_{t+1}\ge0.
$$

家庭可以转售存量专利，研发部门没有把旧专利还原成最终品的技术。总量约束为

$$
K_{t+1}=\omega K_t+\xi I_t,\qquad C_t+I_t=A K_t.
$$

因此 `compute_payment` 为企业净付 $q_t I_t$，加上 `subsidy` 正好等于全部算力支出 $I_t$。政府补贴与家庭税收在总资源中抵消，福利只通过实际消费受到影响。

## 家庭怎样选择储蓄

家庭选择整个非负持仓与正消费序列，最大化 $\sum_{t=0}^{\infty}\beta^t u(C_t)$，其中

$$
u(C)=\begin{cases}
(C^{1-\sigma}-1)/(1-\sigma), & \sigma\ne 1,\\
\log C,&\sigma=1.
\end{cases}
$$

正持仓路径上，少消费一单位换得的未来租金和转售收入必须满足

$$
p_t C_t^{-\sigma}
 =\beta(r_{t+1}+\omega p_{t+1})C_{t+1}^{-\sigma}.
$$

家庭的总资产回报倍数 `gross_return` 为 $(r_{t+1}+\omega p_{t+1})/p_t$，同时包含下一期租金与资本利得。即使当前税收和补贴都是 0，未来的专利价格仍会改变今天储蓄的回报。算例中第 2 期购入专利的总回报倍数为 0.8475，第 6 期则为 1.43667，分别对应补贴即将生效和即将退出。

横截条件为
$\lim_{t\to\infty}\beta^t C_t^{-\sigma}p_t K_{t+1}=0$。
预算集为线性约束，效用严格凹。把任意可行替代消费的效用增量以上述路径的边际效用作上界，用预算差代入并按欧拉方程逐期抵消，剩余上界不超过末期贴现边际效用乘以原路径期末资产价值。非负持仓和横截条件使这个上界趋于 0，给出价格接受家庭最优性的充分条件。

## 从长期条件倒推公布当期

设 $M=\omega+\xi A$。当前实现对政策最后一次变化后的路径施加平衡增长条件。在这一类路径中，常数税率 $\tau$ 下的消费与知识总增长倍数相同，记为 $g$。投资为正时，由欧拉方程和重置价格得到

$$
g_a=\left[\beta\left(\omega+\frac{\alpha A\xi}{1-\tau}\right)\right]^{1/\sigma}.
$$

当 $g_a>\omega$，采用 $g=g_a$、$p=(1-\tau)/\xi$。当 $g_a\le\omega$，投资为零，增长倍数 $g=\omega$，存续专利价格由欧拉方程确定为
$p=\beta\alpha A/(\omega^\sigma-\beta\omega)$。
此时分母严格为正，且 $p\le(1-\tau)/\xi$。两种情形共同给出

$$
I_t/K_t=(g-\omega)/\xi,\qquad x_t=C_t/K_t=(M-g)/\xi.
$$

必须满足 $0<g<M$ 才有正消费。`long_run_growth` 报告 $g-1$，`tail.growth_factor` 报告 $g$。

对每个更早的日期，给定下期的 $x_{t+1},p_{t+1}$，先按重置成本 $\hat p=q_t/\xi$ 形成消费增长倍数
$h=[\beta(\alpha A+\omega p_{t+1})/\hat p]^{1/\sigma}$。
资源约束和欧拉方程共同给出

$$
x_t=\frac{M x_{t+1}}{h+\xi x_{t+1}},\qquad
I_t/K_t=\frac{Ah-\omega x_{t+1}}{h+\xi x_{t+1}}.
$$

若 $Ah>\omega x_{t+1}$，上述正投资解成立，分支为 `active`。否则采用 `idle` 分支，$I_t=0$、$x_t=A$，且

$$
p_t=\beta(\alpha A+\omega p_{t+1})
       \left(\frac{A}{\omega x_{t+1}}\right)^\sigma\le\hat p.
$$

当 $\omega=0$ 时必然走正投资分支。两种情形在分界点的消费和价格一致。给定平衡增长尾部后，每一步倒推都唯一决定当期消费比与价格。最后从 $K_0$ 正向恢复水平量。这里的唯一性以给定的尾部条件为前提。

要观察暂停研发，可把示例中 `productivity`、`alpha`、`beta`、`depreciation`、`sigma` 分别改为 0.15、0.20、0.95、0.05、1.5。第 0 至 2 期的研发投资会降为 0，专利价格依次约为 0.9697、0.9633、0.9568。第 3 期补贴生效后，研发恢复。

## 无穷期福利与校正政策

用 $T$ 表示常政策尾部的首期，$d=\beta g^{1-\sigma}$。需要 $d<1$，这同时保证福利求和收敛与横截条件成立。若 $\sigma=1$，$d=\beta$，福利尾部含线性时间趋势乘几何贴现项。令 $V_T$ 表示从 $T$ 期起按该期计的效用总和，

$$
V_T=
\begin{cases}
\displaystyle\frac{C_T^{1-\sigma}/(1-d)-1/(1-\beta)}{1-\sigma}, & \sigma\ne1,\\
\displaystyle\frac{\log C_T}{1-\beta}+\frac{\beta\log g}{(1-\beta)^2}, & \sigma=1.
\end{cases}
$$

核验时还从给定参数直接检查这两条严格条件。令 $R=\omega+\alpha A\xi/(1-\tau)$，则正消费要求 $\beta R<M^\sigma$。正投资分支的收敛条件等价于 $\beta R^{1-\sigma}<1$，零投资分支因 $\beta R\le\omega^\sigma<R^\sigma$ 也满足这个不等式。这样即使传入一个与临界补贴率极近、残差很小的其他政策的解，仍能识别给定参数本身的不可行性。

具体做法是将 $\beta R$ 分别与 $M^\sigma$、$R^\sigma$、$\omega^\sigma$ 比较，确定消费、福利和投资分支。若 $\sigma=a/b$ 约分后的分子和分母均不超过 64，程序直接比较有理数 $(\beta R)^b$ 和各底数的 $a$ 次方，能识别严格相等的边界。其余情况使用高精度对数近似，太接近边界时报告数值范围错误。底数为 0 或 1 时直接比较。

按 $V_t=u(C_t)+\beta V_{t+1}$ 回推，`continuation` 为 $V_t$，`W` 为 $V_0$。`equivalent_consumption` 是使 $u(\bar C)/(1-\beta)=W$ 的恒定消费。

社会规划者考虑知识外部性，在同一资源约束下最大化家庭效用。内点时社会回报倍数为 $M$。永久补贴 $\tau^*=1-\alpha$ 使私人回报倍数等于 $M$。若投资为零，将该政策下的专利价格除以 $\alpha$，也恰好得到规划者的边际影子价格，且不高于 $1/\xi$。因此两种分支都满足规划者的最优条件。资源集为线性约束，目标严格凹，加上相同的横截条件即可支持全局最优。`corrective` 给出该政策实现的可行路径，前提是它具备正消费和有限福利。这个税率依赖线性创新技术、知识外部性和定额融资，不能直接移用到其他模型。

## 为什么还要核对临界值附近的差额

取 $\alpha=\beta=1/2$，$\sigma=A=\xi=\delta=K_0=1$。两个永久补贴率 0.74999999999 和 0.749999999999 都让经济几乎把全部产出投入创新。两者增长倍数只相差约 $3.6\times10^{-11}$，首期消费却相差约十倍。若仅按增长倍数的相对误差核验，错误路径很容易通过。

正投资尾部用参数直接计算 $\ell=\log(\beta R)/\sigma$。除常规欧拉方程，还核对下列小量各自的相对误差。

$$
\frac{C}{K}=\frac{M}{\xi}(1-e^{\ell-\log M}),\qquad
\frac{I}{K}=\frac{e^\ell}{\xi}(1-\omega e^{-\ell}),\qquad
1-d=1-e^{\ell-\log R}.
$$

这里 $d=g/R$ 来自 $g^\sigma=\beta R$。程序用未舍入到双精度的增长率和贴现余量重新计算终身福利。停投尾部则检查 $(\omega^\sigma-\beta\omega)p=\beta\alpha A$。这样即使家庭非常耐心，未来转售价很高，也能检出远高于租金现值的专利价格。

政策切换前的微小投资也需要单独核验。按照候选路径申报的分支，令

$$
\lambda_t=(r+\omega p_t)(K_t/C_t)^\sigma,\qquad
z_t=(\beta\lambda_{t+1}/\hat p_t)^{1/\sigma},\qquad \hat p_t=q_t/\xi.
$$

从尾部的高精度价格和消费比得到 $\lambda_T$。若申报正投资，欧拉方程给出 $z_t=K_{t+1}/C_t$。据此逐项核对

$$
I_t(\xi+z_t)=K_t(Az_t-\omega)>0,\qquad
C_t(\xi+z_t)=K_t M,\qquad
\lambda_t=(r+\omega\hat p_t)\left(\frac{\xi+z_t}{M}\right)^\sigma.
$$

若申报停投，则要求 $Az_t\le\omega$、$p_t(\omega/A)^\sigma=\beta\lambda_{t+1}$，并代入 $\lambda_t=r/A^\sigma+\beta\omega^{1-\sigma}\lambda_{t+1}$。这些等式只检验申报的分支，不搜索替代分支。它们避免把下期消费或价格的显示误差放大到本期投资额中。

当 $\beta$ 接近 1、消费接近 1 时，每期很小的消费误差也可能改变终身福利。例如 $\beta=1-10^{-11}$、对数效用和恒定消费下，每期消费从 1 增加到 $1+10^{-11}$，终身福利会增加约 1。核验器从输入的 $K_0$ 出发，用已核查的消费比和知识增长倍数重新计算福利所需的消费序列。正投资过渡期的两个比率分别为 $M/(\xi+z_t)$ 和 $Mz_t/(\xi+z_t)$，停投时分别为 $A$ 和 $\omega$。这样可以核验无限期总效用，即便某期消费在公开结果中恰好被舍入为 1。

## 核对外部路径和失败原因

`verify_knowledge_growth` 从输入与候选路径重新检查企业投入、投资互补条件、家庭预算、资产市场、算力实物资源、政府收支、跨期欧拉方程、平衡增长尾部和终身福利。它不调用倒推求解器。可从 Python 或 MCP 提交候选。

```python
import json
from pathlib import Path
from econspec import call_tool

model = json.loads(Path("examples/knowledge_growth.json").read_text(encoding="utf-8"))
result = call_tool("solve_equilibrium", {"model": model})
audit = call_tool("verify_knowledge_growth", {"model": model, "candidate": result["candidate"]})
print(audit["valid"], audit["residual"], audit["near_switch_periods"])
print(result["comparison"]["vs_baseline"])
```

- `checks.near_switch_periods` 列出投资量和重置成本价差同时接近零的时期。此处的分支标签对小扰动敏感。
- `nonpositive_consumption` 表示永久政策对应的平衡增长率会用尽或超出可用产出。`divergent_welfare` 表示无法形成有限福利尾部。主路径遇到这些情况会报告错误。
- 若只有对照不可解，主路径仍返回 `status=verified`。此时 `comparison_status=partial`，相应对照、检查和比较项为 `null`，从 `reference_errors` 和 `comparison_errors` 读取原因。例如把补贴率调到 0.85，默认限期政策仍可解，永久补贴与预告后永久补贴都无法维持正消费。
- 参数按有理数读取，约分后分子和分母各限 40 位十进制数字。计算使用 110 位 Decimal，公开路径转成双精度数后再核验。量、金额和长期净增长率按相对误差检查，接近零的效用允许绝对误差，容差为 $10^{-9}$。
- 临近上限的价格比例、投资份额、增长倍数和贴现比可能因显示舍入失去有效数字。仅当字段等于高精度结果转换为双精度后的标准显示值时，允许该字段的差额存在相应的显示误差。直接报告的消费、投资和终身福利仍要独立通过检查。
- 若正消费、正投资或贴现余量无法可靠分辨，或公开路径无法用双精度正常数及零表示，返回 `numeric_range`。例如正投资尾部的 $1-g/M$、$1-\omega/g$、$1-d$ 若小至 $10^{-75}$，程序会拒绝继续。临近 1 的贴现比在显示时可能更早就被舍入为 1，因此不保证所有数学可行路径都能返回数值解。`welfare_gain` 在福利差绝对值不超过 `sign_tolerance` 时为 `null`。

[测试](../tests/test_knowledge_growth.py)还用正投资路径的全部资源现值从头推算首期消费，以 1,500 期直接求和核对福利，并检查两期可行投资扰动能否提高规划者福利。另见[独立核算](growth-audit.md)。这些检验用于发现推导和数值实现中的错误，结论仍以给定的制度假设为限。
