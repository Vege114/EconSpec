"""Short runnable C-arm examples for the compact trial's offline manual."""

_EXCHANGE = """# 两户转移与竞争交换
两村用盐计价，芦苇支出份额分别为 5/8 和 1/8。南村在开市前赠北村 2 或 8 单位盐。报告芦苇价格和两村的消费，判断价格是否上涨、南村盐消费是否未降。

```python
import json
from econspec import call_tool
from econspec.delivery import build_delivery, verify_delivery

m = {"kind":"exchange.cobb_douglas", "goods":["reed","salt"], "numeraire":"salt",
     "agents":[
        {"id":"north","shares":{"reed":"5/8","salt":"3/8"},
         "endowment":{"reed":18,"salt":7}},
        {"id":"south","shares":{"reed":"1/8","salt":"7/8"},
         "endowment":{"reed":6,"salt":23}}]}
gifts = {"base":2, "alt":8}
models, sources, req = {}, {}, {}
for k, g in gifts.items():
    t = {"from":"south","to":"north","good":"salt","amount":g}
    req[k] = {"model":m, "transfer":t}
    models[k] = call_tool("counterfactual", req[k])["model_after"]
    sources[k+"_p"] = k+".solution.prices.reed"
    for who in ("north","south"):
        for good in ("reed","salt"):
            sources[k+"_"+who+"_"+good] = k+".solution.allocations."+who+"."+good

d = build_delivery(models, sources)
v = d["values"]
d["claims"] = [v["alt_p"] > v["base_p"], v["alt_south_salt"] >= v["base_south_salt"]]
verify_delivery(d)
d["independent"] = {}
for k, g in gifts.items():
    p, x, y, z, w = [v[k+"_"+f] for f in
                    ("p","north_reed","north_salt","south_reed","south_salt")]
    d["independent"][k] = {
        "north_budget":p*x+y-(18*p+7+g), "south_budget":p*z+w-(6*p+23-g),
        "north_mrs":3*p*x-5*y, "south_mrs":7*p*z-w,
        "reed_market":x+z-24, "salt_market":y+w-30}
d["lean_request"] = req
print(json.dumps(d, allow_nan=False))
```

交卷前可对每一档单独调用 lean 工具，request_json 填 json.dumps(req[k]) 的内容。最终程序只提交请求字典。请求绑定转移前模型与计价品全额转移，数值来自转移后模型。有其他实物交付时先逐档更新 m。
在 independent_method 说明用两户预算、边际替代率和市场出清回代。在 lean_scope 说明 EconSpec.certify 核对转移前后均衡，先前的实物记账和题面断言另验。
"""

_PRODUCTION = """# 水力发电竞争均衡
一户拥有 49 单位水权和全厂利润，只消费计价品电力。电厂选择用水量 x，发电量为 a√x。比较两个效率值下的水价、用水量、发电量、利润和用电量，判断水价是否上涨、利润是否至少增至三倍。

```python
import json
from econspec.delivery import build_delivery, verify_delivery

def plant(a):
    return {"kind":"static.competitive","goods":["water","power"],
        "numeraire":"power","markets":["water","power"],
        "resources":{"water":49,"power":0},
        "households":[{"id":"town","endowment":{"water":49,"power":0},
            "preferences":{"kind":"cobb_douglas","shares":{"water":0,"power":1}}}],
        "firms":[{"id":"mill","owners":{"town":1},
            "technology":{"kind":"sqrt","input":"water","output":"power",
                          "productivity":a}}]}

eff = {"base":1.25, "alt":2.75}
models = {k:plant(a) for k,a in eff.items()}
paths = {"p":"prices.water","x":"firms.mill.input","q":"firms.mill.output",
         "profit":"firms.mill.profit","c":"allocations.town.power"}
sources = {k+"_"+f:k+".solution."+path for k in models for f,path in paths.items()}
d = build_delivery(models, sources)
v = d["values"]
d["claims"] = [v["alt_p"] > v["base_p"], v["alt_profit"] >= 3*v["base_profit"]]
verify_delivery(d)
d["independent"] = {}
for k, a in eff.items():
    p,x,q,profit,c = [v[k+"_"+f] for f in ("p","x","q","profit","c")]
    d["independent"][k] = {
        "input_market":x-49, "marginal_product":2*p*x**0.5-a,
        "technology":q-a*x**0.5, "earnings":profit-(q-p*x),
        "budget":c-(49*p+profit), "power_market":q-c}
d["lean_request"] = {k:{"model":m} for k,m in models.items()}
print(json.dumps(d, allow_nan=False))
```

交卷前可逐条调用 lean 工具，request_json 填 json.dumps({"model":models[k]}) 的内容。若每档包含多家独立经济体，分别建立模型和同名请求，参考 checks/lean.md。
在 independent_method 说明给定水价求边际产出，并检查预算、技术和市场出清。在 lean_scope 说明 EconSpec.Production.certify 的单户单厂条件，外加费用和跨模型判断须另验。
"""


def manual() -> dict[str, str]:
    """Return new entries for the C arm only."""
    return {"checks/exchange.md": _EXCHANGE, "checks/production.md": _PRODUCTION}
