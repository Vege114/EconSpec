"""First-turn guidance for new model deliveries, separate from the frozen study."""

import json

from .delivery_values import MAX_FIELDS
from .model import SpecError, fields, identifier


def validate_task(task):
    """A public question contains field names and propositions, never the answer."""
    fields(task, "task", ("prompt", "fields", "claims"), ("id",))
    if not isinstance(task["prompt"], str) or not task["prompt"].strip():
        raise SpecError("invalid_question", "task.prompt", "Provide a question.")
    if "id" in task:
        identifier(task["id"], "task.id")
    names = task["fields"]
    if not isinstance(names, list) or not 1 <= len(names) <= MAX_FIELDS:
        raise SpecError("invalid_fields", "task.fields", f"List 1–{MAX_FIELDS} required fields.")
    for name in names:
        identifier(name, "task.fields")
    if len(set(names)) != len(names):
        raise SpecError("duplicate_field", "task.fields", "List each required field once.")
    if not isinstance(task["claims"], list) or any(
        not isinstance(c, str) or not c.strip() for c in task["claims"]
    ):
        raise SpecError("invalid_claims", "task.claims", "List the propositions in order.")


def example() -> str:
    """Return a complete offline program, without Markdown or a stored answer."""
    return """import json
from econspec.delivery import build_delivery, verify_delivery

def firm(price):
    return {
        "kind": "optimization.separable",
        "variables": [{"id": "q", "start": 1, "lower": 0, "upper": 4}],
        "objective": {"q": {"linear": price, "quadratic": -1}},
        "constraints": [],
    }

models = {}
sources = {}
for name, price in (("base", 6), ("alt", 10)):
    models[name] = firm(price)
    q = name + ".solution.candidate.values.q"
    sources[name + "_q"] = q
    sources[name + "_sales"] = {"op": "mul", "args": [price, q]}

d = build_delivery(models, sources)
v = d["values"]
d["claims"] = [v["alt_q"] > v["base_q"], v["alt_sales"] <= 2 * v["base_sales"]]
verify_delivery(d)
print(json.dumps(d, allow_nan=False))
"""


def instructions(arm: str = "B", *, task: dict | None = None) -> str:
    """Explain the shared numeric delivery and the assigned verification scope."""
    if arm not in ("B", "C"):
        raise SpecError("invalid_choice", "arm", "Choose B or C.")
    scope = (
        "B 组可自行验算，交卷时保留引擎结果。"
        if arm == "B"
        else "C 组还须另附独立核验，按任务要求提供适用的 Lean 证书及范围。即使整题含有额外步骤，也要分别核对各子模型可证明的部分。"
    )
    text = f"""在离线 Python 中导入 econspec.delivery，使用内置引擎建模求解。
{scope}交卷前允许独立试算、交叉核验。若发现差异，检查设定并说明原因。
最终数值须来自引擎结果，不能改写引擎、用自行求解的数值替换结果、写死答案或附无关记录。
条件不足或无法求解时，如实说明缺少的条件或失败原因，勿编造结果。

把每个情景的模型放进 models。分开求解时保留 base 和 alt 两个模型，
联合求解时可用 {{"joint": model}}。会话中的 python 只用来运行程序，
不要将它填入记录的 tool 字段。用 build_delivery 自动生成全部记录。
sources 的键与题目字段一致。路径以情景名开头，后接该记录 result 内的字段路径。
每个输出量都要引用相应情景的结果，派生量用含路径的表达式。
例如可分离优化的基准最优目标值用 base.solution.checks.objective。
派生运算支持 add、sub、mul、div、pow、log、exp、abs、min 和 max。
比较 gt、ge、lt、le 给出数值 1 或 0。多方案可用 base_old、base_new 等名分组。
不要用零乘路径、同项相减等拼接常数。外生价格可用相应经济方程和模型解推导。
先写出原始预算和实物平衡。区分放贷和还款、税前和税后、每人和总量。
核对按单位收取的费用是否乘上对应数量，保留成本系数和结算时点。
价格接受者在决策时固定价格，之后才用市场出清确定价格。求博弈最优反应时固定对手。
economy.system 在对私人决策求偏导时固定公共变量，自身税费、需求等随选择变化的关系
要放进目标或私人约束。可以在求解前调用 econspec.delivery_diagnostics.warnings(models)
检查遗漏的私人关系。optimization.separable 的 quadratic 按平方项本身的系数填写。
若为求解略去常数项，报告总收入、总利润或效用水平时要还原。用原始条件复核两档和角点。
路径指向的分数字符串会自动转换为数值，无需自行调用 float。
保留 build_delivery 生成的 values，按题面顺序从结果计算 claims。
用 verify_delivery 预检，再把完整数值交付打印成唯一的 JSON 对象。
预检通过后仍需核对经济假设、结果含义和判断依据。

下面是可直接运行的数值交付示例。实际作答请替换模型、字段和判断。
企业在 0 ≤ q ≤ 4 下最大化 p·q − q²，价格从 6 升至 10。报告两档产量及销售额，
依次判断产量是否增加、销售额是否至多为基准的两倍。

```python
{example()}```"""
    if task is not None:
        validate_task(task)
        text += "\n\n本次题目。请逐项报告 fields，并按顺序回答 claims。\n"
        text += json.dumps(task, ensure_ascii=False)
    return text
