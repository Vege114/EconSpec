# 把跨期决策写成可编辑的模型

从 [Ramsey 声明](../examples/dynamic_ramsey.json)开始。家庭选择当期消费和下一期资本，企业租用资本并雇工。模型只给出逐期目标、约束、市场条件和终端遗赠。程序推导储蓄的欧拉方程和企业的一阶条件。

```sh
python3 -m econspec compile examples/dynamic_ramsey.json
python3 -m econspec solve examples/dynamic_ramsey.json
python3 -m econspec export examples/dynamic_ramsey.json > experiment.json
python3 -m econspec replay experiment.json
```

同一接口可以运行[生产率风险与工时](rbc.md)和[财政、知识与投资](fiscal-growth.md)。在网页模型库搜索“跨期”，选择模型后即可运行。MCP 使用 `compile_model`、`solve_equilibrium`、`verify_dynamic` 与 `export_experiment`。

## 先核对一条已知路径

[原 Ramsey 模型](ramsey.md)用专用路径算法求解。[新声明](../examples/dynamic_ramsey.json)把同一组原始条件送到通用求解器。总期限为 12 期，初始资本为 3，劳动固定为 1。两条路径的生产率都从 1 开始。改革路径在第 4 到 7 期升至 1.1，第 0 期就已公布。

| 路径 | 首期消费 | 首期投资 | 终端资本 | 含遗赠的折现效用 |
| --- | ---: | ---: | ---: | ---: |
| [基准](evidence/v2.4/ramsey_base.json) | 1.166556 | 0.275694 | 1.482566 | 2.340904 |
| [已公布的变化](evidence/v2.4/dynamic_ramsey.json) | 1.191032 | 0.251218 | 1.538299 | 2.606496 |

`python3 -m unittest tests.test_dynamic` 逐期比较两种算法的资本、消费、产出、工资、资本租金、投资以及终端遗赠效用。基准路径把 `series.A` 换成 12 个 1。比较程序还会关闭 [RBC](rbc.md) 的冲击、固定工时，用相同期限与遗赠权重还原确定性路径。

## 如何写一份声明

入口为 `"kind": "dynamic.system"`，沿用[自定义系统](system.md)中的标识符、表达式和参数域。可用分数字符串保存精确概率。示例中的价格都用当期最终品计价。

| 字段 | 经济含义 |
| --- | --- |
| `periods` | 决策期数 $T$。日期从 0 到 $T-1$ |
| `parameters` | 固定参数，逐个写 `value`、`domain` 和可选 `source` |
| `series` | 第 0 期已知的外生时间序列，每项长度为 $T$ |
| `process` | 可选的一阶马尔可夫过程，含已观察的初态编号、各状态的外生值和逐行合计恰为 1 的转移矩阵 |
| `states` | 预定状态。每个状态须有 `initial`、`domain` 和下期值求解初猜 `guess`。状态 `k` 自动生成 `next_k`，每个子节点继承同一数值 |
| `variables` | 当期流量、控制与价格，含 `id`、`domain` 和初猜 `initial`。变量域支持 `positive`、`real` |
| `agents` | 主体的当期目标、控制变量、私人等式与不等式。`discount` 指定取值在 $(0,1]$ 的参数名，缺省为 1。`terminal` 是终端状态和参数的函数，缺省为 0 |
| `equations` | 公共恒等式、出清、税收、转移或状态转移。每个不由主体优化的流量或下期状态需要一条闭合方程。带 `check_only` 的方程仅用于回代，违反它仍会拒绝候选 |

每项决策由一个主体控制。价格接受者把非本人控制的当期量视作给定。若一种转移机制直接约束私人选择，应写进该主体的 `constraints`，否则相应影子价格不会进入它的一阶条件。终端目标只能依赖状态和参数。非负选择宜声明为实数并写明不等式，以允许边界取等。正域会排除零点。

## 时序、方程和凭证

先观察本期冲击和继承的状态，再选择消费、工时和下期状态。可达历史分别编号，零概率分支不展开。未实现的冲击不能改变本期已作出的决策。设主体的当期拉格朗日函数为 $L=u+\sum_j\mu_j g_j$，不等式统一写成 $g_j\geq0$。对流量生成驻点条件。对控制的下一期状态 $x'$ 生成

$$
L_{x'}(h)+\beta\sum_{h'\mid h}p(h'\mid h)L_x(h')=0.
$$

在末期，用 $\beta V_T'(x')$ 替代右侧的续期贡献。每条不等式同时生成 $0\leq\mu_j\perp g_j\geq0$。例如把 `{"id":"hour_limit","expression":"hours <= 0.40"}` 追加到 RBC 的家庭约束后，15 个历史中有 11 个触及上限。可在 `checks.binding` 查看节点、约束和乘子。恰好取等时，影子价格仍可能为零。

检查 `compiled.histories` 中的父子关系与条件概率，按 `compiled.equations` 的 `node`、`field`、`source`、`inputs` 和 `timing` 回到目标、约束、转移概率、折现与遗赠设定。初值与终端收益分别列在 `states` 和 `terminal_payoffs`。求解器使用带回溯的半光滑牛顿法，按历史组织稀疏雅可比矩阵，互补条件使用最小值等于零的等价形式。

`verify_dynamic` 只读原始目标、等式与候选，重新做前向自动微分。它逐节点核对条件期望、互补、继承、市场及期初期望效用。继承要求两个保存值相同，其余归一化残差的阈值为 $10^{-8}$。`candidate` 代表通过检查的一阶候选，未证明全局最优性、存在性或唯一性。`rejected` 保留未通过回代的点，`not_converged` 记录停止原因。求解失败不能证明不存在解。

范围限于有限期、离散风险与当前状态可观测的环境。最多 5 个外生状态、127 个可达历史、1,100 个未知数及 50,000 个展开后的表达式节点。历史树随期限增加很快。无限期个体风险使用另一个[稳态分布求解器](aiyagari.md)。
