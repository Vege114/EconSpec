# 创新算力补贴的财政与局部方向证明

[政策模型](policy.md)的表 1 校准给出一个看似矛盾的结果。**在零补贴处，边际增加创新算力补贴会使数据共享下降、创新算力上升、福利上升。** [Fiscal.lean](../formal/Fiscal.lean) 的 `table_welfare` 证明了这一局部判断的代数部分。前提是配置满足内点条件、进入技术的整数幂关系，且沿补贴率变化的响应满足下文列出的线性化方程和福利链式法则。

证明用任意有序域中的等式与不等式，不调用数值求解器。它没有证明实数解的存在性、可微性或某个有限补贴区间内的福利增益。判断 25% 补贴的效果、寻找福利交点仍需另行计算。

## 税款如何回到家庭预算

设两类算力的购买价为 $p_1=p_K$ 和 $p_2=(1-\tau)p_K$。按供给价与购买价之差计算政府支出 $G_i=(p_K-p_i)K_i$。在总劳动为 1 时，算力供给者收取的款项满足

$$
G_1=0,\quad G_2=\tau p_K K_2,\quad
p_1K_1+p_2K_2+G_2=w(1-s).
$$

`Account.Flows` 的假设包括劳动出清、算力定价、产品收入分解、中介零利润以及创新部门的数据和算力支出条件。创新的两笔支出合计为 $\pi\Delta N$，因此全部利润 $(N+\Delta N)\pi$ 扣除进入成本后，家庭收到 $N\pi$。

保留任意税额 $T$，上述条件已能推出

$$
c+T-(w+N\pi+p_d d)=T-G_2-G_1.
$$

左侧是家庭支出减收入，右侧是财政结余。加入当期定额税规则 $T=\tau p_K K_2$，二者同时归零。这一推导没有把家庭预算当作前提。

| Lean 定理 | 对应的检验 |
| --- | --- |
| `settlement`、`ownership` | 算力付款、财政补足和利润归属 |
| `budget_identity`、`balanced_budget` | 任意税额下的残差恒等式、实施定额税后的双重平衡 |
| `zero_accounts` | 零补贴下价格统一，税款与两项补贴为零，恢复式（2）与（9） |
| `aggregate_to_focs`、`zero_focs` | 由三项劳动支出条件得到政策方程，零补贴时与式（17）、（18）等价 |

这里的“恢复”指方程和收支。比较求解器在零补贴下返回的全部数值见[政策回归测试](../tests/test_policy.py)。

## 共享量何时上升

记 $s$ 为存储劳动，$j=\chi_c K_2$ 为创新算力劳动，$u=\chi_c K_1$ 为生产算力劳动，$s+j+u=1$。定义

$$
q=1-\tau,\quad a=1/\gamma,\quad b=1-a,\quad
A=b\eta_1,\quad B=b(1-\eta_1),\quad \eta=\eta_2,\quad
H=\phi/\chi_s^2,\quad r=\Delta N/(N+\Delta N),\quad v=w/c.
$$

`Interior` 要求 $A,a,q,s,j,u,v$ 为正，$0<\eta,r<1$，$H\ge0$，并满足资源约束及三条支出关系

$$
sv+Hs^2=A+a\eta r,\qquad uv=B,\qquad qjv=a(1-\eta)r.
$$

沿同一组原始参数改变 $\tau$。用撇号表示对 $\tau$ 的导数，设 $x=s'/s$、$y=j'/j$、$t=r'$、$z=v'$。由于单位成本不变，$x=d'/d$，$y=K_2'/K_2$。`Response` 把以下四条线性化方程作为前提

$$
\begin{aligned}
t&=r(1-r)[\eta x+(1-\eta)y],\\
sz+(sv+2Hs^2)x&=a\eta t,\\
uz&=v(sx+jy),\\
qjz+qjvy-jv&=a(1-\eta)t.
\end{aligned}
$$

消去 $t,z$。令 $P=u(A+Hs^2+a\eta r^2)$、$Q=ua(1-\eta)r^2$、$F=ua\eta(1-\eta)r(1-r)$。两个未知量 $x,y$ 的方程为

$$
\begin{aligned}
(P+F+vs^2)x&=(F-vsj)y,\\
(Q+F+qvj^2)y-(F-qvsj)x&=ujv.
\end{aligned}
$$

系数行列式展开后为

$$
PQ+(P+Q)F+(P+F)qvj^2+(Q+F)vs^2+(1+q)Fvsj>0.
$$

所以 $y>0$。由创新支出条件，$F-vsj=vj[q\eta(1-r)u-s]$，故 `sharing_direction` 给出

$$
\operatorname{sgn}(d')=\operatorname{sgn}\big(q\eta(1-r)u-s\big).
$$

`downward_crossing` 还证明，当括号内为零时，$x=0$、$t>0$，且该判据的形式导数为负。这个局部结论不保证零点一定存在。

## 福利与共享量为何可能反向变化

`WelfareSlope` 使用 $b\Gamma=a+A$ 和 $W=\ln c-Hs^2/2$ 的链式法则。把三项支出条件代入后，`welfare_identity` 给出

$$
qbW'=q(A r\eta +aHs^2)x+r(1-\eta)(qA-\tau a)y.
$$

`welfare_direction` 因而给出两个充分条件。若共享判据非负且 $qA>\tau a$，福利局部上升。若共享判据非正且 $qA<\tau a$，福利局部下降。两项方向相反时需要比较大小。

### 表 1 的零补贴点

取 $A=39/100$、$B=21/100$、$a=2/5$、$b=3/5$、$\eta=13/20$、$H=5/2$、$q=1$、$\Gamma=79/60$。支出关系给出

$$
1/3<s<9/20,\quad u>33/100,\quad j>7r/50.
$$

由于 $N=1$、$\chi_s=\chi_c=1/5$，令 $X=5s(1-r)/r$、$Y=5j(1-r)/r$。`TableEntry` 使用进入技术升至二十次幂的结果 $X^{13}Y^7=1$。若 $r\le1/4$，上式的边界要求 $X>5$、$Y>1/2$，则 $X^6(XY)^7>1$，矛盾。因此 $r>1/4$，共享判据严格为负。`table_sharing` 由此得到 $x<0<y$。

由联立方程还能推出 $220x+63ry>0$。此时

$$
1200 W'=(507r+2000s^2)x+273ry.
$$

因 $507r+2000s^2<912$ 且 $x<0$，右侧大于 $912x+273ry>0$。`table_welfare` 由此得到 $W'>0$。这说明零补贴处的福利改善可以与共享下降同时出现。

## 独立复验

在项目根目录用 Lean 4.24.0 执行

```sh
lean formal/Fiscal.lean
```

文件只导入 `Std`。13 个公开定理均在 `EconSpec.Fiscal` 命名空间中，各自的公理报告仅涉及 `propext`、`Classical.choice` 和 `Quot.sound`。证明只检查明示条件的代数推论。实数幂的转写、微分步骤、Python 实现及浮点残差仍需单独核对。
