# 运输成本下降，哪些企业会退出，哪些开始出口？

[示例文件](../examples/melitz.json)让三个对称国家同时降低冰山贸易成本。原来交付一单位货物要发出 1.5 单位，现在只要发出 1.2 单位。每个出口目的地仍需耗费两单位固定劳动。企业先支付进入成本，得知自己的生产率后再选择退出、仅内销，或内销并出口。

在这个教学算例中，**国内生存门槛上升，出口门槛下降**。生产率为 1.6 的企业从仅内销转为退出，生产率为 2 的企业仍只内销，生产率为 3 的企业开始出口。生产率为 4 的企业在两种情景下都出口。所有企业自身的技术都没变，行业生产率随存活企业构成和销售份额而变。

| 每个国家的稳态结果 | 基准 `baseline` | 改革 `policy` |
| --- | ---: | ---: |
| 国内生存门槛 `domestic_cutoff` | 1.564279 | 1.649959 |
| 出口门槛 `export_cutoff` | 3.318337 | 2.800073 |
| 新进入者开始生产的概率 | 16.7010% | 13.4930% |
| 在产企业中出口的比例 | 4.9383% | 12.0563% |
| 在产企业规模 | 167.010309 | 134.929724 |
| 出口企业规模 | 8.247423 | 16.267569 |
| 出口销售总额 | 197.938144 | 390.421655 |
| 按厂门销售额加权的行业生产率 | 2.570547 | 2.856696 |
| 计入运输损耗的交付生产率 | 2.309511 | 2.550006 |
| 消费者可得品种规模 | 183.505155 | 167.464862 |
| 人均福利 | 20.857052 | 21.999450 |

品种规模有所减少，交付生产率提高的幅度足以抵消这种损失。价格指数从 0.047945 降至 0.045456，人均福利增加约 **5.4773%**。模型以消费品指数衡量福利，品种和企业采用可连续变化的规模。

## 运行、编辑与复验

```sh
python3 -m econspec validate examples/melitz.json
python3 -m econspec compile examples/melitz.json
python3 -m econspec solve examples/melitz.json
python3 -m econspec export examples/melitz.json > melitz-record.json
python3 -m econspec replay melitz-record.json
python3 -m unittest tests.test_melitz
```

`candidate.comparison.intervals` 把生产率分布按两种政策的门槛共同分段。区间左闭右开，最后一段的 `upper` 为 `null`，表示没有上界。并列时选择生产或出口，连续分布下边界概率为零。`draw_share` 的分母为所有事前抽样。示例中，两种政策下均不生产的抽样占 83.2990%，由仅内销转为退出占 3.2081%，由仅内销转为同时出口占 0.8020%。若改用基准下在产企业作为分母，后两组分别占约 19.21% 和 4.80%。这些比例比较相同生产率在两个稳态中的选择，不含过渡期的企业追踪数据。

在 `parameters` 中可以输入十进制数或分数字符串。

| 字段 | 经济含义及取值范围 |
| --- | --- |
| `labor`、`partners` | 每国劳动禀赋 $L>0$，外国目的地数 $n$ 为正整数 |
| `sigma` | 品种间替代弹性 $\sigma>1$，记 $s=\sigma-1$ |
| `minimum`、`shape` | 帕累托分布下界 $m>0$、形状参数 $k>s$，后者保证 CES 矩有限 |
| `fixed_labor` | 每期在产企业固定用工 $f>0$ |
| `export_labor` | 每期每个出口目的地的摊销用工 $f_x\ge0$ |
| `entry_labor` | 知道生产率之前支付的沉没用工 $f_e>0$ |
| `exit_rate` | 每期生产结束后外生退出概率 $0<\delta\le1$ |
| `baseline_iceberg`、`iceberg` | 基准和改革的冰山系数 $\tau\ge1$，支持正反两种调整及不变对照 |

把 `export_labor` 改为 0 可观察全部企业出口时的共同门槛。把 `entry_labor` 从 2 改到 20 可观察所有抽样都开始生产、但只有部分企业出口的情况。把两项冰山系数设为相同值，所有变化量都应为零。

## 原文及本项目的设定

根据 [Melitz（2003）发表于 *Econometrica* 的论文](https://doi.org/10.1111/1468-0262.00467)，各国劳动供给固定，工资归一为 1，消费者有 CES 偏好，各品种厂商在垄断竞争下定价。本文采用[原文第 6 节](https://melitz.scholars.harvard.edu/sites/g/files/omnuum5906/files/melitz/files/aggprod_ecma.pdf#page=14)的对称国家和无额外贴现假设。若一次性出口投资为 $f_{ex}$，每期用工口径为 $f_x=\delta f_{ex}$。降冰山成本实验对应[第 8.2 节](https://melitz.scholars.harvard.edu/sites/g/files/omnuum5906/files/melitz/files/aggprod_ecma.pdf#page=23)。

原文用一般的连续分布。这里额外采用帕累托抽样 $\Pr(\phi\ge z)=(m/z)^k$，$z\ge m$。参数、具体政策幅度、下界约束及分段表由 EconSpec 设定，表中数值供复算练习。对称性意味着企业要么服务所有外国市场，要么只服务本国。非对称收入、不同双边成本、进入过渡期和企业内部生产率演进超出这个模型的范围。

### 定价、进入和两道门槛

记价格加成为 $\mu=\sigma/s$。按[原文式 (2)–(5)](https://melitz.scholars.harvard.edu/sites/g/files/omnuum5906/files/melitz/files/aggprod_ecma.pdf#page=5)、[式 (15)–(16)](https://melitz.scholars.harvard.edu/sites/g/files/omnuum5906/files/melitz/files/aggprod_ecma.pdf#page=14)，内销价格为 $\mu/\phi$，出口交付价格为 $\tau\mu/\phi$。国内销售额、单一国外目的地的销售额和营业利润为

$$
r_d(\phi)=L(P\phi/\mu)^s,\quad
r_x(\phi)=\tau^{-s} r_d(\phi),\quad
\pi(\phi)=r_d(\phi)/\sigma-f+n\max\{0,r_x(\phi)/\sigma-f_x\}.
$$

以 $d,x$ 分别表示国内生存和出口门槛。当 $m<d<x$ 时，$r_d(d)/\sigma=f$，$r_x(x)/\sigma=f_x$，得到[式 (19)](https://melitz.scholars.harvard.edu/sites/g/files/omnuum5906/files/melitz/files/aggprod_ecma.pdf#page=17)的 $x=d\tau(f_x/f)^{1/s}$。如果 $x=d$，最低生产率企业的出口利润可以为正，国内利润可以为负，需检查合计利润。如果 $d=m$，最低生产率企业也可以赚取正的合计利润。编译器对所有情形给出统一的互补条件。

$$
0\le d-m\perp\pi(d)\ge0,\qquad
0\le x-d\perp r_x(x)/\sigma-f_x\ge0.
$$

记 $p=(m/d)^k$ 为进入后生产的概率，$p_x=(d/x)^k$ 为生产后出口的概率。存活期间生产率固定，平均每期营业利润为 $\bar\pi$，所以事前自由进入要求 $p\bar\pi/\delta=f_e$。在产企业规模 $M$ 与每期进入规模 $M_e$ 满足 $p M_e=\delta M$。两者合起来得到 $M\bar\pi=M_e f_e$。在稳态中总利润支付进入投资用工，家庭消费支出等于 $L$。[原文第 6.3–6.4 节及式 (21)](https://melitz.scholars.harvard.edu/sites/g/files/omnuum5906/files/melitz/files/aggprod_ecma.pdf#page=18)

### 如何求解

令 $H=k/(k-s)$，$b=\tau^{-s}$，$A=r_d(d)/\sigma$，$T=f_x/b$。当不受抽样下界影响时，边际企业的总利润为零。得到

$$
A=\min\{f,(f+nf_x)/(1+nb)\},\quad
p_x=\begin{cases}(A/T)^{k/s}& A<T,\\
1& A\ge T,\end{cases}\quad
p=\frac{\delta f_e}{(H-1)(f+np_xf_x)}.
$$

若 $p\le1$，取 $d=mp^{-1/k}$。若上式给出 $p>1$，实际取 $d=m$、$p=1$。先检验所有企业出口时的 $A=(\delta f_e+f+nf_x)/(H(1+nb))$ 是否达到 $T$。否则用二分法求严格递增方程 $HA-f+nf_x(H-1)(A/T)^{k/s}=\delta f_e$，并更新 $p_x$。

最后由 $x=dp_x^{-1/k}$，$P=(\mu/d)(\sigma A/L)^{1/s}$，$M=L/[\sigma HA(1+np_xb(x/d)^s)]$ 恢复两道门槛、价格和在产企业规模。程序分别计算固定生产用工、出口用工、进入投资用工及包含冰山损耗的变动用工。四项合计必须等于劳动禀赋。

### 如何区分生产率指标

定义无条件尾部矩和销售加权矩

$$
I_j(z)=\int_z^\infty\phi^j\,dG(\phi)=\frac{k}{k-j}(m/z)^kz^j,\qquad
J_j=I_j(d)+n\tau^{-s}I_j(x).
$$

- `domestic_productivity` 为 $[I_s(d)/p]^{1/s}$，涵盖本国所有在产企业。`export_productivity` 为 $[I_s(x)/I_0(x)]^{1/s}$，仅涵盖出口企业。示例中的出口企业平均生产率下降，因为较低生产率的企业开始出口。
- `industry_productivity` 采用[附录 D.3 式 (D.2)](https://melitz.scholars.harvard.edu/sites/g/files/omnuum5906/files/melitz/files/aggprod_ecma.pdf#page=27)，选择 $h(\phi)=-1/\phi$，以国内及国外合计销售额为权重，取厂门生产率的调和平均 $J_s/J_{s-1}$。
- `delivered_productivity` 采用[第 6.2 节和式 (17)](https://melitz.scholars.harvard.edu/sites/g/files/omnuum5906/files/melitz/files/aggprod_ecma.pdf#page=16)，把进口品生产率按运输损耗折算。令 $M_t=M(1+np_x)$，则 $\tilde\phi_t=[MJ_s/(M_tp)]^{1/s}$。人均福利为 $W=1/P=M_t^{1/s}\tilde\phi_t/\mu$。

### 独立核验

求解器使用条件平均销售额。核验器从候选价格和门槛出发，按原始需求积分，检查两项门槛条件、事前利润积分、企业进入退出平衡、各类生产率、劳动配置和价格指数。它还在存活与出口两处切换点分别积分，检查应该处在哪个分支，再逐段核对政策前后的选择、区间是否完整和概率总和。即使当期仅内销的企业占比小于残差容差，也不能把它们归入全部出口。测试另用 Simpson 数值积分从单个品种的交付需求重算销售、利润和变动用工，不调用闭式矩函数。

```python
import json
from pathlib import Path
from econspec import call_tool

model = json.loads(Path("examples/melitz.json").read_text())
point = call_tool("solve_equilibrium", {"model": model})["candidate"]
point["policy"]["export_cutoff"] *= 1.01
audit = call_tool("verify_melitz", {"model": model, "candidate": point})
assert not audit["valid"]
print(audit["residuals"]["policy.export_zero_profit"])
```

内部使用 80 位十进制精度，输出为双精度数值，冰山系数保留分数。变化量按已公布水平计算，`welfare_gain` 用改革水平除以基准水平再减一。普通等式用左右差除以两侧绝对值的较大者，同为零记为零，最大绝对残差须不超过 $10^{-10}$。当门槛、尾部概率或福利变化无法可靠表示时，程序可返回 `numeric_range`。通用入口负责参数校验、编译结果展示、导出与重放，条件均值、门槛切换与积分核验均由[专用模块](../econspec/melitz.py)实现。这里未给出 Lean 证明。
