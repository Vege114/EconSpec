# EconSpec

[下载 v3.3.3](https://github.com/Vege114/EconSpec/archive/refs/tags/v3.3.3.zip) · [English](README.en.md) · [使用手册](docs/guide.md) · [更新记录](CHANGELOG.md)

**EconSpec 的初衷，是让研究者只需提出一个经济学问题，就能借助 AI 自动建立一般均衡模型。** 目前，EconSpec 已能从家庭和企业的目标与约束出发，自动推导均衡条件、求解模型，并保存模型设定和结果，供他人独立复算。

[25 道新题盲测](docs/evidence/fresh25/README.md) · [逐题比较 EconSpec 与直接编程](docs/evidence/fresh25/reader.html) · [100 个会话的数据](docs/evidence/fresh25/sessions.csv)

[交卷与核证诊断](docs/evidence/compact/diagnosis/README.md) · [配对试验结果](docs/evidence/compact/README.md) · [按题查看](docs/evidence/compact/reader.html) · [开发轮结果](docs/evidence/compact/development.md) · [私人决策检查](docs/delivery/diagnostics.md) · [通用建模示例](docs/delivery/modeling.md) · [多方案比较与取数检查](docs/delivery/sources.md) · [小规模配对试验](docs/compact-protocol.md)

## 从一句话起草模型

用 AI 比较两种情景时，先运行 `python3 -m econspec delivery prompt --task docs/delivery/task.json`。首轮说明包含可运行的求解示例。[多情景交付](docs/delivery/README.md)把每个数字追溯到对应的引擎解，支持逐条复算和单独审阅。

运行 `python3 -m econspec serve --open --page ask`，输入“养老金缴费率从 10% 提高到 15%，哪一代受益？”核对四项假设后，可以改动参数、比较各代福利、导出复算记录。[命令行与网页说明](docs/ask.md) · [离线报告](docs/evidence/v2.1/pension/) · [算力扩容对劳动份额的影响](docs/automation.md)

若要检验“提高缴费率总会损害第 0 代”这句猜想，运行 `python3 -m econspec claim examples/pension_claim.json`。[反例和变号区间](docs/dynamic-claims.md) · [养老金证明](docs/pension-proof.md) · [调价频率与加息](docs/new-keynesian.md)

[候选点的逐主体检验](docs/optimality.md)显示每个主体是否还能找到更好的选择。[异质性企业贸易模型](docs/melitz.md)比较贸易成本下降后哪些企业会退出或开始出口。

用[跨期建模语言](docs/dynamic.md)编写有限期家庭和企业决策，比较[总量生产率冲击](docs/rbc.md)、[借贷限制与财富分布](docs/aiyagari.md)或[公共研发、投资和发债](docs/fiscal-growth.md)。

[从增长论文复现储蓄实验](docs/shaaf.md)，追溯每个参数和图表坐标。另可比较 [Romer 模型中的市场增长率、规划者与研发补贴](docs/romer.md)。

[用公开数据估算资本弹性和折旧率](docs/estimation.md)时，两组参数拟合相同，却给出相反的稳态养老金排序。还可核对[碳税由谁承担、返还给谁](docs/climate.md)，或导出[离线研究包](docs/research-package.md)。

## 先看一个结果

**旅游节的空车返站补贴会让乘客受益吗？** [冻结引擎后的新题](docs/shuttle.md)从假设确认一直走到独立求解。先看[五组对照](docs/evidence/v3.0/effects.svg)，再看[补充探索中出现反转的四个点](docs/evidence/v3.0/exploration/signs.svg)。下载源码后打开 `docs/evidence/v3.0/index.html`，可离线切换对照，或用[研究包](docs/portable-study.md)复算。

**给 AI 一套建模工具，能提高首次交付的通过率吗？** 两套 AI 系统作答 360 道新题，共 2,160 个会话。在条件完整题上，每种方法各有 480 次交付机会。直接编程通过 332 次，使用冻结版 EconSpec 和增加独立核验的两组各通过 1 次。多数失败涉及工具使用和交付要求。详见[工作论文](docs/methods-paper.md)、[PDF](docs/evidence/protocol-v2/working-paper.pdf)、[逐题查看页](docs/evidence/protocol-v2/reader.html)和[匿名复算资料](docs/evidence/protocol-v2/README.md)。盲评与独立复算由同机不同 AI 会话承担。

如果政府今天宣布三期后开始补贴研发，今天的研发投入就会改变吗？补贴退出后，影响能持续多久？

[下载并解压项目](https://github.com/Vege114/EconSpec/archive/refs/tags/v3.3.3.zip)，打开 `docs → evidence → v2.0 → knowledge_growth` 文件夹，双击 **`index.html`**。这份报告可以离线阅读，无需安装任何软件包。旁边的 `paths.csv` 是逐期数据，`comparison.csv` 汇总了六种情景。

这个例子里，政府从第 3 期到第 6 期补贴研发算力支出的 25%，每期向家庭征收定额税来支付补贴。所有人从第 0 期就知道这项安排。

**补贴还没发，研发投入先降了。** 到第 7 期补贴退出时，知识存量却比无补贴时高了约 10.54%。此后两条路径每期都增长约 1.7055%，这个比例差距一直保留。

![跨期实验的研发算力投入图。绿色实线在蓝色补贴期之前低于橙色虚线，补贴生效后超过它。右侧显示第 0 期的两组数值。](docs/paths-preview.png)

## 自己改一改

交互实验需要 **Python 3.11 或更高版本**。打开解压后含有 `pyproject.toml` 的文件夹，在这里打开终端。第一次运行只要下面一条命令，无需安装第三方库或配置 API 密钥。

**macOS 或 Linux**

```sh
python3 -m econspec serve --open --page paths
```

**Windows**

```powershell
py -3 -m econspec serve --open --page paths
```

浏览器会打开[跨期路径页](http://127.0.0.1:8765/paths)。先保留终端窗口，实验结束后在终端按 Ctrl+C 停止。如果页面没有自动打开，复制终端里的地址。若端口已被占用，在命令末尾加 `--port 0` 再运行。

1. **看预期。** 保持「研发算力投入」指标，点「首期」。补贴率还是 0，投入已从约 0.09705 降至 0.09576。点「补贴生效」，第 3 期投入升到约 0.12922。
2. **看积累。** 点「补贴退出」，把指标换成「期初知识」。第 7 期两条线的读数约为 1.24436 和 1.12567。选「只看差值」可以跟踪此后的差距。
3. **换个政策。** 把「情景」切到「立即永久」，看图下方对照表，长期净增长率升至约 4.1537%。页面顶部仍显示原来的主设定。想亲自改变主设定，可把「持续期数」改成 2，再点「计算路径」。

这些数值来自[知识积累教学模型](docs/knowledge-growth.md)，依赖完全预见、专利收益、知识外部性和筹资方式。这里的一期有多长由模型设定决定。将结果用于现实政策判断，还需要数据和经验检验。

## 换一个经济问题

点击页面上方的「模型库」，从 **35 个模型、25 个实验和 9 个论文拓展**中挑选。可以搜中文或英文，看清来源和假设后再点「运行示例」。[第一次使用模型库](docs/library-web.md)

| 如果你想知道 | 从这里开始 |
| --- | --- |
| 给一个家庭转移收入，为什么同一种商品的价格有时涨、有时跌？ | [两人两商品的交换实验](docs/guide.md#纯交换实验) |
| 预见收入上升，今天该存多少钱？养老金改革让哪一代受益？ | [消费与储蓄](docs/ramsey.md) · [代际养老金](docs/olg.md) · [三套离线报告](docs/evidence/v2.0/) |
| 补贴创新能否同时改善数据共享和福利？ | [先核对政策假设](docs/research.md) · [查看 361 组结果](docs/regions.md) · [检查格点之间的范围](docs/enclosures.md) |
| 算力已经用满，补贴给了谁？换种税收筹资会怎样？ | [补贴组合](docs/policies-web.md) · [预算选择](docs/choice.md) · [税收筹资](docs/financing.md) · [家庭得失](docs/households.md) |
| 想自己写企业目标、资源约束和市场方程，或研究国际贸易？ | [模型工作台](docs/models-web.md) · [自定义方程](docs/system.md) · [生产网络与贸易算例](docs/evidence/v1.3/) |
| 论文里的数值能算出来吗？AI 建模时漏了哪些假设？ | [《数据与算力经济》复现与差异](docs/replication.md) · [复现基准](docs/benchmarks.md) · [三种建模方法的对照试验](docs/trials.md) |

## 把结果交给别人复算

网页上的「下载模型」保存设定，「下载逐期表」方便用表格软件分析，**「导出复算记录」同时保存输入和结果**。要检查手里的 JSON，运行 `python3 -m econspec replay 文件路径`。希望把图表、两张数据表和记录一起分享，可以在项目目录另开终端运行以下命令。

```sh
python3 -m econspec paths examples/knowledge_growth.json --output output/knowledge
python3 -m econspec verify-report output/knowledge
```

第一条会创建 `output/knowledge`。重复实验时请换一个新目录名。第二条会重新求解并核对四个文件。看到 `reproduced` 和 `verified_files` 为 4，就可以把整个目录交给同事。对方也可以直接打开里面的 `index.html`。

读结果时，请先看结论的范围。**复算一致**说明按这份输入能得到相同结果。**网格扫描**只覆盖实际算过的点。**Lean 证明**只覆盖写进定理的条件和结论。例如[长期增长证明](docs/growth-proof.md)检查的是长期条件，过渡期另用[家庭一生预算和专利租金](docs/growth-audit.md)复核。

[命令行与 Python 示例](docs/guide.md) · [接入 AI 客户端](docs/mcp.md) · [核对旧版记录](docs/records.md) · [Lean 证明](formal/README.md) · [测试与安装包](docs/testing.md) · [开发路线图](ROADMAP.md)
