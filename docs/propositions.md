# 跨模型命题检验

```sh
python3 -m econspec claim examples/privacy_claim.json
python3 -m econspec claim examples/transfer_claim.json --record > search.json
python3 -m econspec replay search.json
python3 -m econspec claim examples/capacity_claim.json
```

## 提出问题

模型和制度由研究者给定。每次扫描一个参数，其他参数保持文件值或论文表 1 默认值。输入 `domain.parameter`、1–201 个严格递增的 `domain.values` 及正数 `domain.precision`。精度是相邻网格点之间二分定位的目标区间宽度。使用分数或十进制字符串可避免客户端预先舍入。

| 输入示例 | 可变参数 | 可比较的制度 | 指标 |
| --- | --- | --- | --- |
| [数据与算力](../examples/privacy_claim.json) | 表 1 的任一参数 | `market`、`planner` | 共同数量指标，例如 `d`、`W`、`kappa`、`K_c2` |
| [转移](../examples/transfer_claim.json) | `recipient_share`、`donor_share`、`amount` | `after`、`baseline` | 两商品模型中非计价商品的名称。要指定计价物的转移，份额指对另一商品的份额 |
| [容量](../examples/capacity_claim.json) | `time`、`capacity`、`productivity`、`consumption_share` | `equilibrium`、`reference` | 用工 `labor`、工资 `wage`、影子价格 `shadow` 等。参照为原文件中的固定均衡 |

`comparison` 中的 `left`、`right` 为两侧制度，`metric` 是同一指标。`relation` 可取 `gt`、`ge`、`eq`、`lt`、`le`，依次表示大于、大于等于、等于、小于、小于等于。`quantifier` 取 `forall` 或 `exists`。纯交换按分数精确判定。浮点差的绝对值落在 `tolerance` 以内时仅报告 `within_tolerance`，对严格顺序或精确相等都保留判断。默认容差为 $10^{-10}$，可根据输入、求解误差和研究问题调整。

## 解读记录

- `counterexample` 给出全称命题的首个反例，`witness` 给出存在命题的首个例子。记录保留两侧的参数、解与回代结果。始终扫描完整网格。
- `no_counterexample_in_grid`、`no_witness_in_grid` 仅适用于给定离散点。若仍有不可判定的点或未能细化的区间且没有决定性样本，返回 `undetermined`。
- `unsolved` 列出无解、超出输入精度或核验失败的取值与原因。遇到失败点，程序中断跨该点的区间比较。`unresolved_intervals` 列出无法细化的区间。
- `zero_samples` 是计算差为零的采样点。相邻两点异号或容量绑定状态改变时，`boundaries` 给出至多 80 次二分后的区间、宽度、端点差和分支。浮点定位使用计算差的符号，精度仅指参数区间宽度。根附近的符号对舍入敏感。若两个端点之间已无可表示的浮点中点而区间仍过宽，程序保留未定位区间。二分点只用于定位，不计入原网格的量词判断。此法可能漏掉同号区间中的偶数次穿越及相切点。

## 过量共享猜想

固定生产弹性 0.70、创新弹性 0.65，其余沿用表 1，改变隐私成本。比较市场与社会最优的共享量之差。

| 隐私成本 | 市场减社会最优 |
| ---: | ---: |
| 0 | +0.045222 |
| 0.003 | +0.009205 |
| 0.004 | −0.002809 |
| 0.01 | −0.074001 |

首个反例是 0.004。交点约 0.003766108，唯一性未证。此结果与[零成本配置排序](paper-lean.md)相容。转移例中接收方份额为 1/5 时，价格变化恰为 −2/75。增加接收方份额至超过转出方的 3/10 后，变化转正。容量例中两种分支在上限约为 1 时切换。

## 跨期命题

[养老金反例](dynamic-claims.md)演示用出生队列代替观察期，比较初代退休者、改革当期出生者和稳态代表代。相同接口支持 Ramsey 的终身效用与知识积累模型的长期增长率。
