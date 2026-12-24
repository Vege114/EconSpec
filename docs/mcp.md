# 让 AI 调用 EconSpec

[提问建模](ask.md)从原问题生成草案。调用 `ask` 只传 `question`，先核对假设和示例值。研究者确认后，用 `export_ask` 保存原问题和包含 `model`、`assumptions`、`confirmed` 的 `review`。

EconSpec 提供本地 [MCP stdio 服务](https://modelcontextprotocol.io/specification/latest/basic/transports)。AI 客户端把研究问题转换成模型和实验参数，EconSpec 在本机求解。服务无需 API 密钥，不监听端口，也不接受模型文件路径、编译器路径或可执行代码。

## 安装与接入

在仓库根目录用 Python 3.11 或更新版本安装可选的 [MCP Python SDK](https://py.sdk.modelcontextprotocol.io/)。以下命令适用于 macOS 和 Linux 的新环境。如果已用 uv 创建了 `.venv`，把前两行替换为 `uv pip install -e '.[mcp]'`。

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[mcp]'
.venv/bin/python -m unittest discover -s tests -p 'test_mcp.py' -v
```

测试会启动服务子进程，并检查工具发现和错误恢复。要覆盖包含证明在内的全部工具，需在服务环境中准备 [Lean 4.24.0](../formal/README.md)，让虚拟环境的可执行文件目录或 PATH 包含 `lean`。用 [Codex CLI](https://developers.openai.com/codex/mcp/) 时，可在同一目录运行以下命令，将本地服务加入 Codex 配置。

```sh
codex mcp add econspec -- "$PWD/.venv/bin/econspec-mcp"
```

其他支持 stdio 的客户端可把启动命令设为虚拟环境中 `econspec-mcp` 的绝对路径。也可以指定同一环境的 Python 解释器，参数填 `["-m", "econspec.mcp_server"]`。服务由客户端启动，在终端单独运行时会等待协议消息。

## 查找模型和研究实例

`search_library` 只读[模型库](catalog.md)。可用空对象查看清单，也可传 `{"query":"国际贸易","category":"model"}`。用 `{"id":"factor_trade"}` 查看来源、数值覆盖、证明范围和 `arguments`。确认后可以直接用 `export_library` 传相同编号，或先编辑入参，再调用条目标注的 `mcp` 工具。前者返回一份可用 `replay_experiment` 复算的原操作记录。

## 建模试验

新任务可先调用 `delivery_instructions`，传入 `arm` 和含 `prompt`、`fields`、`claims` 的 `task`。把[示例计划](delivery/plan.json)直接作为 `build_delivery` 的入参即可保存两份记录。将其返回对象作为 `verify_delivery` 的 `delivery`，另传公开题面 `task` 和首交数字与判断 `expected` 做核对。[审阅者判断](delivery/README.md)由外部单独提供，模型不能通过 MCP 给自己签发通过结果。

`trial_brief` 取六道公开题，`score_trial` 接收 `{"submission": 答案对象}`，只核对数值和判断，不认证实现方式。`run_trials` 从封存提交重新计算三条路径的成绩。分数与历史语义审阅、计时的区别见[盲测报告](trials.md)。三个接口都不执行用户程序。

## 创新算力补贴研究

> 政府只补贴创新部门使用的算力，能否改善数据共享并提高福利？请先列出需要我决定的假设，等我确认后再开始求解。给出同时改善的例子和反例，报告未求解范围并解释每项证明适用的条件。

1. 向 `plan_research` 提交 `{"question":"创新部门的算力补贴能否改善数据共享和福利？"}`。展示 `questions` 和 `plan`，对照 `provenance` 的原文与默认值，核对补贴对象、筹资、福利、无补贴参照、共享标准和扫描参数。
2. 研究者确认后，才在 `plan` 上设置 `confirmed: true`。把 `{"plan": ...}` 传给 `run_research` 或 `export_research`。后者包含原始参数，可作为 `replay_experiment` 的 `record`。先报告 `focus_answer.primary` 的主设定结果和 `focus_answer.scenarios` 的同一补贴率比较。再解读全网格的 `answer`（存在）和 `claim`（全称）。
3. 将 `result.model` 和对应弹性、补贴率的 `solution` 分别作为 `verify_policy` 的 `model` 与 `candidate`。要核查其他点，需同步修改 `model.base` 和 `model.rate`。模型也支持 `validate_model`、`compile_model`、`solve_equilibrium` 和 `export_experiment`。
4. 向 `export_fiscal_lean` 或 `check_fiscal_lean` 传空对象，取得未核验源码或 13 条定理的公理报告。证明前提独立列出，不能把它当作有限补贴的数值证书。

MCP 不写入文件。将 `export_research` 的返回对象保存为 `research.json`，用 `python3 -m econspec research research.json --output study` 复验并生成[完整研究包](research.md)。网页也提供 ZIP 下载。

## 参数区域与预算选择

把[参数网格](../examples/policy_regions.json)的完整对象直接交给 `scan_regions` 或 `export_regions`。先看 `summary` 的样本覆盖，再对照 `witness`、`counterexample` 与 `boundary_coverage`，明确给出 `sharing` 所用的口径。[修订猜想](regions.md)只覆盖列出的网格点。

把[预算与扰动](../examples/budget_choice.json)交给 `choose_policy` 或 `export_choice`。比较 `comparison.nominal.robust` 和 `comparison.robust.robust`，即可看到在相同情景中两种选择的支出与最差福利增益。缺少候选时相应比较项为 `null`。有未决区间时需同时给出范围。[解读数值候选](choice.md)

两个导出工具都返回可交给 `replay_experiment` 的记录。把结果原样保存为 JSON 后，可用[独立程序](policy-audit.md)核查数值。

## 多项补贴、筹资与家庭分配

1. `plan_policies` 接收单个 `question`。检查 `ready`、`issues`、`provenance` 及待确认条件。核对后，将 `spec` 直接交给 `compare_portfolio` 或 `export_portfolio`。说明预算口径和所有未求解项，再比较 `vs_baseline` 与 `vs_neutral`。[中英文例子](policy-plan.md)
2. 需要反求数据所得税率时，用 `finance_policy` 或 `export_financing` 接收[筹资示例](../examples/income_financing.json)。检查每档容量是否已在零税下平衡、是否存在变号证据与未解决区间。
3. [组合政策](../examples/instrument_mix.json)和[异质家庭](../examples/households.json)可作为模型传入通用校验、编译、求解或导出工具。`verify_instruments`、`verify_constrained_planner` 和 `verify_incidence` 分别接收 `{model,candidate}`。核验有容量限制的社会最优时，传入 `solution.planner`。家庭模型遇到多根或未决时不要自行挑选一个分支。

## 自定义方程、生产网络和贸易

这五类模型可把 `{"model": 模型对象}` 交给 `validate_model`、`compile_model`、`solve_equilibrium`、`run_model` 或 `export_experiment`。在返回的 `solution` 中提取 `candidate`，连同原始 `model` 交给下表工具。只有一组候选通过时才应直接取值。核验多候选中的某一项时，选择 `solution.candidates[i].candidate`，保留选择理由。

| 模型与文档 | 核验工具 | 必须审阅的条件 |
| --- | --- | --- |
| [自定义方程](system.md) | `verify_system` | 目标中哪些价格被视为给定，哪些由决策影响。核验只检查一阶条件与所列方程 |
| [生产网络](network.md) | `verify_network` | 生产要素、中间投入、所有权与最终消费 |
| [要素贸易](heckscher.md) | `verify_factor_trade` | 专业化、要素价格与可能不确定的贸易方向 |
| [算力与数据跨境](trade.md) | `verify_trade` | 非竞争性数据、许可费流向、关税返还和冰山成本 |
| [品种与进入](varieties.md) | `verify_varieties` | 自由进入、固定劳动和返还给家庭的许可费 |

## 优化问题、互补条件与容量上限

使用 [optimization.separable 或 equilibrium.capacity](optimization.md) 作为模型，仍可校验、编译、求解和导出。分别调用 `verify_optimization`、`verify_capacity`，传入 `model` 和求解结果的 `candidate`。调用 `audit_branches` 时传入与 `solve_extension` 相同的转售或合成 `scenario`。

## 命题检验、反例与临界点

`test_proposition` 和 `export_proposition` 直接接受[命题文件](../examples/privacy_claim.json)的内容。前者返回搜索结果，后者连同原始输入生成可交给 `replay_experiment` 的记录。[参数与证据范围](propositions.md)

## 模型绑定与 Lean 证明

`export_certificate` 导出未检查的实例，`check_certificate` 在本地重新生成实例并检查 Lean 版本与公理。生产和零成本模型传 `model`，两商品交换另传 `transfer`。[三类证明的范围](certificates.md)

## 论文复现与建模基准

`run_benchmarks` 接收空对象，离线重算[对照实验](benchmarks.md)，返回每组的误差、核验、负面测试与原文数据差异。

## 声明式建模与重放

按[静态模型约定](static.md)组织 `model`，可直接传给 `validate_model`、`compile_model`、`solve_equilibrium`。核验生产模型时向 `verify_equilibrium` 传入原模型和求解输出的 `prices`、`allocations`、`firms`。纯交换无需 `firms`。

`run_model` 合并编译与求解。`export_experiment` 接收同一个 `{"model": ...}`，返回包含参数、方程、解和各项核验的 JSON 记录。将记录放入 `{"record": ...}` 交给 `replay_experiment`，可逐字段重算比对。命令行的 `export` 和 `replay` 直接读取相应文件。重放只调用允许的工具，无法鉴别记录作者。

## 论文复算

> 用 EconSpec 读取《数据与算力经济》表 1，求社会最优与市场均衡，核验市场的价格、利润和预算。再将隐私成本系数设为 0.01，让生产部门的数据弹性分别取 0.65 和 0.90，解释共享量的排序为何改变。报告表 2 与图 5 的原文对照，区分数值复算与 Lean 的证明范围。

`data_compute_example` 返回的 `{"model": ...}` 可原样传给 `validate_model`、`compile_model`、`solve_equilibrium`。论文模型由 `model.kind = "data_compute.xie_wei_li_2026"` 识别，`model.parameters` 里没有填写的参数取表 1 的值。三个工具分别给出补全的模型、方程和两种制度的解。以下六项是论文专用工具。

| 工具 | 输入 | 输出 |
| --- | --- | --- |
| `data_compute_example` | `{}` | 表 1 的完整模型 |
| `verify_data_compute` | `model`、`regime`、`candidate` | 取 `"planner"` 或 `"market"`，传入求解结果中同名的整行，独立回代各方程并返回 `valid` 与残差 |
| `scan_data_compute` | `model`、`parameter`、`values` | 逐点改变一个参数。每次可传 1 至 201 个值 |
| `solve_extension` | `scenario` | 用明确给定的设置求解正文第四节的一个拓展，见[参数表](replication.md#九项拓展) |
| `reproduce_paper` | `section` | 取 `"summary"`、`"tables"`、`"extensions"` 或 `"figure2"` 至 `"figure7"`、`"figure9"`、`"figure10"`。先看摘要可减少数据量 |
| `check_paper_lean` | `{}` | 编译随附的四项证明，返回源码和公理审计。无自定义执行参数 |

例如，对 `scan_data_compute` 传入下面的对象。令每个点的 `market.d` 减去 `planner.d`，可在 0.75 和 0.80 之间观察到符号改变。

```json
{
  "model": {
    "kind": "data_compute.xie_wei_li_2026",
    "parameters": {"phi": 0.01}
  },
  "parameter": "eta1",
  "values": [0.65, 0.75, 0.80, 0.90]
}
```

命令行可用 `python3 -m econspec call scan_data_compute examples/scan_low_privacy.json` 或 `python3 -m econspec call solve_extension examples/digital.json` 复验。论文模型返回 JSON 数值。`reproduce_paper` 按论文参数运行，曲线上的 `W_chart` 是专为对照图形而列的诊断值，比较福利请用 `W`。

## 纯交换实验

连接后可让 AI 直接执行以下研究任务。

> 用 EconSpec 建立两人两商品的纯交换经济。以 y 为计价物，A 和 B 各有 5 单位 x、5 单位 y，分别把 70% 和 30% 的收入用于 x。验证并求解均衡，再从 B 向 A 转移 2 单位 y。报告 x 的价格变化，复核转移后的市场出清。最后让双方对 x 的支出份额分别取 0.2、0.5、0.8，寻找“这种转移总会提高 x 价格”的反例。若 Lean 可用，再对反例中的模型和转移运行检查，报告验证范围。

客户端可通过 `tools/list` 获取每个工具的输入格式。下表按纯交换经济说明，除 `example_model` 外，每次都传入完整 `model` 对象。各次实验相互独立。建议将小数、分数和大整数写成字符串，如 `"0.7"`、`"1/3"`，以免客户端提前舍入。

| 工具 | 除 `model` 外的参数 | 用途 |
| --- | --- | --- |
| `example_model` | 无需任何参数 | 取得示例 `model` 和 `transfer` |
| `validate_model` | 无 | 检查份额、禀赋、计价物等条件 |
| `compile_model` | 无 | 查看完整市场方程和价格归一化后的线性系统 |
| `solve_equilibrium` | 无 | 取得 `prices`、`allocations`、`incomes` 与 `checks` |
| `verify_equilibrium` | `prices`、`allocations` | 独立核验一组候选解 |
| `counterfactual` | `transfer` | 基准与转移后的均衡、价格差和变化率 |
| `comparative_statics` | 不带 `amount` 的 `transfer`、`amounts` | 逐次从同一基准转移，比较价格 |
| `search_counterexample` | `transfer`、`claim`、`grid` | 在两商品模型中转移计价物，检查价格命题 |
| `export_lean` | `transfer` | 为两人两商品模型中的计价物转移生成 Lean 源码 |
| `check_lean` | `transfer` | 从数值参数生成实例，调用本机 Lean 编译并审计公理 |

下面是 `search_counterexample` 的完整 `arguments`。需要复算该次转移时，只保留 `model` 和 `transfer` 传给 `counterfactual`。

```json
{
  "model": {
    "goods": ["x", "y"],
    "numeraire": "y",
    "agents": [
      {"id": "A", "shares": {"x": "0.7", "y": "0.3"}, "endowment": {"x": 5, "y": 5}},
      {"id": "B", "shares": {"x": "0.3", "y": "0.7"}, "endowment": {"x": 5, "y": 5}}
    ]
  },
  "transfer": {"good": "y", "from": "B", "to": "A", "amount": 2},
  "claim": {"effect": "increases", "when": "any"},
  "grid": ["0.2", "0.5", "0.8"]
}
```

- 在原始偏好下，x 的价格从 1 上升到 29/25，涨幅 16%。将 `model_after` 作为新 `model`，再把 `after` 下的 `prices`、`allocations` 一起传给 `verify_equilibrium`，即可复核转移后的均衡。
- 网格覆盖九种偏好组合，其中三种上涨、三种不变、三种下降。A 对 x 的份额为 0.2、B 为 0.8 时，价格从 1 降到 19/25。
- 将 `when` 改为 `"recipient_share_higher"` 后，三个符合条件的组合均上涨。`no_counterexample_in_grid` 仅说明在该网格内未发现反例。一般性结论还需要数学证明。

## 如何读取结果

服务在 [MCP 结构化结果](https://modelcontextprotocol.io/specification/latest/server/tools) 的 `structuredContent` 中返回对象，同时把同一对象编码为 `content[0].text` 中的 JSON。精确量以字符串表示，复核时保留 `"29/25"` 等原值。

- `isError: true` 表示工具执行出错。检查 `structuredContent.error` 下的 `code`、`path`、`message`，修正对应字段后重试。
- `verify_equilibrium` 返回 `valid: false` 表示核验已完成，候选解未通过。查看各项残差可以定位问题。
- `export_lean` 返回 `status: "unchecked"`，同时提供变量映射、工具链版本和源码。此操作只生成源码，另行调用 `check_lean` 才会执行 Lean。安装指定版本的 Lean 后，可在仓库根目录运行 `.venv/bin/python -m econspec lean --check` 来核验上面的基准例子。

## 如何验证反例

将 `witness.model` 和 `witness.transfer` 组成新的参数对象传给 `check_lean`。该工具只支持两人两商品、转移计价物的情形。它为一次具体转移核验均衡、价格变化、方程系数、收入和消费量。检查通过后读取 `status: "checked"`、`binding` 与 `axioms`。若本机没有 Lean，会明确返回 `missing_lean`。可改用 `export_lean` 保存源码，状态为 `unchecked`。

## 检查连续区间

1. 用 `search_library` 查找 `policy_box`。把返回的 `arguments` 原样交给 `certify_box` 或 `export_box`。前者返回区间证书，后者带输入，可由 `replay_experiment` 复算。
2. `verify_box` 和 `audit_box` 接收 `{"spec": 输入, "certificate": 证书}`。前者检查完整切分和给出的根，后者增加分数、整数和对数级数核验。存在未决叶子时不能确认全域结论。
3. `export_cover` 与 `check_cover` 接收 `{"spec": 输入}`。只有后者执行 Lean。要报告全域结果，同时注明[局部区间前提](cover-proof.md)和证据状态。
4. `export_certificate` 和 `check_certificate` 也接受 `{"model": 组合政策模型}`，可用正租金的 [instrument_mix](../examples/instrument_mix.json) 查看[财政与租金定理](mix-proof.md)。

## 动态一般均衡

`plan_growth` 可接收 `{"question":"创新算力补贴率25%，第3期开始，持续4期，如何影响长期增长率？"}`，返回日历、假设和参数来源。先看 `ready` 和 `issues`，缺少日历时先补齐信息。核对教学参数和完全预见假设后，将 `model` 交给 `export_experiment` 保存方程、路径和核验结果。

| 模型库 id | 只核对候选的工具 | 需要说明的区别 |
| --- | --- | --- |
| [knowledge_growth](knowledge-growth.md) | `verify_knowledge_growth` | 给定的政策日历与其他五种对照，知识水平与长期净增长率，展示窗口与终身效用 |
| [ramsey](ramsey.md) | `verify_ramsey` | 有限期最优路径与假设最终生产率永久维持的参考稳态 |
| [generations](olg.md) | `verify_olg` | 初代老人、各出生队列、稳态一代，按各自消费口径比较 |

三种核对工具均接收同一模型和该模型的 `candidate`。由 `export_experiment` 取得的候选位于 `result.solution.candidate`，由 `solve_equilibrium` 取得的候选直接位于 `candidate`。代际模型的候选本身包含改革与基准两条路径。对知识模型，可用 `check_certificate` 检查[平衡增长条件](growth-proof.md)，检查成功仍需核对各项 `viable`。
