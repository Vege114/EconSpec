# 独立复核创新算力补贴

给定相同的经济假设，换一种求解方法，是否仍会选中相同的网格点？[独立复核程序](../econspec/controls/policy_audit.py)使用 Python 标准库的 60 位 Decimal 运算。它从原始参数开始，分别计算零补贴市场、规划者和政策均衡。主程序的价格、配置和分类仅用于事后比较。

## 复核两份示例

在项目根目录运行以下命令。前两条命令分别生成[区域扫描](regions.md)和[预算选优](choice.md)的记录。若已有记录，可直接运行后两条命令。

```sh
python3 -m econspec regions examples/policy_regions.json --record > regions-run.json
python3 -m econspec choose examples/budget_choice.json --record > choice-run.json
python3 -m econspec.controls.policy_audit regions-run.json
python3 -m econspec.controls.policy_audit choice-run.json
```

| 记录 | 检查对象 | 本次最大字段绝对差 |
| --- | --- | ---: |
| [区域扫描](../examples/policy_regions.json) | 361 个格点的福利变化、共享变化、与规划者的距离变化、补贴及相应判断 | $3.68\times10^{-15}$ |
| [预算选优](../examples/budget_choice.json) | 17 个补贴率各 3 组参数，另有 4 个候选情景和 8 个预算区间端点情景，共 63 次比较 | $4.62\times10^{-15}$ |

区域扫描的补贴率为 25%。当共享改善指“更接近社会最优”时，361 个格点中有 42 个同时改善共享和福利。换为“共享量增加”后，满足两项目标的有 33 个。两项计数来自同一组均衡。预算上限为 0.2 单位消费品时，选优示例给出的名义候选约为 26.0901%，考虑两组扰动后的稳健候选约为 15.3460%。复核程序逐项比较候选配置、价格和收支，并检查候选值至少达到对应的可行网格最优值。

`status` 为 `matched` 表示本次检查的字段一致。`mismatch` 时，`mismatches` 列出有差异的字段路径。`incomplete` 表示尚有未能比较的样本或约束区间，两种情况均以状态码 1 退出。`unsolved` 区分原记录未解和高精度算法未收敛。`max_absolute_error` 与 `worst_field` 给出最大绝对差及其位置，`max_decimal_residual` 报告高精度方程的最大残差。不同平台的末位数字可能略有变化。

## 单独核对临界值

```python
from econspec.controls.policy_audit import reference

baseline = reference({})
for rate in ("0.26090110", "0.26090111", "0.60088769", "0.60088770", "0.95", "0.99"):
    row = reference({}, rate)
    print(rate, row["tax"], row["W"] - baseline["W"])
```

第一对补贴率对应的财政支出分处 0.2 两侧。第二对补贴率对应的福利变化由正转负。把补贴率从 95% 提到 99% 时，财政支出反而从约 4.0090 降到 3.6954。算力投入与价格都会响应补贴，不能依据一次预算穿越就认定所有更高补贴率都超支。

## 计算方法和边界

主求解器先给定新增品种占比，再消元和二分。[复核程序](../econspec/controls/policy_audit.py)改用存储劳动 $s$、创新算力劳动 $j$ 为未知量，令生产算力劳动 $u=1-s-j$。记 $e=\eta_1$，$f=\eta_2$，$r=\Delta N/(N+\Delta N)$，$q=1-\tau$。直接用技术函数计算新增品种，联立求解两个条件。

$$
\frac{z e + a f r}{s} - \frac{z(1-e)}{u} - \frac{\phi s}{\chi_s^2}=0,
\qquad
\frac{a(1-f)r}{j}-q\frac{z(1-e)}{u}=0.
$$

市场取 $a=1/\gamma$、$z=1-a$。规划者取 $a=e+1/(\gamma-1)$、$z=q=1$。牛顿迭代每步要求三项劳动均为正且最大方程残差下降，收敛阈值为 $10^{-44}$。随后从单品种产量和 CES 聚合恢复消费，从数据中介收支恢复工资，并用家庭预算计算净分红。

比较采用 $10^{-11}$ 相对容差。对数消费、福利、变化量及约束余量另设 $10^{-11}$ 的绝对容差。联合改善仍按 $10^{-10}$ 判断，预算可行性按实际支出判断，不放宽预算。若极接近阈值时两种算法的分类不同，报告保留该分歧。

复核覆盖原网格、选中的候选和已报告的预算或共享约束区间端点。它没有重新搜索所有连续参数点，也没有逐条核对区域边界或报告文本。核对原始记录的全部字段请另用 `python3 -m econspec replay 文件名.json`。两种算法一致仍不能证明连续域上的全局最优、交点唯一性或模型假设正确。
