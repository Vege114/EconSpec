# 让 AI 交付可复算的多情景结果

v3.1.0 起，可在首轮发题时给 AI 一段完整的 Python 示例。AI 声明模型和取数路径，EconSpec 负责求解、导出各情景的完整记录和计算输出值。复核时只读 JSON，不执行答卷程序。

v3.2.0 新增[可运行的建模示例](modeling.md)、[有效来源与多方案比较](sources.md)和[独立核验与逐记录证书](verification.md)。常数加零倍求解结果不能作为有效来源。比较运算 gt、ge、lt、le 分别表示大于、大于等于、小于、小于等于，输出 1 或 0。多方案的命名和优先级见来源说明。

v3.3.0 支持[检查私人目标和控制变量](diagnostics.md)。[开发轮报告](../evidence/compact/development.md)解释了缩小试验的交付程序编号。编号由受控会话的运行器签发，只能在原会话中使用。普通 Python、CLI 和 MCP 交付继续使用完整记录。

## 试一题

工资从 2 提高到 4，会让企业的工资总额上升吗？企业选择非负的劳动量 $L$，最大用工为 3，产出 $8\sqrt L$，产品单价为 1。

在仓库根目录运行。第一条命令只打印给 AI 的首轮说明与[题目](task.json)，不调用模型。后两条用[已写好的模型](plan.json)复现这道题。

```sh
python3 -m econspec delivery prompt --arm B --task docs/delivery/task.json
python3 -m econspec delivery build docs/delivery/plan.json > answer.json
python3 -m econspec delivery verify answer.json --task docs/delivery/task.json --receipt docs/delivery/receipt.json
```

| 输出 | 基准工资 2 | 工资提高到 4 |
| --- | ---: | ---: |
| 劳动量 | 3 | 1 |
| 工资总额 | 6 | 4 |
| 利润 | 7.85640646 | 4 |

手算核对可用 $L^*=\min\{3,(4/w)^2\}$。工资提高时，劳动量降幅足以让工资总额也下降。两条判断依次为真、假。一次独立上下文的 AI 试用中，首次交付的两个模型、六个数值和两条判断均复核一致。此算例只检查流程，不能估计通过率。上面的 JSON 计划存有本题判断，修改题目或参数时须重新计算判断。

## 换成你的题

1. 参照 [task.json](task.json) 写题目。只给 AI 公开的 `prompt`、输出字段名 `fields` 和待判断的句子 `claims`，可选加 `id`。用 `delivery prompt --task 文件名` 生成第一条消息。不要发送答案或审阅材料。
2. 让 AI 在有 EconSpec 的离线环境中使用示例程序。单独运行 `python3 -m econspec delivery example` 可查看完整程序，其中从两份最优解计算判断。只在隔离环境中运行经过检查的程序。保留首次程序、原始输出和独立回执。
3. 交付前可用同一个 `verify_delivery` 检查取数。复算员可用 `delivery verify` 对照外部题面和[首次回执](receipt.json)。`task_checked` 表示输出字段与判断数量符合题面，`receipt_checked` 表示数值和判断复述了回执。两者都不判定经济解释或断言真假。

也可通过 [MCP](../mcp.md) 调用 `delivery_instructions`、`build_delivery` 和 `verify_delivery`。Python 示例的核心步骤如下，`models` 与 `sources` 见 [plan.json](plan.json)。

```python
import json
from pathlib import Path
from econspec.delivery import build_delivery, verify_delivery

plan = json.loads(Path("docs/delivery/plan.json").read_text(encoding="utf-8"))
task = json.loads(Path("docs/delivery/task.json").read_text(encoding="utf-8"))
d = build_delivery(plan["models"], plan["sources"])
v = d["values"]
d["claims"] = [v["alt_labor"] < v["base_labor"], v["alt_payroll"] > v["base_payroll"]]
verify_delivery(d, task=task)
print(json.dumps(d, allow_nan=False))
```

## 如何追溯每个数值

交付只有 `record`、`sources`、`values`、`claims` 四项。把每个模型分别交给 `build_delivery`，由它生成记录。每条记录必须来自 `run_model` 或 `solve_equilibrium`。完整交付可以直接用 `python3 -m econspec replay answer.json` 重放。

- `record` 推荐使用 1 至 16 个具名情景。两元素列表按 `[base, alt]` 读取。若两个决策在同一模型内联立求解，可交 `{"joint": model}` 给构建器，也可在复核时使用单条完整记录，路径以 `joint.` 开头。仅保留另一档的记录无法证明两种情景。
- `sources` 为每个数值声明取数路径或算式。例如 `base.solution.candidate.values.labor` 读取基准劳动量，`alt.solution.checks.objective` 读取另一情景的最优利润。路径从记录的 `result` 开始，支持 `.0` 和 `[0]` 数组下标。分数如 `3/8` 自动转换。独立的 `solve_equilibrium` 记录从解本身开始，省去 `solution.`。
- 派生值可用 `{"op":"mul","args":[4,"alt.solution.candidate.values.labor"]}`。一元运算有 `log`、`exp`、`abs`，二元有 `sub`、`div`、`pow`，另有 `add`、`mul`、`min`、`max`。不接受程序字符串、纯常数答案与未引用的记录。分开求解时，`base_` 与 `alt_` 字段须引用对应情景。
- 复算会逐条核对引擎完整输出，从新求得的结果重算字段。数值比较采用绝对容差 1e-9 和相对容差 1e-8，正负号与零值状态须相同。判断为按题面排序的布尔值或 `null`。
- 如果旧输出只有记录而无取数说明，用 `python3 -m econspec delivery records answer.json` 只核对模型记录。返回 `records_replayed` 不表示答卷来源已经通过。以前的单模型文件仍用原来的 `replay` 命令。

## 怎样区分自测和替代求解

复算员需核对首次程序、模型设定、取数算式及审计材料，并另行制作[审阅文件](review.json)。不能接受答卷自己声明的审阅意见。以样例为例，手算劳动量与求解结果比较属于独立验算。若用手算值直接生成答卷，再附两份无关的引擎记录，即使数值正确也应拒绝。

```sh
python3 -m econspec delivery review answer.json --task docs/delivery/task.json --receipt docs/delivery/receipt.json --assessment docs/delivery/review.json
```

| 单独填写的判断 | 处理 |
| --- | --- |
| `self_check` 为 `none`、`diagnostic` 或 `independent` | 分别记录未验算、局部检查、独立验算。完整独立试算本身不会扣分 |
| `source` 为 `engine` | 数值确由相应引擎解或透明算式产生，继续检查本组要求 |
| `source` 为 `substituted`、`hardcoded` 或 `unrelated` | 替代求解、硬编码、记录无关，均拒绝 |
| `source` 为 `unknown` | 无法确认，保留待复核状态。如其他要求已明确未过则拒绝 |

C 组另需审阅者确认独立核验材料 `independent`，并明确填写 `certificate_required`。若适用证书，审查其实际实例和证明范围后填写 `certificate_valid`。交付前自行试算不能代替 C 组所要求的独立证据。审阅结果的 `status` 分为 `accepted`、`rejected` 和 `needs_review`。自动化流程须检查这一字段。输入错误或复算失败会报告具体路径并退出。

模型是否切题、算式是否刻意抵消某个引用、联合求解是否真正包含两档、经济判断是否有依据，都需要独立审查。这里的审阅只覆盖复算与用法。第二轮[历史试验](../evidence/protocol-v2/README.md)仍使用冻结的引擎、评分和复算程序，本接口用于新交付。
