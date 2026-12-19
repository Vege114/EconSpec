# 用 Lean 核对连续政策区域的覆盖

在[政策区间算例](../examples/policy_box.json)的第四个区域，程序把生产数据弹性 $\eta_1\in[0.10,0.20]$、创新数据弹性 $\eta_2\in[0.60,0.95]$ 的矩形切成 63 个闭子盒。创新算力补贴率固定为 $1/4$，隐私成本系数固定为 $1/10$。

**Lean 核对了 63 个闭子盒恰好覆盖该矩形，也核对了从各盒估计到全域结论的推理。** 给定每个子盒上的区间估计都包住其中每一点的真实变化，全域就有以下下界。

| 变化 | 63 个下界中最小的值 |
| --- | ---: |
| 福利增量 $W_1-W_0$ | 0.000001407983638556846 |
| 共享量增量 $d_1-d_0$ | 0.00001941167194782504 |
| 共享差距缩小量 $\lvert d_0-d^*\rvert-\lvert d_1-d^*\rvert$ | 0.00001941167194782504 |

下标 $0,1$ 分别指无补贴与有补贴的市场，$d^*$ 是规划者选择。表内每项都是保守下界，实际最小值可能更大。各子盒的局部估计来自[区间求解器及其数学推导](enclosures.md)，仍需单独审查。

## 运行与重放

```sh
python3 -m econspec cover examples/policy_box.json > cover-record.json
python3 -m econspec replay cover-record.json
python3 -m econspec cover examples/policy_box.json --check --output output/cover-proof
```

首条命令只导出记录，不依赖 Lean。带 `--check` 时需要 Lean 4.24.0 和标准库。`--output` 指向新目录。要独立核对自己导出的源码，在该目录执行

```sh
lean -o PolicyCover.olean PolicyCover.lean
LEAN_PATH=. lean Instance.lean
```

MCP 工具 `export_cover` 和 `check_cover` 都接收一个字段 `spec`，值为算例文件的完整内容。Python 入口直接接收算例。

```python
from pathlib import Path

from econspec import cover_proof
from econspec.jsonio import decode_json

spec = decode_json(Path("examples/policy_box.json").read_bytes())
result = cover_proof.proof(spec, check=True)
print(result["evidence"])
for group in result["binding"]["regions"]:
    print(group["id"], group["leaves"], group["status"], group["theorems"])
```

整个文件包含 4 个根盒、66 个叶子，其中 `v11_rectangle` 占 63 个。各区分别生成证明，不要求不同根盒彼此不交。默认用 `closer_to_planner` 比较共享差距。`baseline` 的福利提高，差距扩大，因而不能实现双改善。其他三个区域都通过双改善判据。如果改为 `higher_quantity`，`less_data` 会因共享量下降而转为失败。

## 证书证明了什么

[生成器](../econspec/cover_proof.py)先调用 `enclosures.run`，再由 `enclosures.verify` 读取给出的根区间，重新计算每个叶子的估计和汇总。只有复验通过且每个根盒有一致判定时，程序才会生成 Lean 实例。源文件只使用固定模板、有理数常量、预设枚举和顺序编号。输入的区域名称仅作为记录标签。重放会重新生成源码和证书，不执行记录携带的任意程序。

[Lean 库](../formal/PolicyCover.lean)用有理数存储所有端点。每个节点给出切分轴、中点、左子树和右子树。每个叶子保留原证书公布的参数范围与三个变化量的上下界。`binding.regions[].leaf_order` 保存叶子在源码中的路径顺序，0 表示下半区，1 表示上半区。根盒按输入从 0 编号。以第四个区域为例，可按下列顺序阅读 `Instance.lean`。

| 定理 | 核验内容 |
| --- | --- |
| `summary3` | 根盒满足参数域，叶子数为 63，三个区间的合并结果精确等于按叶子取最小下界和最大上界。福利及所选共享目标的全区下界严格高于 $10^{-10}$ |
| `verified3` | 逐次按最长边做有理中点二分，等长时按 $\eta_1,\eta_2,\tau,\phi$ 排序。两个分支齐全，每个叶子的实际边界与递归重建的边界完全相同 |
| `covered3` | 对任意参数点，它属于根盒当且仅当它属于某个闭叶子。两个方向分别保证无缺口和无越界 |
| `separated3` | 一个叶子的相对内部点不能属于其他不同的闭叶子。固定参数仍保留为单点区间，共同边界由相邻叶子一并覆盖 |
| `margins3` | 每个叶子三个区间均有序且包含在汇总界中。每个叶子的福利和所选共享目标下界均严格高于判定容差 |
| `checked3` | 给定各叶子上逐点成立的区间估计，三个全域界及严格双改善对根盒中的每一点成立 |

对于双改善失败的盒子，`margins0` 等定理逐叶检查福利或所选共享目标至少有一项上界严格小于 $-10^{-10}$。`checked0` 对每个点给出这个析取结论。一般情况下，不要求所有点都由同一项指标判负。

## 为什么结论能覆盖格点之间的点

`Point R` 的四个坐标都取自任意线性有序域 $R$。`Embed R` 把有理端点保序地嵌入其中，并要求零映到零。取通常的实数解释时，点的坐标可以是无理数。证明只用到一个点与有理切分位置之间的大小关系，无须该点有有限小数表示。

以一条边 $[a,b]$ 和内点 $m$ 为例。若 $a\le x\le b$，则 $x\le m$ 或 $m\le x$，故 $x$ 属于两个闭子区间之一。反过来，两个子区间中的点均在父区间内。等号处不会遗漏。`closed_split` 将该论证用于相应坐标，`coverage` 对树归纳。证明无需对经济结果在参数空间中的连续性另作假设。

`Outcome R` 包含 $W_0,W_1,d_0,d_1,d^*$。福利变化、共享量变化和绝对差距变化由 Lean 在同一点上定义。`Estimates` 的含义是对每个叶子及其中每一点，这三个变化都在该叶子给出的界内。`uniform` 用覆盖定理选取含该点的叶子，把叶界传递到全域汇总界，并推出对应的严格符号。

## 如何理解可信范围

- `evidence.calculation=verified` 表示区间证书已经用 Python 复验。复验不需要重新搜索候选根，但与生成器共享区间算术和部分经济方程。
- `evidence.coverage=proved` 表示 Lean 已检查有理切分树、包含关系、叶子数、汇总界和数值符号。通用定理和生成实例均经过公理审计，只允许 `propext`、`Classical.choice`、`Quot.sound`。默认四区共报告 33 项。
- `evidence.theorem=proved_conditional` 表示 Lean 已证明从 `Estimates` 到全域经济结论的条件推理。经济模型的存在唯一性、根的区间包围、对数的外舍入及有限变化恒等式仍属于[区间方法](enclosures.md)的依据。原始 `certificate.method.lean_checked` 因此保持 `false`。
- 若有未判定叶子或某一区域混合了不同判定，程序会拒绝生成全域证书。先用 `enclose` 查看区间记录，调整分割预算或缩小目标区域。覆盖检查未通过时，仍不能断言政策无效。

[测试](../tests/test_cover_proof.py)覆盖完整的 63 叶矩形、失败区域、两种共享定义以及四维参数盒。另将中点、叶子边界、下界和叶子数分别改错，检查 Lean 内核能否拒绝错误实例。
