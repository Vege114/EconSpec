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
