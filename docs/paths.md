# 读懂一条经济路径

如果政府今天宣布三期后才开始补贴研发，今天的家庭就会调整储蓄吗？打开[跨期实验室](paths-web.md)，先看第 0 期，然后看看补贴生效和退出时的数值。这里的每一期是模型中的时间单位。没有日历校准时，不能直接按年解释。

```sh
python3 -m econspec serve --open --page paths
```

## 选对比较对象

| 问题 | 输入文件 | 时间结构 | 先看哪一项 |
| --- | --- | --- | --- |
| 预告创新补贴会推迟今天的研发吗？ | [knowledge_growth.json](../examples/knowledge_growth.json) | 无限期，最后一次政策变化后沿平衡增长路径延续 | 第 0 期创新算力投入、第 7 期知识存量、不同政策下的长期净增长率 |
| 预见收入上升，会减少今天的储蓄吗？ | [ramsey.json](../examples/ramsey.json) | 有限期，显式指定终端遗赠权重 | 第 0 期消费与储蓄率、冲击生效后的变化、期末资本 |
| 提高养老金缴费率，哪一代会受益？ | [generations.json](../examples/generations.json) | 每代活两期，年轻时工作，退休期消费 | 改革时已退休者的剩余消费、各出生队列的消费等价变化、稳态代表代 |

三个案例都用自设参数说明机制。模型之间没有共同的福利单位。这些结果不能直接用来预测现实政策的影响。

## 先看摘要，再带走结果

在项目根目录执行下面的命令。第一条直接打印一段中文结论。第二条把同一输入的报告、数据和完整计算记录放到一个新目录。

```sh
python3 -m econspec paths examples/knowledge_growth.json
python3 -m econspec paths examples/knowledge_growth.json --output output/knowledge
python3 -m econspec verify-report output/knowledge
```

打开 `output/knowledge/index.html`。报告顶部是第 0 期的反应和长期结果，图中的虚线表示基准。下方的表格给出本次设定的逐期值。已安装 wheel、手上没有示例文件时，可以直接取内置模型。

```sh
python3 -m econspec library --id knowledge_growth --record > knowledge.json
python3 -m econspec replay knowledge.json
```

若要在自己的研究中改参数，可打开网页下载模型，也可在 Python 中从模型库取得原始输入。

```python
from econspec import call_tool

model = call_tool("search_library", {"id": "knowledge_growth"})["example"]
model["policy"]["duration"] = 2
result = call_tool("solve_equilibrium", {"model": model})
path = result["candidate"]["path"]
print([(row["t"], row["rate"], row["innovation_compute"]) for row in path[:6]])
audit = call_tool("verify_knowledge_growth", {"model": model, "candidate": result["candidate"]})
print(audit["valid"], audit["residual"])
```

### 用中英文问题指定补贴日历

```sh
python3 -m econspec plan-growth '创新算力补贴率25%，从第3期开始，持续4期，如何影响长期增长率？'
python3 -m econspec plan-growth 'What is the effect of a 25% innovation compute subsidy from period 3 for 4 periods on long-run growth?'
```

`plan-growth` 只提取有文字依据的**补贴率、生效期和持续时间**，需要写明补贴对象为创新或研发算力。可以用“立即”“第 3 期开始”“持续 4 期”“永久”等表达。`provenance` 区分原文、由日历推算的字段和示例参数。若主政策为永久补贴，另用四期临时补贴作对照。遇到未说明的时间、额外数字、借债融资或读不懂的用语，会列出 `issues`，此时 `model` 为空。

核对 `ready`、`assumptions`、`model` 和时间口径后，可以只取模型再运行。若需要自定义技术或偏好，在导出的模型中编辑 `parameters`。

```sh
python3 -m econspec plan-growth '创新算力补贴率25%，从第3期开始，持续4期，如何影响长期增长率？' --model > calendar.json
python3 -m econspec paths calendar.json
```

把时间紧跟在补贴后面有助于区分实施期与观察期。比如“创新算力补贴 25%，永久实施，如何影响当期消费？”只说明想观察当期消费，缺少生效期。若政策从今天开始，请写“立即永久实施”。同样，“福利提高 10%”只说明研究目标，补贴率还需另行给出。

自然语言入口采用本地规则。静态数据共享问题仍使用 [plan](research.md)，多项税收和补贴组合使用 [plan-policies](policy-plan.md)。知识积累模型没有引入静态例中的数据市场和隐私损失。

## 第 7 期的差距会消失吗？

在[默认知识积累模型](knowledge-growth.md)中，政府公布第 3 到 6 期的补贴，补贴率为 25%。第 0 期研发投入从约 0.09705 降到 0.09576。补贴生效后，第 3 期投入升至约 0.12922。到第 7 期，知识存量比无补贴高约 10.54%。此后两条路径均按约 1.7055% 增长，知识存量的**比例**保持不变。永久实施同一补贴率时，长期增长率约为 4.1537%。

这一结果依赖完全预见、知识外部性、专利权、线性研发技术和定额税筹资。延长 `periods` 只会增加显示期数。无限期效用已经包括窗口之后的消费。请查看 `comparison_status`，有些永久补贴会导致消费非正或终身效用发散。报告会保留可行的主要路径和无法比较的原因。

在 [Ramsey 模型](ramsey.md)中，增加决策期数会改变问题本身。期末资本由遗赠权重决定，稳态按最终生产率一直不变另算。在 [Diamond 模型](olg.md)中，延长展示窗口会增加出生队列。最后一个队列仍会按下一期工资和资本回报计算退休消费。福利比较对每代人分别进行，初代老人只算余下的一生。

## 复核与导出

- `index.html` 可离线阅读或打印。`paths.csv` 按情景和日期给出路径。`comparison.csv` 在知识模型中按政策、在 Ramsey 模型中按情景、在养老金模型中按出生队列给出比较。`record.json` 保存输入、方程、求解结果和核验条件。
- `paths --record` 与 `export` 采用相同的 `run_model` 记录。单个 JSON 交给 `replay`，完整目录交给 `verify-report`。直接复算[本次发布的三套结果](evidence/v2.0/)。
- [独立现值核算](growth-audit.md)在短路径上枚举研发启停日历。[一生预算对照](macro-checks.md)从价格恢复需求和代际福利。[Lean 长期定理](growth-proof.md)给出平衡增长的存在前提、阈值和矫正补贴条件。过渡期路径和无限期福利数值没有在 Lean 中逐项证明。
