# 放宽借贷限制后，有多少家庭会负债？

[可编辑示例](../examples/aiyagari.json)比较两个长期稳态。家庭会在高收入和低收入之间转换，无法购买针对收入风险的完全保险。基准情景禁止借款，反事实允许每户借入最多 1 单位最终品。企业仍按同一技术雇用劳动和资本，利率和工资在两种情景中分别由市场决定。

| 指标 | 禁止借款 | 最多借 1 单位 |
| --- | ---: | ---: |
| 年净利率 | 2.4199% | 2.6009% |
| 每单位有效劳动的工资 | 1.2854 | 1.2730 |
| 家庭平均净资产，即企业人均资本 | 6.9392 | 6.7550 |
| 负债家庭比例 | 0 | 11.2502% |
| 位于资产下限的家庭比例 | 5.4233% | 4.4639% |
| 净资产第 10 百分位数 | 0.570 | −0.265 |
| 第 25 百分位数 | 2.720 | 2.203 |
| 中位数 | 6.328 | 6.098 |
| 第 75 百分位数 | 10.332 | 10.352 |
| 第 90 百分位数 | 14.028 | 14.472 |

在这组参数和网格下，借款使部分低资产家庭能提前消费，净资产为负的家庭约占九分之一。稳态人均资本减少，资本边际产出和净利率上升。第 75 百分位数变动很小，网格误差足以影响方向判断。两列分别对应完整的稳态分布，无法据此推算改革当年的借款人数或同一户的福利变化。

## 运行和复核

```sh
python3 -m econspec validate examples/aiyagari.json
python3 -m econspec compile examples/aiyagari.json
python3 -m econspec solve examples/aiyagari.json
python3 -m econspec export examples/aiyagari.json > wealth.json
python3 -m econspec replay wealth.json
python3 -m unittest tests.test_aiyagari
```

单独核对存档候选时可调用 `verify_aiyagari`，它不重新寻找利率或调用策略迭代。下列代码同时打印存档中的分布质量、一期转移误差和资本供需差。

```python
import json
from pathlib import Path
from econspec import call_tool

record = json.loads(Path("wealth.json").read_text(encoding="utf-8-sig"))
candidate = record["result"]["solution"]["candidate"]
audit = call_tool("verify_aiyagari", {**record["arguments"], "candidate": candidate})
assert audit["valid"]
for name in ("baseline", "policy"):
    case = candidate[name]
    checks = audit[name]
    mass = sum(sum(row) for row in case["distribution"])
    print(name, mass, checks["residuals"]["stationarity"], case["assets"] - case["capital"])
    print(checks["approximation"])
```

`candidate.baseline` 与 `candidate.policy` 各含资产网格 `grid`，以及储蓄选择 `savings`、家庭消费 `household_consumption`、价值函数 `values` 和联合分布 `distribution`。每个矩阵的第 0 行为低收入，第 1 行为高收入，列按期初资产从低到高排列。例如 `savings[0][j]` 是低收入家庭持有 `grid[j]` 时选择的下期净资产。`debt_share` 只累计严格负值，`at_floor` 记录在借贷边界上的质量，两者口径不同。分位数选取累计概率首次达到目标的网格值。`comparison` 中各项等于反事实减基准。

## 模型来源与可修改的设定

[Aiyagari（1994），第 665–670 页，式 (1)、(2)、(5)、(8)](https://www.sfu.ca/~kkasa/aiyaga94.pdf)给出家庭的跨期预算、借贷边界、动态规划和按稳态分布加总资产的思路。第 675 页采用一年一期、贴现因子 0.96、资本份额 0.36 和折旧率 0.08，示例沿用这四项。论文的定量分析考察相对风险厌恶系数 1、3、5，使用更细的劳动效率过程。[论文出版信息](https://doi.org/10.2307/2118417)

这里取相对风险厌恶系数 2，生产率 1，固定劳动供给。两种效率水平和转移矩阵为教学设定。可参考 [Sargent 与 Stachurski 的两状态数值模型](https://eqm.quantecon.org/aiyagari.html)理解家庭和企业的关系。放宽借贷限制是本项目的政策实验。上表没有按原文数值拟合。

| 输入 | 约束和解释 |
| --- | --- |
| `parameters.beta`、`alpha` | 贴现因子和资本份额，分别严格介于 0 与 1 之间 |
| `parameters.productivity`、`depreciation` | 生产率为正，折旧率取闭区间 $[0,1]$ |
| `baseline_borrowing_limit`、`borrowing_limit` | 均在 `parameters` 下，表示允许借入的非负金额 $b$，资产下限为 $-b$ |
| `income.efficiency` | 两个严格正值，按从低到高填写，示例为 0.5 和 1.5 |
| `income.transition` | 两行两列，各行概率严格为正、精确加总为 1。行表示当期效率，列表示下期效率，示例维持当期状态的概率均为 90% |
| `grid.asset_max`、`grid.intervals` | 上界须为正且不小于任一借贷额度，区间数为 20 至 360。网格在债务边界附近加密，包含零和两个端点 |

### 怎样求一个稳态

给定净利率 $r$，先由效率转移矩阵 $P$ 的不变分布计算平均有效劳动 $L$，再用企业的边际条件求资本需求 $K$ 和工资 $w$。

$$
Y=A K^\alpha L^{1-\alpha},\qquad
(r+\delta)K=\alpha Y,\qquad wL=(1-\alpha)Y.
$$

家庭在每个效率 $z$ 和资产 $a$ 处选择下期净资产 $s$。消费 $c=(1+r)a+wz-s$ 须为正，效用 $-1/c$ 与通常的系数 2 的 CRRA 写法相差一个常数。用邻近网格点间的线性插值 $\widetilde V$ 计算延续价值。

$$
V(z,a)=\max_{-b\le s\le a_{\max},\ c>0}
\left[-\frac{1}{c}+\beta\sum_{z'}P_{zz'}\widetilde V(z',s)\right].
$$

Howard 策略迭代交替改进储蓄选择和求解给定策略下的价值函数。若 $s$ 落在 $a_j$ 与 $a_{j+1}$ 之间，置 $t=(s-a_j)/(a_{j+1}-a_j)$，把质量按 $1-t$ 和 $t$ 分给两点。两点资产的加权均值仍为 $s$。同时按 $P$ 转移效率。所得联合转移矩阵采用[Grassmann、Taksar 和 Heyman 的状态消元方法](https://ideas.repec.org/a/inm/oropre/v33y1985i5p1107-1116.html)求不变分布 $\mu$。若发现多个闭合状态类，程序会停止并说明原因。

用割线步与二分回退调整 $r$，直至 $\left|\sum_{z,j}\mu_{z,j}a_j-K\right|<5\times 10^{-10}$。搜索要求 $-\delta<r<1/\beta-1$，同时保证最低收入能支付限额债务的利息并留下正消费。若无法得到包住交点的区间，先扩大资产上界或加密网格。失败本身不能证明模型不存在均衡。

### 数值核验覆盖哪些条件

[独立核验函数](../econspec/aiyagari.py)对每个家庭状态穷举所有可行网格段，分别比较段内最优点和边界。它重算 Bellman 方程、策略价值、可获利偏离与左右导数，连稳态概率为零的状态也检查。另从头转移一次联合分布，核对概率总和、转移前后绝对差之和、劳动供给、价格、企业利润、资本和资源出清，以及分位数和两情景变化。最大核验误差须不超过 $10^{-8}$。单元测试还从全部家庭持有零资产的初始分布出发，向前迭代 1,200 期核对粗网格结果。求解使用专门的策略迭代和稀疏消元程序，复用模型工具和重放接口。这些检查没有证明均衡唯一性或连续问题的精确解。

## 网格误差有多大

`checks.policy.approximation` 单列连续模型的 Euler 偏差。令 $e=\beta(1+r)c^2E[1/(c')^2]-1$，在下限取 $\max(e,0)$，其他位置取 $|e|$。其中未来边际效用采用相邻点加权。下表固定资产上界为 45，改变区间数，只列出允许借款的情景。均值按稳态概率加权，最大值涵盖所有状态。

| 区间数 | 净利率 | 家庭负债占比 | 资本 | Euler 偏差均值 | Euler 偏差最大值 |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 60 | 2.625420% | 11.2318% | 6.73065 | 0.004179 | 0.028834 |
| 120 | 2.607442% | 11.2619% | 6.74848 | 0.002504 | 0.017075 |
| 240 | 2.600897% | 11.2502% | 6.75499 | 0.001286 | 0.010873 |
| 360 | 2.599098% | 11.2445% | 6.75678 | 0.001072 | 0.007210 |

分布统计不保证随网格加密单调变化。另将上界提高至 72、区间数设为 304，净利率为 2.600860%，负债占比为 11.2395%。若将上界降至 12、区间数降至 72，约 10.9% 的家庭落在上界，`grid_warning` 会提醒扩大网格。即使此时有限网格上的市场能够出清，截断偏差仍然明显。`bellman_error_bound_on_grid` 是同一有限网格、同一组价格下，Bellman 残差除以 $1-\beta$ 的估算，不包含网格近似和价格误差。

```python
import json
from pathlib import Path
from econspec import call_tool

model = json.loads(Path("examples/aiyagari.json").read_text())
for top, n in [(45, 60), (45, 120), (45, 240), (45, 360), (72, 304), (12, 72)]:
    model["grid"] = {"asset_max": top, "intervals": n}
    result = call_tool("solve_equilibrium", {"model": model})
    case = result["candidate"]["policy"]
    errors = result["checks"]["policy"]["approximation"]
    print(top, n, case["interest"], case["debt_share"], case["capital"], errors)
```
