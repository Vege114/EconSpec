# 永久补贴何时带来可持续的正增长？

在[知识积累模型](knowledge-growth.md)中，长期正增长同时要求家庭愿意投资、经济还能提供正消费、贴现后的尾部满足收敛条件。补贴过高会使私人回报超过经济能支撑的水平。Lean 证书可以分别判断这几个条件，包括恰好落在边界上的情形。

[默认算例](../examples/knowledge_growth.json)的净增长临界补贴率是 $-43/146$。这意味着无补贴时已经有正增长。预告的 25% 补贴在第 7 期退出，因而它与无补贴情景的长期增长率相同。将 25% 补贴改为永久实施会提高长期增长率。若永久补贴 85%，欧拉方程要求的增长倍数会超过资源上限，无法维持正消费。

## 导出与复核

在项目根目录运行以下命令。第一条命令可在未安装 Lean 的环境下导出。第二条使用 Lean 4.24.0，并要求输出目录尚不存在。

```sh
python3 -m econspec certificate examples/knowledge_growth.json > growth-certificate.json
python3 -m econspec certificate examples/knowledge_growth.json --check --output output/growth-proof
python3 -m econspec replay output/growth-proof/certificate.json
```

MCP 的 `export_certificate` 与 `check_certificate` 接收 `{"model": ...}`。记录中的 `result.status` 取 `unchecked` 表示已生成源码，`checked` 表示内核和公理审计均通过。成功核验一项不可行性结论也会返回 `checked`。查看 `result.solution` 中的四个情景即可分清每种政策的经济结果。

| 情景 | 尾期补贴率 | 默认算例中的贴现后重置回报 $\beta R$ |
| --- | ---: | ---: |
| `candidate`，按输入安排实施 | 0 | $1293/1250$ |
| `baseline`，没有补贴 | 0 | $1293/1250$ |
| `permanent`，按输入补贴率永久实施 | $1/4$ | $678/625$ |
| `corrective`，永久矫正知识外部性 | $11/20$ | $762/625$ |

`tail_start` 是补贴率此后保持不变的第一期。时间有限的补贴在尾期归零。提前公布、到期后一直实施的补贴保留给定补贴率。`Plan.steady` 对每个不早于该期的日期证明这一点。政策退出之前的投资决策仍可能改变退出时的知识存量。

## 如何读四项严格比较

令 $\omega=1-\delta$，$\tau$ 为尾期补贴率，$\xi$ 为研发效率，$A$ 为单位知识产出，$\alpha$ 为私人租金份额。设

$$
M=\omega+A\xi,\qquad
R=\omega+\frac{\alpha A\xi}{1-\tau},\qquad
D=\beta R,\qquad
\sigma=\frac{m}{n}>0.
$$

$M$ 是社会回报倍数，也是保留正消费时增长倍数的严格上界。$R$ 按专利重置成本计价，若停止研发，实际成交价可能低于重置成本。$D$ 对应 `discounted_return`。

记消费和知识的共同增长倍数为 $g$，以 $z>0$ 和 $z^n=g^m$ 表达 $z=g^\sigma$。[Lean 库](../formal/KnowledgeGrowth.lean)从以下平衡增长条件出发。

$$
g>0,\quad g\ge\omega,\quad p>0,\quad \xi p\le 1-\tau,\qquad
(g-\omega)(1-\tau-\xi p)=0,\qquad
pz=\beta(\alpha A+\omega p).
$$

把欧拉方程与自由进入条件合并得到

$$
(z-D)\xi p=(1-\tau-\xi p)\,\beta(R-\omega).
$$

右边非负，所以 $z\ge D$。若 $g>\omega$，则研发为正、右边为零，故 $z=D$。反过来，满足这些条件的 $g,z$ 能恢复正价格 $p=\beta\alpha A/(z-\beta\omega)$。于是 $g=\max\{\omega,D^{n/m}\}$。正整数幂在非负数上严格递增，以下比较都可以用有理数完成。

| 情景字段 | 精确条件 | 经济含义 |
| --- | --- | --- |
| `active` | $\omega^m<D^n$ | 当期有研发投资 |
| `growth_above_one` | $1<D$ | 欧拉方程和自由进入条件对应 $g>1$ |
| `positive_consumption` | $D^n<M^m$ | $C/K=(M-g)/\xi>0$ |
| `discount_below_one` | $D^n<R^m$ | $\beta g/z<1$ |

最后一项来自两个分支。研发为正时 $z=\beta R$，贴现比为 $g/R$。研发为零时 $g=\omega<R$ 且 $z\ge\beta R$，贴现比也严格小于一。正消费与贴现两项都成立时，`viable` 才为真。可行且 $g>1$ 时，`viable_positive_growth` 才为真。

在有正整数次根的有序域内，`positive_growth_iff` 给出可行正增长的充要条件

$$
\tau>\underbrace{1-\frac{\beta\alpha A\xi}{1-\beta\omega}}_{\text{growth_cutoff}},
\qquad D^n<M^m,\qquad D^n<R^m.
$$

任一可行性比较取等号就足以排除可行平衡增长尾部。这个否证无需假设正根存在。`growth_boundary` 还处理了完全不折旧的情形。当 $\omega=1$ 且补贴低于临界值时，家庭可以停止新增研发，知识存量保持不变。两项政策都可行时，`higher_rate` 表明提高永久补贴不会降低长期增长率，严格提高增长率当且仅当较高补贴下有正研发投入。

例如，将算例改为永久补贴，设 $\beta=\alpha=1/2$、$\delta=1$、$\sigma=\xi=1$、$A=4$、$\tau=3/4$。此时 $D=M=4$，家庭在重置价格下所需的投资会用尽全部产出。证书给出 `growth_above_one=true` 和 `viable=false`，路径求解器报告 `nonpositive_consumption`。

## 为什么矫正率等于一减私人份额

`correction` 证明 $R=M$ 当且仅当 $\tau^*=1-\alpha$。`planner` 进一步证明，在此补贴率下将专利价格除以 $\alpha$，所得影子价格 $s=p/\alpha$ 满足

$$
s>0,\qquad \xi s\le1,\qquad
(g-\omega)(1-\xi s)=0,\qquad sz=\beta(A+\omega s).
$$

这给出了规划者的稳态一阶条件，也涵盖零研发的角点。即使选取矫正率，仍须检查正消费和贴现条件。若一定区间内的补贴率都不会触发研发，多个补贴率可能实现相同的零投资配置。回报相等的补贴率唯一，实施给定配置的补贴率未必唯一。

## 证明边界与独立重编译

- 证书只讨论政策固定后的平衡增长条件。`unique_tail` 证明这组条件下增长倍数、幂变量和价格至多有一组解。`exists_tail` 使用任一正数具有正整数次根的假设。通用证明在任意满足条件的线性有序域上成立。
- [实例生成器](../econspec/growth_proof.py)将有理参数和时序写入固定模板。`Embed` 要求把有理参数映射到目标有序域时保持加法、减法、乘法、次序及常数零和一。价格和增长倍数可以是无理数。Lean 内核通过 `decide +kernel` 重算参数等式和每项比较，独立于数值路径求解器。
- 约分后的 $\sigma$ 分子和分母各不超过 64。超过此限会得到 `unsupported_proof`。这个限制控制实例计算量，通用证明只要求 $m,n$ 为正整数。
- 贴现比与福利级数、横截极限的联系见[模型推导](knowledge-growth.md)。本证书验证贴现比的代数条件。无穷级数求和、过渡期倒推、数值路径、全局福利最优性及现实政策外推均在证明范围之外。

若要独立重编译，进入刚才生成的目录执行以下命令。工具同时审计每条公开定理的依赖，只接受 `propext`、`Classical.choice` 和 `Quot.sound`。自动核验和重放从模型输入重新生成实例。

```sh
cd output/growth-proof
lean -o KnowledgeGrowth.olean KnowledgeGrowth.lean
LEAN_PATH=. lean Instance.lean
```
