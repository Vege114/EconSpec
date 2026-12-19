# 《数据与算力经济》复算笔记

谢丹夏、魏文石、李尧，《数据与算力经济：一个数字经济的一般均衡理论》，《管理世界》2026 年第 3 期，DOI `10.19744/j.cnki.11-1235/f.2026.0033`。本文按所给 PDF 的正文和网络附录独立编程。原文表格与图形读数只用于比对。涉及从原图反推参数的场合，下文逐项说明。

**基准经济的主要结论复现了。** 按表 1，市场把更多劳动转去生产算力，却把较少算力用于创新。市场投入创新的算力为 0.8756，社会最优为 1.1878。两者的创新算力占比相差 17.98 个百分点。模型也能给出数据共享过量的情形，见[图 5 的实验](#共享不足与共享过量)。

## 最快的复算办法

在仓库根目录使用 Python 3.11 或更新版本。只做数值复现不需要网络、第三方库或原 PDF。

```sh
python3 -m econspec validate examples/data_compute.json
python3 -m econspec compile examples/data_compute.json
python3 -m econspec solve examples/data_compute.json
python3 -m econspec reproduce
python3 -m econspec serve
```

打开[本机实验页](http://127.0.0.1:8765/data-compute)，在**模型结果**里调参。**表格核对**查看计算值与刊载值的差，**比较静态**查看 8 幅数值图、切换假设或导出曲线。图 2 至图 7 可将某个取值带回模型，其他参数恢复为该图设定。**核验方法**页的回代残差随当前结果变化，高精度和 Lean 检查始终针对论文基准。网页导出的实验记录可交给 `python3 -m econspec replay 文件名.json`。

离线阅读、归档或另行计算时，执行以下命令。已有同名文件且被手动编辑过时，请换一个输出目录。

```sh
python3 -m econspec reproduce --output output/replication
python3 -m econspec replay output/replication/baseline.json
```

已配置 Lean 4.24.0 的环境可改用下列命令，结果标记为 `checked`。再次生成时若省略 `--check`，新报告会准确标记为 `unchecked`。PDF 也可直接从离线网页打印，使用 A4、100% 缩放、背景图形，关闭浏览器自带的页眉页脚。

```sh
.venv/bin/python -m econspec reproduce --check --output output/replication
# 可选，需该 Python 环境安装 Playwright、Chromium，且系统有中文字体
python3 tools/print_paper.py
```

| 输出 | 内容 |
|---|---|
| `index.html` | 单文件离线报告，包含曲线、对照点、全部表格和打印版。任意改参重算需本机服务 |
| `baseline.json` | 表 1 的输入及两种制度的完整解，可用 `replay` 重新计算 |
| `tables.csv` | 逐格原值、计算值、计算减原文、是否在舍入范围内 |
| `curves.csv` | 各图的横轴、制度、方程选择、配置与福利。福利分析读 `W`，`W_plotted` 指图上画出的值 |
| `figure_checks.csv` | 原图读数、读图公差、评估字段、误差和结果。图 9、10 的同一点在四种口径下各评估一次 |
| `summary.json`、`results.json` | 数值摘要及含情形、价格、逐方程残差、原图检查与证明状态的完整结果 |
| `DataCompute.lean`、`econspec-files.json` | 可独立检查的证明源码及八个文件的 SHA-256 清单 |

## 方程如何进入 EconSpec

[模型输入](../examples/data_compute.json)的 `kind` 是 `data_compute.xie_wei_li_2026`。`parameters` 可只列出想改变的参数。`compile` 展示归一化、未知数、权重和零残差方程。两种制度共享同一套技术和福利定义。

| 变量 | 表 1 | 含义和约束 |
|---|---:|---|
| `eta1`、`eta2` | 0.65、0.65 | 生产、创新的数据产出弹性，均在 $(0,1)$ |
| `chi_s`、`chi_c` | 0.2、0.2 | 一单位存储、算力所需劳动，均为正 |
| `gamma` | 2.5 | 中间品种间替代弹性，大于 1 |
| `N` | 1 | 原有知识或产品线数，为正 |
| `theta` | 0.85 | 创新中的知识外溢指数，在 $[0,1]$ |
| `phi` | 0.1 | 二次隐私成本系数，非负 |

附录（一）给出 $x=\beta/(\alpha+\beta)=0.46$。按所列归一化公式，$\eta=x/[(1-x)^2+x]\approx0.612028$，与附录的 0.6494 有差异。**基准计算以明确列出的表 1 为准**，两种数据弹性都取 0.65。

总劳动和最终消费品价格各归一化为 1。记存储劳动份额 $s=L_s$，创新算力占比 $\kappa=\kappa_{c2}$。数据非竞争，两个部门都使用 $d$。算力竞争，生产和创新的用量加总为 $K_c$。

$$
d=\frac{s}{\chi_s},\quad K_c=\frac{1-s}{\chi_c},\quad
K_1=(1-\kappa)K_c,\quad K_2=\kappa K_c,\quad
\Delta N=N^\theta d^{\eta_2}K_2^{1-\eta_2}.
$$

记 $M=N+\Delta N$、$r=\Delta N/M$ 和 $\Gamma=1/(\gamma-1)+\eta_1$。由每种中间品产出 $y=d^{\eta_1}(K_1/M)^{1-\eta_1}$ 和 CES 聚合 $c=M^{\gamma/(\gamma-1)}y$ 得

$$
\ln c=\Gamma\ln M+\eta_1\ln d+(1-\eta_1)\ln K_1,\qquad
W=\ln c-\phi d^2/2.
$$

`privacy` 已带负号，因此 `W = log_c + privacy`。令社会最优时 $(a,b)=(\Gamma,1)$、市场均衡时 $(a,b)=(1/\gamma,1-1/\gamma)$。式（15）至（18）可以合并为

$$
\frac{ar\eta_2+b\eta_1}{s}
=\frac{\phi s}{\chi_s^2}+
\frac{ar(1-\eta_2)+b(1-\eta_1)}{1-s},
\qquad
\frac{ar(1-\eta_2)}{\kappa}
=\frac{b(1-\eta_1)}{1-\kappa}.
$$

[主求解器](../econspec/data_compute.py)给定 $r$ 后直接求 $\kappa$，再求唯一的 $s$。将创新方程里的 $r^{1-\eta_2}$ 约去，在 $t=\ln(\Delta N/N)$ 上括住正根并二分，避免把零进入误当内点解。极端参数超出可靠浮点范围或回代不合格时，程序明确报错。

可以用劳动坐标 $s,j=\chi_c K_2$ 再推一次。生产算力占用的劳动为 $u=1-s-j$。上面两式等价于以下函数在劳动单纯形内的驻点条件。

$$
F(s,j)=a\ln(N+\Delta N)+b[\eta_1\ln(s/\chi_s)+(1-\eta_1)\ln(u/\chi_c)]
-\phi(s/\chi_s)^2/2.
$$

创新技术对 $(s,j)$ 是一次齐次的凹函数，对其加 $N$ 后取对数保持凹性。两个具有正系数的对数项分别作用于 $s$ 和 $u$，合起来严格凹。$s$ 或 $u$ 趋向零时目标趋向负无穷，$j$ 从零开始的边际创新收益无界。因此给定此处的参数域，约化方程有唯一内点解。市场情形的 $F$ 仅用于解方程，评价市场仍使用相同的 $W$。

## 独立核验

[第二套算法](../econspec/decimal_audit.py)从三项劳动各占 1/3 出发，以 60 位十进制精度对 $(s,j)$ 做阻尼牛顿迭代，再从单个品种恢复 CES 消费。它不调用主求解器。基准的两种制度各迭代 8 次，14 个指标与主求解器的最大绝对差小于 $5.1\times10^{-16}$。

[核验器](../econspec/data_compute.py)不调用求根，直接检查候选配置、CES 产出、福利与边际条件。市场另外检查家庭预算、定价、进入与中介的零利润等。令 $b=1-1/\gamma$，市场价格与利润按以下关系恢复。

$$
p_v=M^{1/(\gamma-1)},\quad \pi=\frac{c}{\gamma M},\quad
p_{D1}=\frac{b\eta_1 c}{Md},\quad
p_{D2}=\frac{\pi\eta_2\Delta N}{d},\quad
p_{K_c}=\frac{b(1-\eta_1)c}{K_1}=w\chi_c,\quad p_d=c\phi d.
$$

消费者仅持有原来的 $N$ 条产品线。新产品利润支付创新投入。预算要求 $c=w+N\pi+p_d d$。一般等式残差用左右差除以两侧绝对值的较大者。两侧都为零时残差记零。对数消费与福利等式允许正负项抵消，分母下限为 1。各项容差为 $10^{-9}$。基准的 13 项社会最优检查与 24 项市场检查，最大绝对残差分别约为 $1.79\times10^{-16}$ 和 $5.69\times10^{-16}$。

```python
from econspec import call_tool

args = call_tool("data_compute_example", {})
solution = call_tool("solve_equilibrium", args)
check = {**args, "regime": "market", "candidate": solution["market"]}
assert call_tool("verify_data_compute", check)["valid"]
check["candidate"] = {**solution["market"], "w": 1.02 * solution["market"]["w"]}
assert not call_tool("verify_data_compute", check)["valid"]
```

[Lean 证明](paper-lean.md)另行检查四项命题。零隐私成本下的排序见[共享不足与共享过量](#共享不足与共享过量)。给定 $\eta_1>0$，$\Gamma$ 必然超过 $1/(\gamma-1)$。在允许每个印刷值误差为闭区间 $[-0.00005,0.00005]$ 的情况下，表 2 的社会最优列和表 3 的混合列各有一组数据不能同时满足必要条件。这些证明不判断差异产生的原因，也未形式化整个实数模型或浮点实现。

## 表 2 与福利分解

| 指标 | 原文最优 | 重算最优 | 原文市场 | 重算市场 |
| --- | ---: | ---: | ---: | ---: |
| 数据量 $d$ | 2.4336 | 2.433551 | 1.9065 | 1.906452 |
| 总算力 $K_c$ | **2.5663** | **2.566449** | 3.0935 | 3.093548 |
| 创新份额 $\kappa$ | 0.4628 | 0.462825 | 0.2830 | 0.283038 |
| 新增知识 $\Delta N$ | 1.8933 | 1.893297 | 1.4520 | 1.451953 |
| 消费福利 $\ln c$ | 2.0893 | 2.089283 | 1.8791 | 1.879112 |
| 隐私项 $-\phi d^2/2$ | −0.2961 | −0.296109 | −0.1817 | −0.181728 |
| 总福利 $W$ | 1.7932 | 1.793174 | 1.6974 | 1.697384 |

表中 13/14 项落在印刷值上下 0.00005 以内。社会最优总算力四舍五入得 2.5664，较刊载值多一个末位单位。程序始终在未经四舍五入的解上核对。

**补充反事实**　消费对数的增益约为 0.21017，隐私损失增加约 0.11438，净福利差为 0.09579。保持市场隐私损失不变，达到最优福利所需的消费增幅为 $\exp(W^*-W^{**})-1\approx10.05\%$。

再问一个可单独检验的问题。如果只重新分配现有的算力，可以弥补多少差距？固定市场的 $d,K_c$，单独按式（16）优化创新份额，得到 $\kappa=0.453955$、$W=1.735286$。这一步提高福利 0.037902，约占差距的 **39.6%**。再放开存储劳动份额，福利提高 0.057888。分解依赖调整顺序，结果保存在 `fixed_market_data`，没有将其作为论文刊载结果。

## 共享不足与共享过量

当 $\phi=0$ 时，给定两组内点条件与共同的创新技术，市场创新算力占比更低。市场与最优数据量之差和 $\eta_1-\eta_2$ 同号，见 [Lean 证明](paper-lean.md)。这条结论对正成本没有直接保证。可以将 $\eta_1$ 设为 0.70，其余先取表 1，切换**零隐私成本**与**低隐私成本**。数据量之差会从约 $+0.0452$ 变为 $-0.0740$。

[图 5](http://127.0.0.1:8765/data-compute#figures-5)将 $\phi$ 降为 0.01，一次只改一个弹性。以市场数据量减社会最优数据量为零点，额外用二分法定位交点。

| 改变参数 | 固定参数 | 交点 | 交点数据量 | 随横轴上升 |
|---|---|---:|---:|---|
| 生产弹性 $\eta_1$ | $\eta_2=0.65$ | 0.775226 | 3.472142 | 共享不足变为过量 |
| 创新弹性 $\eta_2$ | $\eta_1=0.65$ | 0.519643 | 2.855350 | 共享过量变为不足 |

```sh
python3 -m econspec call scan_data_compute examples/scan_low_privacy.json
```

例如 $\eta_1=0.65$ 时市场少共享约 0.1148，$\eta_1=0.90$ 时多共享约 0.1585。创新弹性固定时，更看重当前生产的数据投入会改变两种制度对增加存储的相对回报。交点针对这两条参数路径，不能外推到其他成本设定。

## 如何核对数值图

[表格转录](../econspec/paper_tables.json)含原 PDF 的 SHA-256。图 1 和图 8 属于机制示意。其余 8 幅数值图共有 38 个面板，[178 个图线读数](../econspec/figure_refs.json)独立取自 PDF 的嵌入图像。[读图方法](figure_refs.md)给出取样位置、原图像素、读图公差和可重复提取的命令。公差由三个纵向像素与一个横向像素引起的纵向误差相加，只衡量读图精度。

| 图 | 横轴，步长 | 表 1 成本下的抽样吻合 | 条件与口径 |
|---|---|---:|---|
| 2 | $N$ 由 0.1 至 5，0.1 | 16/16 | 原有知识 |
| 3 | $\eta_1$ 由 0.05 至 0.95，0.01 | 24/24 | 生产部门 |
| 4 | $\eta_2$ 由 0.20 至 0.90，0.01 | 24/24 | 创新部门 |
| 5 | 分别沿用图 3、4 的网格 | 12/12 | $\phi=0.01$ |
| 6 | $\gamma$ 由 2 至 6，0.1 | 16/16 | 品种替代弹性 |
| 7 | $\phi$ 由 0.01 至 1，0.01 | 16/16 | 隐私成本 |
| 9 | $\beta_1$ 由 0.2 至 0.8，0.01 | 1/34 | 补设 $\beta_2=0.5$ |
| 10 | $q_c$ 由 1.1 至 4，0.1 | 0/36 | 补设 $A=2$ |

图 2 至图 7 的 108 个抽样点均在读图公差内。图 9 和图 10 的缺失参数由图中数量关系推断。两图还暗示单位成本接近 0.5，与表 1 的 0.2 不同。网页可切换以下四种口径，CSV 的 `mode` 字段采用相同名称。

| `mode` | 成本 | 图 9 | 图 10 | 解释 |
|---|---:|---:|---:|---|
| `printed` | 0.2 | 1/34 | 0/36 | 按刊载命题，仍需补设上表列出的缺失参数 |
| `inferred` | 0.5 | 14/34 | 15/36 | 只改两项单位劳动成本 |
| `foc` | 0.5 | 28/34 | 15/36 | 从工资或算力边际收益条件重推 |
| `figure` | 0.5 | 34/34 | 33/36 | 进一步尝试不同的福利计算或括号位置，诊断差异 |

图 9 的 `figure` 只在事后福利计算中改用另一指数，原始 `W` 和 `W_chart` 均保留。图 10 的 `figure` 调整闭源（A.31）的括号读法，并保留（A.30）的原式。开源福利仍比三个读数高约 0.02。条件重建使用了图形信息，不构成对原方程或原计算程序的独立验证。

还可独立检查图 2 至图 7 的**全部计算网格**。以下测试用另一套 60 位十进制算法复算 515 个参数取值、两种制度的七项指标，共 7,210 次比较。此处检验的是两个求解器之间的一致性。对照论文图像的独立读数仍为 108 个。本次运行两种算法间的最大绝对差小于 $2.04\times 10^{-15}$。

```sh
python3 -m unittest tests.test_replication.ReplicationTests.test_every_baseline_curve_point_with_decimal_newton
```

## 九项拓展

`call_tool("solve_extension", {"scenario": ...})` 使用和命令行相同的结构。`scenario` 包含下表的 `kind` 与 `settings`，除 `growth` 外还需给出 `model`。参数全部显式传入。可直接修改[图 9 的示例](../examples/digital.json)并运行 `python3 -m econspec call solve_extension examples/digital.json`。`regime` 在算力隐私与数字化模型中取 `"planner"` 或 `"market"`。

| 正文第四节 | `kind` | `settings` 示例 | 可核对的内容 |
|---|---|---|---|
| [一、数据转售](resale.md) | `resale` | `{}` | 表 3 的四列与价格激励检验 |
| [二、数据合成](synthesis.md) | `synthesis` | `{"beta":0.5,"zeta1":0.5,"zeta2":0.5}` | 表 A1、三种约束情形与合成算力价格 |
| [三、动态积累](growth.md) | `growth` | `{"n":0.02,"rho":0.04,"delta":0.05,"eta":0.6,"beta":0.5,"alpha":0.03}` | 平衡增长路径与储蓄率边界，未求转型路径 |
| [四、算力与隐私](externalities.md) | `privacy` | `{"regime":"planner","exponent":1}` | 对指定函数找内点驻点 |
| [五、未明确产权](externalities.md) | `uncontrolled` | `{"D_hat":1,"eta1_hat":0.3,"eta2_hat":0.3,"phi_hat":0.1}` | 随外生免费数据量改变的市场解 |
| [六、生产数字化](digital.md) | `digital` | `{"regime":"market","intensity":0.4,"beta2":0.5,"literal":false}` | 图 9，`literal` 切换生产劳动条件 |
| [七、算法创新](knowledge.md) | `knowledge` | `{"A":1,"omega":0.5,"variant":"foc"}` | `printed` 依刊载方程，`foc` 从目标函数重推 |
| [八、算法开源](algorithm.md) | `algorithm` | `{"regime":"closed","efficiency":2,"A":2,"variant":"printed"}` | 图 10，`open` 或 `closed`，`variant` 还可取 `foc`、`figure` |
| [九、能源约束](energy.md) | `energy` | `{"E":2.5,"epsilon":1,"variant":"all"}` | `printed` 用原刊出清口径，`all` 计入所有产品线 |

**表 3 的差异可以直接检验。** 按表 1 有 20/28 项吻合。仅供生产列的消费对数存在一处末位偏差，混合转售列的 7 项均有差异。由附录（二）消去转售份额，有 $60\kappa+61\kappa\Delta N=40\Delta N$。原表的 $\kappa=0.3932,\Delta N=1.1114$ 即使允许四位小数的舍入也不能同时满足此式。混合分支重算福利为 1.1871，原表为 1.4052。仅供生产、仅供创新的角点还需交易条件支持，不能只凭方程解认定为均衡。

**表 A1 的结果依赖口径。** 采用附录给出的弹性补足水平函数后，沿用表 1 成本时 0/16 项吻合。按文中数量关系反推两种成本为 0.5 时为 12/16。两列的算力上限都应取等号，故 $K_c=2D_f$。刊载的两个总算力值都不满足此关系。另有价格上限必须独立检查。

其余五项理论拓展没有对应的刊载数值。报告另列 18 组**自设算例**，参数和结果存放在 `results.json` 中的 `illustrations`。可将其中任一条的 `scenario` 原样传回 `solve_extension`。更多客户端用法见 [MCP 接入说明](mcp.md)。
