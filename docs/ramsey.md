# 生产率还没提高，家庭为什么已经减少储蓄？

[示例](../examples/ramsey.json)有 12 期。家庭在第 0 期就知道生产率将在第 4 至 7 期从 1 升到 1.1，随后恢复到 1。基准情景的生产率始终为 1。两条路径的初始资本和第 0 期产出相同。知道将来的收入会增加后，家庭把首期消费从 1.166556 提高到 1.191032，储蓄率从 19.12% 降到 17.42%。等到生产率提高，储蓄率反而高于基准。

| 期数 | 基准消费 | 冲击情景消费 | 基准储蓄率 | 冲击情景储蓄率 |
| ---: | ---: | ---: | ---: | ---: |
| 0 | 1.166556 | 1.191032 | 19.12% | 17.42% |
| 4 | 1.251096 | 1.292858 | 13.53% | 17.68% |
| 7 | 1.328165 | 1.398933 | 5.81% | 11.34% |
| 11 | 1.513138 | 1.570020 | −22.00% | −24.46% |

两条路径分别求解。上表的时序假设是**完全预见**。要研究意外消息，需要另行指定消息到达前沿用的资本路径。

## 复算和更改冲击时间

```sh
python3 -m econspec validate examples/ramsey.json
python3 -m econspec compile examples/ramsey.json
python3 -m econspec solve examples/ramsey.json
python3 -m econspec export examples/ramsey.json > ramsey-run.json
python3 -m econspec replay ramsey-run.json
```

把生产率提高的时间前移或后移，保持增幅、持续期、初始资本、基准路径和终端偏好不变。

```python
import json
from pathlib import Path
from econspec import call_tool

model = json.loads(Path("examples/ramsey.json").read_text())
for start in (0, 4, 8):
    path = [1.1 if start <= t < start + 4 else 1 for t in range(12)]
    scenario = {**model, "productivity": path}
    result = call_tool("solve_equilibrium", {"model": scenario})
    check = call_tool("verify_ramsey", {"model": scenario, "candidate": result["candidate"]})
    print(start, check["valid"], result["comparison"]["delta_W"])
```

三次的折现效用增量分别约为 0.363288、0.265592 和 0.169797。这个例子里的四期生产率提高越早出现，福利增量越大。`delta_W` 以效用为单位。`comparison` 下的差值均按冲击情景减基准计算。`first_change` 记录生产率首次有别的期数。两条生产率路径相同则为 `null`。

## 参数和来源

这是离散时间的 Ramsey–Cass–Koopmans 最优增长模型。内生储蓄和规划问题的背景可参阅 [QuantEcon 的 Cass–Koopmans 讲义](https://python.quantecon.org/cass_koopmans_1.html)。EconSpec 采用单一消费品、固定单位劳动和常相对风险厌恶效用，另设有限期终端偏好、两条生产率路径与教学参数。结果仅说明这些假设下的选择。

`kind` 为 `growth.ramsey`。`productivity` 和 `baseline_productivity` 分别列出两个情景每期的生产率**水平**，长度相同，范围为 1 至 512 期，每个值在 $[10^{-6},10^6]$。下表六个参数放在 `parameters`，均须显式填写。数值可以写成小数或 `"1/3"` 这样的分数。

| 输入 | 含义 | 实现接受的范围 |
| --- | --- | --- |
| `alpha` | 资本产出弹性 $\alpha$ | $[0.01,0.99]$ |
| `beta` | 单期效用折现因子 $\beta$ | $(0,1)$ |
| `delta` | 每期折旧率 $\delta$ | $[0,1]$ |
| `sigma` | 效用曲率 $\sigma$，跨期替代弹性为 $1/\sigma$ | $[0.1,10]$ |
| `initial_capital` | 期初资本 $k_0$ | $[10^{-6},10^6]$ |
| `bequest_weight` | 终端资本效用权重 $b$ | $[0,10^6]$ |

若 $\beta$ 或 $\delta$ 非常接近 1，建议在 JSON 中用字符串写出原数值。例如写成 `"0.99999999999999994"`，与 1 的差为 $6\times10^{-17}$。若调用方先把它转换为双精度数，程序无法推断最初写下的数字。模型用有理数保留这两个参数，直接计算 $1-\beta$ 和 $1-\delta$。通常仍按数字导出，若双精度显示会改写原值，则在导出和编译记录中写成等值分数字符串。

## 消费和储蓄怎样决定

每个情景中，家庭给定 $k_0$，在第 0 期选择整个消费和资本序列，最大化

$$
W = \sum_{t=0}^{T-1}\beta^t u(c_t)+\beta^T b\,u(k_T),
\qquad
u(z)=
\begin{cases}
\ln z & \sigma=1,\\
(z^{1-\sigma}-1)/(1-\sigma)& \sigma\ne 1.
\end{cases}
$$

若 $b=0$，直接略去终端项。企业的技术是 $A_t k_t^\alpha L_t^{1-\alpha}$，劳动供给固定为 1。当前消费品价格归一为 1。令 $r_t$ 为资本租金率，$R_t$ 为一单位资本连同未折旧部分的总回报。

$$
y_t=A_t k_t^\alpha,\quad
w_t=(1-\alpha)y_t,\quad
r_t=\alpha y_t/k_t,\quad
R_t=1-\delta+r_t .
$$

家庭拥有全部资本。预算、资本积累与储蓄率满足

$$
c_t+k_{t+1}=w_t+R_t k_t=y_t+(1-\delta)k_t,\qquad
i_t=k_{t+1}-(1-\delta)k_t,\qquad s_t=i_t/y_t .
$$

模型允许把未折旧资本转换为消费品。因此投资 $i_t$ 可以为负，表示消耗了一部分已有资本。消费和用于生产的资本均为正。第 $t$ 期减少一单位消费，可以为下一期增加 $R_{t+1}$ 单位可用资源。由此得到 $0\le t<T-1$ 的欧拉方程

$$
\left(c_{t+1}/c_t\right)^\sigma=\beta R_{t+1}.
$$

`candidate` 与 `baseline` 各自给出 `capital` 的 $T+1$ 项，以及 `consumption`、`output`、`investment`、`saving_rate`、`wage`、`rental`、`gross_return` 各 $T$ 项。`W` 为整条路径的折现效用。单期模型没有相邻两期的欧拉方程。

## 终端偏好与无限期稳态

没有终端效用时，最后一期用尽所有可用资源，$k_T=0$。若 $b>0$，把资本留给下一代也有效用，最后一期在消费与留存之间满足

$$
k_T=(\beta b)^{1/\sigma}c_{T-1}.
$$

示例取 $b=1$，冲击情景的终端资本约 1.538299。改为 $b=0$ 会改变此前的整条路径，折现效用增量也变为约 0.238425。若要跨终端偏好比较福利，应先选定共同的评价标准。

`steady_state` 单独计算一个参照。假设各情景最后一期的生产率 $\bar A$ 此后永久不变，令消费和资本在无限期内保持平稳，则

$$
k^*=\left(\frac{\alpha\bar A}{1/\beta-1+\delta}\right)^{1/(1-\alpha)},
\qquad c^*=\bar A(k^*)^\alpha-\delta k^*.
$$

示例的两个情景最终都恢复到 $\bar A=1$，对应 $k^*\approx4.534827$。有限期求解只使用上述终端偏好。这个稳态值既不约束 $k_T$，也不能代替无限期转型路径或横截条件的检验。稳态超出可靠浮点范围时标记 `available=false`。

设 $m=(1-\beta)/\beta+\delta$。稳态核验从返回的资本量重新计算边际产出 $r=\alpha\bar A(k^*)^{\alpha-1}$，`euler_residual` 取 $\lvert\beta(1-\delta+r)-1\rvert$ 与 $\lvert r-m\rvert/\max(r,m)$ 的较大者。这样即使折现因子和总回报都极接近 1，仍可查出资本量的大幅偏差。例如 $\bar A=1,\alpha=1/2,\delta=0,\beta=0.99999999999999994$ 时，$k^*=[\beta/(2(1-\beta))]^2\approx6.94444\times10^{31}$。此时总回报显示为 1，核验仍保留所需边际产出与 0 的差别。

## 求解与单独核验

求解器用对数表示资本和消费。先代入终端条件，再把所有日期的资源与欧拉方程联立。牛顿步先消去消费变动，只需求解资本对数增量的三对角线性系统。单步所需的空间和算术操作量与期数成正比。更新时检查残差是否下降，最多迭代 80 次，每步至多试 24 个步长。目标对数残差为 $2\times10^{-13}$。

核验器用 72 位十进制运算独立回代。它从资本和生产率重算下一期边际产出，按原始折现因子和资本存续率核对欧拉方程。家庭预算同时使用申报的工资与总回报、按技术重算的可用资源两种口径。资本积累先对公开资本量按精确有理数计算 $k_{t+1}-(1-\delta)k_t$，再和申报的投资核对。

`checks.residuals` 与 `baseline_checks.residuals` 按方程记录跨期最大误差。每项以等式两边绝对值的较大者归一化，商品核算还考虑消费和投资规模，效用尺度至少为 1。投资和储蓄率按投资净额本身的量级核验，因而很小的变卖收入也能被识别。例如 $\delta=0.99999999999999994$、$k_0=524288$、$T=1$、$b=0$ 时，投资为 $-3.145728\times10^{-11}$。若只用当期产出缩放误差，变卖收入很小时，即使错误地写成零也可能通过。残差超过 $10^{-9}$ 的首个日期记在 `first_failure`。复核基准候选时应先将模型的 `productivity` 替换成 `baseline_productivity`。

完全折旧且采用对数效用时，可用动态规划交叉核对。设价值函数对 $\log k_t$ 的斜率为 $v_t$。从 $v_T=b$ 反推

$$
v_t=\alpha(1+\beta v_{t+1}),\qquad s_t=\frac{\beta v_{t+1}}{1+\beta v_{t+1}}.
$$

`solver.analytic_check` 和 `baseline_solver.analytic_check` 分别核对这一闭式策略推出的资本和消费。若取 $b=\alpha/(1-\alpha\beta)$，所有日期都得到 $s_t=\alpha\beta$。

数值输入先按分数检查界限。若折现权重下溢、冲击在浮点转换中消失，或核验与求解不一致，程序会返回错误。`no_convergence` 只表示本次数值搜索未收敛。`comparison.welfare_direction` 在两者效用规模与 1 的最大值乘 $10^{-9}$ 以内标记为 `within_tolerance`，避免根据极小误差判断福利方向。
