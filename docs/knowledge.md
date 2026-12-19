# 算法知识创新 · 附录（八）

谢丹夏、魏文石、李尧（2026）网络附录第 III-5 页给出计划者的目标、技术约束和式（A.25），没有对应的数值表。这里做两次计算，一次从约束出发最大化福利，一次按印刷版（A.25）逐式求根，最后把两组配置都代回同一目标。

## 示例与结果

```python
from econspec.data_compute import Parameters
from econspec.knowledge import solve_knowledge

p = Parameters()
for variant in ("foc", "printed"):
    x = solve_knowledge(p, A=1, omega=0.5, variant=variant)
    print(variant, x["d"], x["W"], x["foc_residual"], x["printed_residual"], x["global_gap"])
```

示例取表 1 的基础参数，另设初始算法存量 $A=1$、算法研发的数据弹性 $\omega=0.5$。这两个值由复现者选定。附录简化了存储器生产，因此 $\chi_s$ 在此处不参与计算。我们假设非竞争性数据可全部复用，令三个部门的可用量 $D_3=D=d$，同时保留二次隐私损失。若不约束 $D_3$ 与消费者提供的数据之间的关系，研发数据没有成本或上限。若 $\phi=0$，共享量也没有有限最优值。

| 变量 | 最大化目标 `foc` | 求解印刷式 `printed` |
|---|---:|---:|
| 研发劳动 $L_a$ | 0.334536 | 0.001617 |
| 数据 $d$ | 4.165437 | 7933.342255 |
| 算力 $K_c$ | 3.327319 | 4.991915 |
| 创新算力份额 $\kappa_{c2}$ | 0.523972 | 0.568160 |
| 算法增量 $\Delta A$ | 1.180462 | 3.581596 |
| 新品种 $\Delta N$ | 5.097143 | 1326.678914 |
| 对数消费 | 3.975390 | 16.562809 |
| 隐私损失（带符号） | −0.867543 | −3146895.966650 |
| 福利 $W$ | **3.107847** | **−3146879.403841** |

两列各自所解方程的最大相对残差都小于 $10^{-12}$。右列若仅将数据量降低 1%，福利就会提高。它满足印刷式，却没有实现附录列出的福利最大化。左列在内点沿三个方向做中心差分，通过了梯度检查。测试还直接计算了包含零研发、零创新角点在内的 12,800 个可行配置，没有找到更高的福利。

## 方程差别

写 $l=L_a$、$k=\kappa_{c2}$、$b_i=1-\eta_i$。按附录的技术约束有

$$
K_c=\frac{1-l}{\chi_c},\quad
\Delta A=A^\theta d^\omega l^{1-\omega},\quad
X=(A+\Delta A)d,\quad
\Delta N=N^\theta X^{\eta_2}(kK_c)^{b_2}.
$$

目标函数为

$$
W=\Gamma\ln(N+\Delta N)+\eta_1\ln X+b_1\ln((1-k)K_c)-\phi d^2/2.
$$

记 $r=\Delta N/(N+\Delta N)$、$v=\Delta A/(A+\Delta A)$、$h=\eta_1+\Gamma r\eta_2$、$g=b_1+\Gamma r b_2$。在求导时，算法存量中只有新增部分会随本期劳动和数据变化。有效数据 $X$ 对研发劳动和共享数据的弹性分别为 $(1-\omega)v$ 与 $1+\omega v$。由此得到

$$
\frac{(1-\omega)vh}{l}=\frac{g}{1-l},\qquad
\frac{(1+\omega v)h}{d}=\phi d,\qquad
\frac{\Gamma r b_2}{k}=\frac{b_1}{1-k}.
$$

印刷版（A.25）的第三式相同，前两式读作

$$
\frac{\Gamma r\omega\eta_2+(1-\omega)\eta_1}{l}
=\frac{b_2\Delta N+b_1}{1-l},\qquad
\frac{\Gamma r(1+\omega)\eta_2}{l}+\frac{\omega\eta_1}{d}=\phi d.
$$

尤其是第二式第一项的分母印作 $l$。研发劳动变小时，该项会很大，照排求根时便需要巨大的 $d$ 与之平衡。`printed` 先给定 $\ln(\Delta N/N)$，依次算出 $l,d,k$，再用创新技术检验 $\Delta N$。程序在对数区间 $[-256,256]$ 内扫描并求解首个发现的变号区间，不承诺解唯一。若没有找到变号区间，会返回 `no_bracket`，此时解的存在性仍待确定。

## 怎样排除较差的局部解

设 $H(r)=-r\ln r-(1-r)\ln(1-r)$，端点用连续延拓。利用恒等式

$$
\ln(N+\Delta N)=\max_{0\le r\le 1}
\left[(1-r)\ln N+r\ln\Delta N+H(r)\right]
$$

可以先固定 $r$ 求配置，再对 $r$ 做一维优化。给定 $r$，条件最优解满足

$$
k=\frac{\Gamma r b_2}{g},\qquad
l=\frac{h(1-\omega)v}{g+h(1-\omega)v},\qquad
d=\sqrt{\frac{h(1+\omega v)}{\phi}}.
$$

将这些式子代入 $v/(1-v)=A^{\theta-1}d^\omega l^{1-\omega}$。左侧对 $v$ 的弹性是 $1/(1-v)$，右侧弹性为 $\omega^2 v/[2(1+\omega v)]+(1-\omega)(1-l)<1$，故只有一个内点根。固定 $r$ 时，零研发的劳动边际回报趋于无穷，$l$ 接近 1、$d$ 接近零或无穷都会压低目标，因此该根给出条件最大值。$r=0$ 时取 $k=0$。

去掉 $\Gamma H(r)$ 后，固定配置的目标关于 $r$ 是仿射函数。对所有配置取上确界得到凸函数 $G(r)$。在每个子区间上，$G$ 的端点割线不低于 $G$ 本身，因此“割线加 $\Gamma H$”在区间上的最大值就是福利上界。若割线斜率为 $m$，最大值点为 $1/(1+\exp(-m/\Gamma))$ 截到区间内。求解器优先细分上界最高的区间，并比较发现的其他驻点。`global_gap` 是所返回配置与剩余福利上界的距离，采用浮点运算。示例左列该差约 $1.62\times 10^{-10}$，没有做区间算术或 Lean 形式证明。

[测试](../tests/test_knowledge.py) 还包含一个有三个驻点的构造例。简单二分可能停在福利约 −0.34033 的局部极大值，上述区间检查找到更高的 −0.32417。
