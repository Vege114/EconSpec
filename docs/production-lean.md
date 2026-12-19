# 单户单企生产经济的 Lean 证书

[开发用例](../examples/production.json)中，家庭有 1 单位劳动、拥有企业全部利润，只消费最终品。企业以劳动生产最终品，技术为 $y=2\sqrt L$。以最终品计价，唯一均衡的工资与利润均为 1，产出与消费均为 2。

[Production.lean](../formal/Production.lean) 在有理数域中证明这类模型的一般结论。给定任意正生产率 $A$ 和正劳动禀赋 $e$，有理数均衡存在当且仅当存在正有理数 $r$ 使 $r^2=e$。此时均衡唯一，且

$$
L=e,\quad w=\frac{A}{2r},\quad y=Ar,\quad
\pi=we=\frac{Ar}{2},\quad c=y.
$$

例如，$A=3/7$、$e=9/25$ 时，$w=5/14$、$y=c=9/35$、$\pi=9/70$。若 $e=2$，常规求解器仍可返回含浮点数的配置。该实例超出有理数证书的范围。

## 从最优选择到方程

企业比较所有满足 $K,z\ge 0$ 且 $z^2\le A^2K$ 的有理数投入产出组合。这个集合允许自由处置产出，也包含 $K$ 没有有理平方根的可行组合。令 $t=A/(2w)$。对每个可行组合，

$$
A^2\big[(At-wt^2)-(z-wK)\big]
=w\big[(At-z)^2+(A^2K-z^2)\big]\ge 0.
$$

等号要求 $z=At$、$K=t^2$。这就证明了根变量 $t$ 的一阶条件 $2wt=A$ 与利润最大化等价，也说明程序检查的 $y^2=A^2L$、$2wy=A^2$ 足以排除次优方案。

家庭按最终品消费量给消费束排序。给定正工资和非负收入 $I$，在 $w\ell+c\le I$、$\ell,c\ge 0$ 的预算集中，最优选择是 $\ell=0$、$c=I$。企业利润全部归家庭，故收入为 $I=we+\pi$。劳动市场要求 $\ell+L=e$，最终品市场要求 $c=y$。

| Lean 定理 | 检查内容 |
| --- | --- |
| `firm_optimal_iff`、`firm_equations_iff` | 企业最优、根变量的一阶条件和两个多项式条件相互等价 |
| `household_optimal_iff` | 检查所有预算可行的替代消费束，推出需求 |
| `active_iff_equilibrium` | 即使从联立方程中删去家庭预算和劳动市场，仍可推出完整均衡 |
| `compiled_iff_equilibrium` | 用工资单位销售额 $R=y/w$，解 $R/2=e$ 并恢复其余变量，所得条件与完整均衡等价 |
| `equilibrium_exists_iff`、`equilibrium_unique` | 明确有理数均衡存在的条件，给出唯一性 |
| `certify` | 将模型、编译系数和实例配置与这些一般结论绑定 |

上述定理都位于 `EconSpec.Production` 命名空间中。

## 对照导出结果

| Lean 结构 | 各字段依次对应的经济量 |
| --- | --- |
| `Model` | 生产率 $A$、家庭劳动禀赋 $e$ |
| `State` | 工资、最终品价格、企业用工、产出、利润、家庭红利、收入、自用劳动、最终品消费 |
| `System` | 销售额方程系数、右端项、生产率平方、利润份额 |

在 [编译器](../econspec/static_compile.py) 输出的 `reduced_system` 中，`System` 取值依次来自 `matrix[0][0]`、`rhs[0]`、`productivity_squared[最终品]`、`profit_shares[家庭][最终品]`。开发用例的系数是 $(1/2,1,4,1)$。

使用 Lean 4.24.0，将导出的 `Instance.lean` 和 `Production.lean` 放在同一目录后运行

```sh
lean --version
lean -o Production.olean Production.lean
LEAN_PATH=. lean Instance.lean
```

成功时，`coefficients` 核对程序生成的系数，`quantities` 核对具体状态满足方程，`checked` 再由通用定理推出唯一竞争均衡。公理报告仅涉及 `propext`、`Classical.choice`、`Quot.sound`。将基准实例的销售额系数从 $1/2$ 改为 $1/3$，或仅将消费量从 2 改为 1，再次检查都应失败。

证书只覆盖一户一企、最终品价格等于 1、家庭只消费最终品、无额外容量约束的平方根技术。使用时仍需核对原模型的角色、计价物和变量映射。Python 解析器、显示方程的字符串、浮点近似和多部门求解器不在该证明范围内。
