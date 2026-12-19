# 从一个研究问题到可复算的政策结论

> 政府只补贴创新部门使用的算力，能否改善数据共享并提高福利？

**有些参数下可以，原始校准下的 25% 补贴做不到。** 在这个例子里，政府向家庭征收当期定额税，福利用消费的对数减去隐私成本衡量。共享改善的默认定义是共享量更接近社会最优。这是一项以《数据与算力经济》为基础的反事实研究，税制、补贴和两组对照弹性为本项目另设。

[研究包](evidence/v1.0/) · [逐点数据](evidence/v1.0/points.csv) · [政策方程](policy.md) · [Lean 证明及其前提](fiscal.md) · [MCP 接入](mcp.md)

## 三组参数给出不同答案

补贴率均为 25%，各组与自身的零补贴市场比较。正的差距缩小量表示更接近社会最优。

| 生产 / 创新数据弹性 | 基准共享量 | 补贴后共享量 | 社会最优共享量 | 差距缩小量 | 福利变化 | 两项目标 |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| 0.65 / 0.65 | 1.906452 | 1.879685 | 2.433551 | −0.026766 | +0.018737 | 未同时改善 |
| 0.20 / 0.80 | 1.096473 | 1.098905 | 1.429879 | +0.002432 | +0.002893 | 同时改善 |
| 0.90 / 0.10 | 1.926138 | 1.828661 | 1.857354 | +0.040092 | +0.026957 | 同时改善 |

第三组说明了为什么要先选判断标准。该组基准市场的共享量超过最优值。政策使共享量下降并越过最优值，新的绝对偏差仍比原来小。若把标准换成“共享量增加”，同一配置便不符合要求。

![三组弹性下共享差距缩小量随补贴率的变化。绿色为基准，橙色为低生产弹性，蓝色为高生产弹性](evidence/v1.0/gap_gain.svg)

基准组的福利差在补贴率约 60.0888% 处由正转负。[记录](evidence/v1.0/study.json)保留数值区间的两个端点。二分法只定位已发现的变号区间，不能排除同号端点之间的多次过零或相切。交点的唯一性仍待证明。

## 在网页中研究

运行 `python3 -m econspec serve --open`，选择[政策研究](http://127.0.0.1:8765/research)。本地服务只监听回环地址，不保存输入和结果。

1. 输入中英文研究问题，点击**生成研究计划**。在示例上修改问题会使先前的确认失效。
2. 阅读补贴对象、财政来源、福利标准、比较基准和共享标准。展开初始设定来源，核对哪些参数来自问题、哪些取了默认值。核对关注补贴率、主设定及弹性对照后，点击**确认假设并求解**。
3. 先读主设定在关注补贴率下的判断，再比较同一补贴率下的各组弹性，最后看全部补贴率的探索结果。选择指标和弹性组合，移动滑块或点选图表。点击**放大选点附近**可看清关注点周围的差异。转到反例可检查当时的税额、算力账单及家庭分红。
4. **导出记录**下载单个 JSON，**下载研究包**得到含报告、源码及数据的 ZIP。默认不运行 Lean，可以勾选本机核验。用 `python3 -m econspec verify-study econspec-study.zip` 直接复验 ZIP，或解压后打开 `index.html`。

![待确认的政策计划与实验参数](research.png)

## 从命令行提出新问题

在仓库根目录使用 Python 3.11 及以上版本。无需注册外部 API。

```sh
python3 -m econspec plan '政府只补贴创新部门使用的算力，能否改善数据共享并提高福利？' > draft.json
```

输出的 `questions` 列出五项待确认问题。`provenance` 列出每项假设、八个参数及关注补贴率的初始值和来源。每项的 `path` 相对于 `plan`，`source` 为 `explicit` 时，`evidence` 保留识别出的原文片段。取默认值时，`source` 为 `default`。实际求解只读取 `plan`，修改计划不会改写这些初始来源。默认 `confirmed` 为 `false`，未确认的研究会以 `confirmation_required` 退出。核对完毕后再运行以下命令。

```sh
python3 -m econspec research draft.json --confirm --output output/new-study
python3 -m econspec verify-study output/new-study
python3 -m econspec replay output/new-study/study.json
```

`--output` 接受新目录，已有目录不会被覆盖。省略此项会向标准输出写入可供 `replay` 使用的 JSON。若已安装 [Lean 4.24.0](../formal/README.md)，可在导出新目录时加 `--check`，也可对未核验的包运行 `verify-study 目录 --check`。后者不会改写文件。

如果手里只有网页或 MCP 导出的单个实验记录，可以运行 `python3 -m econspec research research.json --output output/restored`。命令会先重放原记录，确认一致后再生成报告。

### 输入边界

本地解析用规则识别创新部门的算力补贴，最长 500 个可打印字符。它能识别一个关注补贴率以及明确赋值的模型参数，例如 `创新算力补贴23%，η₁=1/5，η₂=80%，φ=0.1，能否增加数据共享量并提高福利？`。也可以使用 `Will a 25% subsidy for innovation computing improve data sharing and welfare?`。核对拟定计划是必要步骤。自然语言中的隐含条件可能未被识别。

| 问题片段 | 处理方式 |
| --- | --- |
| 生产数据弹性20%，政府只补贴创新部门的算力 | 生产数据弹性为 0.20。问题未指定补贴率，关注点默认取 25% |
| 创新算力补贴能让福利提高20%吗？ | 20% 描述的是预期效果，程序返回 `ambiguous_rate`。请单独指定补贴率和待比较指标 |
| 创新算力补贴如何筹资？ | `ambiguous_financing` 提醒核对税制。写明向家庭征收当期定额税后可继续 |
| 创新算力补贴由发行国债融资 | `unsupported_policy` 指出该筹资方式超出当前模型 |

遇到这类问题，先澄清条件再生成计划。补贴率、模型参数或共享标准在问题中已明确指定时，实际计划须与之相符，否则会收到 `question_mismatch`。如果问题只写“改善数据共享”，可在确认前选择下列任一共享标准。

- 模板仅支持创新部门算力采购补贴、当期定额税、固定福利口径和同参数无政策参照。若要研究生产部门补贴、举债或所得税，需要另建模型。更广泛的问题可交给 [MCP 客户端](mcp.md)转成支持的结构化模型。
- `assumptions.sharing` 可取 `closer_to_planner` 或 `higher_quantity`。前者要求 $|d_0-d^*|-|d_\tau-d^*|>0$，后者要求 $d_\tau-d_0>0$。两者都要求 $W_\tau-W_0>0$。
- `model` 给出[基准模型的八个参数](replication.md)。`alternative_elasticities` 可列出 0 至 5 组互不重复、与主设定不同的弹性。两项弹性都严格位于 0 和 1 之间。
- `rates` 必须从 0 开始，含 2 至 51 个严格递增且小于 1 的取值。`focus_rate` 必须是其中的正数。JSON 中 25% 写成 `0.25` 或 `"1/4"`。若在问题中写明参数或补贴率，实际计划必须与之相符。
- 缺省网格从 0% 到 95%，步长 5 个百分点，另加入未落在网格上的关注点。零补贴用于复原原市场的数量和价格。未能核验基准的组合整组记为未求解，其他组合照常计算。

### 复算示例和单个候选

[示例计划](../examples/innovation_study.json)已经写入示范性假设和 `confirmed: true`，用于复现上表。它不表示研究者已经批准这些假设。

```sh
python3 -m econspec research examples/innovation_study.json --output output/example-study --check
python3 -m econspec verify-study output/example-study
python3 -m econspec compile examples/innovation_policy.json
python3 -m econspec solve examples/innovation_policy.json
```

[单点模型](../examples/innovation_policy.json)的 `base` 是论文经济，`rate` 是补贴率。核验器直接回代候选配置与价格，独立检查 44 项关系。下例核对基准组的 25% 补贴，并故意删掉家庭缴税额。

```python
import json
from pathlib import Path
from econspec import call_tool

r = json.loads(Path("docs/evidence/v1.0/study.json").read_text())["result"]
model = r["model"]
point = next(p for p in r["series"][0]["points"] if p["rate"] == r["focus_rate"])
inputs = {"model": model, "candidate": point["solution"]}
assert call_tool("verify_policy", inputs)["valid"]
inputs["candidate"] = {**point["solution"], "tax": 0}
assert not call_tool("verify_policy", inputs)["valid"]
```

## 交付给另一位研究者

[完整示例](evidence/v1.0/)包含 15 个文件。将整个目录交给复核人，或发送网页导出的 ZIP。

| 文件 | 内容与核对方法 |
| --- | --- |
| `plan.json`、`assumptions.json`、`model.json` | 问题、参数、假设含义及主设定关注点的单点模型 |
| `equations.json` | 部门方程、政府预算、原文公式编号与新增政策条件 |
| `study.json`、`findings.json` | 全部样本、两侧配置、反例、变号区间、结论的依据路径和未决问题 |
| `points.csv` | 每项弹性与补贴率的状态、共享量、福利、创新算力、收支和残差 |
| `index.html`、`delta_W.svg`、`delta_d.svg`、`gap_gain.svg` | 断网可读的报告与三张独立矢量图 |
| `Fiscal.lean`、`lean-toolchain`、`proof.json` | 定理源码、工具链版本、变量映射、证明状态和公理依赖 |
| `REPLAY.md` | 复算命令和字段说明 |

### 区分关注点和整个网格

例如，问“政府只补贴创新部门 95% 的算力支出，能否同时改善数据共享并提高福利？”时，三组弹性下的福利都下降。研究记录分三层回答这个问题。

| 结果字段 | 覆盖范围 | 95% 示例 |
| --- | --- | --- |
| `focus_answer.primary` | 主设定在关注补贴率下的一个点 | `not_improved`，共享和福利未同时改善 |
| `focus_answer.scenarios` | 同一补贴率下的主设定及所有弹性对照 | 0 组同时改善，3 组未同时改善，0 组待定 |
| `answer`、`claim` | 所有弹性组合和所有正补贴率组成的网格 | 其他补贴率下有成功样本，全称命题也有反例 |

`focus_answer` 中的 `based_on` 指向各自的逐点记录。未求解或变化接近容差时，主设定可为 `undetermined`，这类样本计入同一补贴率下的待定组。历史 [v1.0 记录](evidence/v1.0/study.json)保留原有问题解析方式和字段，复验时可在 `findings` 查看关注点的判断。

`answer` 检验是否**存在**同时改善的情形，`claim` 检验**所有**正补贴样本是否都改善。`witness` 与 `counterexample` 各保留一个经核验的样本。两者可以同时出现。判断符号使用 $10^{-10}$ 的容差，未确定的结论以 `null` 表示。若任一指标明确恶化，联合判据为假。变号定位的目标区间宽度为 $10^{-9}$。`sharing_slope` 只给出导数方向，不能读成导数大小。

默认 60 个样本全部通过，57 个正补贴样本中有 14 个同时改善，按弹性组合分别为 0、8 和 6 个。这是网格计数，不能解释为政策成功概率。当前政策模型只检查内点分支，不含外生容量约束。容量切换可另用[容量实验](optimization.md)检验。

每组的 `branch_checks.minimum_margins` 记录两项劳动份额、两项算力份额和创新净价比的最小值及其补贴率。这个网格中最小的是第三组在 95% 补贴时的生产算力份额，约 1.0552%，仍为正。已核验的相邻点之间未观察到分支切换。含未求解端点的区间会列入 `branch_checks.unresolved_intervals`，不作跨区间推断。

### 在干净环境重放

只需复核数值时，可以在仓库根目录直接运行 `python3 -m econspec replay docs/evidence/v1.0/study.json`。复验已核验的整包需要安装 Lean 4.24.0，并使 `lean` 位于 PATH。以下 macOS 或 Linux 命令从源码构建 wheel，安装到全新虚拟环境，再离开仓库运行。构建环境需要 setuptools 和 wheel，依赖已在本机时安装和复算均可离线完成。

```sh
repo="$PWD"
work=$(mktemp -d)
python3 -m pip wheel --no-deps --no-build-isolation --wheel-dir "$work" .
python3 -m venv "$work/env"
"$work/env/bin/python" -m pip install --no-index --no-deps "$work"/econspec-*.whl
cd "$work"
env/bin/econspec --version
env/bin/econspec verify-study "$repo/docs/evidence/v1.0"
env/bin/econspec research "$repo/examples/innovation_study.json" --output fresh --check
env/bin/econspec verify-study fresh
env/bin/econspec replay "$repo/docs/evidence/v0.7/benchmark.json"
```

期望状态为 `reproduced`、`proof = checked`、`verified_files = 15`。程序重新求解并核对记录，再据已核对的内容重建各文件。Lean 只检查当前安装包提供的源码，不执行下载记录中的代码。不同平台允许工具链目标字符串不同。重放能检查内容是否自洽，无法认证记录作者。要检查推导本身，另见[政策推导](policy.md)、[条件性证明](fiscal.md)及[独立的 60 位数值复核](../tests/test_policy.py)。
