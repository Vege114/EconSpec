# 图 9 复现说明

谢丹夏、魏文石、李尧《数据与算力经济：一个数字经济的一般均衡理论》第 51–52 页与网络版附录（七）在生产和创新中都加入了直接劳动。下面记录数值重建采用的条件及可检验的差异。

## 直接运行

```python
from econspec.data_compute import Parameters
from econspec.digital import solve_digital

p = Parameters(chi_s=0.5, chi_c=0.5)
for regime in ("planner", "market"):
    q = solve_digital(p, regime, intensity=0.4, beta2=0.5)
    print(regime, q["L_1"], q["L_2"], q["W"], q["W_chart"], q["residual"])
```

`intensity` 表示横轴 $\beta_1$，图中区间为 $[0.2,0.8]$。两部门的数字化程度均可取 $(0,1]$。取 $\beta_1=\beta_2=1$ 时，两部门只直接使用数据和算力，模型退化为表 2 的结构。此时需同时用 `Parameters()` 恢复表 1 的参数。

## 图中未列出的参数

正文给出表 1 的基准参数，图 9 及附录（七）未列出这张图的全部取值。保留 $\eta_1=\eta_2=0.65$ 等设定，假定 $\chi_s=\chi_c=\chi$，从资源约束和创新部门的劳动、算力边际收益相等可得

$$
\chi=\frac{1-L_1-L_2}{d+K_c},\qquad
\beta_2=\frac{\chi K_c\kappa_{c2}}{\chi K_c\kappa_{c2}+(1-\eta_2)L_2}.
$$

在 $\beta_1=0.8$ 的社会最优曲线上，近似读得 $L_1=0.185,\ L_2=0.075,\ d=0.91,\ K_c=0.57,\ \kappa_{c2}=0.092$，对应 $\chi\approx0.50,\ \beta_2\approx0.50$。据此将两项单位劳动投入均改成 0.5，并固定 $\beta_2=0.5$。这些值由图推断，原文表 1 的两项单位劳动投入为 0.2。求解器不会暗改传入的参数。

## 均衡与福利

令 $M=N+\Delta N$、$r=\Delta N/M$、$u=\beta_1$、$b=\beta_2$，并写 $(e_d,e_c,e_\ell)=(b\eta_2,b(1-\eta_2),1-b)$。从附录给出的生产函数和对称的 CES 最终品聚合器得

$$
\Delta N=N^\theta d^{e_d}K_{c2}^{e_c} L_2^{e_\ell},\qquad
\Gamma'=\frac{1}{\gamma-1}+u\eta_1,
$$

$$
W=\Gamma'\ln M+u\eta_1\ln d+u(1-\eta_1)\ln K_{c1}+(1-u)\ln L_1-\frac{\phi d^2}{2}.
$$

设社会最优时 $(a,h)=(\Gamma',1)$，市场均衡时 $(a,h)=(1/\gamma,1-1/\gamma)$。用 $\lambda$ 表示劳动的边际价值，市场下为工资与消费的比值。条件为

$$
\begin{aligned}
\lambda L_1 &= h(1-u), &\lambda L_2 &= ar e_\ell,\\
\lambda \chi_c K_{c1} &= hu(1-\eta_1), &\lambda \chi_c K_{c2} &= ar e_c,\\
\lambda L_s &= hu\eta_1+ar e_d-\phi d^2, &L_s &= \chi_s d.
\end{aligned}
$$

给定 $r$，记 $A=hu\eta_1+ar e_d$、$B=h(1-u)+hu(1-\eta_1)+ar(e_c+e_\ell)$。令 $s=L_s$，由劳动出清解

$$
A/s-B/(1-s)-\phi s/\chi_s^2=0,\qquad \lambda=B/(1-s).
$$

按上式计算各部门投入，再在 $t=\ln(\Delta N/N)$ 上二分求解创新恒等式。`residual` 取劳动出清、对数创新恒等式和上述五个边际条件的最大绝对残差。`tests/test_digital.py` 另外逐品种还原产出与消费，并核对原始边际收益。

### 附录的两种市场劳动写法

附录 III-4 列出生产部门劳动收益时含因子 $1-1/\gamma$，下方命题第三行左侧未保留该因子。默认计算按上方边际收益式保留。设 `literal=True` 可改用命题第三行，即仅把 $\lambda L_1$ 改为 $1-u$。在 $\beta_1=0.5$ 时，市场 $L_1$ 分别为 0.5130 和 0.6347，图示约 0.51。`production_wedge` 记录 $\lambda L_1-h(1-u)$，用于区分两种条件。附录 III-5 的式（A.23）、（A.24）对应两部门完全数字化的特例，未作为额外约束。计划者算力分配式中使用计划者自己的 $\kappa_{c2}$。

### 右下角的福利曲线

按附录定义计算的福利 `W` 呈 U 形，水平低于图示。为定位差异，固定所有投入，在**事后计算福利**时把 $\Delta N$ 中 $L_2$ 的指数从 $1-\beta_2=0.50$ 改为 $1-\eta_2=0.35$。这给出一个与图形相容的候选解释

$$
\widetilde{\Delta N}=N^\theta d^{e_d} K_{c2}^{e_c} L_2^{1-\eta_2},\qquad
\widetilde W = W+\Gamma'\ln\frac{N+\widetilde{\Delta N}}{N+\Delta N}.
$$

| $\beta_1=0.4$ | 图中约值 | `W` | `W_chart` |
| --- | ---: | ---: | ---: |
| 社会最优 | −0.6053 | −0.6455 | −0.6052 |
| 市场均衡 | −0.6188 | −0.6495 | −0.6186 |

`delta_N_chart`、`W_chart` 仅供读图诊断，不进入任何均衡条件。图像精度有限，且 $\eta_1=\eta_2$，无法据此唯一确定原作的计算程序。做福利分析应读取 `W`。在上述推断参数下，$\beta_1$ 从 0.2 升至 0.8 时，模型福利差从约 0.00062 增至 0.02099。若采用图形诊断的计算方法，两个差值约为 0.00448 和 0.03565。
