# 从研究问题起草组合政策

`plan-policies` 在本地读取明确写出的政策名称和数值，生成可编辑的[组合政策实验](portfolio.md)。起草时不求解。下面这两个问题会生成相同的五个备选方案。

```sh
python3 -m econspec plan-policies '生产算力补贴5%，创新算力补贴25%，数据采购补贴10%，数据所得税20%，家庭数据收益权80%，政府许可证租金份额50%，创新算力上限0.9，总额预算0.6，比较组合与分别实施和无政策。'
```

```sh
python3 -m econspec plan-policies 'Compare a 5% production compute subsidy, a 25% innovation compute subsidy and a 10% data purchase subsidy, data income tax 20%, households own 80% of data rights, government receives 50% of permit rents, innovation capacity 0.9, gross budget 0.6, combined and separately vs no policy.'
```

| 方案 | 生产算力补贴 | 创新算力补贴 | 数据采购补贴 | 数据所得税 | 家庭税前数据收益份额 | 政府许可证租金份额 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `neutral` | 0 | 0 | 0 | 0 | 100% | 0 |
| `mix` | 5% | 25% | 10% | 20% | 80% | 50% |
| `production` | 5% | 0 | 0 | 20% | 80% | 50% |
| `innovation` | 0 | 25% | 0 | 20% | 80% | 50% |
| `data` | 0 | 0 | 10% | 20% | 80% | 50% |

五个方案共用 0.9 的创新算力实物上限和 0.6 的补贴总支出上限。分别实施时只拆分补贴，其他制度保持一致。若另写“无补贴”，草案会在需要时增加 `institution` 方案，保留税率和产权，只将三项补贴归零。无政策对照 `neutral` 始终列入备选范围，相同设定只列一次。

把第一条命令的输出保存为 `draft.json`，逐项核对并按需编辑其中的 `spec` 后，可直接执行以下命令。实验记录保存实际使用的参数。若需归档问题原文和初始来源，请一并保留草案。

```sh
python3 -m econspec portfolio draft.json --confirm --output output/policies
python3 -m econspec verify-report output/policies
```

## 如何写问题

用中文或英文写一行，最多 500 个可打印字符。每项只给一个数值，建议用逗号分隔。`25%`、`0.25` 和 `1/4` 表示同一比例。裸数字 `25` 超出补贴率的范围。

| 项目 | 示例 | 未指定时 |
| --- | --- | --- |
| 三种补贴 | 生产算力补贴5%，创新算力补贴25%，数据采购补贴10% | 各为 0，均须在 $[0,1)$ |
| 税率 | 数据所得税20% | 0，须在 $[0,1)$ |
| 产权 | 家庭数据收益权80%，政府许可证租金份额50% | 家庭取得全部数据收入和许可证租金。两项比例分别须在 $(0,1]$、$[0,1]$ |
| 实物约束 | 创新算力上限0.9 | 无上限。填写时须为正数 |
| 财政约束 | 总额预算0.6 或 净额预算0.6 | 不限额。设置时须明确口径，使用非负消费品金额 |
| 补贴比较方式 | 组合、分别实施、比较组合与分别实施 | 直接列出各项时合并实施。写“比较”并列出多项补贴时按分别实施处理，明确写出的方式优先 |
| 参数和冲击 | 可在草案里编辑 `base.parameters`、`shocks` 和 `capacities` | 表 1 参数，没有额外冲击 |

总额预算约束三项补贴支出之和。净额预算约束扣除数据所得税、公共数据收入和政府许可证租金后的支出。净支出由家庭当期定额税平衡，盈余返还家庭。模型设定见[税收、产权和补贴](instruments.md)。

## 核对草案再计算

1. 先检查 `ready`。若为 `false`，`status` 为 `needs_clarification`，`spec` 为 `null`。`issues` 列出无法采用的原文及改写建议。例如“补贴25%”没有说明对象，“预算0.6”没有说明口径。国债融资、其他税种、未归属的百分比、重复或越界的数值都会阻止生成实验。
2. 若 `ready` 为 `true`，`status` 为 `needs_confirmation`。请核对 `provenance` 和 `questions`。`explicit` 附有问题中的依据，`default` 表示默认设定。字段路径描述原问题中的条件，例如 `subsidies.innovation_compute` 表示要考察的创新算力补贴率。实际应用到哪些方案以 `spec.policies` 为准。
3. 确认后仅将 `spec` 对象保存为 `policies.json`，可按需编辑。`python3 -m econspec portfolio policies.json --output output/policies` 将求解并导出报告，请选择新的输出目录。

Python 和 MCP 都可以先向 `plan_policies` 传入 `{"question": "创新算力补贴25%，数据采购补贴5%，净额预算0.3，分别实施"}`。下例只展示草案和待确认的问题。

```python
from econspec import call_tool

draft = call_tool(
    "plan_policies", {"question": "创新算力补贴25%，数据采购补贴5%，净额预算0.3，分别实施"}
)
if draft["ready"]:
    print(draft["provenance"], draft["questions"], draft["spec"])
else:
    print(draft["issues"])
```

核对后可将 `draft["spec"]` 直接传给 `compare_portfolio`，或传给 `export_portfolio` 获取可重放的记录。若要比较多组税率、外生冲击或一系列容量上限，请参考[完整实验示例](../examples/policy_portfolio.json)。家庭之间的分配问题请看[异质家庭](households.md)，二维或三维参数扫描请看[区域分析](regions.md)。
