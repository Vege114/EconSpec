# 从公开账户估算资本份额和折旧率

[七文件离线报告](evidence/v2.6/estimation/)可直接下载到同一目录，打开 `index.html` 查阅。运行 `python3 -m econspec verify-report docs/evidence/v2.6/estimation` 核对数值、图文与全部 CSV。

美国非金融公司的账面收入份额，能把养老金政策的福利排序限定到什么程度？[示例](../examples/estimation.json)用 1991–2020 年的四个矩估算资本弹性和年折旧率，再用 2021–2025 年检验。**同样的四个矩可以支持相反的稳态排序。** 原因在于收入数据无法单独识别生产弹性和价格加成。

## 从原始行复算

```bash
econspec estimate examples/estimation.json
econspec estimate examples/estimation.json --record > estimates.json
econspec replay estimates.json
econspec estimate examples/estimation.json --output estimation-report
```

以上步骤全程离线。MCP 的 `estimate_moments` 和 `export_estimation` 直接接收示例中的对象。记录保留所有原始观测、权重、重抽样种子和政策假设。取得记录后也可单独运行核验器。

```python
from pathlib import Path
from econspec import estimation
from econspec.jsonio import decode_json

record = decode_json(Path("estimates.json").read_bytes())
checks = estimation.verify(record["arguments"], record["result"])
assert checks["valid"], checks
```

核验器把每段数据隐含的参数按目标函数曲率加权，独立重建估计值和重抽样分位点，并把六组存档路径交给 [OLG 核验器](olg.md)检查。此过程不调用估计器或均衡求解器。`checks.valid` 说明复算与方程检查通过。拟合好坏应看 `estimate.targets` 和 `validation`。

## 先检验已知参数的恢复

每次运行都先生成 20 个模拟年度，使用 $\alpha=0.32$ 和 $\delta=0.08$。对 $t=0,\ldots,19$，要素收入 $F_t=100000+2000\lfloor t/2\rfloor$，期初存量 $K_{t-1}=150000+4000t$，期末增加 4000。令 $\bar K_t=(K_{t-1}+K_t)/2$，$s_t=(-1)^t$，生成工资总额 $(0.68+0.01s_t) F_t$ 和折旧额 $0.08\bar K_t-0.005s_t F_t$。增加值含净生产税 7000，剩余归净营业盈余。

两个十年窗口内的份额扰动成对抵消，每年仍有非零扰动。将模拟账户交给相同的收入分解和矩估计程序，要求两项参数的最大绝对误差小于 $10^{-35}$，通过才读取公开样本。这个构造检验的是单位、公式和估计程序。它没有检验真实数据生成过程。

## 公开数据和版本

来源为美国经济分析局（U.S. Bureau of Economic Analysis，BEA）。[转载说明](https://www.bea.gov/help/faq/145)允许复用未特别标注的公开数据。两个原文件均按年发布，单位为当年价百万美元，范围为美国非金融公司部门。2026-12-20 UTC 抽取的 211 行保留了原始序列码、年份、双引号和千位分隔符。

| 原始数据与字典 | 表和行 | 代码 | 含义 |
|---|---|---|---|
| [NIPA 年度数据](https://apps.bea.gov/national/Release/TXT/NipaDataA.txt) · [字典](https://apps.bea.gov/national/Release/TXT/SeriesRegister.txt) | 1.14 第 17 行 | `A455RC` | 总增加值 $V$ |
| 同表 | 第 18 行 | `B456RC` | 固定资本消耗 $D$ |
| 同表 | 第 20 行 | `A460RC` | 雇员报酬 $C$ |
| 同表 | 第 23 行 | `W325RC` | 生产和进口税减补贴 $T$ |
| 同表 | 第 24 行 | `W326RC` | 净营业盈余 $S$ |
| [固定资产](https://apps.bea.gov/national/FixedAssets/Release/TXT/FixedAssets.txt) · [字典](https://apps.bea.gov/national/FixedAssets/Release/TXT/SeriesRegister.txt) | 6.1 第 4 行 | `k1pnofi2es00` | 年末按当期重置成本计的固定资产净存量 $K$ |

NIPA 文件标记为 2026-11-25，固定资产文件标记为 2026-09-30。BEA 会修订历史数据。下列命令仅在需要联网核对版本或另存新版时使用。

```bash
python tools/fetch_moments.py --check examples/estimation.json
python tools/fetch_moments.py > new-vintage.json
```

[采集脚本](../tools/fetch_moments.py)按字典核实表号、行号、当年价、水平值和百万单位后截取原始行。`--check` 分开比较文件哈希、时间戳和样本行，遇到差异返回非零退出码。`file_sha256` 针对完整文件字节，`rows_sha256` 针对按原顺序逐行追加单个 LF 的 ASCII 字节。离线只重算后者。`matches_reference_rows` 和 `matches_reference_metadata` 分别判断所给样本和文件元数据是否与此处的快照一致。自行更新摘要的输入也能计算，来源仍需另行核对。

## 清洗和目标矩

1. 核验列名对应的序列、整数年份和金额分组，去掉千位逗号。按年份匹配五列流量与存量，要求完整连续、无重复。1990 年末存量仅用来构造 1991 年初值。缺失时停止，未插值。
2. 计算 $F_t=V_t-T_t$，要求 $|F_t-C_t-D_t-S_t|\leq2$。五个金额均按百万美元取整，误差和最多为 2.5，整数差至多为 2。样本最大差为 1。
3. 计算 $\ell_t=C_t/F_t$、$d_t=D_t/F_t$、$q_t=(K_{t-1}+K_t)/(2F_t)$。先算各年份额再按年等权平均。例如 2025 年 $F=15736706-1369831=14366875$，平均存量为 $25991772.5$，劳动份额为 $0.6133410$。存量是时点量，年度流量按当期价格核算，用两端均值近似年内敞口，参见 [BEA 存量和折旧定义](https://www.bea.gov/resources/learning-center/definitions-and-introduction-fixed-assets)。

设规模报酬不变的 Cobb–Douglas 技术，给定毛加成 $\mu$，模型劳动份额为 $(1-\alpha)/\mu$。令固定资产按年以常数率 $\delta$ 折旧，模型折旧份额为 $\delta q_t$。用 $j$ 表示两个训练窗口，最小化

$$
Q=\sum_j w_{Lj}\left(\frac{1-\alpha}{\mu}-\bar\ell_j\right)^2
 +\sum_j w_{Dj}\left(\delta\bar q_j-\bar d_j\right)^2.
$$

基准设 $\mu=1$。`design.weights` 中四项均为 1，两种份额使用相同量纲和相同权重。该权重没有按抽样协方差优化。`early_end` 和 `fit_end` 指定含边界年份的两个训练窗口。每窗至少容纳两个完整重抽样块，最后至少保留两年。误差统一取拟合值减观测值。

| 训练窗口 | 目标 | 权重 | 观测 | 拟合 | 误差（百分点） |
|---|---|---:|---:|---:|---:|
| 1991–2005 | 劳动份额 | 1 | 0.691930 | 0.663770 | −2.8160 |
| 1991–2005 | 折旧份额 | 1 | 0.146347 | 0.146154 | −0.0193 |
| 2006–2020 | 劳动份额 | 1 | 0.635610 | 0.663770 | +2.8160 |
| 2006–2020 | 折旧份额 | 1 | 0.166939 | 0.167108 | +0.0169 |

两段平均 $q$ 分别为 1.637098 和 1.871806 年。可用下式直接重算，得到 $\hat\alpha=0.33623025$、$\hat\delta=0.08927636$、$Q=0.00158605$。

$$
\hat\alpha=1-\mu\frac{\sum_jw_{Lj}\bar\ell_j}{\sum_jw_{Lj}},\qquad
\hat\delta=\frac{\sum_jw_{Dj}\bar q_j\bar d_j}{\sum_jw_{Dj}\bar q_j^2}.
$$

给定 $\mu$ 时，四个矩对两个参数的雅可比矩阵秩为 2。若同时估计加成，只能识别 $(1-\alpha)/\mu$ 和 $\delta$。敏感性分析允许指定 $\mu\geq1$，若反推的 $\alpha$ 超出 $(0,1)$ 则停止并指出参数冲突。折旧率也受资本品构成、相对价格变化及年内投资时点的影响。

## 留出检验和抽样波动

训练期劳动份额的总体标准差为 3.1254 个百分点，常数份额模型给出 0。这一矩未参与估计。留出的 2021–2025 年也不参与拟合、调权和重抽样。折旧份额使用留出年实际的存量收入比，属于条件检验。净营业盈余份额由会计恒等式联系到另两项，不能再算一条独立识别证据。

| 留出年份额 | 平均误差（百分点） | 均方根误差（百分点） |
|---|---:|---:|
| 劳动 | +5.0418 | 5.0459 |
| 折旧 | −0.4103 | 0.4409 |
| 净营业盈余 | −4.6315 | 4.6393 |

在两个训练窗口内分别循环抽取连续 3 年的块，窗口尾部可绕回同一窗口的起点，按原长度截断。随机种子为 2601，共 499 次。按从小到大的第 $\lceil np\rceil$ 个次序统计量取边际 2.5% 和 97.5% 分位点。$\alpha$ 的区间为 $[0.33052,0.34240]$，年折旧率为 $[0.08800,0.09070]$。分块保留了块内短期相关性。样本很短，区间依赖窗口、块长和版本，也没有覆盖模型设定误差。

## 传入养老金比较

[两期代际模型](olg.md)中，缴费率从 10% 永久提高到 15%。生产率 6、折现因子 1、代际人口增长率 25% 和初始人均资本 8 均为教学假设。只有资本弹性和折旧率来自数据。假定同一单位资本每年按固定比例存留，一代 $h$ 年的折旧率取 $1-(1-\hat\delta)^h$，基准取 25 年，得到 0.903469。两项输入按小数点后 12 位传入模型。变动代长时固定其余代际参数，以隔离折旧换算的影响。

下表为消费等价福利变化，正值表示偏好改革。`policy.cases` 保存逐案可编辑的 `model` 和可单独回代的 `candidate`。

| 情景 | $\alpha$ | 年折旧率 | 初始老人 | 第 0 期出生者 | 稳态代表代 |
|---|---:|---:|---:|---:|---:|
| 估计基准 | 0.33623 | 0.08928 | +7.113% | +0.654% | −2.594% |
| 后窗权重乘 4 | 0.35313 | 0.08922 | +6.743% | +0.340% | −3.108% |
| $\alpha$ 低分位抽样对 | 0.33052 | 0.08790 | +7.204% | +0.746% | −2.431% |
| $\alpha$ 高分位抽样对 | 0.34240 | 0.08990 | +6.992% | +0.545% | −2.777% |
| 估计时设加成 1.2 | 0.20348 | 0.08928 | +10.839% | +3.998% | **+2.074%** |
| 折旧换算改为 15 年 | 0.33623 | 0.08928 | +5.868% | **−0.019%** | −3.088% |

两行分位抽样均保留当次联合抽出的年折旧率，不能当作福利的置信区间。加成只改变由收入份额推断弹性的方式，后续仍在竞争性 OLG 模型中比较政策。这个情景有相同的四项拟合误差，却改变了稳态的排序。缩短折旧换算期则改变第 0 期出生者的排序。`reversals_vs_estimated` 仅列举所检验情景的严格变号，消费等价变化绝对值不超过 $10^{-10}$ 时暂不排序。这里没有识别美国养老金改革的因果效应。

[实现](../econspec/estimation.py) · [独立分数复算、留出隔离和篡改测试](../tests/test_estimation.py)
