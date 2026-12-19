# 财政预算下怎样选择创新算力补贴率

政府最多能支出 0.2 单位消费品。只按[基准参数](policy.md)计算，补贴率约 **26.09%** 时接近预算上限。但若生产和创新数据弹性变为 0.78 和 0.55，同时算力成本降至 0.17，照用这一补贴率要花费 0.393942，几乎是预算的两倍。

若要求[示例](../examples/budget_choice.json)中的三组参数都不超支，并尽可能提高最差情形下的福利增益，搜索得到的候选补贴率约为 **15.35%**。这两项结果都来自数值搜索，参数扰动是演示设定。

## 在浏览器里比较方案

启动 `python3 -m econspec serve --open` 后，打开[预算选择](http://127.0.0.1:8765/choose)。先选主设定候选，查看哪组超支，再切换到稳健候选。拖动补贴率滑块或点选曲线可对照初始网格。展开参数情景可增删扰动，逐项改写生产和创新数据弹性、隐私成本及算力成本。其他参数取自示例，命令行可修改全部八个参数。

页面的百分比会舍入。在预算边界附近，请点击**导出记录**，用 `result.robust.candidate.rate` 的原始比例重复计算。若需要额外的共享约束，可选择不扩大共享差距或不降低共享量，再点击**比较两种方案**。

![主设定和全部情景的预算比较](choice.png)

## 复算与比较

在仓库根目录运行以下命令。导出时请指定尚不存在的目录。

```sh
python3 -m econspec choose examples/budget_choice.json --output output/choice
python3 -m econspec verify-report output/choice
python3 -m econspec replay output/choice/record.json
```

打开 `output/choice/index.html` 阅读报告，`points.csv` 保留网格数据。只要实验记录时，可改用 `python3 -m econspec choose examples/budget_choice.json --record`。MCP 的 `choose_policy` 和 `export_choice` 分别返回求解结果和可重放记录，输入都是示例文件中的完整对象。

| 方案 | 初始网格最佳补贴率 | 细化后的候选率 | 主设定福利变化 | 三组中最小福利变化 | 三组中最高支出 | 三组均满足预算 |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| 只按主设定选择 | 25% | 26.0901% | +0.019275 | +0.013532 | 0.393942 | 否 |
| 按三组参数稳健选择 | 15% | 15.3460% | +0.012701 | +0.008898 | 0.200000 | 是 |

每一组都与该组参数下的零补贴市场比较。稳健方案中，福利增益最低的是情景 1，支出最高的是情景 2。核对预算时使用完整精度的 `candidate.rate` 和 `budget_slack`，直接拿表中的显示值重新求解可能越过边界。

## 如何改设定

| 字段 | 经济含义与允许取值 |
| --- | --- |
| `model` | [单点政策模型](../examples/innovation_policy.json)。只补贴创新部门算力，家庭缴纳当期定额税。`model.rate` 给出用于比较的参考补贴率 |
| `budget` | 非负预算上限，单位为消费品。比较政府补贴支出，政府收支差仍须为零 |
| `domain.lower`、`domain.upper` | 包含两端的搜索区间，满足 $0 \leq \tau_{\min}<\tau_{\max}<1$。即使区间不含 0，也用零补贴计算福利增益 |
| `domain.steps` | 2 至 80 个等长区间，默认 20，因此默认取 21 个网格点 |
| `domain.precision` | 局部搜索的目标区间宽度，允许 $10^{-12}$ 至 $10^{-2}$，默认 $10^{-7}$。这项精度不放宽预算 |
| `perturbations` | 可选的 0 至 5 组互不重复的参数变动。每一组独立覆盖主设定中的一个或多个[参数](replication.md)，填写调整后的水平值 |
| `require_sharing` | 默认 `false`。设为 `true` 后还要求共享不恶化，允许保持原状 |

情景 0 始终是主设定。示例中的情景 1 同时设置 $\eta_1=0.55,\eta_2=0.75,\phi=0.12$。情景 2 同时设置 $\eta_1=0.78,\eta_2=0.55,\chi_c=0.17$，其隐私成本仍取主设定的 0.1。未列出的组合没有参加稳健检验。

## 目标与可行性

令 $S$ 为参与决策的情景集合，$W_i(\tau)$ 为情景 $i$ 的福利，$G_i(\tau)$ 为政府的补贴支出，$B$ 为预算上限。`nominal` 只使用情景 0，`robust` 使用全部情景。两者都在同一个区间内选择一个共同补贴率，数值求解

$$
\max_{\tau}\ \min_{i\in S}\{W_i(\tau)-W_i(0)\}
\qquad\text{满足}\qquad G_i(\tau)\le B\quad(i\in S).
$$

启用共享约束时，每个参与决策的情景还要满足 `sharing_gain` 非负。按 `model.assumptions.sharing` 选择计算口径。

- `closer_to_planner` 采用 $|d_i(0)-d_i^\star|-|d_i(\tau)-d_i^\star|$，允许市场共享量下降后更接近社会最优。
- `higher_quantity` 采用 $d_i(\tau)-d_i(0)$，要求共享量至少保持在无补贴时的水平。

示例加入共享约束后，两种选择都回到零补贴。若保留原有共享设置，只将预算上限从 0.2 提高到 2，主设定和稳健方案会分别在约 37.72% 和 37.36% 附近出现福利峰值，此时预算还有余量。

## 怎么判断搜索是否充分

1. 先看 `grid` 和 `grid_best`。每个网格点先求解并核验均衡，再逐个情景检查补贴支出和共享约束。`grid_best` 是仅在原始网格中找到的最佳可行样本。比较目标值相同的样本时选择较低补贴率。
2. 查看 `reference` 和 `refinements`。参考率落在区间内时也参加候选比较。程序试算已求解相邻点之间的中点，对观察到的预算或共享可行性切换逐一二分，再在可行样本的局部高点附近进行黄金分割搜索，端点也参与比较。约束边界只取实际核验可行的一侧。`candidate.source` 区分原网格、参考率、中点、约束边界或福利搜索。`comparison` 把两种候选率都带回全部情景。
3. 检查 `status`、`unsolved` 和 `unresolved_intervals`。一个情景的基准或政策点无法核验时，稳健搜索会保留该失败，停止跨过该点的区间细化。每种目标最多考察 512 个不同的补贴率。遇到未求解点、局部搜索中发现新的不可行区间或达到计算上限时，`status` 为 `undetermined`，仍可能保留其余已核验样本中表现最好的候选。

`candidate` 表示本次搜索得到的可行候选。`no_feasible_sample` 只说明已检查的点均不可行。支出未必随补贴率上升。例如在主设定、预算上限 4、补贴率 90% 至 99% 的区间中，取 9 个等长子区间，支出会在约 94.94% 和 98.40% 两次穿越上限。更窄的可行区间、未观察到的峰值或相切点仍可能被漏掉。黄金分割的最终区间只记录局部搜索的收缩过程，无法证明连续区间上的全局最优性或唯一性。

## 独立核验候选

`candidate.cases` 按参与决策的情景保留模型、均衡、回代残差、财政余量和福利变化。下例逐项核对稳健方案，完整重放还会重新执行参数搜索。

```python
import json
from pathlib import Path
from econspec import call_tool

record = json.loads(Path("output/choice/record.json").read_text())
result = record["result"]
winner = result["robust"]["candidate"]
assert len(winner["cases"]) == len(result["scenarios"])
for case in winner["cases"]:
    inputs = {"model": case["model"], "candidate": case["candidate"]}
    assert call_tool("verify_policy", inputs)["valid"]
    assert case["candidate"]["subsidy"] <= result["budget"]
    if result["require_sharing"]:
        assert case["sharing_gain"] >= 0
assert winner["objective"] == min(c["delta_W"] for c in winner["cases"])
```
