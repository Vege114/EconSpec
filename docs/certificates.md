# 由模型生成 Lean 证书

```sh
python3 -m econspec certificate examples/production.json --check --output output/production-proof
python3 -m econspec replay output/production-proof/certificate.json
python3 -m econspec certificate examples/transfer_certificate.json --check
python3 -m econspec certificate examples/zero_privacy.json --check
python3 -m econspec certificate examples/instrument_mix.json --check
python3 -m econspec cover examples/policy_box.json --check
python3 -m econspec certificate examples/knowledge_growth.json --check
```

`--output` 需要一个新目录，以避免覆盖既有证据。省略时直接输出 JSON 记录。未安装 Lean 时省略 `--check`，仍可导出源码，但证明状态为 `unchecked`。证书目录包含记录、`lean-toolchain`、库源码和 `Instance.lean`。所有命令均可离线运行，检查证明需要 Lean 4.24.0 及标准库。

| 模板 | 具体绑定 | 结论与边界 |
| --- | --- | --- |
| [交换与转移](../formal/README.md) | A、B、商品顺序、份额、禀赋、转移量、前后价格矩阵、收入和消费 | 两户两商品的有理数竞争均衡唯一性与价格方向 |
| [生产](production-lean.md) | 家庭和企业、技术、资源、所有权、销售额方程和配置 | 单户单企、只消费最终品。检查最优性、利润、市场、编译等价性和唯一性。具体实例要求劳动禀赋存在有理平方根 |
| [零隐私成本](paper-lean.md) | 将 $N,\eta_1,\eta_2,\gamma,\phi$ 的有理值写入实例，核对 $\phi=0$ 及定理所需参数条件 | 在给定两组内点必要条件、共同单调技术函数的前提下证明排序。$\chi_s,\chi_c,\theta$ 记录在数值模型中，技术化简与求根过程仍需另行核验 |
| [满额补贴与税收](mix-proof.md) | 三类补贴、收入权、容量、租金分配和政策变化 | 给定满足方程的满额配置，证明补贴归宿与财政约束。数值分支识别留在 Python |
| [连续区域](cover-proof.md) | 由 `cover` 接收闭区间输入，绑定有理切分树、端点、判据、变化界 | 证明覆盖无遗漏。由每片局部估计推出整域结论。局部估计的经济推导和舍入仍需复核 |
| [知识积累](growth-proof.md) | 政策日历、技术偏好、有理幂阈值及四种恒定政策尾部 | 有正整数次根时证明平衡增长尾部的存在条件、唯一性和矫正政策。过渡路径及终身福利求和另行计算 |

## 如何读证据

1. 对照 `arguments`、`result.binding` 与 `assumptions`，确认问题、角色、变量、单位和条件。
2. 检查 `compiled`、`solution`、`claim` 和 `theorem`。数值或分数回代通过记为 `calculation: verified`。证明未运行时为 `theorem: undetermined`，成功后为 `proved` 或 `proved_conditional`。反例由[命题检验](propositions.md)给出，有限扫描没有命中不能直接升级为证明。
3. 检查 `source`、`library_source`、`toolchain`、`lean` 和 `axioms`。允许的公理只有 `propext`、`Classical.choice`、`Quot.sound`。没有公理报告、版本不符或证明含占位符都会失败。

在可信源码上独立复验时，可以仅将生成的 Lean 文件和工具链文件复制到空目录。以生产模型为例，在该目录执行

```sh
lean -o Production.olean Production.lean
LEAN_PATH=. lean Instance.lean
```

另两类的库名分别为 `EconSpec`、`DataCompute`。重放记录时，程序只按输入调用随包库与数值模板，重新生成实例，逐项比对记录，绝不编译记录携带的任意文本。可在[回归测试](../tests/test_certificates.py)中查看系数、消费量和隐私成本的故意改错。重放能验证本次输入、证明和结果的一致性，无法保证文件作者或引文的真实性。
