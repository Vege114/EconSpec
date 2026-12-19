# 在模型库查找可复算的案例

先从经济问题检索，再看命中的案例用了哪些假设。模型库在本地运行，检索时仅读取条目和按需选择的示例，不求解、不执行证明。

```sh
python3 -m econspec library '创新补贴的预算约束'
python3 -m econspec library 'international trade' --category model
python3 -m econspec library --paper xie_wei_li_2026 --category extension
python3 -m econspec library --mechanism exchange --solver exact --proof lean
```

第一条命令可以找到下列研究设计。

| 想回答的问题 | 可选条目 | 需要核对的前提 |
| --- | --- | --- |
| 预算有限时，补贴率选多少？ | [budget_choice](choice.md) | 允许的补贴率区间、参数扰动及共享约束 |
| 在若干税收、产权和补贴组合中选哪一个？ | [policy_portfolio](portfolio.md) | 备选方案、容量、外生冲击，以及总额和净额预算的区别 |
| 数据所得税能否筹足补贴？ | [income_financing](financing.md) | 随税率变化的税基、搜索的税率上界及尚未排除的区间 |

也可以在本机使用[网页模型库](library-web.md)。如果希望一次运行并保留可重放记录，用 `--record` 指定收录的操作。默认的检索和提取不会计算结果。

```sh
python3 -m econspec library --id cournot --record > cournot-run.json
python3 -m econspec replay cournot-run.json
```

## 选择跨期案例

输入“跨期决策”会找到三个[动态模型](paths.md)。`knowledge_growth` 比较补贴时序，`ramsey` 研究消费储蓄，`generations` 研究养老金。使用 `--solver transition` 也能找到它们。若要复算原论文附录中的人口与数据积累，选择[增长拓展](growth.md) `growth`。两个增长例的外部性和福利口径不同。

## 从检索结果运行一个例子

```sh
python3 -m econspec library --id compute_trade
python3 -m econspec library --id compute_trade --arguments | python3 -m econspec call solve_equilibrium -
python3 -m econspec library --id resale --arguments | python3 -m econspec call solve_extension -
```

第一条只查看[算力贸易与跨境数据许可](trade.md)的来源、参数和执行方式。第二条将参数通过标准输入交给求解器。第三条运行论文的[数据转售拓展](resale.md)，需要逐分支核对价格激励。`--arguments` 与 `--id` 一起使用，从安装包中也能直接提取参数。使用 `examples/` 路径的命令请在仓库根目录运行。

在 Python 和 MCP 中，可先向 `search_library` 传空对象查看完整清单。下面的 Python 示例检索两国贸易模型，取得指定条目的参数，再单独求解。

```python
from econspec import call_tool

hits = call_tool("search_library", {"mechanism": "trade", "category": "model"})
for item in hits["items"]:
    print(item["id"], item["title"], item["source"])

detail = call_tool("search_library", {"id": "compute_trade"})
entry = detail["items"][0]
print(entry["numeric_scope"], entry["lean_scope"])
result = call_tool(entry["mcp"], detail["arguments"])
print(result["comparison"]["vs_open"])
```

## 筛选条件

所有字段都可省略。一个字段选一个值，多个条件取交集。`query` 使用本地词表、标题、摘要、来源和关键词，中英文均可。它会忽略常见问句用词，合并 `computing` 和 `compute` 等同义词，并要求保留的关键词同时匹配。遇到复杂长句，可缩短为关键词并使用结构化条件。

| 字段 | 用法 |
| --- | --- |
| `query` | 最多 200 个可打印字符。例如“算力补贴能否提高福利”或 `data income taxes` |
| `category` | `model` 经济模型和主体优化问题，`experiment` 研究实验，`extension` 论文第四节的九个拓展 |
| `mechanism` | 经济机制，例如 `exchange`、`trade`、`network`、`incidence`、`budget`、`capacity` |
| `paper` | `xie_wei_li_2026`、`korpela_2019`、`courtault_2014`、`dixit_stiglitz_1977`、`miller_pazgal_2002`、`diamond_1965` 或 `econspec` |
| `solver` | `exact` 有理数、`linear` 线性系统、`closed_form` 闭式、`numerical` 数值求根、`kkt` 最优与互补条件、`branches` 分支、`grid` 网格、`interval` 连续区间、`transition` 跨期路径、`optimization` 约束搜索、`audit` 独立核对 |
| `proof` | `lean` 有对应的 Lean 证明源码，`none` 没有直接对应的形式证明 |
| `id` | 精确选择一个内置条目，例如 `production_network`、`economic_system` 或 `innovation_study`。不接受文件路径 |

`total` 是库内条目总数，`count` 表示命中数。`facets` 列出各筛选值 `value`、中文名称 `label` 和当前交集下的数量 `count`，包括数量为零的值。一个案例可以涉及多个经济机制，因而机制计数之和可能大于命中数。

## 如何判断证据范围

- `paper` 指直接依据的论文或自拟案例类别。查看 `source` 可区分原文设定、手算例和附加假设。例如[品种模型](varieties.md)采用 Dixit 与 Stiglitz 的对称 CES 特例，进入许可费和合规劳动由 EconSpec 另设。[创新补贴实验](research.md)沿用论文技术参数，政策结果属于 EconSpec 自拟反事实。
- `numeric_scope` 说明计算范围。`proof=lean` 表示存在相关源码，需查看 `lean_scope` 才能判断证明涉及哪条命题以及依赖哪些前提。数据转售条目的证明只检验表 3 混合列的舍入相容性。检查具体实例时请参阅[证书说明](certificates.md)。
- `items` 提供仓库相对路径 `docs` 和 `example_file`、可选网页入口 `web`、命令 `command` 和工具名 `mcp`。网页链接进入对应实验页，精确重现给定输入请使用 `arguments`。
- 只有指定 `id` 且其余条件也匹配时才返回 `example` 和 `arguments`，否则这两项均为 `null`。`example` 是可编辑的示例对象，`arguments` 已按工具需要加入 `model` 或 `plan` 等外层字段。部分拓展和实验的示例直接放在[模型库清单](../econspec/catalog.json)对应条目的 `inline` 中。未知编号报 `unknown_id`，不支持的筛选值报 `invalid_filter`。
