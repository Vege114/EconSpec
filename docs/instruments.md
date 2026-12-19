# 组合补贴、数据收益权与创新算力上限

如果算力已经用满，补贴创新部门还能增加创新吗？在这里的设定下，**只要补贴前后创新部门都用满上限，单独增加创新算力补贴会等额推高许可证总租金，实际投入和福利保持不变。** 如果原先还有闲置容量，结果就会不同。

这一页在[数据与算力经济](replication.md)的技术和偏好上增加政策工具，结果均为项目设计的反事实实验。原有的[单项补贴研究](policy.md)仍可单独复算。

## 先看一项政策

取表 1 校准，仅补贴创新算力 25%，家庭持有全部数据收益权和许可证，以定额税筹资。每行都与**相同上限**下没有补贴的市场比较。金额以消费品计。

| 创新算力上限 | 补贴前使用量 | 补贴后使用量 | 福利变化 | 政府支出 | 许可证总租金增量 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 无 | 0.875592 | 1.095631 | +0.018737 | 0.188578 | 0 |
| 1 | 0.875592 | 1.000000 | +0.012728 | 0.164730 | 0.063370 |
| 0.5 | 0.500000 | 0.500000 | 0 | 0.061827 | 0.061827 |

在仓库根目录运行以下 Python 代码即可核对各行。

```python
from econspec import DataComputeParameters, instruments as im

for cap in (None, 1, 0.5):
    model = im.Mix(DataComputeParameters(), im.Subsidies(innovation_compute=0.25),
                   innovation_capacity=cap)
    run = im.solve(model)
    changes = run["comparison"]["vs_baseline"]
    print(cap, run["baseline"]["K_c2"], run["candidate"]["K_c2"],
          changes["delta_W"], changes["delta_subsidy"], changes["delta_capacity_rent"])
```

## 比较一组补贴与筹资方案

[完整示例](../examples/instrument_mix.json)把生产算力、创新算力和数据采购补贴率分别设为 5%、25% 和 10%。家庭拥有 80% 的原始数据销售收入，对自己的份额缴纳 20% 的数据所得税。创新算力上限为 0.9，许可证租金由政府和家庭平分。

```sh
python3 -m econspec validate examples/instrument_mix.json
python3 -m econspec compile examples/instrument_mix.json
python3 -m econspec solve examples/instrument_mix.json
python3 -m econspec export examples/instrument_mix.json > mix-record.json
python3 -m econspec replay mix-record.json
```

| 返回字段 | 保留的制度 | 共享量 | 创新算力 | 福利 |
| --- | --- | ---: | ---: | ---: |
| `candidate` | 全部政策 | 1.687413 | 0.900000 | 1.633279 |
| `baseline` | 撤销三项补贴，保留税率、产权、分租比例和上限 | 1.604824 | 0.900000 | 1.601503 |
| `neutral` | 只保留上限，家庭取得全部数据收入与租金 | 1.906452 | 0.875592 | 1.697384 |
| `planner` | 同一技术、总劳动与上限下的社会最优 | 2.522138 | 0.900000 | 1.778875 |

在示例税制下引入三项补贴，福利提高 0.031776，数据共享量也更接近社会最优。若从只有上限的市场同时引入补贴、税制与产权安排，福利反而降低 0.064105。两个数分别出现在 `comparison.vs_baseline.delta_W` 和 `comparison.vs_neutral.delta_W`。切换参照时，不能把整套制度的影响都归于补贴。

政府补贴总额 `subsidy` 为 0.540929。数据所得税 0.420278、公共数据收入 0.525348 和政府取得的许可证租金 0.055158 合计超过这一支出，因此家庭定额税 `tax` 为 −0.459856，表示当期返还。财政结余 `government_balance` 为零。各项独立四舍五入后加总可能有尾差。

## 输入与核验

模型类型为 `policy.instrument_mix`，`base` 为 [`data_compute.xie_wei_li_2026`](../examples/data_compute.json) 模型。其余字段均可省略，可填十进制数或分数字符串。

| 字段 | 取值 | 缺省值与含义 |
| --- | --- | --- |
| `subsidies.production_compute` | $[0,1)$ | 0，生产部门购买算力的补贴率 |
| `subsidies.innovation_compute` | $[0,1)$ | 0，创新部门购买算力的补贴率，许可证另付 |
| `subsidies.data_purchase` | $[0,1)$ | 0，两部门向中介购买数据的补贴率 |
| `data_income_tax` | $[0,1)$ | 0，对家庭取得的原始数据收入征税 |
| `household_data_share` | $(0,1]$ | 1，家庭取得的税前数据收入份额，余下归政府 |
| `innovation_capacity` | 正数或 `null` | `null`，不另设上限。填数值时限制创新部门的算力实物量 $K_2$ |
| `public_rent_share` | $[0,1]$ | 0，政府持有的许可证份额，余下归家庭 |

`comparison` 中的 `gap_gain` 是政策前共享量与受限最优值的绝对差距减去政策后的差距。`joint` 要求差距缩小且福利提高。两者均大于 $10^{-10}$ 时返回 `true`，任一小于 $-10^{-10}$ 时返回 `false`，其余返回 `null`。若只关心共享量是否增加，请直接比较 `delta_d`。

网页或 MCP 可调用 `validate_model`、`compile_model`、`solve_equilibrium` 和 `export_experiment`。将记录交给 `replay_experiment` 重算。两个独立核验入口均接收 `model` 和 `candidate`，核验时无需再次求解。

```python
import json
from pathlib import Path
from econspec import call_tool

model = json.loads(Path("examples/instrument_mix.json").read_text())
r = call_tool("solve_equilibrium", {"model": model})
args = {"model": model, "candidate": r["candidate"]}
assert call_tool("verify_instruments", args)["valid"]
args["candidate"] = {**r["candidate"], "public_rent": 0}
assert not call_tool("verify_instruments", args)["valid"]
args["candidate"] = r["planner"]
assert call_tool("verify_constrained_planner", args)["valid"]
```

要复核另外两种市场，可用 `compile_model` 输出的 `references.baseline` 和 `references.neutral` 作为各自的模型输入。

## 为什么上限会改变补贴归宿

令 $q_P,q_I,q_D$ 分别为 1 减生产算力、创新算力、数据采购补贴率，$t$ 为数据所得税率，$\alpha$ 为家庭税前数据收益份额，$m=(1-t)\alpha$。每单位创新算力需附一份可交易许可证，价格 $\xi$，总租金 $R=\xi K_2$。政府持有份额 $\rho$。无上限时无需许可证。禁止转售、冒领和重复申报。

消费者在给定工资、价格、分红、许可证租金和定额税 $T$ 下决定数据供给。记 $p_d$ 为原始数据的税前价格，$p_{D1},p_{D2}$ 为中介向两部门收取的补贴前数据价格。家庭与政府收支为

$$
\frac{mp_d}{c}=\phi d,\qquad c+T=w+N\pi+mp_d d+(1-\rho)R,
$$

$$
G=(1-q_P)p_KK_1+(1-q_I)p_KK_2+(1-q_D)(Mp_{D1}+p_{D2})d,
$$

$$
T+t\alpha p_d d+(1-\alpha)p_d d+\rho R=G.
$$

模型中 $T$ 可以为负。家庭把它当作给定的转移，税率 $t$ 会改变边际数据收益。改变公共数据收益权也会改变这一激励。只要 $m$ 相同，数据所得税和收益权安排对配置的作用相同，财政分类仍有差别。家庭有提供数据的决定权，模型只改变收入分配，不处理排他使用、议价或个人之间的产权冲突。

令 $M=N+\Delta N$，$r=\Delta N/M$，$a=1/\gamma$，$b=1-a$，$h=1-\eta_2$。新增产品利润用于支付进入成本，家庭净分红为 $N\pi$。两部门的支出决策为

$$
Mq_Dp_{D1}d=b\eta_1 c,\qquad q_Pp_KK_1=b(1-\eta_1)c,
$$

$$
q_Dp_{D2}d=ar\eta_2 c,\qquad (q_Ip_K+\xi)K_2=arhc.
$$

创新算力的净单价 `p_Kc2` 只含 $q_Ip_K$，需再加 `permit_price` 才是创新部门的边际支付。中介和算力供给者分别满足 $(Mp_{D1}+p_{D2})d=ws+p_d d$ 和 $p_K=w\chi_c$。有上限 $\bar K$ 时满足

$$
\xi\ge0,\qquad K_2\le\bar K,\qquad \xi(\bar K-K_2)=0.
$$

记 $s=\chi_s d$，$u=\chi_cK_1$，$j=\chi_cK_2$，$\lambda=w/c$，有 $s+u+j=1$。进一步记

$$
A=\frac{b\eta_1}{q_D},\quad B=\frac{b(1-\eta_1)}{q_P},\quad
C=\frac{a\eta_2}{q_D},\quad D=\frac{ah}{q_I},\quad
H=\frac{\phi}{m\chi_s^2}.
$$

没有正租金时，按[单项政策的消元过程](policy.md#内点求解与唯一性)求解 $s\lambda+Hs^2=A+Cr$、$u\lambda=B$、$j\lambda=Dr$ 与创新技术。这里 $A,B,C,D$ 仍严格为正，$H\ge0$，原有的单调性推导仍适用。

若该解超过上限，固定 $j=\chi_c\bar K$，将 $\Delta N=N^\theta(s/\chi_s)^{\eta_2}(j/\chi_c)^h$ 代入

$$
\frac{A+Cr(s,j)}s-Hs-\frac{B}{1-s-j}=0.
$$

由于 $s r_s=\eta_2r(1-r)<r$，左侧对 $s$ 严格递减，在 $0$ 与 $1-j$ 之间恰有一根。以该根恢复 $\lambda=B/u$ 和 $\xi=arhc/K_2-q_Ip_K$。当上限固定且持续绑定时，这个方程与 $q_I$ 无关。提高创新算力补贴率不改变 $s,j,u$，增加的补贴恰好转为租金。政府持有的许可证越多，新增的定额税负越小。该结论依赖于定额税调节、给定的许可证总量和家庭持有其余租金等假设。

社会最优直接最大化 $W=\ln c-\phi d^2/2$。相同的求解步骤把 $a,b$ 换成 $\Gamma=1/(\gamma-1)+\eta_1$ 和 1，并令 $q_P=q_I=q_D=m=1$。上限仍然有效。`planner.shadow_value` 以福利计量，与用消费品计价的市场许可证价格单位不同。补贴和税收已通过均衡进入消费，再从福利中扣税会重复计量。

## 数值边界

[核验代码](../econspec/instruments.py)独立回代消费、技术、边际条件、毛价与净价、产权与租金分配、家庭和政府的预算。一般等式按两侧绝对值较大者缩放，福利和对数消费另设单位尺度下限，最大残差容许 $10^{-9}$。现金流单独检查，极小金额不足以在正常浮点范围内表示时拒绝出具核验结果。

- `unlimited` 表示未设上限，`slack` 表示还有闲置量，`binding` 表示达到上限且租金严格为正。
- `threshold` 表示达到上限，边际收益与扣除补贴后的算力支出之差在两者较大者的 128 个浮点间距内，按零租金处理。`capacity_binding` 对 `threshold` 和 `binding` 均为真。`checks.near_switch` 提醒使用者该点接近切换处。极近的点不宜据此断言真实租金严格为零。
- 数据和算力保持正投入。上限为零、全额补贴、家庭完全失去数据收益权等会改变优化问题，超出该模型范围。模型不含债务、未来税收、不同家庭之间的再分配或外生算力总量上限。

运行 `python3 -m unittest tests.test_instruments -v`。测试另用 60 位十进制牛顿法联立求解劳动份额，从家庭预算倒推出定额税，核对市场与社会最优的内点和绑定解。上述推导和数值交叉检查均不等同于 Lean 证明。
