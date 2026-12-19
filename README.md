# EconSpec

**Specify. Solve. Verify.** 用同一份模型描述做一般均衡计算、反例搜索和 Lean 验证。

[声明式静态模型](docs/static.md)可以组合家庭、企业、竞争性资源和市场。也可以用[数据与算力经济](docs/replication.md)复算论文、分解福利差距，或用[纯交换经济](docs/model.md)精确检验禀赋转移的价格效应。命令行与 MCP 共用模型和核验接口。网页包含纯交换和论文两个实验室。

[开发路线图](ROADMAP.md) · [版本记录](CHANGELOG.md) · [v0.3 留出论文复算](docs/evidence/v0.3/README.md)

## 先跑起来

在仓库根目录使用 Python 3.11 及以上版本。求解器、命令行和本地网页只依赖标准库。

```sh
python3 -m econspec demo
python3 -m econspec serve --open
```

打开 [本地实验室](http://127.0.0.1:8765/)，按 Ctrl+C 停止。若端口被占用，加 `--port 0` 可自动选择可用端口。使用已安装 MCP 或 Lean 的虚拟环境时，把 `python3` 换成该环境的 Python。

## 优化问题、互补条件与容量上限

用 `python3 -m econspec solve examples/capacity.json` 查看容量约束如何改变工资与用工。也可给出[消费](examples/optimization_consumer.json)或[企业](examples/optimization_firm.json)的目标、约束和边界，运行 `compile` 查看一阶条件。[求解、影子价格与充分条件](docs/optimization.md)

## 命题检验、反例与临界点

运行 `python3 -m econspec claim examples/privacy_claim.json` 检验市场是否总是过量共享数据。加 `--record` 可保存带完整反例的重放记录。同一接口可检查价格方向和容量切换。[命题语法与结果解释](docs/propositions.md)

## 模型绑定与 Lean 证明

运行 `python3 -m econspec certificate examples/production.json --check` 可检查最优性、市场出清和编译等价性。加 `--output 新目录` 导出可在干净环境复验的源码和记录。[证书用法与证明范围](docs/certificates.md)

## 论文复现与建模基准

用 `python3 -m econspec benchmark` 对照独立程序、论文数值与错误输入。加 `--record` 导出重放记录。[研究设计、留出案例及未复现项目](docs/benchmarks.md)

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

AI 客户端将研究问题转为结构化模型与待检验的命题。EconSpec 负责校验、计算和验证。无需把模型交给外部 API，也不内置自然语言聊天模型。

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
| 声明式生产 | 单一要素、多个行业和企业、平方根技术、利润归属与休闲。按有理数消元，必要时数值开方 |
| 建模、编译、精确求解、独立核验 | 静态竞争性纯交换，1–32 位消费者、2–12 种商品，各人对每种商品的支出份额严格为正 |
| 禀赋转移与比较静态 | 任意两位消费者间转移一种商品，每次从同一基准模型出发 |
| 反例搜索 | 两商品，正量转移计价物，改变双方对另一商品的份额。`no_counterexample_in_grid` 只涵盖当前网格 |
| Lean 4 证明 | 两人两商品，有理数上的最优需求、均衡唯一性、编译等价性和价格变化条件。另核验每个实例的价格、矩阵、收入和配置 |
| 论文模型 | 数据、存储、算力与创新，式（1）至（18）、数值图表和正文第四节九项拓展。拓展区分方程候选、分支约束和自设算例 |
| 论文的 Lean 证明 | Γ 的取值范围、零隐私成本下的配置排序，以及表 2、表 3 的两项舍入相容性检验 |

Lean 源码导出时标记为 `unchecked`，实际编译并审计公理后才返回 `checked`。具体定义和限制见 [Lean 证明与复验](formal/README.md)。多商品情形、论文的数值求根和 Python 程序本身尚未形式化。静态生产使用有限技术模板，超出范围的设定会收到字段级错误。

## 测试

```sh
python3 -m unittest discover -v
```

完整测试需要 MCP 2.x 和 Lean 4.24.0。缺少可选依赖时对应联测会跳过。Lean 测试包含三组故意改动的价格、方程系数和消费量，均应被内核拒绝。

如需测试网页，可在已安装 Playwright 和 Chromium 的 Python 环境中执行 `python3 -m unittest tests.browser tests.paper_browser -v`。测试仅启动临时本机服务，覆盖控件、价格精度、反例复算、证书检查、下载重放、断网查看与打印布局。
