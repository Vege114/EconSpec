# 三套跨期实验和一份长期增长证明

想先读结果，可以下载仓库，在对应目录双击 `index.html`。想检查每一期，用下表的 CSV。模型期的长度由研究设定决定。

| 实验 | 默认输入 | 离线报告 | 逐期数据 | 对照结果 | 复算记录 |
| --- | --- | --- | --- | --- | --- |
| 预告补贴与知识积累 | [模型](../../../examples/knowledge_growth.json) | [图表](knowledge_growth/index.html) | [6 种情景各 16 期](knowledge_growth/paths.csv) | [长期与终身指标](knowledge_growth/comparison.csv) | [JSON](knowledge_growth/record.json) |
| 生产率与家庭储蓄 | [模型](../../../examples/ramsey.json) | [图表](ramsey/index.html) | [2 种情景各 12 期](ramsey/paths.csv) | [终端与稳态](ramsey/comparison.csv) | [JSON](ramsey/record.json) |
| 现收现付养老金 | [模型](../../../examples/generations.json) | [图表](generations/index.html) | [2 项制度各 8 期](generations/paths.csv) | [初期老人、8 个队列与稳态](generations/comparison.csv) | [JSON](generations/record.json) |

## 复核所有文件

在项目根目录运行。每条命令重算相应的均衡，再从核对过的记录重建报告与数据表。应返回 `reproduced` 和 `verified_files = 4`。

```sh
python3 -m econspec verify-report docs/evidence/v2.0/knowledge_growth
python3 -m econspec verify-report docs/evidence/v2.0/ramsey
python3 -m econspec verify-report docs/evidence/v2.0/generations
```

想看调整过的参数，按照[跨期使用指南](../../paths.md)另存一个新目录。这里保留的数字来自教学设定，不能直接外推到具体国家或企业。

## 一份记录还可以怎样检查

- [知识积累](../../growth-audit.md)从 128 个投停日历中筛出一条符合专利价值与投入条件的路径，用所有未来租金的现值及家庭一生预算交叉核算。第 7 期的知识存量高约 10.54%，退出后与无补贴时的长期净增长率相同。
- [消费储蓄与养老金](../../macro-checks.md)用终身预算、遗赠价格、独立现值需求和单位缩放检验。养老金改革下初代老人消费增加 25%，第 0 期出生者的消费等价约为 −4.3164%。
- [增长证明记录](tail.json)保存 Lean 4.24.0 核对过的库、实例和 29 项公理审计。以[给定长期条件](../../growth-proof.md)为前提核对投入、正增长、正消费和贴现收敛。证明不涉及逐期数值路径和福利级数的具体值。

```sh
python3 -m econspec.controls.growth_audit examples/knowledge_growth.json
python3 -m unittest tests.test_growth_audit tests.test_macro_controls
python3 -m econspec replay docs/evidence/v2.0/tail.json
```

最后一条需要 [Lean](../../../formal/README.md)。其他命令仅需 Python 标准库。
