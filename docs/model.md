# 纯交换模型规范与解的含义

本文说明纯交换经济的输入与求解规则。数据与算力经济的参数、方程和拓展见[论文复算说明](replication.md)。

## 如何写一个经济体

```json
{
  "kind": "exchange.cobb_douglas",
  "goods": ["x", "y"],
  "numeraire": "y",
  "agents": [
    {"id": "A", "shares": {"x": "7/10", "y": "3/10"}, "endowment": {"x": 5, "y": 5}},
    {"id": "B", "shares": {"x": "3/10", "y": "7/10"}, "endowment": {"x": 5, "y": 5}}
  ]
}
```

- 纯交换模型的 `kind` 为 `exchange.cobb_douglas`，可省略。它约定静态、无生产、价格接受、交易前禀赋给定、无税收或交易成本。模型检查会拒绝未知字段。
- `goods` 按顺序给出 2–12 种商品，`numeraire` 必须是其中一种，价格固定为 1。每一位消费者都有一组对应全部商品的份额和禀赋。即便禀赋为零也要显式填写。
- `agents` 支持 1–32 位消费者。各人份额均严格大于 0 且总和恰为 1。禀赋非负，每人至少拥有一种正数量的商品，每种商品的总供给严格为正。各人的 ID 唯一，商品名唯一。名称长 1–48 个可见字符，不含空白、点、斜线、反斜线或方括号。
- 数字接受 JSON 数值、十进制字符串和分数字符串。优先使用 `"1/3"` 等精确形式。CLI 和 HTTP 从十进制字面量直接读取。若上游已经把输入转成浮点数，SDK 只能读取该数的十进制表示。输入分数约简后的分子绝对值和分母最多各 18 位十进制数，全模型分母最小公倍数最多 256 个二进制位。改变禀赋和替换偏好后也检查这些限制。它们用于控制计算开销。
- 外部结果对象按名称索引，价格、数量和残差都返回约简后的字符串。内部不可变对象 `Economy` 的向量按 `goods` 排序，配置的行按 `agents` 排序。网页小数和曲线坐标经过显示舍入。

## 需求与价格方程

令 $s_{ig}$ 为支出份额，$\omega_{ig}$ 为初始禀赋，$p_g$ 为正价格。第 $i$ 位消费者最大化 $\prod_g c_{ig}^{s_{ig}}$，预算为 $p\cdot c_i\le p\cdot\omega_i$。在上述假设下收入为正，最优需求用尽预算，且各商品的消费都严格为正。

$$
m_i=\sum_k p_k\omega_{ik},\qquad
c_{ig}=s_{ig}m_i/p_g.
$$

这组需求的唯一最优性可以由加权算术平均与几何平均不等式得到。对于任意可负担的消费束 $b$，其效用与上述需求的效用之比满足

$$
\prod_g (b_g/c_{ig})^{s_{ig}}
\le \sum_g s_{ig} b_g/c_{ig}
=\frac{\sum_g p_g b_g}{m_i}\le1.
$$

最后等号成立时预算用尽，且必须所有比例都等于 1 才能达到相同效用。

设 $S_g=\sum_i\omega_{ig}$。用 $p_g$ 乘第 $g$ 个市场的出清式，整理得到

$$
C p=0,\qquad
C_{gk}=\mathbf{1}_{g=k} S_g-\sum_i s_{ig}\omega_{ik}.
$$

因为每人的份额和为 1，$C$ 各列和为零，所以可用 $p_n=1$ 替换计价商品 $n$ 所在行。`compile_model` 返回原始 `market_matrix` 及替换后的 `matrix` 和 `rhs`。求解器对后者做有理数消元，并从收入与份额恢复配置。

**为什么在本模型类中可以这样求解？** 所有非对角元严格为负。删掉 $n$ 行、$n$ 列后，剩余子矩阵 $B$ 正对角且严格列对角占优。考虑 $B^\top z\ge0$。如果某个最小分量 $z_i<0$，则第 $i$ 行与 $z$ 的内积至多为该行元素之和乘 $z_i$，严格小于零，矛盾。故 $z\ge0$。分别对零空间中的 $z$ 和 $-z$ 应用该结论得可逆性，逐列应用于单位矩阵得 $B^{-1}\ge0$。又因右端 $-C_{-n,n}$ 严格为正，所有解出的价格严格为正且唯一。各列和为零恢复被替换的出清式。这段论证针对本页的严格正份额假设，多商品情形尚未写成 Lean 定理。

## 如何检查候选解

`verify_equilibrium` 直接从原始模型和给定价格、配置计算以下量，不调用消元程序。

| 字段 | 对应条件或残差 |
| --- | --- |
| `prices_positive`、`incomes_positive`、`allocations_positive` | 全部严格为正 |
| `numeraire_residual` | $p_n-1$ |
| `budget_residuals` | $p\cdot c_i-m_i$ |
| `share_residuals` | $p_g c_{ig}-s_{ig}m_i$ |
| `market_residuals` | $z_g=\sum_i c_{ig}-S_g$，包括计价商品 |
| `walras_residual` | $\sum_g p_g z_g$ |

`valid` 要求所有正性检查通过且所有残差精确为零。仅凭 Walras 残差为零无法知道各市场是否分别出清。即使所有市场出清、预算用尽，消费也可能没有达到最优。

## 转移与比较静态

`counterfactual` 接收 `{"good":"y","from":"B","to":"A","amount":"2"}`。转移在交易前发生，数量必须非负且不超过 B 的持有量。转出后 B 仍需持有正数量的某种商品。`comparative_statics` 将 `amount` 从转移对象移出，另传 `amounts` 列表，各点都相对同一个初始经济体，最多 65 个点。

对于两商品、转移计价物的情形，设 $x$ 为另一商品，$\alpha_i=s_{ix}$，以 $x_i,y_i$ 表示初始禀赋。令 $N=\sum_i \alpha_i y_i$，$D=\sum_i(1-\alpha_i)x_i$。由第一行价格方程直接得 $p=N/D$。从 B 向 A 转移 $\tau$ 后 $D$ 保持不变，$N$ 变化 $\tau(\alpha_A-\alpha_B)$。计算内核将此闭式关系与完整求解结果交叉核对，并在 `two_good_identity` 中给出斜率。一般多商品转移仍逐点求解，该字段为 `null`。

`search_counterexample` 只改变受让方与转出方对 x 的支出份额，各人剩余份额用于 y。其他人的偏好和所有初始禀赋固定。给定至多 17 个互不相同的网格值，取笛卡尔积，筛选满足 `when` 的组合，再逐对求解转移前后的均衡。

| 参数 | 可选值 |
| --- | --- |
| `when` | `any`、`recipient_share_higher`、`equal_shares`、`recipient_share_lower` |
| `effect` | `increases`、`nondecreasing`、`unchanged`、`nonincreasing`、`decreases` |

搜索针对正转移。若没有组合满足前提，返回 `empty_search` 错误。若存在多个反例，返回其中绝对价格变化最大的一组完整记录。没有反例时，`no_counterexample_in_grid` 只陈述该次有限搜索的结果。
