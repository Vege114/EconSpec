# 算力扩容会降低劳动收入份额吗？

[两类任务示例](../examples/automation.json)给出了两个方向相反的结果。劳动者保留四分之一数据许可费时，算力上限从 2 提到 10，自动化比例从 15.34% 升到 47.62%，劳动收入份额从 52.19% 降到 38.93%。再把上限提到 14，自动化比例继续上升，**劳动收入份额却回升到 39.59%**。这两段比较的技术、劳动供给和产权相同。

这是 EconSpec 自拟的单期教学模型。它沿用[直接劳动与数字化](digital.md)区分直接用工和算力运营用工的思路，并借用[算力上限与数据收益权](instruments.md)中的许可租金和数据供给激励。任务技术、偏好、两类家庭和全部数值均由本项目设定。没有用论文图表估计参数，也没有对现实就业作预测。

## 运行与复算

```sh
python3 -m econspec validate examples/automation.json
python3 -m econspec compile examples/automation.json
python3 -m econspec solve examples/automation.json
python3 -m econspec export examples/automation.json > automation-record.json
python3 -m econspec replay automation-record.json
```

输入中的 `baseline` 和 `policy` 各列明算力上限和劳动者的数据收益份额。一次求解分别改变两个条件，再同时改变。工资和其他价格均以最终消费品计价。

| 返回字段 | 算力上限 | 劳动者数据收益份额 | 自动化比例 | 工资 | 劳动收入份额 | 最终产出 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `baseline` | 2 | 25% | 15.34% | 3.0708 | 52.19% | 47.0705 |
| `capacity_only` | 10 | 25% | 47.62% | 2.5000 | 38.93% | 51.3750 |
| `rights_only` | 2 | 75% | 21.05% | 2.7500 | 44.96% | 48.9375 |
| `candidate` | 10 | 75% | 49.13% | 2.0943 | 32.15% | 52.1141 |

`comparison` 下的 `capacity_only_vs_baseline` 和 `rights_only_vs_baseline` 分别给出单项变化。`vs_capacity_only` 是扩容后再改变数据收益权的差值，`vs_rights_only` 是改变收益权后再扩容的差值。`vs_baseline` 包含两项变化。份额差按小数给出，乘 100 可得百分点。

下列代码先核对四个情景，再复算开头的反例。所有数字均保存为有理数字符串。请在展示时才舍入。

```python
import json
from fractions import Fraction
from pathlib import Path
from econspec import call_tool

spec = json.loads(Path("examples/automation.json").read_text(encoding="utf-8"))
compiled = call_tool("compile_model", {"model": spec})
result = call_tool("solve_equilibrium", {"model": spec})
for name, model in {"candidate": spec, **compiled["references"]}.items():
    audit = call_tool("verify_automation", {"model": model, "candidate": result[name]})
    assert audit["valid"], audit["violations"]

spec["policy"] = {"capacity": 14, "worker_data_share": "1/4"}
record = call_tool("export_experiment", {"model": spec})
z = record["result"]["solution"]["candidate"]
assert Fraction(z["labor_share"]) == Fraction(154, 389)
assert Fraction(z["labor_share"]) > Fraction(result["capacity_only"]["labor_share"])
assert call_tool("replay_experiment", {"record": record})["status"] == "reproduced"
```

## 企业怎样选择技术

每种任务有一家企业。每个完成单位可由人工或 AI 提供，两种方法在同一任务内完全替代。设人工量为 $h_i$、AI 量为 $x_i$，总任务量为 $q_i=h_i+x_i$。最终品价格为 1。企业同时选择任务量和技术，最大化

$$
a_i q_i - b_i q_i^2/2 - u_i h_i - v_i x_i,\qquad h_i,x_i\ge 0.
$$

其中 $a_i,b_i$ 分别对应 `intercept` 和 `slope`。单位人工需要 $l_i$ 单位劳动，单位 AI 需要 $k_i$ 单位算力和 $d_i$ 次数据许可。各输入系数见 `human_labor`、`ai_compute` 和 `ai_licenses`。令工资为 $w$、每单位算力运营用工为 $\chi$、每单位算力许可证租金为 $r$、每次数据许可价格为 $p$，则两种成本为

$$
u_i=w l_i,\qquad v_i=(\chi w+r)k_i+p d_i.
$$

有生产时选成本较低的方法，同价时可以混用。企业的最优任务量为 $\max(0,a_i-\min(u_i,v_i))/b_i$。输出 `tasks` 中的 `mode` 分别用 `human`、`ai`、`mixed` 和 `inactive` 表示全人工、全 AI、混合与停产。

以仅扩容的 `capacity_only` 为例，数据密集型任务的人工成本为 $5/2$，AI 成本为 $51/16$，因此全部使用人工。算力密集型任务的人工成本也是 $5/2$，AI 成本仅为 2，因此全部用 AI。两项任务量分别为 $11/2$ 和 5。算力行业另用 $5/2$ 单位劳动运营设备，总用工为 8。

上限从 10 放宽到 14 后，两项任务的技术选择保持不变。算力实际使用量从 10 增至 $112/11$，仍有 $42/11$ 闲置。许可证单价从 $1/16$ 降到零。运营用工增加挤占了第一项任务的直接用工，推高了其边际产出和工资。工资升至 $28/11$，增长幅度超过总产出，因而劳动收入份额回升。

## 数据供给、算力和收入归属

令 $K=\sum_i k_i x_i$ 为算力使用量，$D=\sum_i d_i x_i$ 为数据许可次数。许可按使用次数计费，使用一次不消耗底层数据。家庭承担随许可次数递增的隐私损失。劳动者在给定价格、分红和租金下最大化消费减去 $\gamma D^2/2$，每次许可保留收入 $\theta p$，投资者取得剩余许可费。由此得到数据供给与两项市场条件

$$
\gamma D=\theta p,\qquad
0\le r\perp\bar K-K\ge0,\qquad
0\le w\perp L-\sum_i l_i h_i-\chi K\ge0.
$$

记号 $\perp$ 要求两侧乘积为零。算力运营商按成本 $\chi w+r$ 提供服务，利润为零。劳动者拥有全部劳动禀赋，另按 `worker_profit_share` 和 `worker_rent_share` 分享企业利润和算力租金，投资者取得余额。两组消费各自等于四项收入之和。以仅扩容为例，收支如下。

| 收入来源 | 劳动者 | 投资者 | 合计 |
| --- | ---: | ---: | ---: |
| 工资 | 20 | 0 | 20 |
| 企业利润 | 5.525 | 22.1 | 27.625 |
| 数据许可费 | 0.78125 | 2.34375 | 3.125 |
| 算力租金 | 0.15625 | 0.46875 | 0.625 |
| 消费 | 26.4625 | 24.9125 | 51.375 |

`workers` 和 `investors` 各列出以上四种收入、消费与效用。劳动者的效用还扣除隐私损失。算力运营工资已计入工资总额，算力服务的采购支出不能再算作最终产出。自动化比例和劳动收入份额的分母不同，分别为

$$
\text{automation\_share}=\frac{\sum_i x_i}{\sum_i q_i},\qquad
\text{labor\_share}=\frac{w(\sum_i l_i h_i+\chi K)}{\sum_i(a_iq_i-b_iq_i^2/2)}.
$$

前者按任务完成单位加权，跨任务的单位应具有可比性。后者只统计工资，劳动者持有的资产收益另记。

## 输入范围和核验边界

- `parameters` 中的劳动供给 `labor`、算力运营用工系数 `compute_labor`、隐私成本系数 `privacy_cost` 均须为正。所有收益份额均在 $[0,1]$ 内，算力上限 `capacity` 可以为零。
- `tasks` 可含一至三项任务，每项有唯一的 `id`、五个正参数和可选的 `source`。有限规模便于枚举全部人工与 AI 的互补条件。所有输入都可用整数、十进制数或分数字符串。
- 单独调整利润或租金的分配只改变家庭消费。调整 `worker_data_share` 还会改变边际数据供给激励。算力上限或劳动者数据收益份额为零时，AI 产量为零，对应的未成交价格可能无法唯一确定。
- 求解器用通用的[有理数消元](../econspec/solver.py)求解各组互补条件。任务方程、家庭许可供给和两组收入账由[专用模块](../econspec/automation.py)生成。`selection` 公布找到的不同基本解个数。若有多个基本解，程序按工资、算力租金单价、数据许可单价、输入顺序下各任务的人工量与 AI 量依次取字典序最小者。只找到一个基本解也不声称证明均衡唯一。
- 独立核验直接检查各企业能否达到全局最大利润 $\max(0,a_i-\min(u_i,v_i))^2/(2b_i)$，并核对技术选择、数量、市场、收入归属、两户预算与效用。每个残差必须精确为零。[测试](../tests/test_automation.py)还会平衡地挪动两户分红，确认总账仍平时也能发现产权错配。这些检查不含 Lean 证明。
