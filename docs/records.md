# 如何复核不同版本的实验

单个实验交给 `replay`，整份研究目录或网页下载的 ZIP 交给 `verify-study`。以下命令核对仓库中保留的原版结果。最后一条需要 Lean 4.24.0，因为原研究包已经记录了内核核验结果。

```sh
python3 -m econspec replay docs/evidence/v0.3/heldout.json
python3 -m econspec replay docs/evidence/v0.7/benchmark.json
python3 -m econspec replay docs/evidence/v1.0/study.json
python3 -m econspec verify-study docs/evidence/v1.0
```

## 记录和报告的两个版本号

| 输入 | 如何读取 |
| --- | --- |
| 没有格式字段的历史记录 | 视作格式 1。历史研究问题用原来的规则核对，报告按模板 1 重建 |
| `format_version` 为字符串 `"2"` | 自 v1.0.1 起导出的记录。研究记录另有 `template_version`，值为字符串 `"2"` |
| 未知版本、缺少要求的模板版本或混合新旧证明记录 | 复验失败。保留原始文件，使用支持其版本的程序验证 |

引擎版本由 `python3 -m econspec --version` 报告。格式版本描述记录的结构，模板版本决定如何重建派生文件。兼容的发布沿用同一编号。升级程序不会自动改写历史资料。

每个实验包含工具名 `tool`、参数 `arguments` 和结果 `result`。复核时按白名单调用本机实现，逐项比较计算结果、核验状态和证明绑定。浮点量按字段尺度使用容差，输入坐标及按构造应为零的财政数值严格比较。整包复核还要依照经核对的记录重建 CSV、报告、图表与其余文件，逐字节比较。记录中附带的代码不会执行。

## 恢复旧报告或开展新研究

手上只有 `study.json` 时，以下命令会先核对旧实验，再按原模板生成一份未运行 Lean 的包。若要一并核对证明，给第一条命令加 `--check`。输出路径必须尚未存在。

```sh
python3 -m econspec research docs/evidence/v1.0/study.json --output output/recovered
python3 -m econspec verify-study output/recovered
```

要使用新的解读方式，先核对问题、参数与假设，然后用 `plan.json` 开展新研究，写到另一个目录。格式 1 的 `answer` 只判断整个网格上是否有成功样本。格式 2 增加 `focus_answer`，将主设定的结论、相同补贴率下各组的比较与全网格发现分开。对于旧版可能误读的百分比，建议重新写明具体参数名和单位。

重放成功表示记录与重算结果一致。它无法确认作者身份，也无法替代经济学假设审查。若更严格的核验器拒绝旧候选，应保留原件、报告差异并重新评估结论。不要手工改动版本字段或删除差异。


## 数量与残差如何区分

例如[跨境数据实验](evidence/v1.3/compute_trade.json)中，`solution.open.countries` 保存开放情景的实际配置，`solution.reference_checks.open.residuals` 保存同一情景的核验误差。两个系统的数学库可能给出 0 和约 $2.2\times10^{-16}$ 的劳动需求残差。v1.3.1 起按字段所在位置区分，前述残差按绝对容差 $10^{-13}$ 或相对容差 $10^{-12}$ 比对。普通价格和实物量使用相对容差，构造为零的免税收入必须保持零。若原版 v1.3.0 在此处报告重放差异，可以用修订版直接读取原文件。求解、证明和试验题目均无需改写。

### 预算方程的残差与财政上限

在 v2.0.0 中，Linux 上复核 [Ramsey 报告](evidence/v2.0/ramsey/)可能在 `checks.residuals.budget` 处中止。这个字段记录家庭预算等式两边的相对误差，存档值约为 $2.60\times10^{-16}$。不同数学库导致的末位差别会改变这个数。

v2.0.1 起，核验器对上述字段及基准路径、异质家庭、自定义系统中同类的预算残差使用绝对容差 $10^{-13}$ 或相对容差 $10^{-12}$。实际支出上限 `result.budget` 仍须逐值一致，按构造应为零的 `government_balance` 也必须为零。直接复核原目录即可，无需重新生成报告。

```sh
python3 -m econspec verify-report docs/evidence/v2.0/ramsey
```

### 自定义系统的存档候选

通过 Python 接口导出的浮点参数在命令行中按十进制无损解析。编译模型中的原始参数副本按十进制书写核对，实际数值有改动时拒绝重放。

v2.3 起 `solution.solver.best_response_audit` 标识逐主体审查。每个已通过一阶检查的候选都要保留 `checks.optimality`。重放时还会以存档中的主体选择和价格重新检查每项证据。更早的记录没有审查版本和审查字段，可继续核对原来保存的内容。

从 v2.0.2 起，`run_model` 和 `solve_equilibrium` 的重放在重算比对后调用与 `verify_system` 相同的原方程核验。以最大化 `-(1e8*(x-1))**2` 为例，存档的 1 改为 1.00000000000002 后，坐标差很小，但驻点误差超标。单候选错误定位到 `record.result.solution.candidate`，多候选逐个检查，路径如 `record.result.solution.candidates[1].candidate`。直接求解记录的路径省略 `.solution`。未收敛且未产生候选的记录仍可重放。

自定义系统的方程名由建模者选择。`household.budget`、`household.rate` 和 `household.gamma` 三个名字均使用相同的残差容差。正值决策仍按相对量级核对，编译后的参数须精确一致。可用以下命令检查旧版报告及篡改用例。

```sh
python3 -m econspec replay docs/evidence/v1.3/economic_system.json
python3 -m unittest tests.test_system.ArchivedCandidates
```

## 区间证书与派生报告

对[区间报告](evidence/v1.5/boxes/)运行 `verify-report` 可重建并比较三个文件。`verify-box` 直接复验证书，`verify-box --independent` 加做整数和分数运算。请看返回的 `valid` 字段。部分记录也可以被完整重放，重放一致仅说明同一计算得到了同样的未决结果。另存的 `check_cover` 和 `check_certificate` 重放时会重新生成证明并运行 Lean。

## 动态模型和逐期表

`paths --record` 采用 `run_model`，与同一输入的 `export` 一致。`paths --output` 在新目录生成[四个文件](evidence/v2.0/)。用 `verify-report` 验证完整目录，它会先重算均衡，再按原记录恢复图表和 CSV。

知识和代际模型的内部运算使用十进制高精度，重放逐项比较对外公布的数字。靠近 1 的增长和贴现倍数即使只差一个浮点单位，减去 1 后也可能得到不同的经济判断。临界值请用字符串给出，防止在进入求解器之前已经丢失精度。

Ramsey 求解用对数路径和二进制浮点数。重放保留技术与偏好输入，按各项自身的量级比较逐期数据和稳态水平。即使某期只卖出了极少的资本，投资和储蓄率也要保留负号。终端资本若应为零，就必须为零。程序还会将存档中的两条路径分别代回经济方程，并核实表中每一期的变化量等于两条路径的数值之差。

命令行重定向输出使用 UTF-8 编码。仓库将证据目录中的文本固定为 LF 换行，避免跨系统检出时改变文件字节。核验前请保留原始文件，用副本在电子表格中做后续分析。
