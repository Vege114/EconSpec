# 第 0 代的养老金福利在哪些资本弹性下变号？

将[代际算例](../examples/generations.json)的基准缴费率设为 10%，改革缴费率设为 15%。两种永久制度从相同初始资本出发。让资本弹性 $a=\alpha$ 在 $[1/6,1/3]$ 连续变化，考察第 0 期出生者一生的消费等价变化（CEV）。

默认设置返回 33 个首尾相接的闭区间。相邻区间只共享端点。以 $l=26565373/100663296$、$r=13282687/50331648$ 表示最窄的未定区间两端。

| 资本弹性范围 | 子区间数 | 数值界给出的方向 |
| --- | ---: | --- |
| $[1/6,l]$ | 21 | 严格受益 |
| $[l,r]$ | 1 | 整段无法判定同一符号 |
| $[r,1/3]$ | 11 | 严格受损 |

两侧区间分别给出 $l$ 处为正、$r$ 处为负。由下述连续性，开区间 $(l,r)$ 内至少有一个零点。未定段约为 $[0.2639032702,0.2639032801]$，宽度小于 $10^{-8}$。这项计算没有证明交点唯一性，也没有对其他代或稳态福利作判断。这里的区间界由 Python 数值程序计算，另见[单点 Lean 证书的适用范围](pension-proof.md)。

## 复算和读取结果

在仓库根目录运行以下命令。模型采用[两期代际交叠模型](olg.md)的输入约束，包括任意允许的 $\beta>0$。程序检查原模型，随后将其中的标量 `alpha` 替换成给定区间，要求 $0<\text{lower}<\text{upper}<1$。

```sh
python3 - <<'PY'
import json
from fractions import Fraction
from pathlib import Path
from econspec.pension_interval import enclose

m = json.loads(Path("examples/generations.json").read_bytes())
m["parameters"].update(baseline_tax="1/10", payroll_tax="3/20")
result = enclose(m, Fraction(1, 6), Fraction(1, 3))
for key in ("status", "coverage", "counts", "certified_fraction", "unresolved_intervals"):
    print(key, result[key])
for row in result["leaves"]:
    print(row["lower"], row["upper"], row["sign"], row["consumption_equivalent"])
PY
python3 -m unittest tests.test_pension_interval
```

- `coverage` 为真表示程序用有理数逐段检查了首尾相接和整个定义域的覆盖。只要还存在未定段，`status` 即为 `partial`。`certified_fraction` 是已判定区间的长度占比，本例为 $16777215/16777216$。
- `leaves` 按左端点排序，端点为有理数字符串。`consumption_equivalent` 给出整段 CEV 的下界和上界，采用比例单位，0.01 表示 1%。`capital` 是两种制度各自的下一期资本界。`log_ratio_at_midpoint` 和 `log_ratio_derivative` 分别记录下文 $F$ 的中点值区间和整段导数区间。
- CEV 下界大于零时记为 `positive`，上界小于零时记为 `negative`。两种税率相同时，整段有 $\mathrm{CEV}=0$，直接给出 `zero`。其余情况保留 `unresolved` 并按有理中点逐层二分。
- `max_leaves` 默认为 128，可设为 1 至 256。达到叶子数上限或深度 24 后，未定段记录 `limit`。算术失败时保留 `reason="arithmetic"` 和空的数值界。`unresolved_intervals` 合并相邻未定段，原始分段在 `leaves` 中保留。

## 从家庭预算到区间界

记 $G=1+n$、$q=1-\delta$、$B=(1-a)A$、$D=aA$、$L=\ln k_0$、$C=1+\beta$、$\nu=\beta/C$。对每种缴费率 $\tau$，记下一期人均资本为 $x>0$，并令

$$
z=q x^{1-a},\qquad t=\frac{\tau B}{D+z},\qquad
H=\frac{\beta(1-\tau)B e^{aL}}{G}.
$$

储蓄是 $Gx$，退休时领取 $G\tau Bx^a$，储蓄总回报倍数为 $R=q+D/x^{1-a}$。由两期预算及欧拉方程 $c_o=\beta R c_y$，得到

$$
x(C+t)=H,\qquad
c_y=(1-\tau)B e^{aL}\frac{1+t}{C+t}.
$$

资本方程左端从零增至无穷，对 $x$ 的导数为 $C+\tau B(D+a z)/(D+z)^2>0$。给定 $a$ 时正资本解存在，且它随 $a$ 连续可微。令 $u=\ln x$，先用 $0\le t\le\tau B/D$ 对 $u=\ln H-\ln(C+t)$ 求初始界。再由当前 $u$ 的界计算 $z$ 和 $t$，用同一等式右端的区间与当前界取交集，至多更新 14 次。每次交集均保留整段参数的真实解，提前停止只影响界的宽度。

把一生效用除以 $1+\beta$，消去在两种制度中相同的项，得到

$$
J_\tau=\ln\left((1-\tau)\frac{1+t}{C+t}\right)+\nu\ln R,\qquad
F=J_{\rm policy}-J_{\rm baseline},\qquad
\mathrm{CEV}=e^F-1.
$$

## 控制同一参数反复出现造成的界宽

为缩小两种制度直接相减的区间宽度，再对同一个 $a$ 求全导数。令

$$
p=\frac{z}{D+z},\quad d=1-p,\quad \rho=\frac{t}{C+t},\quad
h=L-\frac{1}{1-a},\quad b=pu-\frac{1}{1-a}-\frac{d}{a}.
$$

由资本方程隐式求导，得到

$$
u'=\frac{h-\rho b}{1-\rho p(1-a)},\qquad
J_\tau'=\frac{t\beta}{(1+t)(C+t)}\left[b-p(1-a)u'\right]
+\nu d\left[\frac1a+u-(1-a)u'\right].
$$

当缴费率为零时 $t=0$，上式仍然有效。对闭区间 $I$ 和有理中点 $m$，中值定理给出 $F(I)\subseteq F(m)+(I-m)F'(I)$。程序将此界与直接计算得到的界取交集，再取指数并减一。覆盖整段的依据是区间运算与中值定理。测试另外用原始预算对储蓄二分求解，在端点和中点核对数值。

计算沿用[区间运算模块](../econspec/enclosures.py)的 36 位十进制有效数字。分数转换和四则运算分别向下、向上舍入。对数与指数取最近舍入值，再向外扩一格可表示数，精确的 $\ln 1=0$ 除外。发布上下界时再按相应方向舍入到 16 位有效数字。复算可用同一模型、区间与 `method.max_leaves` 重新调用 `enclose`。
