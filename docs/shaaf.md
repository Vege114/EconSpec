# 增加储蓄能否提高稳态消费？

本例复现 [Shaaf（2008），《Designing An Interactive Program To Simulate Economic Growth Models For College Education》](https://files.eric.ed.gov/fulltext/EJ1052557.pdf) 中的 Solow 部分。范围是第 58–59 页的式 (4) 至 (8)、第 63 页表 1 和相关图形。原文还比较其他模型，未纳入本次检验。

[事先写定的误差标准](evidence/v2.5/freeze.json)和[揭盲前的模型清单](evidence/v2.5/prediction-lock.json)分别固定论文、比较方法和两套独立计算。PDF 抽取、方程转写、独立控制及揭盲评分分开执行。独立角色是同机不同 AI 会话，未向第三方登记。

## 从原文生成声明

从项目根目录复算。使用仓库内的[输入映射](evidence/v2.5/input-map.json)时只需标准库。

```sh
python3 -m tools.translate_shaaf --output output/shaaf-inputs
python3 -m econspec compile output/shaaf-inputs/model.json
python3 -m econspec export examples/solow.json > solow-record.json
python3 -m econspec replay solow-record.json
```

如需检查原 PDF，使用 PDF 原件与 `pdfplumber`、`pypdf`、`Pillow`。抽取器先核对原件的 SHA-256，拒绝悄悄换版。以下两条命令分开读取输入和目标，第二条只能用于模型封存之后的核对。

```sh
python3 tools/extract_shaaf.py --inputs-only /path/to/EJ1052557.pdf -o inputs.json
python3 tools/extract_shaaf.py --targets /path/to/EJ1052557.pdf -o observed.json
```

[抽取器](../tools/extract_shaaf.py)按这篇论文的版式定位文本、表格与嵌入图像，横轴标签和部分坐标需要人工识读。输入映射保留印刷页码、PDF 页号、原始字符串、坐标和状态。[生成器](../tools/translate_shaaf.py)限定公式编号和输入签名，生成[可编辑声明](../examples/solow.json)、预测表和两种储蓄率下的稳态。改动参数时可直接使用 `solve`，但不能把这类探索算入原文复现。

| 项目 | 来源和处理 |
| --- | --- |
| $y=Ak^\alpha$ | 第 58 页式 (4)。第 60 页表头省略生产率，取 $A=1$ 为归一化。第 63 页取 $\alpha=0.5$ |
| $s_1=0.5, s_2=0.70, d=0.1$ | 第 63 页表格。第 60 页令人口与效率增长率均为零。另一个线性生产技术的指数不进入这项试验 |
| $i=sy, c=y-i$ | 第 58 页式 (5) 至 (7)。第 60 页的重置投资 $I=dk$ 在稳态才等于实际投资 |
| $k'=(1-d)k+sy$ | 第 59 页式 (8) 没有给出完整的离散积累方程。此处补写转移，把相图读作 $(k'-k)/k$。$k=0$ 的增长率不定义 |
| 两个消费列 | 原文没有给第二个表头的定义。锁定第一列为 $y-s_1y$，第二列为可维持的消费 $y-I$。保留其他口径 |
| 稳态与黄金律 | 正稳态满足 $sAk^\alpha=dk$，另有吸收原点。可持续消费最大化给出 $\alpha A k^{\alpha-1}=d$。正文已提及的资本参照不计独立留出 |

## 两种算法怎样相互检查

[通用 Solow 模块](../econspec/solow.py)直接计算生产量和正稳态。给定两种储蓄率，正稳态资本从 25 增至 49，产出从 5 增至 7，消费却从 **2.5 降到 2.1**。因为第一种储蓄率已处在黄金律，增加的产出不足以弥补新增资本的重置支出。这里比较的是两个稳态，不能据此断言过渡期中的每一代都受损。

[独立算法](../econspec/controls/shaaf.py)反解生产函数，在产出空间二分寻找投资平衡点，并用区间搜索最大化可持续消费。[比对记录](evidence/v2.5/prepared/cross-check.json)列出 2,328 个数值对照项，最大绝对差约 $7.11\times 10^{-15}$。数量包含重复的横坐标、图表共用量和备选口径，不代表独立观测数。原点的八项比率留空。论文数值是否匹配另行检验。

## 揭盲后得到什么结果

[预测提交 00008d7](https://github.com/Vege114/EconSpec/commit/00008d7)固定两种口径、两套算法与比较规则。揭盲后对照[论文读数及位置](evidence/v2.5/targets.json)，没有用目标值拟合参数。表格允许末位印刷精度的一半，另加 $10^{-10}$ 的端点余量。图形在相同资本处按两像素或纵轴跨度的 1% 取较大者，图 7 的容差为 0.022。

| 主检验 | 吻合 | 不符 | 不可比 |
| --- | ---: | ---: | ---: |
| 表 1 直接复算的产出、两种储蓄和重置投资 | 132 | 0 | 0 |
| 补充定义的两种消费 | 66 | 0 | 0 |
| 补充定义的两列资本增长率 | 3 | 61 | 2 |
| 表末未标情景的稳态产出、消费，按第一种储蓄率 | 2 | 0 | 0 |
| 图 6 无纵轴刻度 | 0 | 0 | 40 |
| 图 7 按资本增长率 | 1 | 33 | 2 |

表末摘要若归入第二种储蓄率，产出和消费两项均不符。正文已透露的稳态资本和黄金律资本按第一种储蓄率吻合两项，按第二种吻合一项。这些备选对应关系和已知参照都不并入主检验。表中零资本处印了两个零，但主检验的比率没有定义。图 7 没有图例，颜色按两种储蓄的相对次序推定，$k=1$ 处两条线过宽，均不判定。

![图 7 的测量点与两种事先保留的定义](evidence/v2.5/growth.svg)

差异集中在 `Gk` 的量纲。例如 $k=4$ 时，第一种储蓄为 1，重置投资为 0.4。两者相减得 0.6，与原表相同。再除以资本则得到 0.15。只把 `Gk` 换成预测文件中保留的资本净增量 $sy-dk$，表内 66 格、图 7 的 34 个可读点全部吻合。**净增量是与数据相符的备选解释**，原文没有直接确认这一定义。两种口径共用数据，不能合并计数，也不能据此删除主检验的失败项。

## 如何核对

```sh
python3 -m tools.report_shaaf
python3 -m tools.report_shaaf --output output/shaaf-comparison
```

第一条命令检查已锁定文件与原文读数的摘要，重算预测并逐字节核对结果。第二条将结果写入新目录。可按 `group`、`column` 和 `k` 在[逐项 CSV](evidence/v2.5/comparisons.csv)或[完整记录](evidence/v2.5/comparisons.json)中定位印刷值、预测值、容差、误差、不可比原因和原页坐标。
