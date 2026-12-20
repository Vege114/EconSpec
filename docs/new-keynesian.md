# 企业更常调价时，一次加息怎样传到产出和通胀？

[可编辑示例](../examples/new_keynesian.json)让中央银行的利率规则在第 0 季度意外上移 25 个基点。两种情景都从零通胀稳态出发，区别在于每季度有机会重新定价的企业占比。表中列出冲击当季相对无冲击路径的变化。

| 每季度可调价的比例 | 平均价格持续期 | 名义利率 | 预期实际利率 | 季度通胀率 | 产出缺口 |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 25% | 4 个季度 | +14.93 基点 | +16.16 基点 | −4.92 基点 | −0.2155% |
| 50% | 2 个季度 | +4.06 基点 | +7.35 基点 | −13.14 基点 | −0.0979% |

在这组教学参数下，调价机会增加使通胀对需求收缩的反应更大，产出缺口的降幅更小。通胀和产出回落又使央行按规则下调利率，所以两列名义利率的涨幅都小于 25 个基点。这里的 25 个基点是规则中外生项的变化。若把冲击持续性从 `1/4` 改为 `1/2`，在 50% 调价情景中名义利率反而下降约 4.76 个基点，同期预期实际利率仍上升约 4.76 个基点。

## 复算两条路径

在仓库根目录运行以下命令。

```sh
python3 -m econspec compile examples/new_keynesian.json
python3 -m econspec solve examples/new_keynesian.json
python3 -m econspec export examples/new_keynesian.json > monetary.json
python3 -m econspec replay monetary.json
python3 -m unittest tests.test_new_keynesian
```

`candidate.baseline.path` 为基准，`candidate.policy.path` 为改变调价概率后的反事实。`candidate.comparison[t]` 给出反事实减基准。每行含季度编号 `t`，原始结果以有理数字符串保存。将季度利率和通胀偏差乘以 10,000 得基点数，将对数产出缺口乘以 100 得近似百分数。表内数字均未年化。

以下代码会打印每季度的响应，随后单独降低央行对通胀的反馈系数。可将 `verify_new_keynesian` 的两个参数换成别人提交的模型和候选。

```python
import json
from fractions import Fraction
from pathlib import Path
from econspec import call_tool

model = json.loads(Path("examples/new_keynesian.json").read_text())
result = call_tool("solve_equilibrium", {"model": model})
candidate = result["candidate"]
audit = call_tool("verify_new_keynesian", {"model": model, "candidate": candidate})
assert audit["valid"]
for case in ("baseline", "policy"):
    print(case, "季度  名义利率(bp)  实际利率(bp)  通胀(bp)  产出缺口(%)")
    for row in candidate[case]["path"]:
        rates = [10000 * float(Fraction(row[k])) for k in ("nominal_rate", "real_rate", "inflation")]
        gap = 100 * float(Fraction(row["output_gap"]))
        print(row["t"], *(round(v, 5) for v in rates), round(gap, 6))

model["parameters"].update(phi_pi="4/5", phi_x=0)
passive = call_tool("solve_equilibrium", {"model": model})
assert passive["status"] == "indeterminate" and passive["candidate"] is None
print(passive["diagnostics"])
```

## 假设与输入

模型采用代表性家庭、线性劳动生产技术、垄断竞争和 Calvo 随机调价。以零通胀稳态为中心做一阶对数线性化。自然实际利率和自然产出的偏差都为零。只有货币政策意外，未来创新的条件均值为零。没有利率平滑、利率下限、资本或成本推动冲击。下列数值为 EconSpec 教学设定，无法直接据此预测实际政策效果。

| 参数 | 默认值 | 含义与范围 |
| --- | ---: | --- |
| `beta` | 0.99 | 季度贴现因子，严格介于 0 与 1 之间 |
| `sigma`、`chi` | 1、1 | 跨期替代弹性的倒数为正，Frisch 劳动供给弹性的倒数非负 |
| `phi_pi`、`phi_x` | 1.5、0.125 | 利率对当期通胀与产出缺口的反应系数，均非负 |
| `persistence` | 0.25 | 规则外生项的持续性 $\rho$，从 0 到 1，含 0 不含 1 |
| `shock` | 0.0025 | 利率规则的当季创新。负值代表宽松，零值可重建无冲击路径 |
| `baseline_reset_probability`、`reset_probability` | 0.25、0.5 | 两种情景的季度调价概率 $q$，均严格介于 0 与 1 之间 |
| `periods` | 8 | 顶层字段，设为 1 至 40 个季度。只影响显示长度 |

### 原方程和来源

调价概率对应的价格黏性为 $1-q$，平均价格持续期为 $1/q$。斜率取自 [Eric Sims（2024），第 1 页](https://sites.nd.edu/esims/files/2024/04/notes_nk_high_level_sp2024.pdf#page=1)，其符号 $\phi$ 对应此处的 $1-q$。

$$
\kappa=\frac{q[1-\beta(1-q)]}{1-q}(\sigma+\chi).
$$

[Galí（2006 年 8 月初稿），第 3 章，式 (21)、(22)、(25) 和第 4.1.1 节](https://www.homepages.ucl.ac.uk/~uctpgl0/ch3Gali.pdf#page=11)给出通胀 $\pi_t$、产出缺口 $x_t$、季度名义利率 $i_t$ 与规则冲击 $u_t$ 的关系。下面都写成稳态偏差，$r_t$ 是预期实际利率的偏差。

$$
\begin{aligned}
\pi_t&=\beta E_t\pi_{t+1}+\kappa x_t,\\
\sigma(x_t-E_t x_{t+1})&=-i_t+E_t\pi_{t+1},\\
i_t&=\phi_{\pi}\pi_t+\phi_x x_t+u_t,\\
u_t&=\rho u_{t-1}+\varepsilon_t,\qquad r_t=i_t-E_t\pi_{t+1}.
\end{aligned}
$$

### 为什么有时没有唯一的比较结果

把前两项组成向量 $y_t=(x_t,\pi_t)'$，消去利率得到 $y_t=M E_t y_{t+1}+b u_t$。两个变量都可以即时跳动，局部唯一性要求 $M$ 的两个特征根都在单位圆内。在这里限定的参数域中，矩阵迹为正，行列式小于 1 且为正，余下的条件为

$$
\det(I-M)=\frac{\kappa(\phi_{\pi}-1)+(1-\beta)\phi_x}
 {\sigma+\phi_x+\kappa\phi_{\pi}}>0.
$$

这与 [Galí 第 3 章式 (27)](https://www.homepages.ucl.ac.uk/~uctpgl0/ch3Gali.pdf#page=12) 一致。程序用精确分数计算符号。负值标为 `indeterminate`，恰为零标为 `unit_root`。两种情形都不选定一条响应作为均衡。可分别试用 $(\phi_{\pi},\phi_x)=(4/5,0)$ 和 $(1,0)$。改为 $(0.99,0.3)$ 时，仅基准情景有唯一解，`partial` 保存该路径和核验，`candidate` 仍为空。

### 如何与独立解对照

主算法用有理数消元求三个当期变量对冲击状态的响应系数。核验器自行重建斜率和唯一性条件，再把逐期候选代回原方程，同时使用 [Galí 第 4.1.1 节的闭式解](https://www.homepages.ucl.ac.uk/~uctpgl0/ch3Gali.pdf#page=13)。记 $B=1-\beta\rho$、$D=B[\sigma(1-\rho)+\phi_x]+\kappa(\phi_{\pi}-\rho)$，则

$$
(x_t,\pi_t,i_t,r_t)=
\frac{u_t}{D}\left(-B,-\kappa,\sigma(1-\rho)B-\rho\kappa,\sigma(1-\rho)B\right).
$$

即使只展示一期，最后一期的预期值仍取该期变量乘 $\rho$。核验记录保存每一项等式、闭式响应和两情景变化的残差，要求全部精确为零。测试还从显示窗口之后 180 季度的零终值反推，复核多组参数和窗口长度。精确性限于已线性化的三方程模型。该模块使用专用的价格斜率、确定性判据和响应系数，复用通用有理数消元、模型编译入口与重放格式，没有 Lean 证明。
