# EconSpec

**EconSpec 1.5.0** 让研究者用一份模型描述推导均衡、检验命题并交付可复算的证据。在本地网页、命令行或 MCP 中，可以从一个政策问题开始，也可以直接写模型、检查候选解或复算论文。

[开发路线图](ROADMAP.md) · [版本记录](CHANGELOG.md) · [政策研究指南](docs/research.md) · [论文复现基准](docs/benchmarks.md) · [接入 AI 客户端](docs/mcp.md)

## 先跑起来

在仓库根目录使用 Python 3.11 及以上版本。求解、网页和研究包导出仅依赖标准库。Lean 和 MCP 分别用于内核核验和连接 AI 客户端。

```sh
python3 -m econspec demo
python3 -m econspec serve --open
```

打开[政策研究](http://127.0.0.1:8765/research)、[纯交换实验](http://127.0.0.1:8765/)或[论文复现](http://127.0.0.1:8765/data-compute)。按 Ctrl+C 停止服务。端口被占用时加 `--port 0` 可自动选择可用端口。

## 从一个问题开始

> 政府只补贴创新部门使用的算力，能否改善数据共享并提高福利？

按[示例设定](examples/innovation_study.json)，只向创新部门补贴 25% 的算力支出，家庭以当期定额税筹资。原始校准下，福利上升 0.018737，共享量由 1.906452 降到 1.879685，离社会最优更远。把生产、创新数据弹性分别改为 0.20、0.80，两个目标可以同时改善。换用其他税制或调整“改善”的含义，需重新判断。

![EconSpec 政策研究页，可先核对财政来源、比较基准和共享标准再求解](docs/research.png)

```sh
python3 -m econspec plan '政府只补贴创新部门使用的算力，能否改善数据共享并提高福利？' > draft.json
```

阅读 `draft.json`，从 `provenance` 区分原问题和默认假设，检查五项假设、参数与补贴率。确认后，在同一目录执行以下命令。`--output` 使用尚不存在的新目录。

```sh
python3 -m econspec research draft.json --confirm --output output/study
python3 -m econspec verify-study output/study
```

打开 `output/study/index.html` 离线阅读。安装 [Lean 4.24.0](formal/README.md) 后可给第一条命令加 `--check`。网页下载的 ZIP 也可直接交给 `verify-study`。[完整示例包](docs/evidence/v1.0/)含 60 个样本、三幅图和 13 条定理的核验记录。详见[研究指南](docs/research.md)、[模型推导](docs/policy.md)与[财政证明](docs/fiscal.md)。

先看 `focus_answer` 中主设定和同一补贴率下的比较，再看覆盖全部正补贴率的 `answer` 与 `claim`。[旧研究包仍可复核](docs/records.md)。

## 政策在什么条件下有效

打开[有效区域](http://127.0.0.1:8765/regions)查看哪些参数下福利与共享同时改善。示例 361 组里有 42 组缩小共享差距，其中 33 组共享量也增加。在[预算选择](http://127.0.0.1:8765/choose)中把支出上限设为 0.2，只考虑主设定和兼顾三个情景的候选率分别约为 26.09% 和 15.35%。

```sh
python3 -m econspec regions examples/policy_regions.json --output output/regions
python3 -m econspec choose examples/budget_choice.json --output output/choice
python3 -m econspec verify-report output/choice
```

两份报告均可离线阅读。样本计数不代表成功概率，数值搜索不保证全局最优。[扫描方法](docs/regions.md) · [预算选择](docs/choice.md) · [独立复算](docs/policy-audit.md)

## 如何比较补贴工具和家庭得失

打开[政策组合](http://127.0.0.1:8765/policies)，把创新算力上限从不限收紧到 0.5。示例中，25% 创新补贴带来的新增财政支出和新增稀缺租金同为 0.061827，实际投入与福利不变。另可查看[数据所得税筹资](http://127.0.0.1:8765/finance)和[不同家庭的福利变化](http://127.0.0.1:8765/policies#households)。

```sh
python3 -m econspec portfolio examples/policy_portfolio.json --output output/portfolio
python3 -m econspec finance examples/income_financing.json --output output/funding
python3 -m econspec solve examples/households.json
```

[从问题起草方案](docs/policy-plan.md) · [政策比较](docs/portfolio.md) · [收入与支出](docs/financing.md) · [家庭分配](docs/households.md)

## 自己写一个模型

在[模型工作台](http://127.0.0.1:8765/models#economic_system)调整企业的用工上限，观察工资和新增一单位容量的价值。也可以用同一套语言描述两家企业如何决定产量。

```sh
python3 -m econspec compile examples/economic_system.json
python3 -m econspec solve examples/cournot.json
python3 -m econspec replay docs/evidence/v1.3/compute_trade.json
```

[自定义方程](docs/system.md)给出满足所列一阶条件的候选点。最优性需要额外判断。[工作台说明](docs/models-web.md)还介绍了生产网络、要素贸易、跨境许可和品种进入。[六份实验记录](docs/evidence/v1.3/)均可离线重放。

## 查找模型，核对自己的题解

在本机打开[模型库](http://127.0.0.1:8765/library)，可按经济机制、论文、求解方式和证明范围找例子。命令行能直接从安装包中读取案例。

```sh
python3 -m econspec library '国际贸易'
python3 -m econspec library --id compute_trade --record > trade.json
python3 -m econspec replay trade.json
python3 -m econspec trials --questions
```

[新一轮建模试验](docs/trials.md)比较了直接编程、声明建模和加做独立核验与 Lean 检查三种方法。每组各有 12 个题次通过，样本不足以比较错误率。[方法与英文说明](docs/trials-en.md) · [可复算材料](docs/evidence/v1.4/)

## 从格点走到连续区域

[在网页逐块查看](docs/boxes-web.md)或运行 `python3 -m econspec enclose examples/policy_box.json --output output/boxes`。原扫描中一个包含 24 个格点的矩形，现在可用 63 个子区间核对[整个范围](docs/enclosures.md)。查看[独立复核](docs/enclosure-review.md)、[Lean 覆盖定理](docs/cover-proof.md)和[满额补贴的去向](docs/mix-proof.md)。

## 其他研究入口

| 任务 | 在 `python3 -m econspec` 后加 | 说明 |
| --- | --- | --- |
| 声明主体、技术、利润归属和市场 | `compile examples/two_sectors.json` | [静态竞争经济](docs/static.md) |
| 从目标和约束生成一阶条件 | `compile examples/optimization_consumer.json` | [KKT 条件与求解](docs/optimization.md) |
| 观察容量约束、工资与影子价格 | `solve examples/capacity.json` | [家庭与企业的分别核验](docs/optimization.md#带容量上限的竞争均衡) |
| 检验过量共享命题、定位临界点 | `claim examples/privacy_claim.json --record` | [命题与反例](docs/propositions.md) |
| 检查模型与 Lean 定理的对应 | `certificate examples/production.json --check` | [可重放证书](docs/certificates.md) |
| 核对独立程序、原文数值和错误输入 | `benchmark` | [留出案例与未复现项目](docs/benchmarks.md) |

## 从生产技术到均衡

```sh
python3 -m econspec solve examples/production.json
python3 -m econspec export examples/two_sectors.json > run.json
python3 -m econspec replay run.json
```

[单户单企模型](examples/production.json)中，劳动供给为 1，最终品价格为 1，技术为 $y=A\sqrt{L}$。把参数 A 从 2 改成 3，均衡工资和利润都会从 1 升到 1.5。可继续修改[两部门模型](examples/two_sectors.json)的所有权或休闲份额，查看劳动如何重新配置。[模型字段与求解原理](docs/static.md)

## 复现《数据与算力经济》

在[论文实验页](http://127.0.0.1:8765/data-compute)调整表 1 的八个参数，比较社会最优和市场均衡。选中图 5 的一个点，点击**带入模型**，就能查看对应的配置、价格、预算与福利。**表格核对**页可只看有差异的项目。**核验方法**页提供方程、数值残差、独立高精度复算和 Lean 源码。

```sh
python3 -m econspec solve examples/data_compute.json
python3 -m econspec reproduce
python3 -m econspec reproduce --output output/replication
python3 -m econspec replay output/replication/baseline.json
```

第三条命令生成可断网阅读的 `index.html`、CSV、JSON 和 Lean 源文件。安装 Lean 4.24.0 后，可在该命令末尾加 `--check`，将核验状态写入报告。

基准市场把 28.30% 的算力用于创新，社会最优为 46.28%。表 2 有 13/14 项符合四位小数舍入，图 2 至图 7 的 108 个抽样点均在读图公差内。表 3 混合转售列有两项无法同时满足附录方程。图 9、10 需要补设参数，报告单列重建假设。

[模型输入](examples/data_compute.json) · [完整复算说明与九个拓展](docs/replication.md) · [四项 Lean 证明](docs/paper-lean.md)

![图 3 的生产数据弹性实验。圆圈标出由论文读取的对照点](docs/paper.png)

## 纯交换实验

![EconSpec 转移实验，A、B 的支出份额为 70% 和 30%，转移 2 单位后价格上涨 16%](docs/lab.png)

1. 在**转移实验**调整 A、B 对商品 x 的支出份额，点击曲线设置转移量。切换到交换盒，查看转移后的禀赋点、预算线和均衡消费。
2. 在**命题检验**先搜索“总是上升”的反例，再加入“A 的份额高于 B”的条件。可把反例带回实验页，或下载完整记录。
3. 在**模型编辑器**载入三商品示例，修改 JSON，查看归一化后的价格方程、均衡配置和残差。
4. 在**Lean 证书**生成实例源码。安装 Lean 4.24.0 后可直接运行核验，或下载两个 Lean 文件独立检查。

### 转移会提高相对价格吗？

在[示例模型](examples/redistribution.json)中，每人初始持有 5 单位 x 和 5 单位 y，固定 $p_y=1$。交易前从 B 向 A 转移 2 单位 y。设 $\alpha_i$ 为消费者 $i$ 对 x 的支出份额。

| A 的份额 | B 的份额 | 转移前相对价格 | 转移后相对价格 | 变化 |
| ---: | ---: | ---: | ---: | ---: |
| 70% | 30% | 1 | 29/25 | +16% |
| 50% | 50% | 1 | 1 | 0% |
| 20% | 80% | 1 | 19/25 | −24% |

关键在于两个人如何使用转移的购买力。给 A 增加 1 单位 y，会增加 $\alpha_A$ 的 x 支出，同时减少 B 的 $\alpha_B$ 支出。在两商品模型中，记 $x_i$ 为初始 x 禀赋，转移量为 $\tau$，有

$$
p_1-p_0=\frac{\tau(\alpha_A-\alpha_B)}{\sum_i (1-\alpha_i)x_i}.
$$

分母严格为正。因此对**可行的正转移**，x 的均衡相对价格上涨当且仅当 $\alpha_A>\alpha_B$。这一结论依赖于固定禀赋总量、竞争性交易和 Cobb–Douglas 偏好。[模型推导与核验规则](docs/model.md)解释了它为何成立。

## 给 AI 调用

本地问题解析器限定在创新算力补贴模板，能识别中英文问题、显式补贴率及命名参数。更一般的研究问题可由 AI 客户端转换成支持的结构化模型与待检验的命题。EconSpec 不内置聊天模型，计算过程无需外部 API。

- **MCP**　运行 `python3 -m pip install -e '.[mcp]'` 后，客户端以 `econspec-mcp` 启动本地 stdio 服务。见[接入步骤、工具表和示例提示词](docs/mcp.md)。
- **命令行**　`python3 -m econspec tools` 输出所有工具的 JSON Schema。`python3 -m econspec call 工具名` 从标准输入读取参数对象，或在工具名后传入参数文件。
- **Python**　可直接调用下方的 `call_tool`。纯交换使用 `parse_model` 和 `solve_equilibrium` 取得 `Fraction` 向量。论文模型使用 `DataComputeParameters` 和 `solve_data_compute` 取得两种制度的数值解。

```python
from econspec import call_tool, example_model

scenario = example_model()
trial = call_tool("counterfactual", scenario)
assert trial["after"]["prices"]["x"] == "29/25"
assert trial["after"]["checks"]["valid"]

search = call_tool(
    "search_counterexample",
    {
        **scenario,
        "claim": {"effect": "increases", "when": "any"},
        "grid": ["1/5", "1/2", "4/5"],
    },
)
witness = search["witness"]
assert witness["after"]["prices"]["x"] == "19/25"

checks = call_tool(
    "verify_equilibrium",
    {
        "model": witness["model_after"],
        "prices": witness["after"]["prices"],
        "allocations": witness["after"]["allocations"],
    },
)
assert checks["valid"]
```

## 常用命令

```sh
python3 -m econspec validate examples/redistribution.json
python3 -m econspec compile examples/three_goods.json
python3 -m econspec solve examples/three_goods.json
python3 -m econspec transfer --from B --to A --good y --amount 2
python3 -m econspec scan --amounts 0 1/3 2 5
python3 -m econspec search --effect increases --grid 0.2 0.5 0.8
python3 -m econspec search --effect increases --when recipient_share_higher
python3 -m econspec lean --check
```

纯交换模型的 `transfer`、`scan`、`search`、`lean` 省略模型文件时使用两人示例。若要替换模型，把文件路径放在子命令后。纯交换结果使用精确分数字符串。论文模型使用浮点数，基准值另由 60 位十进制算法核对。模型或实验参数无效时，错误包含 `code`、`path`、`message`，命令行以状态码 2 退出。核验候选解时还需读取 `valid`。

网页下载的 JSON 可用 `python3 -m econspec replay 文件名.json` 重放。程序重新求解并比较结果，若不一致会指出字段路径。重放 Lean 记录时，程序根据模型重新生成源码，不执行记录中携带的文本。重放一致只能说明输入与结果相符，不能证明文件来源。

## 支持范围与证据

| 功能 | 当前覆盖 |
| --- | --- |
| 政策研究 | 创新部门算力补贴、当期定额税、内点均衡、两种共享标准、反例与离线研究包 |
| 约束优化 | 1–4 个变量、可分离目标、仿射约束和边界。容量均衡另验家庭与企业的 KKT |
| 跨模型命题 | 交换、数据与算力、容量三类模型上的全称或存在命题。有限网格与变号区间不证明连续域上的普遍性 |
| 声明式生产 | 单一要素、多个行业和企业、平方根技术、利润归属与休闲。按有理数消元，必要时数值开方 |
| 建模、编译、精确求解、独立核验 | 静态竞争性纯交换，1–32 位消费者、2–12 种商品，各人对每种商品的支出份额严格为正 |
| 禀赋转移与比较静态 | 任意两位消费者间转移一种商品，每次从同一基准模型出发 |
| 禀赋转移反例搜索 | 两商品，正量转移计价物，改变双方对另一商品的份额。`no_counterexample_in_grid` 只涵盖当前网格 |
| Lean 4 证明 | 两人两商品，有理数上的最优需求、均衡唯一性、编译等价性和价格变化条件。另核验每个实例的价格、矩阵、收入和配置 |
| 论文模型 | 数据、存储、算力与创新，式（1）至（18）、数值图表和正文第四节九项拓展。拓展区分方程候选、分支约束和自设算例 |
| 论文的 Lean 证明 | Γ 的取值范围、零隐私成本下的配置排序，以及表 2、表 3 的两项舍入相容性检验 |
| 生产与财政的 Lean 证明 | 单户单企平方根技术的有理数均衡，创新补贴的收支、零补贴复原与有条件的局部方向 |

Lean 源码导出时标记为 `unchecked`，实际编译并审计公理后才返回 `checked`。具体定义和限制见 [Lean 证明与复验](formal/README.md)。多商品情形、论文的数值求根和 Python 程序本身尚未形式化。静态生产使用有限技术模板，超出范围的设定会收到字段级错误。

## 测试

完整构建、浏览器验收和干净环境复验见[测试指南](docs/testing.md)。

```sh
python3 -m unittest discover -v
```

完整测试需要 MCP 2.x 和 Lean 4.24.0。缺少可选依赖时对应联测会跳过。Lean 测试故意改变价格、方程系数、配置和补贴税基，检查内核能否拒绝错误的证明。

如需测试网页，可在已安装 Playwright 和 Chromium 的 Python 环境中执行 `python3 -m unittest tests.browser tests.paper_browser tests.research_browser -v`。测试仅启动临时本机服务，覆盖控件、价格精度、反例复算、证书检查、下载重放、断网查看与打印布局。
