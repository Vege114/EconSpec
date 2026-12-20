# 鼓励空车返站，乘客会受益吗？

[离线交互图](evidence/v3.0/index.html) · [主研究报告](evidence/v3.0/study-report.md) · [可编辑声明](evidence/v3.0/study.json) · [含冻结引擎的复算包](evidence/v3.0/portable.zip) · [独立复算](evidence/v3.0/replication/review.md)

旅游节有 100 辆接驳车。火车站集中到客时，主办方每趟补贴 22 元，鼓励公司从景区空车返站。**在基准设定下，这笔补贴让全节乘客合计少得 308.78 元的预期消费者剩余。** 若高峰更容易连续出现，损失扩大到 424.66 元。每个时段出现高峰的概率始终是 1/2。

空车和载客车都要等到下一期才能在对面发车。两者都能调回车辆，却只有空车能拿补贴。例如，在高峰容易连续出现的基准情景中，第一期遇到高峰时，景区有 45 辆车。补贴让其中 5 辆从载客改为空驶，返程票价涨了 10 元，回到车站的总数仍是 45 辆。去程乘客获得的好处抵不过返程乘客的损失。

## 主检验的五组对照

每组在两个持续性下各算有、无补贴两次。全节有四个营业时段。公司在每期观察当期客流后，同时选择两个方向的价格与派车量，并考虑剩余时段的客流风险。高峰后再次出现高峰的概率分别为 1/2、7/8。统计量为节前期望的两方向需求曲线下面积减实际票款，政策值减无补贴值。差额超过正负 0.10 元才判定方向。这些参数是为问题设定的假想值，评价范围只含乘客，财政成本和公司利润另行记账。

![五组对照的双向乘客剩余变化，只有 G2 在两种持续性下都提高](evidence/v3.0/effects.svg)

五组之中没有一组仅靠改变持续性就改变符号。G2 的高峰去程支付意愿较低，补贴在两种持续性下分别使乘客的预期消费者剩余增加 33.22 元和 133.19 元。G2 与基准 G0 的需求截距不同，跨组比较无法单独识别[原题](evidence/v3.0/design/question.md)第二问中持续性的作用。

## 补充探索找到一个反例

得知上述方向后，出题者[另行固定搜索规则](evidence/v3.0/design/exploration-approval.md)，在 G2 与 G0 之间改变高峰去程需求截距。21 个取值各对应四个场景，84 个场景中有 8 个沿用原端点，其余 76 个另算。在 319.375、320、325、327.5 元这四个已检查的截距上，两种持续性下的政策效果符号相反。

按预定展示规则，下面取出现反转的最小已测值 319.375 元。两行的需求和成本完全相同，列中金额按未舍入数值计算后各自四舍五入。

| 高峰之后再次出现高峰的概率 | 去程剩余变化，元 | 返程剩余变化，元 | 双向合计变化，元 |
| --- | ---: | ---: | ---: |
| 1/2 | +588.14 | −390.68 | **+197.46** |
| 7/8 | +409.95 | −420.64 | **−10.69** |

![21 个需求截距下的两种政策效果，标出已观察到的四处反转](evidence/v3.0/exploration/signs.svg)

[探索报告](evidence/v3.0/exploration/README.md)保留了全部[取点与差额](evidence/v3.0/exploration/points.csv)、[逐次选择](evidence/v3.0/exploration/execution.json)及[声明与求解档案](evidence/v3.0/exploration/evidence.zip)。这些点给出了可行的例子。未检查的点、变号位置的唯一性及真实客运市场效果仍然未知。

## 各项结论的依据

| 层次 | 可核验的内容 |
| --- | --- |
| 事前记录 | 提交 `c345b22` [冻结 v2.6.0 引擎和允许材料](evidence/v3.0/freeze.json)。出题与建模会话分别工作。`4c1a279` 固定[提案](evidence/v3.0/design/proposal.md)与[十项假设、参数、对照和失败处理](evidence/v3.0/design/approval.md)。`d757edc` 在插入中间点前保存[全部原始结果摘要](evidence/v3.0/design/observed-before-exploration.json)。 |
| 引擎 | 每个场景有准备节点和 30 个营业历史节点。20 份记录均可重放，状态为一阶候选。引擎没有证明全局最优。 |
| 建模方回算 | [逐历史检查](evidence/v3.0/check_study.py)从 620 个节点重算概率、库存、约束、利润、乘客剩余和一阶条件。见[检查摘要](evidence/v3.0/audit/audit.json)及[各历史明细](evidence/v3.0/audit/history.csv)。[干预日志](evidence/v3.0/intervention-log.md)记录了表达式过长、奇异雅可比、核算脚本修正及额外编程。没有修改冻结求解器。 |
| 独立求解 | 另一 AI 会话仅收到主包和校验值，在新环境中离线重放。它另用有理数重建二次规划，检查可行性、驻点、互补和对偶间隙。20 个场景的精确间隙均为零，十项政策差额与档案最多相差约 $3.89\times10^{-16}$ 万元。独立检查支持给定凸可行集和凹目标下的最优性。[补充复算](evidence/v3.0/replication/exploration-review.md)只覆盖展示点的四个场景。 |
| 形式化与外部复核 | 没有为本研究生成 Lean 定理。原题作者同时负责[确认设定](evidence/v3.0/design/approval.md)与[确定补充探索规则](evidence/v3.0/design/exploration-approval.md)。建模、补充求解和复算由同机其他 AI 会话完成，未经过异机复现或人类同行审查。 |

## 离线重现

**只读核对。** 在源码根目录运行以下命令。第一行检查锁定的证据，后两行将图与数据重新生成的结果比对。浏览报告时，下载并解压源码，打开 `docs/evidence/v3.0/index.html`，可切换完整的十组对照。

```sh
python3 -I tools/check_shuttle.py
python3 tools/shuttle_exhibit.py --check
python3 tools/shuttle_exploration_chart.py --check
```

**重放原研究。** 在解压或运行包内代码前，按[离线交付说明](portable-study.md)独立核对来源与摘要。下面以类 Unix 系统和 Python 3.14.5 为例。目标目录须为新目录。使用 ZIP 内的冻结版独立复算工具，保留原始研究输入。

```sh
cd docs/evidence/v3.0
echo 'b64c0b2ddfdb9e8d90b79d7af6ae9d9bf7d22c16687432ef0919dffea87fa1de  portable.zip' | shasum -a 256 -c - || exit 1
python3 -I -m zipfile -e portable.zip unpacked
(cd unpacked && shasum -a 256 -c SHA256SUMS) || exit 1
python3 -I -m venv unpacked/env
p=unpacked/env/bin/python
"$p" -I -m pip --isolated install --no-index --no-deps --no-cache-dir unpacked/econspec-2.6.0-py3-none-any.whl
"$p" -I unpacked/research_package.py verify unpacked/study \
  --manifest-sha256 d73a30cd0ce97d30d81ac4ed235e8bea2935d7182e8703ce115cff7b93914d39
"$p" -I generate_study.py --output unpacked/input.json
cmp study.json unpacked/input.json
"$p" -I check_study.py unpacked/study --preflight attempts/all-03 --output unpacked/audit
diff -r audit unpacked/audit
"$p" -I replication/independent.py portable.zip -o unpacked/exact.json
cmp replication/independent.json unpacked/exact.json
"$p" -I replication/independent_exploration.py design/exploration-approval.md \
  exploration/evidence.zip -o unpacked/example.json
cmp replication/exploration-check.json unpacked/example.json
"$p" -I exploration/reproduce.py
```

检查终端中 `records_replayed` 是否为 20，再由 `unpacked/study/claims.csv` 追到各条假设、方程和数值。逐点重求探索组的步骤见[探索目录](evidence/v3.0/exploration/README.md)。

**用新版开展新研究。** 回到源码根目录，安装 v3.0.0 后运行 `econspec study build docs/evidence/v3.0/study.json --output new-study`。记录终端的清单摘要，用 `econspec study verify new-study --manifest-sha256 "$MANIFEST_SHA256"` 核对，然后按[打包步骤](portable-study.md)生成新的移交文件。新版本会写入各自的版本号、清单和记录，不能拿这些文件替换冻结档案。
