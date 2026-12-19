# 组合政策的 Lean 证明

创新算力已经用满时，提高补贴后，企业还需要多付多少许可证费用？数据采购补贴和数据所得税按相同比率设置，能否互相抵消？[组合政策模型](instruments.md)允许用同一套企业、家庭和财政方程回答这两个问题。

在[示例](../examples/instrument_mix.json)中，创新算力上限为 0.9。只把创新算力补贴率从 25% 提至 62.5%，实际投入和消费保持相同。新增补贴约 0.182575，全部转为许可证租金。政府和家庭各取得 0.091287。家庭需多承担 0.091287 的定额税，新增家庭租金与它抵销。

[Lean 库](../formal/InstrumentMix.lean)证明的是**给定一个满足市场方程且用满上限的配置，何时能让它在另一补贴率下继续满足全部方程**。上述数值来自独立回代过的浮点解。证明没有认定数值求根器必定找到正确分支，也没有证明均衡存在或唯一。

## 导出、检查和重放

```sh
python3 -m econspec certificate examples/instrument_mix.json --check --output output/mix-proof
python3 -m econspec replay output/mix-proof/certificate.json
```

`--output` 指向新目录。省略 `--check` 可在没有 Lean 的环境导出未检查的源文件。MCP 工具 `export_certificate` 和 `check_certificate` 接收 `{"model": ...}`。也可直接在 Python 中运行。

```python
from pathlib import Path

from econspec import mix_proof
from econspec.jsonio import decode_json

model = decode_json(Path("examples/instrument_mix.json").read_bytes())
result = mix_proof.proof(model, check=True)
print(result["evidence"], result["binding"]["coefficients"])
print(result["illustrations"]["permit"]["deltas"])
print(result["illustrations"]["data"]["matching_rate"])
```

[实例生成器](../econspec/mix_proof.py)要求正的有限上限，并检查当前市场数值解有明确的正租金。上限缺失、松弛、恰好处于临界点或数值上过于接近切换处时，返回 `unsupported_proof`。这项筛选只约束实例导出。库中的满额定理也允许以零租金的边界为起点。用户输入按有理数读取，约分后的分子分母各限 64 位。若二进制浮点无法分辨相关税率或政策差异，会报告精度问题。

- `binding.parameters` 记录原始参数与政策有理值。`binding.coefficients` 给出[消元方程](instruments.md#为什么上限会改变补贴归宿)中的 $A,B,C,D,H,m$ 和 $\chi_c\bar K$。`parameters`、`coefficients` 两个实例定理由 Lean 内核检查参数范围与这些数值的对应。
- `solution` 是输入模型的求解记录。`illustrations.permit` 与 `illustrations.data` 分别展示两项独立实验及其 `comparison_checks`。它们不使用全部补贴同时撤销的 `solution.baseline` 作为对照。
- 数值核验通过记为 `calculation=verified`。只有 Lean 检查通过，`theorem` 证据才会由 `undetermined` 改为 `proved_conditional`。程序使用随包源码和新生成的有理数实例，检查 Lean 4.24.0，并审计 13 条库定理与 7 条实例定理。允许的基础公理仅为 `propext`、`Classical.choice`、`Quot.sound`。重放时重新生成证明。

在自己导出的可信目录下，可单独编译两份源码。

```sh
lean -o InstrumentMix.olean InstrumentMix.lean
LEAN_PATH=. lean Instance.lean
```

## 一份市场配置怎样进入 Lean

`Base` 保存技术与偏好参数。`Policy` 保存生产算力补贴、数据采购补贴、数据所得税率、家庭数据收入份额、算力上限、公共租金份额。待比较的创新算力补贴率 $\tau$ 单独传入。`Allocation` 记录存储劳动 $s$、数据 $d$、两类算力 $K_1,K_2$、新增产品线 $n$、消费 $c$、工资 $w$、每条产品线利润 $\pi$、算力毛价 $p_K$ 和两部门净数据支出 $P,E$。

`Core` 要求技术、劳动、算力价格、单条产品利润和部门支出条件。`Laws` 用给定的共同函数代表创新与消费技术，政策比较不改变这些函数。`Market` 还要求中介收支、家庭数据供给、创新算力边际条件、容量互补与政府平衡预算。用 $R=p_d d$ 表示原始数据收入，$\xi$ 表示许可证单价，$\rho$ 表示公共持证比例，$T$ 表示允许为负的定额税。若数据所得税率为 $t$、家庭税前收入权份额为 $\alpha$，家庭保留份额为 $m=(1-t)\alpha$。

`household_budget` 从上述条件和 $\gamma\ne0$ 推出

$$
E+(1-\tau)p_K K_2+\xi K_2=\pi n,\qquad
c+T=w+N\pi+mR+(1-\rho)\xi K_2.
$$

进入者承担的数据、算力和许可证支付用尽了新增利润。家庭取得原有 $N$ 条产品线的利润。家庭预算在这里是推论，因此能单独检查分红和公共收入有没有重复计入。

## 一、满额配置可以支持哪些补贴率？

令 $B=p_KK_2>0$ 是创新算力补贴前账单，$V=\pi n(1-\eta_2)$ 是创新算力边际产值乘以用量。固定满额配置 $K_2=\bar K$。由 $(1-\tau)B+\xi K_2=V$，

$$
\tau_* = 1-\frac{V}{B},\qquad \xi=p_K(\tau-\tau_*).
$$

`switch` 给出价格符号和临界不等式。`full_support`、`feasible` 进一步证明，对任意 $0\le\tau'<1$，存在一组许可证价格和定额税维持这一满额配置，当且仅当 $\tau'\ge\tau_*$。等号时许可证价格恰为零。$\tau_*$ 可为负。低于临界值时，维持该配置要求负的许可证价格，必须重新求解。`slack_zero` 说明真正有闲置容量时租金为零。

具体地，保持两类算力、劳动、数据、消费、原始数据收入及其他实物和企业条件不变，定义

$$
\Delta=(\tau'-\tau)B,\qquad
\xi'=\xi+(\tau'-\tau)p_K,\qquad T'=T+(1-\rho)\Delta.
$$

`raise_subsidy` 证明，当 $\tau<\tau'<1$ 且 $0\le\rho\le1$ 时，新的许可证价格严格提高，创新者含证支付的单价 $(1-\tau')p_K+\xi'$ 保持不变。新增财政补贴与总租金均为 $\Delta$。公共租金增加 $\rho\Delta$，家庭租金和定额税各增加 $(1-\rho)\Delta$。定额税增量为零当且仅当政府拥有全部许可证，增量等于全部新增支出当且仅当许可证全归家庭。由于 $c,d$ 不变，同一福利函数 $\ln c-\phi d^2/2$ 也取相同值。

输入示例的切换率数值约为 2.341394%。把创新补贴从零提升到 25% 会跨过分支。证书使用输入补贴率 $\tau$ 作为起点，以 $(1+\tau)/2$ 演示一次提高，并在实例定理 `checked` 中覆盖全部更高的可行有理补贴率。

## 二、税补抵消要比较哪两个税基？

令 $S=ws$，数据采购补贴率为 $\sigma$。政府对中介毛销售额 $S+R$ 补贴，而所得税与公共数据收入合计只有 $t\alpha R+(1-\alpha)R=(1-m)R$。`data_gap`、`remove_data` 证明

$$
\sigma(S+R)=(1-m)R
$$

是撤去这三项数据干预、将原始数据收入调整为 $mR$，同时维持配置、净采购支出、许可证价格和定额税的充要条件。两项算力补贴和容量安排在比较中固定。当 $\alpha=1$ 且 $\sigma=t>0$ 时，支出多出 $tS>0$，所以同率无法抵消。`equal_rates_fail` 证明了这一点。

反过来，先解无数据采购补贴、无数据所得税、家庭持有全部数据收入权的参照经济。记其原始数据收入为 $R_0$。`matched_rate`、`match_data` 证明，当 $0<m\le1$、$S>0$ 且 $R_0\ge0$ 时，取

$$
R=\frac{R_0}{m},\qquad \sigma_*=\frac{(1-m)R_0}{mS+R_0}
$$

就有 $0\le\sigma_*<1$，参照配置继续满足市场方程。若 $R_0=0$，配套补贴率为零。这一结论只抵消数据工具，保留给定算力政策和容量约束。

示例中 $m=16/25$。输入的 10% 数据采购补贴与数据公共收入相差约 −0.591669。按参照经济重算，配套补贴率约为 26.889670%。调整后数据补贴约 1.303202，等于数据所得税 0.579201 与公共数据收入 0.724001 之和。参照与调整后的数据量均约为 1.886226，福利均约为 1.695725。

## 三、可以手算核对的独立例子

`Example.exact_case` 固定 $N=1,\theta=0,\gamma=2,\eta_1=\eta_2=1/2,\chi_s=\chi_c=\phi=1/4$。生产算力不享受补贴，创新算力上限为 1，政府和家庭平分租金。取 $s=1/4,d=1,K_1=2,K_2=1$。只须假定该点的技术值是 $n^2=dK_2$ 和 $c^2=(N+n)^3dK_1$ 的正根，Lean 就能推出 $n=1,c=4$ 并逐项检查以下三组市场条件。

| 情形 | 创新补贴率 | 数据所得税率 | 数据采购补贴率 | 原始数据收入 | 许可证单价 | 定额税 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 家庭拥有全部数据收入权 | 1/2 | 0 | 0 | 1 | 1/4 | 1/8 |
| 配套数据税补 | 1/2 | 1/2 | 2/5 | 2 | 1/4 | 1/8 |
| 再提高创新补贴 | 3/4 | 1/2 | 2/5 | 2 | 3/8 | 3/16 |

三行的实物配置相同。最后一步新增补贴为 $1/8$，新增定额税为 $1/16$。这个例子是独立的有理数校准。[回归测试](../tests/test_mix_proof.py)还会把该组参数交给 Python 数值求解器，核对各项数值，并故意修改导出的上限、保留份额和补贴率，检查 Lean 是否拒绝错误实例。
