# 总福利上升，哪些家庭会受损？

在[两组家庭示例](../examples/households.json)中，创新算力补贴率从 0 提到 25% 后，人口加权福利上升 0.010410。A 组占人口的 40%，承担 85% 的税款。该组人均消费下降，出售的数据增加，福利下降 0.027175。B 组的福利增量按人口加权后超过了 A 组的损失。这组参数是为研究分配效应设计的假设情景。

| 家庭 | 人均消费，补贴前 → 后 | 人均数据，补贴前 → 后 | 人均福利，补贴前 → 后 | 人均福利变化 | 对总福利变化的贡献 |
| --- | ---: | ---: | ---: | ---: | ---: |
| A | 5.055429 → 4.943809 | 1.119256 → 1.140709 | 1.495189 → 1.468014 | −0.027175 | −0.010870 |
| B | 8.305739 → 8.517494 | 2.725018 → 2.648407 | 1.931304 → 1.966771 | +0.035467 | +0.021280 |
| 人口加权 | 7.005615 → 7.088020 | 2.082713 → 2.045328 | 1.756858 → 1.767268 | +0.010410 | +0.010410 |

## 复算和核验

```sh
python3 -m econspec validate examples/households.json
python3 -m econspec compile examples/households.json
python3 -m econspec solve examples/households.json
python3 -m econspec export examples/households.json > households-run.json
python3 -m econspec replay households-run.json
```

`candidate` 包含总量、价格、财政收支和以组名为键的 `households` 人均明细。`baseline` 在相同家庭和技术下将补贴率设为零，保留自己的候选解、求解诊断和 `checks`。`comparison` 给出总量和逐组的 `delta_c`、`delta_d`、`delta_W`，均按政策值减基准值计算。组内还有各项收入、税额、隐私效用变化与 `weighted_delta_W`。人均福利变化大于 $10^{-10}$ 的组列入 `gainers`，小于 $-10^{-10}$ 的组列入 `losers`。这个阈值用于过滤细小变化，不代表求解误差的上界。

可直接把候选解交给 Python 或 MCP 工具 `verify_incidence`。核验基准时要同时把模型的 `rate` 设为零。

```python
from pathlib import Path

from econspec import call_tool, incidence
from econspec.jsonio import decode_json

model = decode_json(Path("examples/households.json").read_bytes())
result = incidence.solve(incidence.parse(model))
for rate, case in [(model["rate"], result), (0, result["baseline"])]:
    if case["converged"]:
        checks = call_tool("verify_incidence", {
            "model": {**model, "rate": rate},
            "candidate": case["candidate"],
        })
        print(checks["valid"], checks["residual"])
```

核验器直接代回家庭、企业、中介、创新进入、劳动与商品市场、财政收支等条件，不重新搜索均衡。每个组的工资、利润、数据收入和税款需分别对账。通常用等式两侧绝对值的最大值归一化残差，两侧均为零时记零，对数和福利的尺度下限为 1。全部残差的最大绝对值不得超过 $10^{-9}$。

## 家庭和预算

`kind` 取 `policy.households`，`base` 沿用[数据与算力模型](replication.md)的技术参数，`rate` 取 $[0,1)$。`households` 接受 1 至 16 组。每个 `id` 须唯一，每个家庭组分别给出以下五项。

| 输入 | 含义 | 范围 |
| --- | --- | --- |
| `population` | 人口份额 $n_i$ | $[10^{-8},1]$ |
| `labor_share` | 劳动禀赋份额 $\ell_i$ | $[0,1]$ |
| `profit_share` | 净利润所有权份额 $o_i$ | $[0,1]$ |
| `tax_share` | 定额税负担份额 $t_i$ | $[0,1]$ |
| `phi` | 人均隐私成本系数 $\phi_i$ | $[10^{-8},10^8]$ |

四列份额各自精确加总为 1。循环小数可填 `"1/3"` 等分数字符串，约分后分子分母各限 18 位。`base.parameters.phi` 仅保留作参考，家庭选择和福利都使用各组的 `phi`。当三种分配份额均等于人口份额，且各组隐私系数相同时，可还原具有该隐私系数的[代表性家庭模型](policy.md)。

消费为计价物，总人口与总劳动均为 1。本文用 $C,D$ 表示程序中的总消费 `c`、总数据 `d`，用 $c_i,d_i$ 表示组内人均值。企业与创新部门保留原模型的技术和定价。创新部门购买算力享受补贴 $\tau$，政府向家庭征收当期定额税 $T=\tau w\chi_c K_2$。企业扣除进入成本后分红 $N\pi$。家庭把工资、利润、税额及数据收购价视为给定，选择数据供给，

$$
\max_{d_i\ge 0,\ c_i>0}\ \ln c_i-\frac{\phi_i d_i^2}{2},
\qquad
c_i=\frac{\ell_i w+o_i N\pi-t_i T}{n_i}+p_d d_i.
$$

只考虑 $p_d>0$ 的内点。此时一阶条件 $p_d/c_i=\phi_i d_i$ 结合严格凹性确定个人最优。税前劳动和利润收入可以低于应缴税款，家庭可通过出售数据补足差额。改变税负分配会影响数据供给、价格和财政支出，因而每次调整都需重新求解。

$$
C=\sum_i n_i c_i,\qquad D=\sum_i n_i d_i,\qquad
W=\sum_i n_i\left(\ln c_i-\frac{\phi_i d_i^2}{2}\right).
$$

`log_c` 记录 $\ln C$，`mean_log_c` 记录 $\sum_i n_i\ln c_i$。福利等于 `mean_log_c` 加上人口加权的负隐私成本 `privacy`。税款已经计入家庭预算。

## 如何查找和报告多个均衡

给定存储劳动份额 $s$，先取 $D=s/\chi_s$、$K=(1-s)/\chi_c$。记 $a=1/\gamma$、$b=1-a$、$q=1-\tau$。算力配置 $k=K_2/K$ 与创新进入份额 $r$ 联立满足

$$
\Delta N=N^\theta D^{\eta_2}(kK)^{1-\eta_2},\qquad
r=\frac{\Delta N}{N+\Delta N},\qquad
\frac{ar(1-\eta_2)}{qk}=\frac{b(1-\eta_1)}{1-k}.
$$

由算力采购支出和中介零利润恢复工资与数据收购价，

$$
\lambda=\frac wC=\frac{b(1-\eta_1)+ar(1-\eta_2)/q}{1-s},\qquad
v=\frac{p_d}{C}=\frac{b\eta_1+ar\eta_2-\lambda s}{D}.
$$

令 $A_i=(\ell_i w+o_i N\pi-t_i T)/(n_i C)$。用家庭预算与一阶条件的正根计算每户供给，再求数据市场出清。

$$
\frac{c_i}C=\frac{A_i+\sqrt{A_i^2+4v^2/\phi_i}}{2},\qquad
d_i=\frac{v}{\phi_i(c_i/C)},\qquad \sum_i n_i d_i-D=0.
$$

当 $A_i<0$ 时，程序先用 $d_i=(\sqrt{A_i^2+4v^2/\phi_i}-A_i)/(2v)$ 计算供给，减少相近数相减的误差。

求解器先二分定位数据价格为零的端点 $s_0$，对应[代表性家庭模型](policy.md)中隐私成本为零时的存储劳动份额。随后在 $(0,s_0)$ 内取 255 个等距内点，并在两端按二的负幂各补 32 点，最靠近端点的距离为 $2^{-40}s_0$。保留采样零点，对相邻且符号相反的数据供求差做二分。遇到求值失败则断开区间。`solver.roots` 列出已核验根和起始区间。每种情形最多保留 8 个根，到达上限会标记 `truncated` 并停止。

- `equilibrium` 表示本次扫描发现一个通过核验的根，且没有失败的采样或变号区间。有限网格可能漏掉相切零点、同一区间内的偶数个根或端点附近的根。`solver.uniqueness` 始终为 `not_proved`。
- `multiple_equilibria` 将多个候选及各自的核验结果列在 `equilibria`，让研究者检查各分支。举例说，保持示例的技术和补贴率，把 A、B 的五项输入按上表顺序分别设为 `[0.1,0,0,0.9,0.05]`、`[0.9,1,1,0.1,0.1]`，可获得两个通过核验的存储劳动份额，约 0.397783 与 0.615598。
- `not_converged` 表示未找到可核验的根，或仍有数值问题使扫描不完整。可查看 `solver.failed_samples`、`solver.unresolved_brackets` 和可用时的 `solver.first_error`。此状态不能推出均衡不存在。

仅在政策和基准均为 `equilibrium` 时，程序才报告福利比较。这里的福利变化取决于家庭权重、税负、所有权和求得的均衡，不能推出其他参数或所有均衡下的结论。
