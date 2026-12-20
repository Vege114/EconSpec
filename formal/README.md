# EconSpec 的 Lean 证明

## 按模型生成证书

[统一导出与核验](../docs/certificates.md)将模型输入、方程、假设、变量映射、定理、实例和公理报告装入可重放记录。新增的 [Production.lean](Production.lean) 证明单户单企的原始优化、市场与求解方程等价，给出有理数均衡的存在条件和唯一性。参见[证明细节](../docs/production-lean.md)。

## 政策研究的财政与局部比较静态

[Fiscal.lean](Fiscal.lean) 检查创新算力补贴的融资与利润归属、零补贴时的预算和一阶条件，以及给定内点和线性化方程下的局部变化方向。运行 `lean formal/Fiscal.lean` 可查阅 13 条定理的公理报告。也可调用 `python3 -m econspec call check_fiscal_lean`，输入空 JSON 对象 `{}`。原始表 1 的局部结论仅适用于零补贴点。[证明范围和变量映射](../docs/fiscal.md)说明了假设，[政策研究指南](../docs/research.md)说明如何把结果和数值样本一起导出。

## 《数据与算力经济》

运行 `lean formal/DataCompute.lean` 可独立检查 Γ 的取值、零隐私成本下的配置排序和两项舍入区间的代数结论。也可以在项目根目录运行 `python3 -m econspec reproduce --check`，同时复算论文数值并审计 Lean 的公理依赖。

[证明说明](../docs/paper-lean.md)给出表 2、表 3 的参数代入与消元过程。[证明文件](DataCompute.lean)只依赖 Lean 4.24.0 随附的标准库。它检查从给定必要条件可以推出哪些结论，未形式化论文的完整均衡、浮点程序或 PDF 转录。

## 两人两商品交换经济

把第二种商品的价格固定为 1。初始时 A 和 B 各持有两种商品各 5 单位。如果 A 将收入的 70% 用于第一种商品，B 只用 30%，从 B 向 A 转移 2 单位第二种商品，会使第一种商品的均衡价格从 1 升至 29/25。对调两人的偏好，同样的转移会使价格从 1 降至 21/25。

[`Check.lean`](Check.lean) 逐项核验这两个例子，其中 `Regression.reversal` 给出了反驳“正转移总会推高价格”的存在性证明。[`EconSpec.lean`](EconSpec.lean) 证明了适用于任意合法有理参数的结论。

## 本地复验

使用 [Lean 4.24.0](https://github.com/leanprover/lean4/releases/tag/v4.24.0) 及随附的标准库。已安装 Elan 时，进入本目录会按 [`lean-toolchain`](lean-toolchain) 选择版本。以下命令从仓库根目录执行。

```sh
cd formal
lean --version
lean -o EconSpec.olean EconSpec.lean
LEAN_PATH=. lean Check.lean
```

编译应成功退出，并报告 `EconSpec.certify`、`Regression.benchmark`、`Regression.reversal` 仅依赖 `propext`、`Classical.choice` 和 `Quot.sound`。编译生成的 `EconSpec.olean` 已被 Git 忽略。

若已有 EconSpec 导出的实例文件，在同一目录运行 `LEAN_PATH=. lean /path/to/Instance.lean`。实例中的 `checked` 用 `decide +kernel` 检查模型有效、转移可行、基准价格正确、转移后价格正确，再应用通用定理。`coefficients` 核对两次 Python 编译的价格方程系数和右端项，`quantities` 独立核对每人的收入与两种商品的消费量。可把基准例子中转移后的价格从 `29 / 25` 改为 `28 / 25` 观察内核拒绝错误结果。

实例证书中的结论可以继续用于其他证明。例如 `checked.equilibrium_after` 给出转移后均衡价格的存在性与唯一性，`checked.compiled_after` 给出同一价格满足线性方程组的证明，`checked.effect` 给出价格变化的精确等式。见 `Check.lean` 中对 `benchmark` 的使用。

## 证明范围

所有禀赋、可选消费束、价格和转移量都取有理数。每人拥有非负禀赋且至少一种严格为正，每种商品总供给为正。两人的第一种商品支出份额均在开区间 $(0,1)$。转移量满足 $0\leq\tau\leq y_B$ 和 $\tau<x_B+y_B$，故 B 转出全部第二种商品时，仍须持有第一种商品。

设 $\alpha_i=m_i/(m_i+n_i)$，其中 $m_i,n_i$ 为正整数。Lean 对预算集内的所有非负有理消费束比较 $u_i(c,d)=c^{m_i}d^{n_i}$。这一整数幂表示与标准 Cobb–Douglas 效用给出相同的排序。证明直接处理整数幂目标，未引入实数对数或对数效用在边界的延拓。

| 结论 | Lean 定理 |
| --- | --- |
| 用严格加权算术平均与几何平均不等式证明最优消费束唯一 | `weighted_amgm`、`utility_bound`、`optimal_iff` |
| 任意正价格下预算用尽、总超额需求价值为零 | `budget_balance`、`walras` |
| 两市场出清等价于闭式价格，竞争均衡存在且价格唯一 | `clearing_iff_price`、`equilibrium_iff_price`、`unique_equilibrium` |
| 按 $(x,y)$ 排序、以 $y$ 为计价商品的线性系统等价于竞争均衡定义 | `compiled_iff_equilibrium` |
| 可行转移保持禀赋总量和模型有效性 | `transfer_conserves`、`transfer_valid` |
| 有限转移引起的精确价格变化及方向 | `price_change`、`price_increases_iff`、`price_unchanged_iff`、`price_decreases_iff` |

其中 $x_i,y_i$ 是初始禀赋。令 $D=(1-\alpha_A)x_A+(1-\alpha_B)x_B$，有效模型满足 $D>0$。均衡价格和有限变化分别为

$$
p^*=\frac{\alpha_A y_A+\alpha_B y_B}{D},
\qquad
p^*(\tau)-p^*(0)=\frac{\tau(\alpha_A-\alpha_B)}{D}.
$$

当 $\tau>0$ 时，价格变动的符号等于 $\alpha_A-\alpha_B$ 的符号。零转移时，价格始终不变。

这里验证了上述经济模型、对应的两行线性方程以及具体实例的输出。Python 解析、商品和主体名称的映射、矩阵生成与消元程序本身仍需测试。检查导出文件时应对照 `binding` 确认 A 是接收方、B 是转出方、$y$ 是计价商品。超出两人两商品范围的模型和实数域上的全称命题尚未形式化。

## 政策组合与连续参数

[InstrumentMix.lean](InstrumentMix.lean) 证明[容量满额、租金分配与税收](../docs/mix-proof.md)的条件结论。[PolicyCover.lean](PolicyCover.lean) 核对[闭区域切分、汇总界和条件推理](../docs/cover-proof.md)。后者只在每个局部变化量估计逐点成立的前提下推出全域结论。两套实例可从[归档记录](../docs/evidence/v1.5/)直接重放。

## 知识积累

[KnowledgeGrowth.lean](KnowledgeGrowth.lean) 将[长期增长条件](../docs/growth-proof.md)化为有理数比较。默认[已核对实例](../docs/evidence/v2.0/tail.json)报告 29 项公理审计，涵盖主政策、无补贴、立即永久和矫正补贴。用户可将自己的 `growth.knowledge_compute` 模型传给 `certificate --check`。正整数次根的存在性是尾部存在定理的前提，过渡期和福利求和采用[另一套核算](../docs/growth-audit.md)。

## 现收现付养老金

[Pension.lean](Pension.lean)使用有理数界，在竞争均衡条件下证明初代老人的方向，并在两套制度的消费乘积区间可分离时证明第 0 代的方向。用 `python3 -m econspec certificate examples/pension_certificate.json --check` 生成并审计[实例证书](../docs/pension-proof.md)。该证明未涉及稳态或临界弹性的唯一性。
