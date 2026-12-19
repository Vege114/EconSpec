# 算法开源与算力需求 · 图 10

对应谢丹夏、魏文石、李尧（2026）正文第 53 页和网络附录（九）第 III-5 至 III-6 页。这个拓展需要区分**按论文所印方程求解**、**根据图形重建情景**和**从各厂商最优条件重新推导**。三种口径都保留，便于检查结论依赖哪些假设。

## 运行

```python
from econspec.algorithm import solve_algorithm
from econspec.data_compute import Parameters

p = Parameters()  # 表 1
chart = Parameters(chi_s=0.5, chi_c=0.5)  # 据图 10 推断
for model, variant in [(p, "printed"), (chart, "figure"), (chart, "foc")]:
    for regime in ("closed", "open"):
        x = solve_algorithm(model, regime, 4, A=2, variant=variant)
        print(
            variant,
            regime,
            x["K_c"],
            x["W"],
            x["profit"],
            x["residual"],
            x["printed_residual"],
            x["foc_residual"],
        )
```

`efficiency` 是图中横轴 $q_c$，曲线约从 1.1 画至 4。`A` 是开源带来的创新效率增益，与 $q_c$ 是两个独立参数。论文给出二者大于 1，未给 $A$ 的具体值。函数默认 `A=2`，来自下文的图形推算。允许取 1 以检查模型退化到基准市场的极限。`profit` 表示附录末尾用于比较的进入者总预期收益 $\Delta N\,\pi_n$，尚未扣除创新投入。

## 复核结果

| 方程选择 | 单位成本 $\chi_s=\chi_c$ | 闭源 $K_c$，$q_c=1.1\to4$ | 闭源 $\kappa_{c2}$，$q_c=4$ | 闭源 $W$，$q_c=4$ |
|---|---:|---:|---:|---:|
| `printed` 按印刷公式，表 1 | 0.2 | 3.17182 → 3.15791 | 0.30653 | 2.00224 |
| `printed` 按印刷公式，调整成本 | 0.5 | 0.90948 → 0.91349 | 0.23087 | 0.70575 |
| `figure` 按图重建 | 0.5 | 0.89475 → 0.90580 | 0.16985 | 0.65866 |
| `foc` 按边际收益重推 | 0.5 | 0.84975 → 0.84276 | 0.24105 | 0.72351 |

据图重建的 30 个点（$1.1, 1.2, \ldots, 4$）上，开源比闭源的进入者总预期收益高 0.494 至 0.698，福利高 0.605 至 0.790。论文中“闭源时效率提高会增加算力总需求”的方向**依赖成本与方程选择**。

重建的开源配置固定为 $d=1.16318$、$K_c=0.83682$、$\kappa_{c2}=0.27496$、$\Delta N=1.31937$、$\kappa_{cn}=0.41244$。在 $q_c=1.5,2.5,3.5$ 三处，[36 个图形读数](../econspec/figure_refs.json) 中 33 个落在读图容差内。超出容差的 3 个点均为开源福利，式（13）的计算值比图上虚线高 0.01958 至 0.01997。程序始终用 $\ln c-\phi d^2/2$，未对曲线做平移。

## 额外设定如何得到

1. 图中开源的 $d+K_c\approx 2$，闭源曲线也满足这一关系。若两种单位成本相同，劳动出清给出 $\chi_s=\chi_c\approx 1/2$。表 1 的 0.2 要求 $d+K_c=5$，与图的坐标范围冲突。求解器不会自行改动传入的单位成本。
2. 开源生产新品种的技术为 $\Delta N=A N^\theta d^{\eta_2}(\kappa_{c2}K_c)^{1-\eta_2}$。代入图中开源读数 $1.319,1.163,0.275,0.837$ 及表 1 的其他参数，得 $A\approx2$。
3. 定义 $\xi=N\kappa_{cn}/(\Delta N\kappa_{co})$，其中 $\kappa_{co}=1-\kappa_{cn}-\kappa_{c2}$。由闭源两端曲线读数推得 $\xi\approx0.37,0.80$。这与 $(1-\eta_1)q_c^{1-1/\gamma}$ 相符，与式（A.31）印出的 $q_c^{(1-1/\gamma)(1-\eta_1)}\approx1.02,1.34$ 有明显差距。`figure` 尝试将因子 $1-\eta_1$ 移出指数，**这一括号位置是推测**。无法从图形确定作者代码的具体写法。

## 求解与检验

记 $s=L_s$，$k=\kappa_{c2}$，$\alpha=1/\gamma$，$\beta=1-\alpha$，$b_i=1-\eta_i$，$r=\kappa_{cn}/(1-k)$。取 $d=s/\chi_s$、$K_c=(1-s)/\chi_c$。设 $B=A$（开源）或 $B=1$（闭源），则

$$
\Delta N=B N^\theta d^{\eta_2}(kK_c)^{b_2},\qquad
\frac{r}{1-r}=\frac{\Delta N}{N}\xi,\qquad
k=\frac{\alpha r b_2}{\beta b_1+\alpha r b_2}.
$$

式（A.28）或（A.30）可统一写为

$$
\frac{\beta\eta_1+\alpha r\eta_2}{s}
=\frac{\beta b_1+\alpha r g}{1-s}+\frac{\phi s}{\chi_s^2}.
$$

| 情况 | $g$ | $\xi$ |
|---|---|---|
| 开源，式（A.28）至（A.29） | $b_2$ | $1$ |
| 闭源 `printed`，式（A.30）至（A.32） | $\eta_2$ | $q_c^{\beta b_1}$ |
| 闭源 `figure` | $\eta_2$ | $b_1 q_c^\beta$ |
| 闭源 `foc` | $b_2$ | $q_c^{\beta b_1/(1-\beta b_1)}$ |

三种情况复用基准模型的求根器，将 $\ln(B\xi)$ 作为创新项的偏移量。令 $q_o=q_c$（开源）或 $q_o=1$（闭源），旧厂商和新厂商的单个产出分别为

$$
y_o=d^{\eta_1}(q_o\kappa_{co}K_c/N)^{b_1},\qquad
y_n=d^{\eta_1}(q_c\kappa_{cn}K_c/\Delta N)^{b_1}.
$$

式（A.26）给出 $c=(Ny_o^\beta+\Delta N y_n^\beta)^{1/\beta}$。开源时两种厂商对称，故配置与 $q_c$ 无关，福利随 $\ln q_c$ 的斜率为 $b_1$。

**重新推导的依据**　闭源时，以 $z$ 表示新厂商与旧厂商单个算力投入之比。共同算力价格要求单个算力投入之比等于销售额之比，即 $z=(y_n/y_o)^\beta=(q_c z)^{\beta b_1}$。解得 $\xi=z=q_c^{\beta b_1/(1-\beta b_1)}$。创新部门的算力产出弹性为 $b_2$，从算力需求推出的劳动方程右侧用 $b_2$。印出的式（A.30）在右侧仍用 $\eta_2$。`foc` 保留这两处重新推导，便于和印刷公式比较。

`residual` 检查所选方程和资源约束，`printed_residual` 始终回代论文所印方程。`foc_residual` 独立计算 CES 销售份额，检查劳动平衡和三处算力的边际收益是否相等。等式的相对差取两侧差值绝对值除以两侧较大值。例如 $q_c=4$ 时，重建的闭源曲线在所选方程下残差小于 $10^{-12}$，代回印刷公式却为 0.399，按边际收益检验为 0.371。图形接近本身不能证明这些条件成立。
