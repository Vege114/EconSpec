# 提高缴费率会让哪一代受益？

把[代际算例](../examples/generations.json)的基准缴费率设为 10%，改革缴费率设为 15%，两套制度均从第 0 期起永久实行。若资本弹性为 $1/5$，按[数值模型](olg.md)计算，第 0 期出生者的消费等价变化约为 **+0.967%**，稳态代表代约为 **−0.433%**。只看稳态会错过这个反例。

[Lean 程序](../formal/Pension.lean)可以在这组参数下验证第 0 代受益的**方向**。给定两套制度满足下文的价格、家庭预算、欧拉方程和资本积累条件，它会对两期消费乘积给出严格分离的有理数界。两项百分数、稳态方向、交点位置及交点唯一性均在这份证明的范围以外。

## 在本地核对

下面的命令从原示例生成新文件。使用新目录和文件名，以免覆盖已有研究。

```sh
python3 - <<'PY' > pension-impact.json
import json
from pathlib import Path
m = json.loads(Path("examples/generations.json").read_bytes())
m["parameters"].update(alpha="1/5", baseline_tax="1/10", payroll_tax="3/20")
print(json.dumps(m))
PY
python3 -m econspec solve pension-impact.json
python3 -m econspec certificate pension-impact.json --check --output output/pension-proof
python3 -m econspec replay output/pension-proof/certificate.json
```

加上 `--check` 时需要 Lean 4.24.0。输出目录包含 `Pension.lean`、`Instance.lean`、`lean-toolchain` 和 `certificate.json`。也可以用 MCP 的 `export_certificate` 或 `check_certificate`，输入 `{"model": ...}`。前者只生成源码和有理数计算，`status` 为 `unchecked`。

读记录时分别检查以下字段。

| `result` 中的字段 | 怎样判断 |
| --- | --- |
| `status` | `checked` 表示实际运行了 Lean 并审计公理。重放只运行从输入重新生成的程序 |
| `solution.initial_old_sign` | 初代老人消费等价的符号。正、零、负对应 `positive`、`zero`、`negative` |
| `solution.birth_zero` | `separated` 表示两套制度的消费乘积区间分离。`unresolved` 附原因，此时不给第 0 代符号 |
| `evidence.birth_zero` | 必须是 `proved_conditional` 才表示内核已检查第 0 代符号。仅核验其余定理时仍是 `undetermined` |
| `binding.theorems`、`axioms` | 基础证书审计 24 项。界分离时增加两套制度的区间条件、四个乘积界、区间分离和第 0 代消费等价方向，共 29 项 |

## 当期收支与初代老人

令 $G=1+n>0$。每名工人缴费 $\tau w$，每名退休者领取 $G\tau w$。因工人数为退休人数的 $G$ 倍，`payg` 证明两项总额相同，两套制度可各自有不同的工资。

改革日的初始资本相同，故两边的初始产出 $Y_0>0$ 相同，工资为 $(1-\alpha)Y_0$。初代老人的资本收入为 $G[(1-\delta)k_0+\alpha Y_0]$，两边相抵。`old_change` 和 `old_equivalent` 给出

$$
c^o_{0,1}-c^o_{0,0}=G(\tau_1-\tau_0)(1-\alpha)Y_0,\qquad
\operatorname{sign}(e_{\rm old})=\operatorname{sign}(\tau_1-\tau_0).
$$

示例中 $G(\tau_1-\tau_0)=1/16$，所以每位初代老人增加的消费等于初始工资的 $1/16$。

## 完整一生的判据

对一名年轻人，令 $c,d$ 依次为年轻和退休消费，$R$ 为下一期储蓄总回报倍数，$b$ 为下一期养老金。`lifetime_budget` 由两期预算消去储蓄，得到 $c+d/R=H$，其中 $H=(1-\tau)w+b/R$。再用欧拉方程 $d=\beta R c$，得到 $(1+\beta)c=H$ 和 $(1+\beta)d=\beta RH$。

当 $\beta=1$，两期对数效用排序等同于消费乘积排序。`product_optimum` 证明满足这些条件的选择在相同现值预算线上唯一地最大化乘积。`cohort_sign` 根据 $(1+e)^2c_0d_0=c_1d_1$ 和 $1+e>0$ 证明

$$
e>0 \quad\Longleftrightarrow\quad R_1 H_1^2>R_0 H_0^2.
$$

此处下标表示不同制度。Lean 使用正的总消费等价倍数与乘积的代数定义，未形式化实数对数和指数运算。

## 用有理区间比较第 0 代

写 $\alpha=p/q$，令 $u^q=k_0$，$z^q=k_1$，二者均取正值。定义 $w(u)=(1-\alpha)A u^p$ 和 $R(z)=1-\delta+\alpha A/z^{q-p}$。当 $\beta=1$，第 0 代的储蓄为 $G z^q$，欧拉方程和预算要求

$$
2G z^q+\frac{G\tau w(z)}{R(z)}=(1-\tau)w(u).
$$

给定制度，左侧随 $z$ 不减，右侧随 $u$ 不减。[生成器](../econspec/pension_proof.py)用分数运算找出初始根区间和两个下一期根区间。`Inputs.required_mono` 与 `impact_bounds` 逐项核对上述单调性、两个端点的严格不等式和年轻消费的正下界。两套制度可有不同的 $z$。将工资下界与未来资本上界组合得到消费乘积下界，反向组合得到上界。数值求解器没有向这一过程提供候选或待检验的福利符号。

| $\alpha=1/5$ 时的制度 | $c\,d$ 下界，向下取整 | $c\,d$ 上界，向上取整 |
| --- | ---: | ---: |
| 缴费 10% | 14.27622 | 14.27646 |
| 缴费 15% | 14.55373 | 14.55396 |

核验使用记录中的精确分数。生成的 `impact_ce` 在有序域及有理数嵌入下证明，任何满足两套制度条件的第 0 代配置都具有该符号。它不构造均衡，也不证明均衡存在。对 $\alpha=1/3$，同一程序验证方向相反。这里的界覆盖给定参数下的内生根，不能用来外推到两次试验之间的整个弹性区间。

第 0 代的区间检验限于 $\beta=1$ 且约分后的分母 $q\leq12$，以控制内核有理幂运算量。两税率相同、根超出搜索范围、无法保住正消费下界或区间重叠时，生成器保留未决状态。完整的[复核测试](../tests/test_pension_proof.py)包括修改税率、指数、区间端点和乘积界后的拒绝用例。
