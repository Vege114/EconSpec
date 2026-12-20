# Romer 内生增长模型里的研发工资补贴

一家企业拿到新设计后，能独家生产对应的耐用投入品。其他研究者可以免费利用这项知识继续开发新品种。每多一位研究者，生产部门就少一位技术人员。研发补贴会改变这两个部门争用人力资本的结果。

[示例](../examples/romer.json)先计算无补贴市场和社会规划者的平衡增长率，再让政府报销研发工资的 25%，通过家庭定额税筹资。**无补贴市场的长期连续增长率为 2%，规划者为 5.3333%，补贴后的市场为 2.8%。** 补贴使研发使用的人力资本从 2 提高到 2.8，每份专利的市场价值却从 31.25 降至约 20.59。

| 在设计存量 $A=4$ 时观察 | 无补贴市场 `baseline` | 规划者 `planner` | 补贴后市场 `policy` |
| --- | ---: | ---: | ---: |
| 连续增长率 $g$ | 2.0000% | 5.3333% | 2.8000% |
| 研发人力资本 | 2 | 5.333333 | 2.8 |
| 生产人力资本 | 8 | 4.666667 | 7.2 |
| 资本回报率 | 8.0000% | 14.6667% | 9.6000% |
| 单个品种使用量 | 12.500000 | 11.361758 | 8.235098 |
| 实物资本 | 125.000000 | 113.617579 | 82.350981 |
| 总产出 | 40.000000 | 33.327823 | 31.622777 |
| 消费 | 37.500000 | 27.268219 | 29.316949 |
| 一份专利的利润流 | 2.500000 | — | 1.976424 |
| 专利市场价值 | 31.250000 | — | 20.587745 |
| 一份新设计的社会影子价值 | — | 44.635478 | — |
| 补贴支出及等额税收 | 0 | — | 0.768609 |

三列在各自的平衡增长路径上，实物资本随制度内生确定。表中消费水平不能解释为同一初始资本下立刻实施补贴的收益或损失。$g$ 表示连续时间的比例变化率，经过时长 $t$ 的累计增幅为 $e^{gt}-1$。

## 如何运行

```sh
python3 -m econspec validate examples/romer.json
python3 -m econspec compile examples/romer.json
python3 -m econspec solve examples/romer.json
python3 -m econspec export examples/romer.json > romer-record.json
python3 -m econspec replay romer-record.json
python3 -m unittest tests.test_romer
```

`checks.reference_rates` 列出增长率的分数值及公式出处。`unconstrained` 保留忽略非负约束时的结果，`growth` 为允许研发停用后的结果。`candidate.comparison.delta_growth` 用补贴后的增长率减去无补贴值。示例中的 0.008 表示增加 0.8 个百分点。

在 `parameters` 里替换数值，可以用分数字符串保留精确边界。

| 字段 | 符号与范围 | 教学设定 |
| --- | --- | ---: |
| `alpha`、`beta` | 生产人力资本和普通劳动的弹性 $\alpha,\beta>0$，两者之和小于 1 | 1/4、1/4 |
| `human_capital`、`labor` | 固定人力资本 $H>0$ 和普通劳动 $L>0$ | 10、8 |
| `research_productivity` | 研发效率 $\delta>0$ | 1/100 |
| `discount_rate` | 连续贴现率 $\rho>0$ | 1/25 |
| `risk_aversion` | 相对风险厌恶系数 $\sigma>0$，取 1 为对数效用 | 2 |
| `durable_cost` | 一单位耐用投入品所需的最终产品 $\eta>0$ | 5/2 |
| `designs` | 观察时点的设计存量 $A>0$ | 4 |
| `subsidy` | 项目新增的研发工资报销比例 $0\le s<1$ | 1/4 |

## 从原文恢复两个增长率

理论基准取自 [Romer（1990）《Endogenous Technological Change》](https://doi.org/10.1086/261725)。原文采用连续时间、固定劳动和人力资本、永久专利与无折旧的耐用投入品。下列页码均为期刊页码。参数值、具体补贴比例和资产收支表均为项目教学实验，未按实证目标拟合。

### 共同的资源与积累条件

这里用 $\gamma=1-\alpha-\beta$ 表示投入品份额，同质品种的用量均为 $x$。原文[第 S82–S83 页式 (1′)–(3)](https://paulromer.net/posts/2015/pdf/Endogenous.pdf#page=12)与[第 S89 页式 (7)](https://paulromer.net/posts/2015/pdf/Endogenous.pdf#page=19)给出

$$
H_Y+H_A=H,\qquad \dot A=\delta H_A A,\qquad K=\eta A x,\qquad \dot K=Y-C,
$$

$$
Y=H_Y^\alpha L^\beta A x^\gamma=(A H_Y)^\alpha(A L)^\beta(K/\eta)^\gamma.
$$

平衡路径上 $x,H_A,H_Y$ 均为常数，$A,K,Y,C$ 的共同增长率为 $g=\delta H_A$。按[第 S88 页消费最优条件](https://paulromer.net/posts/2015/pdf/Endogenous.pdf#page=18)，资本回报率为 $r=\rho+\sigma g$。有限效用与横截性条件要求 $r-g>0$。程序同时比较规划者与两种市场，故要求 $\rho>(1-\sigma)\delta H$，这保证规划者保留正的生产人力资本且效用积分有限。$\sigma\ge1$ 时自动满足。某些输入单独看市场仍有有限值，却不满足规划者条件，此时整组比较会报告 `nonfinite_utility`。

### 市场均衡

根据[第 S86–S87 页式 (4)–(6′)](https://paulromer.net/posts/2015/pdf/Endogenous.pdf#page=16)，耐用品逆需求、垄断租金、单份专利利润和价值满足

$$
p=\gamma H_Y^\alpha L^\beta x^{\gamma-1}
=\frac{r\eta}{\gamma},\qquad
\pi=(p-r\eta)x,\qquad P_A=\int_0^\infty e^{-rt}\pi\,dt=\frac{\pi}{r}.
$$

生产人力资本的工资为 $w_H=\alpha Y/H_Y$，研究者每单位人力资本产生的专利收入为 $\delta A P_A$。研发活跃时两者相等。若新设计收入不足以支付工资，研发降为零。代入[第 S91–S92 页式 (8)–(13)](https://paulromer.net/posts/2015/pdf/Endogenous.pdf#page=21)得到

$$
\Theta=\frac{\alpha}{\alpha+\beta},\qquad
\Lambda=\frac{\Theta}{\gamma},\qquad
g_0=\max\left\{0,\frac{\delta H-\Lambda\rho}{1+\Lambda\sigma}\right\}.
$$

在教学参数下 $\Lambda=1$，$g_0=(0.1-0.04)/3=1/50$。生产人力资本为 8。每份专利的利润流为 $(0.4-0.08\times2.5)\times12.5=2.5$，用利率 8% 贴现得到专利价值 31.25。按单位设计报告的专利价值在平衡路径上保持不变。

### 规划者

规划者把新增设计带来的后续知识收益也计算在内。用最终产品计价的知识影子价值为 $q_A$。由[第 S100 页附录式 (A1)–(A4)](https://paulromer.net/posts/2015/pdf/Endogenous.pdf#page=30)的协态条件得到

$$
r=\gamma Y/K,\qquad (r-g)q_A=(\alpha+\beta)Y/A,\qquad
0\le H_A\perp w_H-\delta A q_A\ge0.
$$

对照[第 S97 页式 (14)](https://paulromer.net/posts/2015/pdf/Endogenous.pdf#page=27)，再纳入零研发边界，得到

$$
g^*=\max\left\{0,\frac{\delta H-\Theta\rho}{1-\Theta+\Theta\sigma}\right\}.
$$

示例中 $\Theta=1/2$，$g^*=(0.1-0.02)/1.5=4/75$。程序核验规划者平衡路径的一阶条件，没有证明任意初始状态下的全局最优性或过渡路径。

## 项目政策实验

[原文第 S96 页](https://paulromer.net/posts/2015/pdf/Endogenous.pdf#page=26)讨论了定额税筹资的研发就业补贴。这里具体采用政府按研发工资报销比例 $s$ 的制度，设企业仍按共同工资招聘研究者。每单位人力资本的私人净用工成本降到 $(1-s)w_H$。研发条件与增长率变为

$$
0\le H_A\perp (1-s)w_H-\delta A P_A\ge0,\qquad
g_s=\max\left\{0,\frac{\delta H-(1-s)\Lambda\rho}{1+(1-s)\Lambda\sigma}\right\}.
$$

示例中 $g_s=7/250$。研发人力资本增多，生产部门投入减少。资本回报率从 8% 升至 9.6%，单份专利利润流也降低，两者共同压低专利价值。可以再做三项检查。

- 把 `subsidy` 设为 0，`policy` 应与 `baseline` 逐项相同。
- 把 `human_capital` 设为 `"7/2"`，无补贴时研发停用，25% 的报销比例可使研发启动。总人力资本正好为 4 时，无补贴市场在 `threshold`，研发为零且启动的边际净收益也为零。
- 把 `subsidy` 设为 `"15/22"`，市场和规划者的增长率均为 $4/75$。此时市场仍有垄断加成，$rK=\gamma^2Y$，规划者则满足 $rK=\gamma Y$。给定相同的 $A$，市场资本存量约 28.40，规划者约 113.62。仅匹配增长率不足以恢复规划者配置。

## 谁支付研发工资

政府定额税 $T$ 等于补贴支出 $s w_H H_A$。研发企业从新专利销售获得 $P_A\dot A$，再加上补贴，恰好支付工资 $w_H H_A$。家庭同时持有实物资本和现有专利，财富为 $B=K+A P_A$。记普通劳动工资为 $w_L=\beta Y/L$，家庭收支与储蓄满足

$$
C+gB+T=w_L L+w_H H+rB,\qquad
gB=\dot K+P_A\dot A,\qquad
B=\frac{C-w_L L-w_H H+T}{r-g}.
$$

补贴情景的工资总额约为 3.074437，专利购买支出约为 2.305827，税收与补贴均约为 0.768609。新专利购买属于家庭资产积累。实物资源约束为 $Y=C+\dot K$，重复扣除专利购买会破坏这一等式。

## 独立核验

[求解模块](../econspec/romer.py)由边际研发收益与用工成本求出 $H_A$，再恢复均衡价格和数量。核验器直接按式 (13)、式 (14) 及补贴公式计算有理数增长率，逐项回代产出、利润、专利贴现、政府收支和家庭现值预算。[测试](../tests/test_romer.py)另对单品边际收益和研发工资差做两层二分，并用数值积分复核无限期利润的现值。通用入口负责数据结构、来源展示、保存与重放。价格恢复、规划者协态与研发角点使用专用代码。

```python
import json
from pathlib import Path
from econspec import call_tool

model = json.loads(Path("examples/romer.json").read_text())
point = call_tool("solve_equilibrium", {"model": model})["candidate"]
point["policy"]["patent_value"] *= 1.01
audit = call_tool("verify_romer", {"model": model, "candidate": point})
assert not audit["valid"]
print(audit["residuals"]["policy.valuation"])
```

人力资本配置与增长率的求解使用有理数，非整数幂采用 80 位十进制精度。公布水平采用双精度，增长率差额与研发投入差额先按分数相减，专利价值及单品数量也先做高精度差分，再转为双精度。即使两列四舍五入后相同，差值仍能保留微小补贴的影响。核验器用生产人力资本和回报率的比值独立重建两项变化。一般等式按两侧绝对值的较大者归一，同为零记零，最大绝对残差上限为 $10^{-10}$。政府余额须为零，税额与补贴须完全相同。报销接近全额时，家庭现值核算把税后人力资本收入写成 $w_H[H_Y+(1-s)H_A]$，避免大额收支相减损失精度。尺度无法可靠表示时会报告 `numeric_range`。这些核验没有附加 Lean 证明。
