# 25% 创新算力补贴在整个参数区间都有效吗？

在[区域扫描](regions.md)找到的矩形内，答案是**能同时提高福利并缩小共享差距**。这个结论覆盖生产数据弹性 $0.10\le\eta_1\le0.20$、创新数据弹性 $0.60\le\eta_2\le0.95$ 的所有组合，包括边界。补贴率取 $1/4$，其余参数取[算例](../examples/policy_box.json)的值。政策只补贴创新部门购买的算力，由家庭当期定额税融资，福利取对数消费减隐私成本。模型仅考虑有正进入的对称内点。

原先在这个矩形里检查了 24 个格点。现在程序将矩形切成 63 个闭子盒，对每个子盒给出覆盖全部参数的上下界。合并后可得福利变化大于 $1.40\times10^{-6}$，共享差距缩小量大于 $1.94\times10^{-5}$。下界是保守保证，实际最小值仍可能更大。

## 运行、复验与重放

在项目根目录执行以下命令。`--record` 导出原始输入与数值证书。`verify-box` 读取证书给出的根区间，复查是否覆盖完整、端点符号是否成立、结论能否从区间运算推出。`replay` 从输入重新运行搜索和分割，并比对整份结果。

```sh
python3 -m econspec enclose examples/policy_box.json --record > box-record.json
python3 -m econspec verify-box box-record.json
python3 -m econspec verify-box box-record.json --independent
python3 -m econspec replay box-record.json
python3 -m econspec enclose examples/policy_box.json --output output/boxes
python3 -m econspec verify-report output/boxes
```

加 `--independent` 会在验证证书之后再用[整数、分数和对数级数](enclosure-review.md)核对，查看 `valid`、`checked`、`skipped` 和 `failures`。独立路径仍使用相同的经济恒等式。指定 `--output` 时请使用新目录，里面有可打印的 HTML、每个子区间一行的 CSV 和完整记录。可直接查看[随附报告](evidence/v1.5/)、[网页操作](boxes-web.md)与[Lean 覆盖证明](cover-proof.md)。网页中编辑区域后需重新计算。

以下代码只打印每个区域的结论，便于快速查看。

```python
import json
from pathlib import Path
from econspec import call_tool

spec = json.loads(Path("examples/policy_box.json").read_text(encoding="utf-8"))
result = call_tool("certify_box", spec)
for region in result["regions"]:
    print(region["id"], region["status"], region["bounds"])
print(call_tool("verify_box", {"spec": spec, "certificate": result}))
```

MCP 的 `certify_box` 和 `export_box` 直接接收上述 `spec`，后者返回可重放记录。`verify_box` 接收 `spec` 和 `certificate` 两个字段。若已有导出记录，分别传入记录里的 `arguments` 和 `result`。

## 四个算例怎样解读

记 $d_0,d_1,d^*$ 为同一组参数下零补贴市场、补贴市场与社会规划者的共享量。`delta_d` 为 $d_1-d_0$，`delta_W` 为 $W_1-W_0$，`gap_gain` 为 $|d_0-d^*|-|d_1-d^*|$。表内区间向外取整。计算时使用证书里的完整端点。

| 区域 | $\eta_1$ | $\eta_2$ | 福利变化 | 共享量变化 | 共享差距缩小量 |
| --- | --- | --- | --- | --- | --- |
| `baseline` | [0.64, 0.66] | [0.64, 0.66] | [0.00778, 0.03314] | [−0.03519, −0.02015] | [−0.03519, −0.02015] |
| `more_data` | [0.19, 0.21] | [0.79, 0.81] | [0.00173, 0.00450] | [0.00095, 0.00455] | [0.00095, 0.00455] |
| `less_data` | [0.899, 0.901] | [0.099, 0.101] | [0.02423, 0.02982] | [−0.10260, −0.09265] | [0.02542, 0.05476] |
| `v11_rectangle` | [0.10, 0.20] | [0.60, 0.95] | [0.00000140, 0.00925] | [0.0000194, 0.01582] | [0.0000194, 0.01582] |

基准区域里的福利提高，共享却离规划者更远。第三个区域的共享量同样下降，却从高于最优变为略低于最优，绝对差距缩小。因此，把 `sharing` 从默认的 `closer_to_planner` 改为 `higher_quantity` 后，第三个区域的双改善判断会从成立变为失败。

`bounds.market_gap` 和 `bounds.policy_gap` 是两项绝对差距各自的包围区间。`bounds.gap_gain` 保留了政策前后使用同一套参数的关系，因此即使前两个区间有重叠，也可能对差值给出确定的符号。

## 改动区间和计算预算

- `base` 采用 `data_compute.xie_wei_li_2026` 的原始参数格式。省略的参数采用[原模型](policy.md)的默认值。`rate` 为固定补贴率，满足 $0\le\tau<1$。
- `boxes` 可放 1 到 8 个有唯一 `id` 的闭盒。每盒必须指定 `eta1`、`eta2`，可再指定 `rate`、`phi`。给出某项区间后，就用该区间替代对应的固定值。每个范围用按升序排列的两个不同端点表示。两个弹性严格介于 0 和 1，隐私系数非负。
- 例如要同时改变四个参数，可在 `more_data` 的输入中加入 `"rate": ["6/25", "13/50"]` 和 `"phi": ["9/100", "11/100"]`。在这个四维盒内仍能得到双改善。
- 十进制数和分数字符串按有理数解析，约分后分子、分母各限 128 位十进制数字。需要保留很长的小数时，建议传字符串，防止调用方先把小数转成二进制浮点数。
- `max_depth` 允许 0 到 24，默认 16。`max_leaves` 在所有输入盒间共用，最少为输入盒数，最多及默认为 512。程序按广度优先细分，用实际跨度最长的轴做有理中点二分。并列时依次优先 `eta1`、`eta2`、`rate`、`phi`。完整记录受 4 MiB 的输入限制，若超出可减少叶子数或分开运行各盒。

每个区域的 `leaves` 是末端子盒。`path` 从根开始，0 走下半区，1 走上半区。两个子盒都保留公共边界。复验要求路径无重复、没有一条是另一条的前缀，且所有叶子的 $2^{-\mathrm{depth}}$ 之和为 1。再沿路径重建有理端点，就能排除缺失区域和重复计数。`certified_fraction` 只统计该区域内已判定部分的体积分数。各输入区域可重叠，体积分数不代表经济事件发生的概率。

## 如何识别未决结论

`signs` 报告由序列化区间直接推出的数学符号。双改善决策沿用[政策研究](research.md)的 $10^{-10}$ 容差。第二个目标 `sharing_gain` 由所选的共享定义决定。

| `status` | 可推出的结论 |
| --- | --- |
| `joint_improvement` | 每个叶子的两个目标下界都严格大于容差 |
| `joint_failure` | 每个叶子都至少有一个目标上界严格小于负容差 |
| `mixed` | 同一区域中已经找到成立和失败的子盒，其他部分仍可能未决 |
| `undetermined` | 还不能对整盒作统一判断 |

所有叶子都达到相应决策标准时，顶层 `status` 为 `complete`。存在未决叶子时为 `partial`。`verify-box` 只接受完整证书。部分记录仍可用 `replay` 核对。遇到 `partial` 时，先看未决子盒的 `reason` 与 `limit`。

- `sign_overlap` 表示当前上下界无法分开目标与判定阈值。增加预算或缩小区间可能有帮助。
- `zero_policy` 表示补贴率恒为 0，两种市场配置一致，两项变化精确为 0。`below_sign_tolerance` 表示当前区间已排除两个严格决策条件。继续细分也无法越过决策容差。
- `entry_proposal`、`storage_sign`、`entry_lower`、`entry_upper` 等说明尚未获得可核查的统一根区间。`zero_divisor`、`numeric_range` 等说明当前算术范围或区间分母不能支持推断。这类叶子保留在覆盖中，`bounds` 为 `null`。包含这些叶子的区域也不给出整体界。
- `limit` 为 `max_depth` 或 `max_leaves` 时，表示哪项细分预算已经耗尽。遇到极端参数，可以先检查是否接近零进入或全额补贴。求根建议未通过检查，不能据此判断经济均衡不存在。

## 三种内点解为何存在且唯一

以下推导沿用[政策方程](policy.md)。令 $s$ 为存储劳动，$j=\chi_c K_2$ 为生产创新算力的劳动，$u=\chi_c K_1$ 为生产普通算力的劳动，$s+j+u=1$。记 $r=\Delta N/(N+\Delta N)$、$e=\eta_1$、$f=\eta_2$、$h=1-f$、$\Gamma=e+1/(\gamma-1)$、$H=\phi/\chi_s^2$。

| 制度 | $a$ | $b$ | $q$ |
| --- | --- | --- | --- |
| 零补贴市场 `market` | $1/\gamma$ | $(\gamma-1)/\gamma$ | 1 |
| 社会规划者 `planner` | $\Gamma$ | 1 | 1 |
| 政策市场 `policy` | $1/\gamma$ | $(\gamma-1)/\gamma$ | $1-\tau$ |

设 $A=be$、$B=b(1-e)$、$C=af$、$D=ah/q$。三种制度都满足

$$
s\lambda+Hs^2=A+Cr,\qquad
(1-s)\lambda=B+Dr,\qquad j\lambda=Dr,\qquad u\lambda=B.
$$

给定 $0<r<1$，方程 $(A+Cr)/s-(B+Dr)/(1-s)-Hs=0$ 的左边对 $s$ 严格递减，两端极限异号。它决定唯一的 $s\in(0,1)$ 和正的 $\lambda$。沿 $r$ 求导，

$$
\lambda'=\frac{(C+D)\lambda+2HsD}{\lambda+2Hs(1-s)}>0,\qquad
rs'-s=\frac{-A-Hs^2-rs\lambda'}{\lambda+2Hs}<0.
$$

所以 $s/r$ 和 $j/r=D/\lambda$ 都严格递减。将技术方程除以 $r$，

$$
\frac{N}{1-r}=N^\theta\left(\frac{s}{r\chi_s}\right)^f
\left(\frac{j}{r\chi_c}\right)^h.
$$

左侧严格递增，右侧严格递减。在 $r\to0$ 时右侧发散，在 $r\to1$ 时左侧发散，故有唯一内点根。规划者目标中的 $e\log s+(1-e)\log u$ 对 $(s,j)$ 严格凹，新增品种是凹的常报酬生产函数，取 $\log(N+\Delta N)$ 保持凹性，隐私损失的负值也为凹函数。因此规划者内点解是唯一最优解。市场结论仅限于上述正进入分支。

## 每个叶子如何夹住全部根

给定试探值 $r$，将存储方程乘以正的 $s(1-s)$，得到

$$
P(s,r)=(A+Cr-Hs^2)(1-s)-(B+Dr)s.
$$

证书中每个制度的 `r` 给出 $r_-,r_+$。`s_at_r` 分别给出两端对应的 $s$ 区间。`storage_signs` 依次记录每端在 $s$ 下界处的 $P$ 下界和在 $s$ 上界处的 $P$ 上界，必须严格呈现正、负、正、负。固定 $s$ 时，$P$ 对 $r$ 是仿射的。结合存储根的唯一性，两个区间的最小下界和最大上界就夹住所有中间 $r$ 对应的 $s$。

进入方程取左右两侧的对数差，得到

$$
F=(1-\theta)\log N-\log(1-r)
 +f\log\frac{r\chi_s}{s}
 +h\log\frac{\chi_c(r+B/D)}{1-s}.
$$

`entry_signs` 给出 $F(r_-)$ 的上界与 $F(r_+)$ 的下界，前者必须严格为负，后者必须严格为正。每次区间代入都覆盖叶子内全部参数。由前述单调性，所有根都位于这两个 $r$ 端点之间。令 $n=Dr/B$，即可恢复 $u=(1-s)/(1+n)$、$\kappa=n/(1+n)$、$j=(1-s)\kappa$、$d=s/\chi_s$ 与

$$
W=\Gamma\log\frac{N}{1-r}+e\log d+(1-e)\log(u/\chi_c)-Hs^2/2.
$$

## 怎样缩小政策前后差值的区间

若只将两个宽度较大的福利区间相减，很难识别小幅政策效应。下面给出用于收窄的完整差分恒等式。此处固定补贴净价比例 $q=1-\tau$。无下标的配置与工资取零补贴市场，下标 1 表示政策市场，$\Delta$ 表示政策减基准。记

$$
i=\Delta j/j,\qquad z=\Delta s/s,\qquad t=-\Delta u/u,\qquad y=\Delta r/r.
$$

令 $L(x)=\log(1+x)/x$ 且 $L(0)=1$。由 $L(x)=\int_0^1(1+vx)^{-1}\,dv$ 可知，它在 $x>-1$ 上为正且递减。定义

$$
J=L(i),\quad S=L(z),\quad U=L(-t),\quad R=L(y),\quad
T=L(-yr/(1-r)),\quad P_0=(1-r)R+rT,
$$

$$
l=(1-r)/P_0,\qquad M=ar/(\lambda s),\qquad n=j/u,\qquad k=s_1/u_1.
$$

将政策市场与零补贴市场的进入条件分别取对数后作差，得到
$(a/\lambda)\Delta r=l(J\Delta j+fMS\Delta s)$。再对存储条件作差，用 $\Delta\lambda=\lambda(\Delta s+\Delta j)/u_1$ 消去工资变化，得到

$$
V\Delta s=(fJl-k)\Delta j,\qquad
V=1+H(s+s_1)/\lambda+k-f^2MSl.
$$

只有当 $V$ 的区间不含 0 时才计算 $v=(fJl-k)/V$。于是 $\Delta s=v\Delta j$。令 $w=l(J+fMSv)$，则

$$
z=hMvi,\qquad t=n(1+v)i,\qquad y=hwi.
$$

由 $q\lambda_1 j_1=\lambda j(1+y)$ 得 $q(1+i)=(1+y)(1-t)$，从而

$$
[q-hw+(1+y)n(1+v)]i=\tau.
$$

仅在方括号内的量与零分离时，才用除法收紧 $i$。以上恒等式都没有除以 $\Delta j$ 或 $\Delta r$。最后令 $G=[1+(\gamma-1)e]T/P_0$，将对数差代入福利表达式，并用 $be/(\lambda s)=1+Hs/\lambda-fM$ 整理，

$$
\Delta d=jiv/\chi_s,
$$

$$
\Delta W=\frac{\lambda ji}{b}\left[
GJ-U+v\left((G-1)fMS+S-U+\frac{Hs}{\lambda}
\left[S-b(1+z/2)\right]\right)\right].
$$

每一次收窄都取旧界与恒等式所得新界的交集，最多进行 8 轮。`secant` 保留最后一轮的分母、$i$、$v$ 和福利方括号的界。若分母不能与 0 分离，程序跳过该次除法，保留已有的有效界。令 $x_0=d_0-d^*$、$x_1=d_1-d^*$。当两者均非正时，差距缩小量等于 $\Delta d$。两者均非负时，差距缩小量等于 $-\Delta d$。可能跨越规划者时，再用绝对值三角不等式，以及分母严格为正时的恒等式

$$
|x_0|-|x_1|=\frac{-\Delta d\,(x_0+x_1)}{|x_0|+|x_1|}.
$$

## 数值证据的可信边界

[实现](../econspec/enclosures.py)将精确有理端点向外转成 36 位十进制区间。加减乘除使用独立的向下和向上舍入环境。`Decimal.ln` 的契约为按最近值、平局取偶正确舍入，程序对左端结果取 `next_minus`，对右端结果取 `next_plus`，各再扩大一个相邻可表示值。$\log1=0$ 直接精确处理。接近零时，$L(x)$ 还可用 1 和 $1/(1+x)$ 之间的区间包围。整个判定过程在对数空间完成，无需求指数。展示界继续向外舍入为 16 位有效数字，符号判断以展示界为准。

二进制浮点计算只提出候选根区间。端点的十进制值在进入证书前必须重新通过有向区间检验。复验器直接读取这些端点，无需信任候选搜索。复验器与生成器共享区间算术实现。上述推导依赖手工数学论证，数值部分依赖 Python 的有向舍入和对数契约。`lean_checked=false` 表示完整区间证书尚未由 Lean 机械检验。另见[自动化测试](../tests/test_enclosures.py)，其中用有理数级数复核对数包围，用 60 位独立牛顿法检查角点和内部点。这些点检用于排查实现错误，连续域结论依靠闭盒覆盖与区间不等式。

[独立整数复核](enclosure-review.md)还使用另一套区间算术，通过整数、有理数和对数级数余项重新检查示例的 66 个完整叶子，可用于交叉核对十进制包围结果。
