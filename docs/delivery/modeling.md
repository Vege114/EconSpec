# 从经济条件选择模型

给定价格的厂商与能影响售价的厂商可能面对同一条逆需求曲线，最优产量却不同。
例如用 `economy.system` 描述产量为 $x$ 的厂商，先确定它在选择 $x$ 时会考虑哪些变化。

- **价格接受者**的私有目标可写成 `(p-cost)*x`。行情由公共方程确定。编译器对 $x$ 求导时把 $p$ 固定。
- **策略性厂商**若知道售价随总产量下降，可以把 `(a-b*(x+y)-cost)*x` 写进目标。此时固定的是对手的 $y$，自己的增产会影响全部销量的价格。

同一规则也适用于税费。个人无法影响的返还可放在公共方程里。若本人预见多生产会多纳税，私有预算必须反映税额随产量的变化。把税额当成外部给定量，事后再用公共方程算税，可能得到收支相抵但边际条件错误的结果。

## 查一个例子

安装包提供[离线示例](../../econspec/delivery_guide.py)。用 Python 打印目录或指定页，每页的代码都可以单独运行。以下命令只打印文本。

```sh
python3 -c 'from econspec.delivery_guide import manual; print(manual()["modeling/index.md"])'
python3 -c 'from econspec.delivery_guide import manual; print(manual("C")["modeling/market.md"])'
```

| 页面 | 哪一步最值得核对 |
| --- | --- |
| `modeling/market.md` | 竞争运输中，运力有余且有交易时，单位套利收益应为零。运力用尽时再核对容量租 |
| `modeling/bonds.md` | 债券今天按市价购入，明天按面值偿付。核对净供给、两期消费与无约束户的边际替代率 |
| `modeling/network.md` | 固定投入配方下，按行业列单位成本，按商品列最终与中间用途，用劳动出清作冗余核验 |
| `modeling/game.md` | 两家厂商分别固定对手产量，检查最优回应和零产量边界 |
| `modeling/investment.md` | 栽种投入影响下期应税收入，核对税后边际回报和两期实物资源 |
| `modeling/budget.md` | 休闲的机会成本按每小时可得工资算，保留效用函数对数内的常数 |
| `modeling/contracts.md` | 在每档会费下分别优化两种采购合同，再比较扣费后的剩余，用 `gt` 生成数值决策指标 |
| `modeling/accounting.md` | 二次项的系数乘的是 $x^2$。求最优量时略去的固定支出，计算总利润时应扣回 |

## 怎样使用交付

`manual()` 与 `manual("B")` 相同。示例按各自的两条命题从结果计算布尔判断，预检后打印含 `record`、`sources`、`values`、`claims` 的完整 JSON。改题时同步改动模型、情景、字段、判断和自检，生成[新交付](README.md)。原来冻结的[试验手册](../trial-manual.md)保持原样。

`manual("C")` 为同一批算例增加独立核验。例中先预检上述四项，再附加 `independent` 和 `lean_request`。前者分别列出每档的数值残差。例如运输量的验算从两地供需推回单位价差，求零价差点后将它限制在可行区间，再与引擎运量比较。这些示例使用自定义系统或可分离优化，均无对应的 Lean 模板，所以后者为 `null`。使用其他模型时需根据实际适用条件单独判断。

若直接对 C 组程序输出调用 `verify_delivery`，先提取核心四项。附加的两个字段需另行核验。残差很小只能支持受检方程，仍需核实核验公式是否独立、经济解释是否切题、边界和其他分支是否遗漏。

在源码仓库中，运行 `python3 -m unittest -v tests.test_delivery_guide` 可复查目录、检索、两套示例、数值、判断及独立核验。更多语法见[自定义系统](../system.md)和[可分离优化](../optimization.md)。
