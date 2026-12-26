"""Offline modeling examples for new deliveries, independent of the frozen trial manual."""

_INTRO = """
# 建模速查

每页的 Python 可单独运行，输出完整 JSON。交卷前换成实际模型与字段，
按题面从结果计算 d["claims"]，重新 verify_delivery(d)。示例中的判断仅适用于示例。

economy.system 能处理自定义最优化、竞争均衡、纳什博弈、非分离目标和非线性约束。
专用模板的假设不合题意时，可改用这个通用系统。声明语法见 syntax/system.md。

先写下每个主体的控制变量。求偏导时，其他变量固定，公共 equations 不参加链式求导。
本人会预见的后果要代入目标，或用自己的控制变量和私有 constraints 表示。
把价格接受者眼中的价格、外生返还、市场出清放在公共方程中。
每个非控制变量配一条求解等式。冗余恒等式可设 check_only=True。
positive 代表严格正。允许零时用 real，弱不等式写进私有约束。

按机制选页。每页含独立验算要点。
"""

_CHECKLIST = """
## 交付前自检

- 问题缺少决定性条件时，指出具体缺口。不要只为得到唯一数值而自行补足条件。
- 先用 from econspec import call_tool 和 s = call_tool("solve_equilibrium", {"model":m})
  看单个模型。对 economy.system 检查 s["status"]、s["candidate"] 及 checks。
  多个候选须比较可行性和偏离。未收敛时检查符号、尺度、初值、定义域和方程闭合，
  可在模型里加 starts，例如 [{"p":2},{"p":5}]。一次未收敛不足以断言无解。
- 分别代回原始约束，检查乘子符号、存量单位、政府预算和市场出清。
  optimization.separable 的 quadratic 是 x² 的系数。报告总收益时保留常数项。
- 题设确定的价格、税款或分配率可以作为带定义方程的辅助变量，保留原始推导。
  来源必须能追溯，不能拿常数加零倍求解结果。注意某档税率为零时也应保留经济关系。
- 比较全精度结果，判断贴近阈值时用独立推导复核。不要手工覆盖 values。
  预检验证记录和取数，模型是否符合题意、能否支持经济结论还要另查。
"""


def _lesson(title, notes, code, questions, claims, checks, *, arm):
    extra = ""
    if arm == "C":
        extra = (
            'd["independent"] = {}\n'
            + checks.strip()
            + '\nd["lean_request"] = None  # 本例无适用模板。换题请查 checks/lean.md\n'
        )
    return (
        f"# {title}\n\n{notes.strip()}\n\n本例依次判断{questions}\n\n"
        "```python\nimport json\nfrom econspec.delivery import build_delivery, verify_delivery\n\n"
        + code.strip()
        + '\n\nd = build_delivery(models, sources)\nv = d["values"]\n'
        + f'd["claims"] = [{claims}]\nverify_delivery(d)\n'
        + extra
        + "print(json.dumps(d, allow_nan=False))\n```\n"
    )


_LESSONS = {
    "market": (
        "价格接受者、套利、仓储、运输、容量租和市场出清",
        """
例为两地竞争运输。运一单位货需要按西部价格购入，在东部售出并支付运费。
商人给定两地价格选择数量，市场价格在均衡时才随总运输量调整。若把两个价格
先写成运量的函数再对总利润求导，就把市场势力引入了模型。

验算单位净收入。在零运量时应非正，在正量且有余量时应为零，满载时应非负。
跨期保存时还要按实际送达率调整销货量，并将各笔现金流换到同一日期。
报告经营剩余时用成交价计算。上限乘子给出给定价格下额外容量的边际价值。
""",
        """
def route(cap):
    return {
        "kind": "economy.system",
        "variables": [dict(id=z, domain="real", initial=1) for z in ("f","west","east","net")],
        "agents": [dict(id="line", controls=["f"], objective="(east-west-0.5)*f",
            constraints=[dict(id="floor", expression="f>=0"),
                         dict(id="cap", expression=f"f<={cap}")])],
        "equations": [dict(id="supply", expression="west=2+f/4"),
                      dict(id="demand", expression="east=9-f"),
                      dict(id="profit", expression="net=(east-west-0.5)*f")]}

models = {"base": route(2), "alt": route(7)}
sources = {}
for n in models:
    p = n + ".solution.candidate."
    for k in ("f","west","east","net"):
        sources[n+"_"+k] = p+"values."+k
    sources[n+"_shadow"] = p+"multipliers.mu_line_cap"
""",
        "运量是否增加、另一档总经营剩余是否高于基准。",
        'v["alt_f"] > v["base_f"], v["alt_net"] > v["base_net"]',
        """
for n, cap in (("base",2), ("alt",7)):
    f = v[n+"_f"]
    spread = 9-2-0.5-1.25*f
    d["independent"][n] = {
        "flow": f-min(cap, max(0, (9-2-0.5)/1.25)),
        "shadow": v[n+"_shadow"]-max(0,spread),
        "profit": v[n+"_net"]-f*spread}
""",
    ),
    "bonds": (
        "跨期预算、借贷、债券价格、内生利率和多户均衡",
        """
例为两户在今天买卖每张明天兑付一元的债券，净供给为零。持券数可为负。
每买一张，今天少消费 P，明天多消费 1。两户把 P 视为给定，净需求为零决定 P。
负持仓今天获得资金，明天须偿还。若按今天的净存款 s 记账，则今天支出 s，
明天收到 R*s，两期预算移项后的存款系数符号相反。数量限制要核对本金和面值单位。

独立检查每期两户消费之和是否等于总禀赋，以及无约束时各户的跨期边际替代率。
""",
        """
def trade(harvest):
    return {
        "kind": "economy.system",
        "variables": [dict(id=z, domain="real", initial=0) for z in ("u","v")]
                     + [dict(id="P", domain="positive", initial=1)],
        "agents": [dict(id="grower", controls=["u"],
                        objective=f"log(8-P*u)+log({harvest}+u)"),
                   dict(id="buyer", controls=["v"], objective="log(28-P*v)+log(12+v)")],
        "equations": [dict(id="clear", expression="u+v=0")]}

models = {"base": trade(24), "alt": trade(40)}
sources = {}
for n in models:
    p = n+".solution.candidate.values."
    for k in ("u","v","P"):
        sources[n+"_"+k] = p+k
    sources[n+"_gross"] = {"op":"div", "args":[1,p+"P"]}
""",
        "债券价格是否上升、种植户的负债面值是否增大。",
        'v["alt_P"] > v["base_P"], max(0,-v["alt_u"]) > max(0,-v["base_u"])',
        """
for n, crop in (("base",24), ("alt",40)):
    p, u, w = (v[n+"_"+k] for k in ("P","u","v"))
    d["independent"][n] = {
        "price": p-(8+28)/(crop+12),
        "grower": (8-p*u)-p*(crop+u),
        "buyer": (28-p*w)-p*(12+w),
        "clear": u+w}
""",
    ),
    "network": (
        "固定系数投入产出、规模报酬不变、零利润、税收返还",
        """
固定配方可用 economy.system。下例工资为 1，一件原料用两小时工，一件成品
用三小时工和四分之一件原料。每件成品另缴费 t，全额返给家庭。两部门均生产，
故价格等于单位成本。家庭给定价格和返还选择最终消费，工时供给固定为 48。

按生产部门列成本，按商品列用途。原料的总产出还要满足中间需求。核对劳动出清，
税费不能占用实物资源。若行业可能停产，需另查零产出分支及单位利润符号。
""",
        """
def industry(t):
    return {
        "kind": "economy.system",
        "variables": [dict(id=k, domain="positive", initial=3)
                      for k in ("p","q","X","Y","c","d")]
                     + [dict(id="T", domain="real", initial=0)],
        "agents": [dict(id="home", controls=["c","d"], objective="3*log(c)+2*log(d)",
                       constraints=[dict(id="budget", expression="p*c+q*d=48+T")])],
        "equations": [dict(id="input", expression="p=2"),
                      dict(id="output", expression=f"q=3+p/4+{t}"),
                      dict(id="tax", expression=f"T={t}*Y"),
                      dict(id="material", expression="X=c+Y/4"),
                      dict(id="final", expression="Y=d"),
                      dict(id="labor", expression="2*X+3*Y=48", check_only=True)]}

models = {"base": industry(0.25), "alt": industry(1.25)}
sources = {n+"_"+k: n+".solution.candidate.values."+k
           for n in models for k in ("p","q","X","Y","c","d","T")}
""",
        "成品总产出是否提高、返还是否增加。",
        'v["alt_Y"] > v["base_Y"], v["alt_T"] > v["base_T"]',
        """
for n, fee in (("base",0.25), ("alt",1.25)):
    x, y, c, t = (v[n+"_"+k] for k in ("X","Y","c","T"))
    d["independent"][n] = {
        "final": y-0.4*48/(3.5+0.6*fee),
        "rebate": t-fee*y,
        "demand": 2*c-0.6*(48+t),
        "labor": 2*x+3*y-48}
""",
    ),
    "game": (
        "纳什博弈、策略互动、定价、共同资源和单边偏离",
        """
例为两家同时选择产量的厂商。每家知道自己的产量会改变售价，因此把逆需求
直接写进各自目标。公共价格方程只用于报告。若改成定价博弈，把需求对自己价格的
依赖写进目标。对称博弈先区分本人和对手，再在求导后利用对称性。

逐家固定对手，核对边际利润、可行边界和可获利偏离。需求有截断时，若先在
正需求支求解，还要与零销量、截断点和其他允许分支比较收益。驻点可能不最优。
""",
        """
def duopoly(cost):
    return {
        "kind": "economy.system",
        "variables": [dict(id=z, domain="real", initial=1) for z in ("x","y","p")],
        "agents": [dict(id="mill", controls=["x"], objective=f"(28-2*(x+y)-{cost})*x",
                        constraints=[dict(id="floor", expression="x>=0")]),
                   dict(id="press", controls=["y"], objective="(28-2*(x+y)-7)*y",
                        constraints=[dict(id="floor", expression="y>=0")])],
        "equations": [dict(id="quote", expression="p=28-2*(x+y)")]}

models = {"base": duopoly(4), "alt": duopoly(24)}
sources = {n+"_"+k: n+".solution.candidate.values."+k
           for n in models for k in ("x","y","p")}
""",
        "售价是否上涨、第二家厂商的产量是否至少翻倍。",
        'v["alt_p"] > v["base_p"], v["alt_y"] >= 2*v["base_y"]',
        """
for n, cost in (("base",4), ("alt",24)):
    x, y, p = (v[n+"_"+k] for k in ("x","y","p"))
    d["independent"][n] = {
        "mill": x-max(0,(28-2*y-cost)/4),
        "press": y-max(0,(28-2*x-7)/4),
        "clear": (28-p)/2-x-y}
""",
    ),
    "investment": (
        "投资、非线性私人约束、税后回报和跨期选择",
        """
家庭选择栽种投入和两期消费。下期按收成比例纳税，税后收入归家庭。
私人预算必须体现投入对自身税额的影响。若预算只扣一个由公共方程定义的税额，
求偏导时该税额固定，会遗漏边际税负。这里仅在报告税收时使用公共方程。

核对当期资源、下期净流量和内部解的边际条件。若有折旧、税款返还或残值，
分别确认承担者与发生时点。检查对数自变量为正，尤其在带习惯或门槛时。
""",
        """
def farm(t):
    return {
        "kind":"economy.system",
        "variables":[dict(id=k, domain="positive", initial=4) for k in ("now","later","seed")]
                    + [dict(id="levy", domain="real", initial=1)],
        "agents":[dict(id="farmer", controls=["now","later","seed"],
                       objective="log(now)+log(later)",
                       constraints=[dict(id="cash", expression="now+seed=32"),
                                    dict(id="yieldnet", expression=f"later=11+(1-{t})*6*sqrt(seed)")])],
        "equations":[dict(id="paid", expression=f"levy={t}*6*sqrt(seed)")]}

models = {"base": farm(0.12), "alt": farm(0.52)}
sources = {n+"_"+k: n+".solution.candidate.values."+k
           for n in models for k in ("now","later","seed","levy")}
""",
        "栽种投入是否减少、下期消费是否增加。",
        'v["alt_seed"] < v["base_seed"], v["alt_later"] > v["base_later"]',
        """
for n, t in (("base",0.12), ("alt",0.52)):
    c, e, z, tax = (v[n+"_"+k] for k in ("now","later","seed","levy"))
    d["independent"][n] = {
        "euler": e/c-(1-t)*3/z**0.5,
        "initial": c+z-32,
        "final": e+tax-11-6*z**0.5,
        "levy": tax-t*6*z**0.5}
""",
    ),
    "budget": (
        "时间预算、工资、机会成本、培训和非劳动收入",
        """
有偿劳动与休闲瓜分总时数。每增加一小时休闲，放弃的是一小时税后工资。
例中休闲效用为 log(2+rest)，可引入辅助变量 joy 并保留常数 2。把目标换成
log(rest) 会改变最优选择。若消去某项时间，先写完整预算，再代入时间约束。

核对工时之和、消费预算、税基和边界。当事人视为外生的定额返还不进入边际工资。
分清补贴收入、筹资扣款和两者抵销后的资源。支出按净购买量计，出售所得为负支出。
""",
        """
def hours(wage):
    return {
        "kind": "optimization.separable",
        "variables": [dict(id="rest", start=4, lower=0, upper=16),
                      dict(id="joy", start=6), dict(id="meal", start=14)],
        "objective": {"rest":{"linear":0}, "joy":{"log":1}, "meal":{"log":2}},
        "constraints": [dict(id="shift", coefficients={"joy":1,"rest":-1},
                             sense="=", rhs=2),
                        dict(id="cash", coefficients={"meal":1,"rest":wage},
                             sense="=", rhs=5+16*wage)]}

models = {"base": hours(1.25), "alt": hours(3.25)}
sources = {n+"_"+k: n+".solution.candidate.values."+k
           for n in models for k in ("rest","joy","meal")}
""",
        "休闲是否增加、餐费是否下降。",
        'v["alt_rest"] > v["base_rest"], v["alt_meal"] < v["base_meal"]',
        """
for n, wage in (("base",1.25), ("alt",3.25)):
    r, m = v[n+"_rest"], v[n+"_meal"]
    d["independent"][n] = {
        "hours": r-min(16,max(0,(5/wage+16-4)/3)),
        "cash": m-wage*(16-r)-5}
""",
    ),
    "contracts": (
        "互斥制度、切换费用、采纳决策和情景分组",
        """
两种采购合同的单价不同，折扣合同另收固定会费。企业先分别优化采购量，再将
两种合同下的最大净收益比较。例中收益为 20*x-x²/2，每档会费下都须比较两种合同。
若采纳取决于家庭福利，须按题意合计工资、利润等收入并统一日期，不能只比企业利润。

每档有多个模型时用 base_ 或 alt_ 加合同名分组，不另设同名 base 或 alt 记录。
数值指标 gt 表示严格大于，返回 1 或 0。另填的 claims 仍须是布尔值或 null。
检验不同档之间是否只改变了题面规定的参数，并核对恰好无差异时的约定。
""",
        """
def order(unit):
    return {
        "kind": "optimization.separable",
        "variables": [dict(id="x", start=1, lower=0)],
        "objective": {"x":{"linear":20-unit, "quadratic":-0.5}},
        "constraints": []}

models, sources = {}, {}
for n, fee in (("base",35), ("alt",60)):
    regular, club = n+"_regular", n+"_club"
    models[regular], models[club] = order(9), order(6)
    suffix = ".solution.checks.objective"
    diff = {"op":"sub", "args":[club+suffix, regular+suffix]}
    gain = {"op":"sub", "args":[diff, fee]}
    sources[n+"_gain"] = gain
    sources[n+"_join"] = {"op":"gt", "args":[gain, 0]}
""",
        "另一档净收益差是否减少、两档选择是否发生变化。",
        'v["alt_gain"] < v["base_gain"], v["alt_join"] != v["base_join"]',
        """
for n, fee in (("base",35), ("alt",60)):
    # 配方得到每种合同下的最优总剩余
    net = ((20-6)**2-(20-9)**2)/2-fee
    d["independent"][n] = {
        "surplus": v[n+"_gain"]-net,
        "choice": v[n+"_join"]-int(net>0)}
""",
    ),
    "accounting": (
        "二次成本、边际价值、利润总额与独立核对",
        """
optimization.separable 的 quadratic 直接乘 x²。边际成本为 k*x 时，利润中
二次项系数是 -k/2。例中厂房已租，租金无论产量多少都要支付。求最优产量可略去
固定租金，但报告利润时须扣回。若企业可以退出并省下租金，须另比较退出分支。

自测时从原始收入、成本、转移和时点重新算总额，检查水平值与边际值的单位。
若用积分或其他等价目标求均衡，报告的经营剩余要从实际收支计算。
判断题按原文处理正负、绝对差和严格不等号，特别留意接近零、基准为零及恰好相等。
""",
        """
def factory(price):
    return {
        "kind": "optimization.separable",
        "variables": [dict(id="x", start=1, lower=0)],
        "objective": {"x":{"linear":price, "quadratic":-3/2}},
        "constraints": []}

models = {"base": factory(7), "alt": factory(11)}
sources = {}
for n in models:
    sources[n+"_x"] = n+".solution.candidate.values.x"
    sources[n+"_profit"] = {"op":"sub", "args":[n+".solution.checks.objective", 15]}
""",
        "另一档利润是否为正、产量是否超过基准两倍。",
        'v["alt_profit"] > 0, v["alt_x"] > 2*v["base_x"]',
        """
for n, p in (("base",7), ("alt",11)):
    d["independent"][n] = {
        "quantity": v[n+"_x"]-max(0,p/3),
        "profit": v[n+"_profit"]-p**2/6+15}
""",
    ),
}


def manual(arm: str = "B") -> dict[str, str]:
    """Return one searchable page per example and a fresh in-memory directory."""
    if arm not in ("B", "C"):
        raise ValueError("Choose arm B or C.")
    pages = {}
    index = [_INTRO.strip()]
    for stem, lesson in _LESSONS.items():
        path = f"modeling/{stem}.md"
        pages[path] = _lesson(*lesson, arm=arm)
        index.append(f"- {path}  {lesson[0]}")
    if arm == "C":
        index.append(
            "\nC 组先核对四项交付，再加入 independent 和 lean_request。"
            "按实际机制另作独立核验，检查证书适用性，参见 checks/independent.md、checks/lean.md。"
        )
    pages["modeling/index.md"] = "\n".join(index) + "\n" + _CHECKLIST
    return pages
