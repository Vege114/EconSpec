# 两国算力贸易与跨境数据许可

允许企业读取更多境外数据，会不会同时改善两国居民的生活？在[两国算例](../examples/compute_trade.json)中，双方扩大数据许可后，两国的人均消费都增加。南方居民承担的数据出境成本更高，净福利反而下降。

`trade.compute_data` 是 EconSpec 自拟的一期竞争均衡模型。算例采用教学参数。工资、投入、服务价格、贸易与收入由模型共同决定。许可费率、产权份额、进口税率和数据准入上限由使用者指定。解读数值时应保留这些假设。

## 运行与比较

在项目根目录运行以下命令。最后两步将模型、结构方程、四组结果与核验记录放入同一份 JSON 文件，再从输入重新计算。

```sh
python3 -m econspec validate examples/compute_trade.json
python3 -m econspec compile examples/compute_trade.json
python3 -m econspec solve examples/compute_trade.json
python3 -m econspec export examples/compute_trade.json > trade-record.json
python3 -m econspec replay trade-record.json
```

结果中每个情景都可按 `countries.North` 和 `countries.South` 查阅。四列结果使用同一计价单位，南方工资为 1。

| 结果 | 改变的条件 | 北方人均消费 | 北方福利 | 南方人均消费 | 南方福利 |
| --- | --- | ---: | ---: | ---: | ---: |
| `candidate` | 输入情景 | 1.7632 | 0.5435 | 0.9570 | −0.0593 |
| `open` | 双方跨境读取上限升至 1 | 1.8764 | 0.6057 | 1.0555 | −0.0960 |
| `restricted` | 双方跨境读取上限降至 0 | 1.5342 | 0.4280 | 0.8791 | −0.1288 |
| `duty_free` | 双方算力进口关税降至 0 | 1.7550 | 0.5388 | 0.9667 | −0.0492 |

`open` 保留许可费和关税。`restricted` 仍允许交易算力。`duty_free` 保留跨境运送损耗。每个对照都重新求解工资和全部市场。

`comparison.vs_open.South.delta_W` 等于输入情景中南方福利减去开放情景中南方福利，约为 **+0.03670**。放开上限使北方读取南方数据的比例从 32% 增至 100%，南方的隐私损失从 0.01536 增至 0.15。这个增量大于南方人均消费对数的增量。把南方的 `outbound_privacy` 改为 0，再次运行即可观察到福利排序改变。价格和投入保持不变，因为本模型中的隐私损失由家庭承担，企业决策不计入这项外部成本。

同理，`vs_restricted` 和 `vs_duty_free` 分别报告输入情景减去禁止读取、免税情景的差值。`welfare_gain` 为 `true` 表示输入情景福利更高，`false` 表示更低，`null` 表示差值落在 `sign_tolerance` 以内。不同情景的金额以同一国的一单位劳动计价。比较生活水平时，选择 `per_capita` 和 `W`。

## 输入和方向

`countries` 填两个不同 `id` 的国家，`numeraire` 填其中一国的 `id`，其工资固定为 1。模型和国家都可附加 `source` 标注参数假设或出处。以下字段均需要填写，支持十进制数与 `"1/3"` 一类分数字符串。以 $i$ 表示本国，以 $j$ 表示伙伴国。

| 本国字段 | 记号与范围 | 含义 |
| --- | --- | --- |
| `labor` | $L_i>0$ | 家庭供给的劳动量，也用作人口 |
| `compute_productivity` | $A_i>0$ | 一单位劳动生产的算力 |
| `service_productivity` | $z_i>0$ | 服务业基础效率 |
| `compute_share` | $0<\beta_i<1$ | 服务商扣除许可费后用于算力的份额 |
| `home_weight` | $0<\omega_i<1$ | 算力组合中本国品种的权重 |
| `substitution` | $\sigma_i\ge 1$ | 国内与进口算力的替代弹性 |
| `iceberg` | $\tau_i\ge 1$ | 本国收到 1 单位进口算力，伙伴需要发出的数量 |
| `tariff` | $t_i\ge 0$ | 本国按进口算力税前货值征收的税率 |
| `data` | $D_i>0$ | 本国可重复使用的数据存量 |
| `data_elasticity` | $0\le\delta_i\le1$ | 本国服务效率对可用数据的弹性 |
| `inbound_access` | $0\le\bar x_i\le1$ | 本国企业获准读取伙伴数据的最高比例 |
| `royalty` | $0\le\rho_i<1$ | 伙伴读取全部本国数据时，按伙伴服务销售额计提的费率 |
| `origin_ownership` | $0\le\theta_i\le1$ | 本国数据许可费中，归本国居民的份额 |
| `outbound_privacy` | $\phi_i\ge0$ | 本国居民承担本国数据出境损失的系数 |

例如，研究北方企业读取南方数据时，准入上限填在北方，许可费率、产权份额和隐私系数填在南方。北方企业支付的许可费中有 $\theta_{\rm South}$ 汇往南方，其余部分归持有相应权利的北方家庭。

## 企业怎样决定实际读取量

本国服务商可以读取比例 $x_i\in[0,\bar x_i]$ 的伙伴数据。实际读取量 `data_read` 为 $x_iD_j$，可用数据 `data_available` 为 $D_i+x_iD_j$。同一份数据可以被两国同时使用，伙伴国仍保有完整的 $D_j$。各企业访问相同的授权数据集合，计算出境风险时按该集合的实际覆盖量计一次。

服务商按销售额的 $R_i=\rho_j x_i$ 缴纳许可费，生产效率为 $Z_i=z_i(D_i+x_iD_j)^{\delta_i}$。给定工资和算力价格，服务商最大化扣费后的生产效率，等价于最大化

$$
V_i(x)=\log(1-\rho_j x)+\delta_i\log(D_i+xD_j).
$$

导数为 $V_i'(x)=\delta_iD_j/(D_i+xD_j)-\rho_j/(1-\rho_j x)$。当 $\rho_j>0$ 时，将下式截取到允许区间即可得到最优比例。

$$
x_i^*=\frac{\delta_iD_j-\rho_jD_i}{(1+\delta_i)\rho_jD_j}.
$$

若免费且数据有价值，企业用满许可。若收费和弹性均为零，所有比例都同样有效，模型约定选择 0。`license_branch` 分别记录禁止读取 `closed`、允许但不用 `unused`、选择内点 `interior` 和用满许可 `capped`。上界恰好使导数为零时仍记为用满许可。

`access_shadow` 在上限取等号时报告 $\max(0,V_i'(\bar x_i))$，其余情形为 0。它衡量增加一单位许可比例的局部净效率对数收益。取值 1 的上限表示全部数据均可访问，此时正导数只描述模型在边界的斜率。一般均衡中的福利变化需要重新求解后比较。

## 生产、进口和交付

劳动可以在本国的服务业和算力业之间流动。家庭提供固定劳动，只消费本地服务。算力按生产国区分品种。设 $X_i$ 为本地使用的国产算力，$M_i$ 为到达本地的进口算力，$w_i$ 为工资。本地产地价格 $b_i=w_i/A_i$，进口到岸含税价 $p_i^m=(1+t_i)\tau_i b_j$。本国生产量与劳动约束为

$$
Q_i=X_i+\tau_j M_j=A_i\ell_i^K,\qquad \ell_i+\ell_i^K=L_i.
$$

`exported_compute` 按发出量 $\tau_j M_j$ 计，`imported_compute` 按收到量 $M_i$ 计，`shipping_loss` 记录本国发货途中损失的 $(\tau_j-1)M_j$。损失已包含在生产成本和进口货值中。

令 $r=(\sigma_i-1)/\sigma_i$。当 $\sigma_i>1$，服务商使用的复合算力 $K_i$ 和单位价格指数 $P_i$ 为

$$
K_i=\left[\omega_i(X_i/\omega_i)^r+(1-\omega_i)(M_i/(1-\omega_i))^r\right]^{1/r},
$$

$$
P_i=\left[\omega_i b_i^{1-\sigma_i}+(1-\omega_i)(p_i^m)^{1-\sigma_i}\right]^{1/(1-\sigma_i)}.
$$

当 $\sigma_i=1$，直接使用几何平均的极限式

$$
K_i=(X_i/\omega_i)^{\omega_i}(M_i/(1-\omega_i))^{1-\omega_i},
\quad P_i=b_i^{\omega_i}(p_i^m)^{1-\omega_i}.
$$

进口在算力含税支出中的份额为
$s_i=(1-\omega_i)(p_i^m)^{1-\sigma_i}/[\omega_i b_i^{1-\sigma_i}+(1-\omega_i)(p_i^m)^{1-\sigma_i}]$。
当 $\sigma_i=1$，份额为 $1-\omega_i$。

服务业产出和竞争性零利润价格为

$$
Y_i=Z_i\left(\frac{\ell_i}{1-\beta_i}\right)^{1-\beta_i}
\left(\frac{K_i}{\beta_i}\right)^{\beta_i},
\qquad p_i=\frac{w_i^{1-\beta_i}P_i^{\beta_i}}{(1-R_i)Z_i}.
$$

居民总收入 $E_i=p_iY_i$。企业扣除许可费后，按 $1-\beta_i$ 和 $\beta_i$ 分配工资支出和算力支出。算力账单满足 $P_iK_i=b_iX_i+p_i^mM_i$。

## 每笔钱归谁

本国的税前进口货值为 $I_i=\tau_i b_j M_i$，含税账单为 $(1+t_i)I_i$。政府把关税收入 $T_i=t_iI_i$ 全数定额返还给本国家庭。生产企业竞争，利润为零。家庭收入与对外收支分别满足

$$
E_i=w_iL_i+T_i+(1-\theta_j)R_iE_i+\theta_iR_jE_j,
$$

$$
I_i+\theta_jR_iE_i=I_j+\theta_iR_jE_j.
$$

第一式中最后两项对应 `royalty_retained` 和 `royalty_inflow`。第二式中关税属于本国转移，进入跨境收支的许可费按持权人居住地计算。若 $\theta_j=0$，本国支付的许可费全部留在本国。若 $\theta_j=1$，本国支付的许可费全部汇往伙伴国。两种制度下服务商都面对相同的总费率，读取比例相同，均衡工资和收入仍可能改变。

在算例中，北方算力进口货值约 0.30419，出口货值约 0.19628。差额约 0.10791，由许可费流入 0.19101 减流出 0.08310 补足。若只核对算力进出口，会误把这笔资金流当成未平衡的贸易赤字。

家庭消费 $C_i=E_i/p_i=Y_i$。人均福利为
$W_i=\log(C_i/L_i)-\phi_i(x_jD_i)^2/2$。
隐私成本以效用计量。许可费和政府转移已经计入家庭收入。

## 工资比的求解与核验

给定试算工资比，两国都能算出 $s_i$。定义进口货值、对外许可费和本地投入占销售额的份额

$$
m_i=\frac{\beta_i(1-R_i)s_i}{1+t_i},\qquad
h_i=\theta_jR_i,\qquad
g_i=(1-R_i)(1-\beta_i s_i).
$$

对外平衡给出共同支付额 $B=(m_i+h_i)E_i=(m_j+h_j)E_j$。本国劳动报酬等于本地投入加出口货值，即 $w_iL_i=g_iE_i+m_jE_j$。令 $a_i=m_i/(m_i+h_i)$，$b_i^*=g_i/(m_i+h_i)$，可得 $w_iL_i=(b_i^*+a_j)B$。两式相除，以 $u=\log(w_0/w_1)$ 为唯一未知量，求

$$
u+\log(L_0/L_1)+\log(a_0+b_1^*)-\log(a_1+b_0^*)=0.
$$

提高 $u$ 时，第 0 国的进口份额不减，第 1 国的进口份额不增。于是 $a_0,b_1^*$ 不减，$a_1,b_0^*$ 不增。左侧连续，每提高一单位 $u$ 至少上升一单位，故有唯一零点。即使许可费或归属于来源国的收入为零，正的进口货值仍使分母为正。程序在对数空间二分求根，再按指定工资归一化，恢复两国支出、实物量与收入分配。

`compile` 输出的 `equations` 按国家展开，`source` 优先显示该国的标注，其次是整个算例来源或字段路径。`used_for_closure` 区分求解需要的方程和额外核验条件。结构秩只描述变量与方程的匹配关系。工资解的唯一性依赖上面的单调性和无差异时的读取约定。

`checks` 和 `reference_checks` 按原始最优条件及市场核算逐项检查。核验器用实物投入重建 CES 组合，核对边际替代率、许可选择的一侧导数、两国劳动市场、税费分配、家庭预算、对外平衡与福利，不调用工资求根器。可通过 MCP 或 Python 的 `verify_trade` 检查外部给出的候选解。

```python
import json
from pathlib import Path
from econspec import call_tool

model = json.loads(Path("examples/compute_trade.json").read_text(encoding="utf-8"))
result = call_tool("solve_equilibrium", {"model": model})
candidate = result["candidate"]
audit = call_tool("verify_trade", {"model": model, "candidate": candidate})
print(audit["valid"], audit["residual"])
print(result["comparison"]["vs_open"]["South"])
```

两种算力非常接近完全替代时，微小的价格偏差可能对应很大的采购量变化。核验器还会分别用报价和工资、生产率、税率及损耗推导的到岸成本检查采购比例，结果见 `sourcing_ratio` 和 `sourcing_cost`。

数值核验容差为 $10^{-9}$。金额与数量采用相对误差，零和微小正值分开处理。福利接近零时允许绝对误差。求解使用双精度浮点，许可端点按规范化参数的十进制表示判断。若贸易量等正值无法可靠表示，程序报告 `numeric_range`。选择相近的计量尺度可减少此类问题。

模型限定为两国、有限的进口成本、正的国内外品种权重、替代弹性至少为 1。完全禁止数据读取、免费许可、单方持有全部权利都能直接表示。完全禁止算力交易、国际借贷、跨境劳动迁移、内生许可定价和跨期数据积累超出当前范围。可在[测试](../tests/test_trade.py)查看对称闭式解、两国预算的独立求解与候选篡改检查。
