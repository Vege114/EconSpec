# 两国贸易中，谁出口资本密集品？

[示例](../examples/factor_trade.json)有机器和布匹两种商品，以布匹为计价物。两国生产同一种商品时使用相同技术。机器的资本成本份额为 70%，布匹为 30%。北国每单位劳动有 2 单位资本，南国约 0.636 单位。开放贸易后，北国净出口 104.1571 单位机器，换回 70.9703 单位布匹。两国的实际消费都提高了。

| 指标 | 北国 North | 南国 South |
| --- | ---: | ---: |
| 自给时一单位机器可换的布匹 | 0.564599 | 0.892626 |
| 贸易时一单位机器可换的布匹 | 0.681378 | 0.681378 |
| 机器净出口 | +104.1571 | −104.1571 |
| 布匹净出口 | −70.9703 | +70.9703 |
| 名义收入，自给 → 贸易 | 218.2613 → 244.1500 | 189.2037 → 177.0888 |
| 消费价格指数，自给 → 贸易 | 1.5386 → 1.6745 | 1.8908 → 1.6745 |
| 实际收入变化 | +2.7870% | +5.6911% |

南国名义收入下降，机器却便宜了更多。南国机器消费增加 21.5709，布匹消费减少 6.6632，按其偏好计算的实际消费由 100.0630 升至 105.7576。这里的结果来自假设参数，未用实际国家数据估计。

## 复算与反事实

```sh
python3 -m econspec validate examples/factor_trade.json
python3 -m econspec compile examples/factor_trade.json
python3 -m econspec solve examples/factor_trade.json
python3 -m econspec export examples/factor_trade.json > factor-trade-run.json
python3 -m econspec replay factor-trade-run.json
```

模型类型为 `trade.heckscher_ohlin`。`goods` 和 `countries` 各恰有两行，各表的 `id` 唯一。`numeraire` 指定价格为 1 的商品。可用 `source` 记录参数来源。数值可填小数或 `"2/3"` 一类分数，约分后分子、分母各限 18 位。

| 字段 | 解释与范围 |
| --- | --- |
| `goods[].capital_share` | 资本成本份额 $\alpha_g\in(0,1)$ |
| `goods[].productivity` | 生产率 $A_g>0$ |
| `goods[].demand_share` | 支出份额 $\beta_g\in(0,1)$，两项精确加总为 1 |
| `countries[].labor`、`countries[].capital` | 正的劳动与资本禀赋 $L_i,K_i$ |

`candidate.prices` 和 `candidate.countries` 报告自由贸易价格、各国收入及各行业投入、产出、消费与净出口。`autarky.candidate.countries` 记录各国独立的价格和配置。`comparison.countries` 报告贸易相对自给的消费与福利变化。`proposition` 分列按禀赋和技术预测的出口国，以及由均衡净出口读出的实际出口国。`counterfactuals` 对下面三种干预分别重新求解并核验。

| 干预 | 保留的条件 | 示例结果 |
| --- | --- | --- |
| `reverse_intensity` 交换两种商品的资本份额 | 生产率、需求、禀赋 | 布匹变为资本密集品，北国出口布匹 |
| `reverse_abundance` 交换两国的资本劳动比，再按相同比例调整两者以保持世界资本总量 | 各国劳动、世界资本、技术、需求 | 南国出口机器，北国专产布匹 |
| `equal_abundance` 按劳动份额分配世界资本 | 同上 | 两国资本劳动比均为 1.25，净出口为零 |

各反事实保留调整后的 `capital` 和 `capital_share`。核验时须使用相应参数。可用 Python 或 MCP 工具 `verify_factor_trade` 复查自由贸易候选解。

```python
from pathlib import Path

from econspec import call_tool, heckscher
from econspec.jsonio import decode_json

spec = decode_json(Path("examples/factor_trade.json").read_bytes())
result = heckscher.solve(heckscher.parse(spec))
checks = call_tool("verify_factor_trade", {"model": spec, "candidate": result["candidate"]})
print(checks["valid"], checks["residual"])
print(result["comparison"]["countries"]["South"]["real_gain_percent"])
```

## 收入、消费与生产

这是 Heckscher–Ohlin 两国、两要素、两商品框架的一个 Cobb–Douglas 特例。每国一个家庭，拥有全部本国劳动和资本。要素可在国内行业间自由流动，不能跨国移动。自由贸易下商品跨境无成本，两国面对同一商品价格。没有政府、国际转移或跨期借贷。

家庭按固定份额消费。工资为 $w_i$，资本租金为 $r_i$，商品价格为 $p_g$。名义收入、消费与福利的定义为

$$
I_i=w_iL_i+r_iK_i,\qquad c_{ig}=\beta_g I_i/p_g,\qquad
P=\prod_g(p_g/\beta_g)^{\beta_g},
$$

$$
U_i=\prod_g c_{ig}^{\beta_g}=I_i/P,\qquad W_i=\ln U_i.
$$

`real_income` 是 $U_i$，`real_gain_percent` 是 $100(U_i^{贸易}/U_i^{自给}-1)$。`delta_W` 是两种制度下 $W_i$ 的差。所有量按一国整个家庭计算，改变计价物不改变实际消费和福利。

行业在完全竞争下按规模报酬不变的技术生产。这里采用份额归一化，改变资本份额时须同时注意该归一化。

$$
x_{ig}=A_g(K_{ig}/\alpha_g)^{\alpha_g}
(L_{ig}/(1-\alpha_g))^{1-\alpha_g},\qquad
u_{ig}=r_i^{\alpha_g}w_i^{1-\alpha_g}/A_g.
$$

成本最小化给出 $r_iK_{ig}=\alpha_g p_g x_{ig}$ 和 $w_iL_{ig}=(1-\alpha_g)p_g x_{ig}$。生产量非负，单位成本 $u_{ig}\ge p_g$，生产量为正时两者相等。即使没有生产某种商品，也要检查按本国要素价格生产该商品是否有利可图。各国劳动、资本分别用尽。净出口 $X_{ig}=x_{ig}-c_{ig}$ 满足每国 $\sum_g p_gX_{ig}=0$ 及每种商品 $\sum_i X_{ig}=0$。

## 如何找到世界价格

以 $H$、$B$ 分别表示资本份额较高和较低的商品。设 $a=\alpha_B$、$b=\alpha_H$、$\beta=\beta_H$、$\bar\alpha=\beta b+(1-\beta)a$，先考虑 $a<b$。记 $o(z)=z/(1-z)$ 和 $d_i=K_i/L_i$。

自给时，两部门收入份额等于家庭支出份额，因此资本获得收入的 $\bar\alpha$。本国的租金工资比为 $\rho_i^A=o(\bar\alpha)/d_i$。若两种商品的单位成本都等于价格，价格比满足

$$
\frac{p_H}{p_B}=\frac{A_B}{A_H}\rho^{b-a}.
$$

自给时取本国 $\rho_i^A$。贸易时以 $\rho$ 表示世界相对价格，求解中允许各国实际租金工资比与它不同。令 $l_i=o(a)/d_i$、$h_i=o(b)/d_i$。

- 在 $l_i<\rho<h_i$ 时，本国生产两种商品，$r_i/w_i=\rho$。资本收入份额 $\lambda_i=\rho d_i/(1+\rho d_i)$，资本密集品的产值份额为 $s_i=(\lambda_i-a)/(b-a)$。
- 在 $\rho\le l_i$ 时，本国只生产 $B$，取 $s_i=0$，$r_i/w_i=l_i$。在 $\rho\ge h_i$ 时只生产 $H$，取 $s_i=1$，$r_i/w_i=h_i$。若恰落在边界，未生产商品也能以市场价收支相抵。`solver.production` 分别用 `diversified`、`specialized` 和 `boundary` 区分生产两种、严格专业化、边界上只生产一种。
- 如果 $\rho_0=o(\bar\alpha)\sum_iL_i/\sum_iK_i$ 处于两国的闭区间 $[l_i,h_i]$ 内，它就使世界市场出清。两国此时的工资和租金分别相同。两国都严格专业化时，不能预先要求要素价格相等。

其余情况以两国自给时的 $\rho_i^A$ 为端点求解 $\sum_i(s_i-\beta)I_i=0$。定义 $F_i(z)=(K_i/z)^z(L_i/(1-z))^{1-z}$、$w^*=p_B A_B/\rho^a$。将各国超额供给价值除以正数 $w^*\rho^a$ 后，分段表达式为

$$
E_i(\rho)=
\begin{cases}
-\beta F_i(a) & \rho\le l_i,\\
\frac{(1-\bar\alpha)K_i\rho-\bar\alpha L_i}{(b-a)\rho^a} & l_i<\rho<h_i,\\
(1-\beta)F_i(b)\rho^{b-a} & \rho\ge h_i.
\end{cases}
$$

各段连续衔接，第一段为负常数，后两段严格递增。各国在自身自给点取零。若两国资本劳动比不同，世界超额供给在较低自给点为负，在较高自给点为正。两国都处在第一段时，世界超额供给严格为负。当有一国离开第一段后，总和就严格递增。因此在本设定下恰有一个使市场出清的世界相对价格。程序先检查两国的分工边界，再在变号区间二分。

## 命题与适用范围

当两种商品资本份额不同，两国资本劳动比也不同时，资本相对丰裕国的自给 $\rho_i^A$ 较低。世界 $\rho$ 处于两国自给点之间，故该国 $s_i>\beta$，净出口资本密集品。上述推导已包含专业化。相同技术、相同支出份额以及无摩擦的商品贸易都是这里的假设。这个结论不能直接用来解释存在技术差异、关税或跨境要素收入的经济。国别代表性家庭获得的福利变化也不能识别国内不同要素所有者的得失。

资本劳动比相同且 $a<b$ 时，两国自给价格相同，贸易量为零。若两种商品的资本份额相同，价格比由生产率比决定，产值可在行业间重新分配。此时程序报告 `trade_pattern=indeterminate`，展示无贸易的一个可行解。核验器也接受符合原始条件的其他分工。这两种持平情形的严格出口命题均记为 `holds=null`。

## 核验与计算精度

编译结果展开 38 个变量和 38 条参与闭合的条件，另列预算、技术、零利润、未进入行业的成本不等式和市场加总等核验行。计价物市场从闭合方程中省去，仍逐项核验。方程数相等本身不能保证解唯一。每个自由贸易方程的 `id` 均可在 `checks.residuals` 找到。自给时额外要求两国每个行业净出口为零，并各自归一化计价物。

程序用有理数比较密集度、丰裕度和共同生产区间的边界，求幂和区间搜索采用 100 位十进制有效数字。专业化时用供求两项最大绝对值归一化，定位边界或二分时的相对残差目标为 $10^{-70}$。输出转成双精度后由独立核验器按原始条件计算残差，阈值为 $10^{-10}$。一般按等式两边绝对值的最大值缩放，福利的尺度至少为 1，净出口定义还考虑产出和消费的规模。极近边界时，打印出的价格可能相同，即使内部计算可以区分两个分支。数值核验只对所给参数和容差有效。

## 理论背景

有关要素丰裕度、两种商品同时生产的条件与要素价格均等化，参见 Ronald W. Jones 的 [Heckscher–Ohlin Trade Theory](https://courses.cit.cornell.edu/econ6100/JonesHecksherOhlin.pdf#page=3)。本页的参数、计算方法和反事实由项目设定，便于从单位成本和市场出清逐步复算。
