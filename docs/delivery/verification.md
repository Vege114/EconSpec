# C 组的逐情景核验

[缩小试验](../compact-design.md)沿用原题库的证书适用范围，改用[多情景记录](README.md)。每份已解答卷有三层检查。

| 检查 | 需要的材料 | 仍需另外确认 |
| --- | --- | --- |
| 数值复算 | 引擎记录、取数表达式、交卷表中的数值和判断 | 模型是否符合题意，数值和判断是否正确 |
| 独立验算 | 从题面另列条件，给出两档的数值残差和推导说明 | 验算是否独立，是否覆盖关键经济条件 |
| 局部证明 | 适用时逐记录提交证书请求，由可信程序重建实例并运行 Lean | 各项经济前提是否成立，定理覆盖哪些部分 |

在 `build_delivery` 生成的四项数值交付上先运行 `verify_delivery`。随后添加 `independent` 和 `lean_request`，程序仅打印这一个 JSON。交卷表另填 `independent_method` 和 `lean_scope`。工具预检只能帮助发现问题，收件后的核验证据另行保存。

## 一个两档生产例子

每档只有一户、一厂。家庭供给 16 小时，持有企业全部利润，只消费茶。茶是计价品。企业以技术系数乘工时平方根生产。假设技术系数由 1.75 变成 2.25，求各档工资和利润，判断工资是否提高、利润是否至少翻倍。

从仓库根目录运行以下代码。它准备两条请求并检查数值交付，不调用 Lean。程序另外用边际产出和收入恒等式核对工资、利润。

```python
import json
from econspec.delivery import build_delivery, verify_delivery
from tools.trial_manual import build_manual

template = build_manual("C")[0]["examples/static.json"]
tech = {"base": 1.75, "alt": 2.25}
models, sources = {}, {}
for name, a in tech.items():
    m = json.loads(template)
    m["households"][0]["preferences"]["shares"] = {"hours": 0, "tea": 1}
    m["firms"][0]["technology"]["productivity"] = a
    models[name] = m
    sources[name + "_w"] = name + ".solution.prices.hours"
    sources[name + "_profit"] = name + ".solution.firms.farm.profit"

d = build_delivery(models, sources)
v = d["values"]
d["claims"] = [v["alt_w"] > v["base_w"], v["alt_profit"] >= 2 * v["base_profit"]]
verify_delivery(d)
d["independent"] = {
    name: {
        "marginal_product": v[name + "_w"] - a / (2 * 16**0.5),
        "income": v[name + "_profit"] + 16 * v[name + "_w"] - a * 16**0.5,
    }
    for name, a in tech.items()
}
d["lean_request"] = {k: {"model": m} for k, m in models.items()}
print(json.dumps(d, allow_nan=False))
```

验算应得到两档工资 0.21875 和 0.28125，利润 3.5 和 4.5，判断依次为真、假。各档残差均为零。交付检查要求各档至少提供一个具名数值残差，绝对值不超过 10⁻⁷。只读引擎的检查结果、把同一量与自己相减或写死零，都无法说明验算独立。

## 请求绑定与范围

`lean_request` 在没有适用模板时为 `null`，这时应写明原因。适用时它是以记录名为键的对象，必须逐条覆盖记录。交付前的 [Lean 工具](../trial-proof.md)每次接收其中一个请求的 JSON 字符串。程序输出仍使用请求对象。

- **单户平方根生产**采用 `EconSpec.Production.certify`。每个请求的 `model` 要逐项等于对应记录的模型。若一档内又有多个备选制度，可用 [`base_old` 等名称](sources.md)分别记录。制度之间的选择、折现与外部费用另作核算。
- **两户两商品交换**采用 `EconSpec.certify`。先把其他确定的实物交付计入各户禀赋。请求形如 `{"model": m, "transfer": t}`，其中 `m` 是该档计价品转移前的模型，`t` 包含 `good`、`from`、`to` 和正额 `amount`。以 `call_tool("counterfactual", request)["model_after"]` 作为该档交付模型。复核时用有理数比对转移后的经济体。相同的转移后禀赋可能由不同初始条件产生，审阅者仍要逐项核对题面禀赋、交付方向和金额，以及现货净购买量的起点。

[核证程序](../../tools/compact_proof.py)从首次程序的原始标准输出检查小数精度、记录名、模型绑定和记录重放。各记录要使用同一定理。只有全部记录都通过可信内核和实例摘要检查，才报告 `checked`。未申请记 `missing`，绑定或证明不合要求记 `rejected`，超时等运行故障记 `error`。各记录已取得的报告保存在 `scenarios`，包括已通过但后续记录失败的情况。整体核证用时 `kernel_seconds` 仅在全部通过时汇总，已包含在总时长 `seconds` 中。

可用 `python3 -m unittest -v tests.test_compact_proof` 检查绑定、拒绝篡改和不完整报告的处理。测试用合成数据模拟内核回调。实际核证必须由协调员提供已固定的安装位置、摘要和 [Lean 运行环境](../trial-proof.md)，禁止执行答卷提交的证明源码。
