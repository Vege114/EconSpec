# 两行业碳税、按人返还与增长

[存档记录](evidence/v2.6/climate.json)可直接用 `python3 -m econspec replay docs/evidence/v2.6/climate.json` 复算。

[示例](../examples/climate.json)中，农场每单位粮食排放 0.1，工坊每件工具排放 0.8。每单位排放征收半单位粮食，再把收入按人口全部返还。**总排放从 4 降到 3.7287，工人组的人均消费等价提高 8.41%，资本所有者组下降 14.36%。** 两组每人拿到一样的返还，但持有的要素和企业股份不同，消费结构也不同。

这是 EconSpec 自拟的教学反事实。基准技术和两组家庭来自[两行业生产网络](network.md)。[OECD《就业展望》2024 年第五章](https://www.oecd.org/en/publications/oecd-employment-outlook-2024_ac8b3538-en/full-report/component-9.html)讨论了碳价收入返还及其分配效应。[Nordhaus（2018）](https://doi.org/10.1257/pol.20170046)用 DICE 研究不同气候政策的影响，[Golosov 等（2014）](https://doi.org/10.3982/ECTA10217)研究一般均衡中的化石能源税和排放外部性。本例的税率、排放强度、人口权重、资本积累、单一碳存量和损害参数均由项目另设。没有复刻上述论文的数值，也没有估计最优税率。

## 运行和核对

```sh
python3 -m econspec validate examples/climate.json
python3 -m econspec compile examples/climate.json
python3 -m econspec solve examples/climate.json
python3 -m econspec export examples/climate.json > climate-record.json
python3 -m econspec replay climate-record.json
python3 -m unittest tests.test_climate -v
```

`candidate.baseline` 和 `candidate.policy` 分别使用零税和指定税率。`static` 是不计损害、不作再投资的单期比较。`path` 和 `summary` 另列有资本积累和碳损害的长期实验。删除 `transition` 即可只做单期比较。`candidate.comparison` 的方向均为政策减基准。

```python
import json
from pathlib import Path
from econspec import call_tool

model = json.loads(Path("examples/climate.json").read_text(encoding="utf-8"))
z = call_tool("solve_equilibrium", {"model": model})["candidate"]
audit = call_tool("verify_climate", {"model": model, "candidate": z})
assert audit["valid"], audit["violations"]
base = call_tool("solve_equilibrium", {"model": model["base"]})["candidate"]
assert all(z["baseline"]["static"][key] == value for key, value in base.items())
for case in ("baseline", "policy"):
    print(case, z[case]["static"]["total_emissions"], z[case]["summary"])

model["transition"]["damage_coefficient"] = 0
no_damage = call_tool("solve_equilibrium", {"model": model})["candidate"]
assert no_damage["comparison"]["transition"]["delta_annualized_growth"] < 0
assert z["comparison"]["transition"]["delta_annualized_growth"] > 0
```

## 单期均衡

| 量 | 零税 | 碳税 0.5 |
| --- | ---: | ---: |
| 粮食产量 | 8 | 7.630434 |
| 工具产量 | 4 | 3.707090 |
| 工具价格 | 2 | 1.992023 |
| 工资 | 2 | 1.812228 |
| 资本租金单价 | 4 | 2.950886 |
| 总排放 | 4 | 3.728715 |
| 政府税收 | 0 | 1.864358 |
| 工人组合计返还 | 0 | 1.398268 |
| 资本所有者组合计返还 | 0 | 0.466089 |

以粮食为计价物。`population` 给出工人组 3 人、资本所有者组 1 人。每人返还约 0.466089。展示值分别舍入，完整记录逐项核对收支。各组禀赋和消费量仍是组内合计。改变人口权重时，模型保持两组的禀赋总量与持股份额不变。

令 $p_j$ 表示买方价格，$y_j$ 为实物产量，$e_j$ 为单位产出的直接排放量，$\tau$ 为每单位排放的税额。企业收到的净价为 $q_j=p_j-\tau e_j$。令 $a_{ij}$ 是中间品或要素 $i$ 在企业 $j$ 的投入指数，$x_{ij}$ 是用量。生产与利润最大化给出

$$
y_j=A_j\prod_i x_{ij}^{a_{ij}},\qquad
p_i x_{ij}=a_{ij}q_j y_j,\qquad
\pi_j=\bigg(1-\sum_i a_{ij}\bigg)q_j y_j.
$$

企业按总产出缴税，中间品购买者支付含税价格。排放只在直接产生的环节记录一次。令 $n_h$ 为组内人数，$N=\sum_h n_h$，则总排放、税收与组内返还为

$$
E=\sum_j e_jy_j,\qquad R=\tau E,\qquad B_h=\frac{n_h}{N}R.
$$

家庭收入由要素报酬、持股利润和返还构成。各组用消费预算按份额 $s_{hg}$ 购买产品，组内均分。人均福利为 $W_h=\sum_{g:s_{hg}>0}s_{hg}\ln(c_{hg}/n_h)$。单期消费等价变化 $\exp(W_h^{\rm policy}-W_h^{\rm baseline})-1$ 表示要把基准下的所有消费同比增加多少，才能达到政策下的效用。单期比较不对减排单独赋予效用价值。

### 相对价格如何确定

求解器复用[生产网络](../econspec/network.py)的收入分配和中间投入结构。设 $V_j=q_jy_j$，$A_{ij}^*$ 表示每单位净销售收入带来的商品 $i$ 支出，包括企业中间投入与家庭购买。若有再投资，将资本租金中用于储蓄的部分从原消费组合转到投资品。每单位政府返还带来的商品支出为 $b_i=\sum_h n_h s_{hi}/N$。以 $n$ 表示计价物，$g$ 表示另一产品，由两部门交叉支出平衡得到

$$
\frac{V_g}{V_n}=\frac{A_{gn}^*+b_g\tau e_n/q_n}{A_{ng}^*+b_n\tau e_g/q_g}.
$$

给定 $\ln q_g$ 就知道 $p_g$、两行业净销售额之比及每单位销售额对应的要素价格。将企业投入条件代回两条生产函数，消去净销售额的共同倍数，求解一个相对价格。程序结合牛顿步和二分限制，再恢复销售额与实物配置。高税率下若无法解出两个正净价，会报告无法核定内点均衡，也不会据此判定停产后的均衡不存在。

[独立测试](../tests/test_climate.py)另用手算关系求解。令 $p$ 为工具价格，固定示例中的劳动 2 和资本 $1/2$，由农场与工坊的条件直接得到 $y_{\rm farm}=16(1-0.05)/p$ 和 $y_{\rm workshop}^3=32(p-0.4)$。据此重建两组收入，对粮食超额需求二分求根，无需净销售额矩阵。

## 资本和碳存量如何影响增长

默认记录 $t=0,\ldots,50$，共 51 期生产和 50 个相邻增长区间。另记最后一期生产结束后的资本和碳存量。两条路径从相同资本和碳存量出发，每期先根据期初存量决定生产率和均衡配置，再更新存量。

设 $K_t$ 是期初资本，$M_t$ 是期初碳存量，$\rho$ 是保留比例，$d$ 是损害系数。总要素生产率按共同增长率 $g$ 上升，碳存量按相同比例降低两个行业的生产率。

$$
M_{t+1}=\rho M_t+E_t,\qquad
D_t=\frac{d M_t^2}{1+d M_t^2},\qquad
A_{jt}=A_j(1+g)^t(1-D_t).
$$

家庭把当期资本租金收入的固定份额 $s$ 用于购买投资品 $I$，每单位投资品转化为一单位新资本。设 $w_{Kt}$ 为资本租金单价，$K_{ht}$ 为该组期初持有量，$i_{ht}$ 为实物投资。则

$$
p_{It}i_{ht}=s w_{Kt} K_{ht},\qquad
K_{t+1}=(1-\delta)K_t+\sum_h i_{ht}.
$$

所有组使用相同的再投资率和折旧率，因此资本持有比例保持不变。消费预算等于收入减去投资支出，投资品需求也进入实物出清。储蓄率由输入给定，程序只核对该规则下的均衡。此处没有跨期最优储蓄的欧拉方程。

| 长期指标 | 零税 | 碳税 0.5 |
| --- | ---: | ---: |
| 第 0 期实际 GDP | 9.9991 | 9.9325 |
| 第 50 期实际 GDP | 17.4751 | 17.5180 |
| 实际 GDP 复合年增长率 | 1.1228% | 1.1413% |
| 51 期累计排放 | 318.7374 | 285.0994 |
| 第 51 期期初资本 | 3.7591 | 2.5447 |
| 第 51 期期初碳存量 | 71.5192 | 64.7251 |

实际 GDP 按 `reference_prices` 的固定价格加总消费和投资。核验时改用总产出减去中间使用量。第 0 期已经有再投资，因此基准的第 0 期配置可与上面的单期配置不同。增长率取首末期之比的五十次方根再减 1，只描述这个时间段。

**结论取决于损害假设。** 允许损害时，征税减少了排放和后期的生产率损失，尽管资本较少，复合增长率仍高约 0.0185 个百分点。只把损害系数设为零，零税和征税路径的增长率分别变成 2.7183% 和 2.4914%，差值改为 −0.2269 个百分点。两种比较均无法确定无限期增长率或经验因果效应。

以 $\beta=0.95$ 贴现，报告期内每组的消费等价变化为 $\exp(\sum_t\beta^t\Delta W_{ht}/\sum_t\beta^t)-1$。工人组为 +8.73%，资本所有者组为 −17.28%。只计报告期内的消费，不对终值另加福利。

## 编辑与核验边界

- `base` 接受有两个产品的 [network.competitive](network.md)，计价物须为产品。`emissions_intensity` 按产品名填非负强度，`population` 按家庭编号填正人口。`carbon_tax` 为非负从量税，乘计价物排放强度须小于 1。
- `transition` 可省略。启用后，`periods` 可填 2 至 80，`capital_factor` 指定原网络中的某种要素，`investment_good` 指定产品。`reinvestment_rate` 与 `depreciation` 均取 $[0,1)$。`initial_carbon`、`damage_coefficient` 非负，`retention` 取 $[0,1]$，`productivity_growth` 大于 −1，`discount` 取 $(0,1]$。两项固定参考价格须为正。
- [求解与核验程序](../econspec/climate.py)以 48 位十进制精度恢复价格和路径，再对公布的浮点量逐户、逐企业、逐期回代。普通残差按两侧较大绝对值缩放，福利与差值另计舍入尺度。最大残差不得超过 $10^{-10}$，按构造为零的政府余额必须精确为零。`checks.worst_at` 标注每项最大误差来自哪个情景和日期，`violations` 列出失败位置。
- 两行业、从量税、返还和存量递推使用专用代码。碳的单一保留比例与直接进入生产率的损害函数省略了多层碳循环、温度、主动减排、技术替代和不确定性。结果通过数值回代，未作 Lean 证明。
