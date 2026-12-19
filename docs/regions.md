# 哪些参数下，创新算力补贴能同时改善共享和福利？

按[示例网格](../examples/policy_regions.json)，补贴率固定在 25%，生产和创新数据弹性各取 0.05 到 0.95 的 19 个等距值。**361 个样本全部通过均衡核验，其中 42 个同时改善共享和福利，319 个未同时改善。** 这些计数取决于参数和网格，不能解释成政策成功的概率。

这里的共享改善指市场共享量与社会最优值的绝对差距缩小。政府向家庭征收当期定额税，只补贴创新部门采购的算力。每个点都重新使用该点的参数计算无补贴市场与社会最优，福利用对数消费减去隐私成本衡量。方程和财政假设沿用[创新算力补贴模型](policy.md)。

| 生产弹性 | 创新弹性 | 共享量变化 | 与社会最优的差距缩小量 | 福利变化 | 同时改善 |
| ---: | ---: | ---: | ---: | ---: | --- |
| 0.65 | 0.65 | −0.026766 | −0.026766 | +0.018737 | 否 |
| 0.20 | 0.80 | +0.002432 | +0.002432 | +0.002893 | 是 |
| 0.90 | 0.10 | −0.097476 | +0.040092 | +0.026957 | 是 |

第三组的共享量下降，离最优值更近。改用 `higher_quantity`，这组便不满足要求。

想知道格点之间是否也成立，可用[连续区域分析](enclosures.md)验证一个指定矩形，或在[网页上查看分割结果](boxes-web.md)。

## 运行和复核

```sh
python3 -m econspec regions examples/policy_regions.json --output output/regions
python3 -m econspec verify-report output/regions
python3 -m econspec replay output/regions/record.json
python3 -m econspec regions examples/policy_regions.json --record > regions.json
python3 -m econspec replay regions.json
```

`--output` 使用新目录，生成离线报告 `index.html`、逐点数据 `points.csv`、变号区间 `boundaries.csv`、临界折线 `contours.csv` 与可重放的 `record.json`。只需要实验记录时用 `--record`。Python 和 MCP 可将同一份 JSON 直接传给 `scan_regions` 或 `export_regions`。前者返回结果，后者还保留输入。

## 设置二维或三维网格

下例同时改变生产弹性、创新弹性和补贴率，将每期补贴总支出限制为 0.07 个消费品单位。12 个政策样本中有 4 个同时改善，3 个还满足预算。

```json
{
  "base": {"kind": "data_compute.xie_wei_li_2026", "parameters": {}},
  "sharing": "closer_to_planner",
  "budget": 0.07,
  "precision": 0.000001,
  "axes": [
    {"parameter": "eta1", "values": [0.2, 0.65]},
    {"parameter": "eta2", "values": [0.65, 0.8]},
    {"parameter": "rate", "values": [0.05, 0.25, 0.7]}
  ]
}
```

- `base` 为[数据与算力经济](replication.md)的模型文件。未填写的参数使用表 1 校准值。每个轴上的数值覆盖基准模型中的同名参数。
- `axes` 指定两个或三个不同参数，可选 `eta1`、`eta2`、`chi_s`、`chi_c`、`gamma`、`N`、`theta`、`phi` 和 `rate`。每轴 2 至 101 个严格递增的值，全部组合最多 4096 个。可以写小数或分数字符串。
- 补贴率严格大于 0 且小于 1，零补贴参照自动计算。固定补贴率时必须提供顶层 `rate`。扫描补贴率时可省略顶层 `rate`，若填写则须为轴上的取值。
- `sharing` 可选 `closer_to_planner` 或 `higher_quantity`。前者以绝对差距缩小量 `gap_gain` 衡量改善，后者以共享量变化 `delta_d` 衡量。所选指标记作 `sharing_gain`。
- `budget` 可省略，填写时必须非负。财政余额始终按[定额税筹资](fiscal.md)核验，额外的支出上限只用于筛选政策。它不改变企业和家庭的决策方程。

## 如何读实验记录

`points` 中最后一轴变化最快，`coordinates` 保存每个点的实际参数。每个点都检查原始经济方程、财政收支以及零补贴是否恢复市场基准。`status=unsolved` 表示无法可靠完成比较，原因记录在 `error` 中。

对核验通过的点，`delta_W` 是相对无补贴市场的福利变化。`sharing_gain` 和 `delta_W` 均大于 $10^{-10}$ 时，`joint=true`。任一个小于 $-10^{-10}$ 时，`joint=false`。其余点为 `null`。汇总中的 `joint_improvements`、`joint_rejections`、`undetermined` 与 `unsolved` 四项之和等于尝试数。

设置预算时，`budget_slack` 等于预算减补贴支出，`within_budget` 在支出不超过预算时为真，`feasible_joint` 在超支时为假。未设置预算时，前两项留空，`feasible_joint` 沿用 `joint`。`feasible_improvements` 单列同时达标且没有超支的样本数。

`witness` 和 `counterexample` 分别取第一个明确同时改善和未同时改善的点，附上模型、三种配置和各自的复核结果。两项证据针对共享与福利，预算情况另见 `point.within_budget`。没有对应样本时该项为 `null`。

### 如何收窄猜想

扫描器在各轴上选取连续的一段网格值，找出样本数最多、每个点都同时改善的矩形或长方体。未求解、待定和反例都会阻断这个区域。若有多个并列结果，程序按轴长从短到长、同长度按输入顺序遍历，并保留先找到的区域。没有至少两个相邻正例时返回 `insufficient_support`。

示例的 `revised_claim` 选出生产弹性 0.10、0.15、0.20 与创新弹性 0.60 至 0.95、步长 0.05 的全部组合，共 24 个正例。这一范围由同一批样本筛选得到。若要推广至区间内任意取值，还需检查内点分支、证明两项指标的符号，并用独立样本复核。待处理的条件列在 `proof_obligations` 中。

### 如何追踪变号

示例有 684 条相邻网格边。福利变化在 26 条边上变号，共享指标在 29 条边上变号。程序固定其他坐标，仅对同一条边上的两个已核验端点做比较。福利或共享的端点值落在符号容差内时，不据此判断变号。预算余量按严格正负比较。任何端点无法求解都会阻断该边。

发现异号后，程序重新求解中点并二分细化。`precision` 为正的绝对区间宽度，默认 $10^{-6}$。`boundaries` 保存端点值、区间宽度、估计坐标和原始边的两个零基样本下标 `edge`。估计值取区间中点。中点求解失败、浮点精度耗尽或达到 64 步仍未满足精度时，保留在 `unresolved_intervals`。

所有网格边均参加端点检查。按输入轴、网格点和指标顺序，最多细化 256 个变号区间，共至多求解 4096 个中点。`boundary_coverage` 记录失败边数、变号数、已定位数、未解决数和因上限省略的数量。达到总量上限而未完成时，`truncated=true`。完整实验记录按缩进后 4 MiB 的重放上限检查，超限时请缩小网格。

变号只提供数值区间。它不能证明交点唯一，也不会发现同号端点之间的相切或偶数次过零。

### 如何从变号边得到临界曲线

固定第三轴，在前两轴的相邻取值构成的每个矩形内，分别追踪福利变化、共享改善和可选的预算余量。四角均已求解，且某项指标在两条边上异号时，连接这两条边上细化区间的中点。默认示例得到 24 段福利临界线和 27 段共享临界线。取值不等距时，每个单元内按其实际跨度线性插值。

`contours.segments` 和 [contours.csv](evidence/v1.1/regions/contours.csv) 保留两端坐标或它们在 `boundaries` 数组中的零基下标。相邻单元共用同一条变号边。四边都变号时，存在多种连接方式，记入 `ambiguous_metrics`。未求解、端点接近零或细化未完成时，也不插值。折线用于显示近似趋势，单元内部可能有其他零点或不相连的区域。可在[区域页](regions-web.md)切换第三轴或查看每个区间，在[预算页](choice.md)比较具体补贴率。
