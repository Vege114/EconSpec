# 附录（五）、（六）的数据外部性

论文给出了两种机制和边际条件，没有随附数值表。下面是[复算程序](../econspec/externalities.py)在表 1 的基础上**另设参数**的实验，目的是区分市场和计划者考虑的成本。均衡核验采用自设函数对应的条件。

## 算力与隐私

附录（五）允许隐私损失依赖生产算力、创新算力和数据。本例设

$$
C(d,K_1,K_2)=\frac{\phi}{2}d^2(1+K_1+K_2)^\lambda.
$$

$\lambda=-1$ 表示算力有助于保护隐私，$\lambda=1$ 表示算力放大隐私风险。因两部门算力的偏导都为 $C\lambda/(1+K_c)$，式（A.20）中的两项相消，给定 $s$ 的创新算力份额仍可按基准条件求。式（A.17）与（A.19）可写为

$$
\frac{ar\eta_2+b\eta_1}{s}
+\mathbf{1}_{P}\frac{\lambda C}{\chi_c(1+K_c)}
=\frac{2C}{s}+\frac{ar(1-\eta_2)+b(1-\eta_1)}{1-s}.
$$

权重 $a,b$ 与[基准模型](replication.md)相同，$\mathbf{1}_{P}$ 对计划者取 1，对市场取 0。市场消费者能控制自己提供的数据，未内部化算力变动对隐私的影响。设 $\lambda=0$ 可退回到表 2。

| $\lambda$ | 配置 | $d$ | $K_c$ | 创新份额 | $W$ |
|---:|---|---:|---:|---:|---:|
| −1 | 最优候选 | 2.8276 | 2.1724 | 46.64% | 2.0365 |
| −1 | 市场 | 2.6647 | 2.3353 | 29.37% | 1.9925 |
| 1 | 最优候选 | 1.5536 | 3.4464 | 44.43% | 1.2075 |
| 1 | 市场 | 0.9463 | 4.0537 | 24.66% | 1.0178 |

程序在 $(0,1)$ 内用 128 段网格寻找符号变化，再二分求驻点。`detected_roots` 只记录被找到的根。计划者报告已找到的候选中福利最高者，市场发现多个根时会提示。网格不能排除切触根或遗漏的其他分支，任意 $\lambda$ 下的唯一性与全局最优性没有得到证明。

## 未明确产权的数据

附录（六）把外生数据 $\widehat D$ 视为即产即用，不占额外存储，也不给家庭带来收入。普通数据仍由家庭自愿提供。中间品和创新分别乘上 $(1+\widehat D)^{\widehat\eta_1}$、$(1+\widehat D)^{\widehat\eta_2}$。计算时用后一项更新创新函数与进入份额，按（A.21）、（A.22）求解市场，再将前一项用于恢复消费。评价福利时再扣除外部损失。

$$
W=\ln c-\phi d^2/2-\widehat\phi\,\widehat D^2/2.
$$

设 $\widehat\eta_1=\widehat\eta_2=0.3,\ \widehat\phi=0.1$。当 $\widehat D$ 从 0 依次变为 1、4、8，市场福利从 1.6974 变为 2.0378、1.8241、−0.2213。共享数据量略有增加。外部隐私成本对给定 $\widehat D$ 是常数，只影响福利，改变其系数不改变市场投入。

```python
from econspec.data_compute import Parameters
from econspec.externalities import solve_privacy, solve_uncontrolled

p = Parameters()
for exponent in (-1, 0, 1):
    for regime in ("planner", "market"):
        z = solve_privacy(p, regime, exponent=exponent)
        print(exponent, regime, z["W"], z["detected_roots"])
for D in (0, 1, 4, 8):
    z = solve_uncontrolled(p, D_hat=D, eta1_hat=0.3, eta2_hat=0.3, phi_hat=0.1)
    print(D, z["d"], z["W"], z["residual"])
```
