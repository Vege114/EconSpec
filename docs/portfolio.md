# 在相同冲击和容量上限下比较政策

如果只看表 1 的参数，创新算力不设上限，补贴创新算力 25% 比补贴数据采购 5% 带来的福利增益更大。把创新算力上限收紧到 0.9，顺序就反过来了。

| 创新算力上限 | 创新算力补贴 25% 的福利变化 | 数据采购补贴 5% 的福利变化 | 两者中福利更高的方案 |
| --- | ---: | ---: | --- |
| 无 | +0.018737 | +0.011425 | 创新算力补贴 |
| 1 | +0.012728 | +0.011425 | 创新算力补贴 |
| 0.9 | +0.002971 | +0.011425 | 数据采购补贴 |
| 0.5 | 0 | +0.012863 | 数据采购补贴 |

两列都与同一上限下的无补贴市场比较。若政策必须提前选定，并满足[示例](../examples/policy_portfolio.json)中全部 15 种外部条件下的总额预算，四个备选方案中，**5% 数据采购补贴的最差福利增益最高，约为 0.005456**。这些是基于[组合政策模型](instruments.md)的反事实计算。模型中的创新算力上限、政策组合和外生冲击均为实验设定。

## 复算

在仓库根目录运行以下命令，导出时请选择一个新目录。

```sh
python3 -m econspec portfolio examples/policy_portfolio.json --output output/portfolio
python3 -m econspec verify-report output/portfolio
python3 -m econspec replay output/portfolio/record.json
```

用浏览器打开 `output/portfolio/index.html`。如只需记录，可用 `python3 -m econspec portfolio examples/policy_portfolio.json --record`。MCP 工具 `compare_portfolio` 和 `export_portfolio` 分别返回结果和可重放的记录，两者均接收示例中的完整对象。

## 如何设置对照实验

| 输入 | 作用 |
| --- | --- |
| `base` | [数据与算力模型](replication.md)。未填参数取表 1 的值 |
| `policies` | 1 至 8 个方案，每个方案必须有唯一的 `id`。可设置三项 `subsidies`、数据所得税率 `data_income_tax`、家庭数据收益份额 `household_data_share` 和政府持有许可证的份额 `public_rent_share` |
| `shocks` | 在主设定 `base` 之外，最多增加 5 组参数。每组给出 `id` 和 `parameters`。从主设定独立替换指定参数，允许多项同时变化 |
| `capacities` | 1 至 12 个创新算力实物量上限。可用 `null` 作为首项表示无上限，其余均为严格递减的正数。省略时只计算无上限情形 |
| `budget` | 消费品计价的非负财政上限，省略或填 `null` 时不设财政限制 |
| `budget_basis` | `gross` 按三项补贴总支出比较，`net` 按扣除专项收入后的定额税融资需求比较。默认 `gross` |

三项补贴率分别填入 `production_compute`、`innovation_compute` 和 `data_purchase`。取值范围与[单点模型](instruments.md#输入与核验)一致。只写 `id` 就能将不补贴、不征数据所得税、家庭享有全部收益权和租金的方案列入备选范围。不同方案和冲击需有不同的有效设定。标识符以汉字或英文字母开头，可再使用数字、下划线或短横线，最长 32 个字符。

程序完整计算方案、冲击和容量的笛卡尔积，总数最多 96 点。示例包含 4 个方案、3 组外生参数、5 个容量水平，共 60 点。除了表 1 参数，程序还单独考察了算力成本升至 0.25 和两项数据弹性变为 0.20、0.80 两种情形。冲击没有设定发生概率。

## 先确定想衡量哪一种影响

以示例第 48 号样本为例，创新算力上限为 0.9，生产算力、创新算力和数据采购补贴率分别为 5%、25%、10%，家庭拥有 80% 的数据收益权，按 20% 的税率纳税，政府取得一半许可证租金。

| 结果 | 保持不变的条件 | 算出的福利变化 |
| --- | --- | ---: |
| `vs_baseline.delta_W` | 保留该方案自己的税制、收益权、分租比例及实物上限，只撤销补贴 | +0.031776 |
| `vs_neutral.delta_W` | 同样的技术和实物上限，所有方案均与无补贴、无数据所得税、家庭享有全部收益权和租金的市场比较 | −0.064105 |

第一行衡量现有制度下单独引入补贴的效果。第二行衡量整套方案相对共同参照的变化，适合比较制度不同的方案。`baseline_reversals` 列出前者显著为正、后者显著为负的样本索引，方向判据采用 $10^{-10}$ 的数值容差。

## 预算与真实资源分开核对

每个样本的 `cash.gross` 为三项补贴之和 $G$。`cash.net` 为需要家庭通过当期定额税提供的金额

$$
T=G-\text{数据所得税}-\text{公共数据收入}-\text{政府许可证租金}.
$$

这里取各项收支在政策实施后的水平值。若要看相对原制度多收多少定额税，读取 `vs_baseline.delta_tax`。第 48 号样本中，$G=0.540929$，$T=-0.459856$，负号表示向家庭返还。预算为 0.25 时，该点超过总额上限，但符合净额上限。切换预算口径只影响筛选和排序，均衡配置保持不变。

`cash.checks` 分别核对三项补贴、定额税、租金分配、进入成本、分红和家庭收入。许可证租金计入创新部门的进入成本，随后分配给家庭和政府。政府取得的那部分可以抵减定额税。`real.checks` 从实物量重算存储劳动、生产算力劳动、创新算力劳动和福利。三项劳动合计为 1。租金转移本身不耗费劳动，福利只取对数消费减隐私损失。

## 如何读排名和反例

- 已知冲击和容量时，`by_cell` 给出该条件下福利最高的已核验预算内方案及其样本 `index`。若只知道容量，查看 `by_capacity` 在不同冲击下的稳健排名。
- 若事前就要选一个方案，`ranking` 要求所有冲击和容量下均能完整核验且满足预算。`eligible` 方案按最小 `vs_neutral.delta_W` 从高到低排列。分数相同时优先选择最高总支出较低者，再按输入顺序。`worst_index` 指向最差福利样本。`recommendation` 只在提交的备选方案中选取，若全部不合格则为空。建议显式加入无干预方案，避免所有备选方案都降低福利的情形。
- 预算超限标为 `over_budget`。如果某个情景未求解，保留错误和模型，整个方案的稳健得分标为 `undetermined`。其他经过核验的格点仍可查看。
- `witness` 和 `counterexample` 检验正补贴下“整套政策既提高福利，又缩小与受限社会最优的共享差距”的说法。它们分别指向首个同时改善和首个明确未同时改善的样本，索引从 0 开始，未找到时为空。此项检验包含超预算的样本。示例 45 个正补贴样本中，20 个同时改善，23 个至少一项恶化，另有 2 个变化接近容差。

`switches` 只记录相邻已核验容量点之间的市场分支变化。较宽松端点的创新算力需求给出临界容量。程序将上限设为该数值，重新求解并核验容量达到上限、许可证租金接近零的条件。示例中主设定下的创新补贴方案在约 1.095631 处切换。未求解的端点或无法核对的临界点会列在 `unresolved_intervals`。这些数值检查没有证明网格外所有制度和冲击下的结论。

## 抽查单个样本

```python
import json
from pathlib import Path
from econspec import call_tool

result = json.loads(Path("output/portfolio/record.json").read_text())["result"]
point = result["points"][48]
model = point["model"]
references = call_tool("compile_model", {"model": model})["references"]
for label in ("candidate", "baseline", "neutral"):
    inputs = {"model": references.get(label, model), "candidate": point[label]}
    assert call_tool("verify_instruments", inputs)["valid"]
inputs = {"model": model, "candidate": point["planner"]}
assert call_tool("verify_constrained_planner", inputs)["valid"]
```
