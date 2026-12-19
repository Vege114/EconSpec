# 复核补贴的连续区间与许可证租金

[区间报告](boxes/index.html)和[每块界限](boxes/leaves.csv)配有[完整计算记录](boxes/record.json)。将本仓库下载到本地后，可在项目根目录重放。

```sh
python3 -m econspec verify-report docs/evidence/v1.5/boxes
python3 -m econspec verify-box docs/evidence/v1.5/boxes/record.json --independent
```

首条命令重算、重建并核对三个文件。第二条命令使用[分数与定点整数](../../enclosure-review.md)，应得到 `valid=true`，检查 66 块，跳过 0 块，无失败。四个原始区域中三个同时改善，基准区域虽提高福利却扩大了与规划者的共享差距。完整假设与分割算法见[区间方法](../../enclosures.md)。

## 已经由 Lean 检查的部分

```sh
python3 -m econspec replay docs/evidence/v1.5/cover.json
python3 -m econspec replay docs/evidence/v1.5/mix.json
```

需要 [Lean 4.24.0](../../../formal/README.md)。重放会使用本机实现重新生成源码，核对证明绑定与公理清单。

| 记录 | 核验范围 | 前提 |
| --- | --- | --- |
| [cover.json](cover.json) | 33 项审计，核对四个闭区域、66 个叶子的覆盖和符号 | [局部估计](../../cover-proof.md)逐点成立，经济推导与舍入由外部核查 |
| [mix.json](mix.json) | 20 项审计，核对满额时补贴转入租金及财政账户、数据税抵销 | [满额市场](../../mix-proof.md)已经满足原始方程。数值分支选择与均衡存在性留在证明范围外 |

## Reproducing the interval results

The first two commands need only Python 3.11 or later. A 25% innovation compute subsidy funded by lump-sum taxes raises welfare and narrows the absolute gap to the planner throughout the rectangle with production elasticity in [0.10, 0.20] and innovation elasticity in [0.60, 0.95]. All other inputs are fixed in the [example](../../../examples/policy_box.json). The guarantee applies to the positive-entry symmetric interior branch. The smaller baseline box shows that welfare can improve while sharing moves farther from the planner.

The 63 closed leaves of the rectangle cover the spaces between the original 24 grid points. The other three regions each have one leaf. Lean checks coverage and aggregation conditional on pointwise enclosures. The separate integer implementation checks the local arithmetic with the same economic identities. Neither establishes that these assumptions describe an observed market.
