"""五个独立竞争均衡问题及其数值核验。"""

from math import isclose, isfinite, sqrt


def _check(x, y):
    assert isclose(x, y, rel_tol=1e-12, abs_tol=1e-12), (x, y)


def _root(f, lo, hi):
    """在严格递增且连续的区间内求零点。"""
    assert f(lo) < 0 < f(hi)
    for _ in range(80):
        mid = (lo + hi) / 2
        if f(mid) < 0:
            lo = mid
        else:
            hi = mid
    x = (lo + hi) / 2
    _check(f(x), 0)
    return x


def _values(fields, base, alt):
    numbers = {
        prefix + key: value
        for prefix, row in (("base_", base), ("alt_", alt))
        for key, value in zip(fields, row, strict=True)
    }
    assert len(numbers) == 8 and all(isfinite(v) for v in numbers.values())
    return numbers


def _workshops():
    def equilibrium(fee):
        d = sqrt(2 * fee)
        p = sqrt(4 + 2 * 40 + d * d) - 2
        n = p - d
        q = (p * p - d * d) / 2
        profit = (p**3 - d**3) / 6 - fee * n
        assert 0 < n < 8 and 0 < p < 20
        _check((p - n) ** 2 / 2, fee)
        _check(q, n * (p - n / 2))
        _check(q, 40 - 2 * p)
        _check(profit, d * n**2 / 2 + n**3 / 6)
        return p, n, q, profit

    fields = ["price", "mass", "output", "profit"]
    base, alt = equilibrium(2), equilibrium(8)
    p0, n0, q0, net0 = base
    p1, n1, q1, net1 = alt
    assert 0 < n1 < n0 and p1 > p0
    extra = (p1 - p0) * n1
    lost = (n0 - n1) * (p0 - (n0 + n1) / 2)
    _check(q1 - q0, extra - lost)
    truth = [net1 / n1 > net0 / n0, extra > 0.75 * lost]
    assert truth == [True, False]
    return {
        "title": "开工费与作坊去留",
        "prompt": (
            "一批生产同种商品的作坊按成本参数 z 在区间 [0,8] 上以密度 1 连续分布，"
            "作坊总量为 8。每家作坊接受市场单价 p，追求净利润最大。可停工且不发生任何费用，"
            "也可开工并选择产量 q>0，支付总成本 F+zq+q²/2。开工与停工无差异时停工。"
            "没有其他生产者，市场需求量为 max(40−2p,0)。两种情景中的作坊一一对应，"
            "只有每家开工费 F 不同，基准为 2，另一情景为 8。"
            "求市场出清时的单价 price、开工作坊总量 mass、全行业产量 output"
            " 和扣除全部费用后的行业净利润总额 profit。"
        ),
        "fields": fields,
        "claims": [
            "开工费提高后，开工作坊的平均净利润上升。",
            "两种情景都开工的作坊合计增产量，超过仅在基准情景开工的作坊原产量的四分之三。",
        ],
        "truth": truth,
        "values": _values(fields, base, alt),
        "criteria": [
            "各作坊按自己的成本选择产量，并把开工后的净收益与停工收益比较。",
            "按类型密度加总开工作坊的供给，使全行业产量与市场需求一致。",
            "利润只扣实际发生的开工费，比较增产和退出损失时按两种情景中的同一批作坊划分。",
        ],
        "reasoning": (
            "令 d=√(2F)。有利可图的作坊生产 p−z，开工条件是 (p−z)>d。"
            "两档解均满足 0<n=p−d<8。对 z 从 0 到 n 积分，"
            "得 Q=(p²−d²)/2=40−2p，故 p=√(84+d²)−2。供给随价不减而需求在此严格递减。"
            "净利润积分为 Π=(p³−d³)/6−Fn，开工者平均净利润为 Π/n。"
            "以 0、1 表示基准和另一情景，n₁<n₀。留存者增产 n₁(p₁−p₀)，"
            "退出者原产量为 (n₀−n₁)[p₀−(n₀+n₁)/2]。"
        ),
    }


def _ports():
    def equilibrium(rate):
        def shipments(r):
            x = 2 * max(0.8 * r - 1 - 6, 0)
            y = 0.8 * x + r - (21 - 2 * r)
            return x, y

        def gap(r):
            _, y = shipments(r)
            return r + 1 - rate * (20 - rate * y)

        r = _root(gap, 7, 10)
        x, y = shipments(r)
        p, s = 6 + x / 2, 20 - rate * y
        assert 0 < p < 12 and 0 < r < 10.5 and 0 < s < 20
        assert x >= 0 and y > 0 and 0.8 * r <= p + 1 + 1e-12
        _check(x * (0.8 * r - p - 1), 0)
        _check(rate * s, r + 1)
        _check(p, 12 - p + x)
        _check(r + 0.8 * x, 21 - 2 * r + y)
        _check(rate * y, 20 - s)
        _check(p + r - (12 - p + 21 - 2 * r + 20 - s), 0.2 * x + (1 - rate) * y)
        return x, y, r, s

    fields = ["first", "second", "middle", "endprice"]
    rate0, rate1 = 0.5, 0.9
    base, alt = equilibrium(rate0), equilibrium(rate1)
    x0, y0, r0, s0 = base
    x1, y1, r1, s1 = alt
    assert x0 == 0 < x1 and r1 > r0 and s1 < s0
    loss0 = 0.2 * x0 + (1 - rate0) * y0
    loss1 = 0.2 * x1 + (1 - rate1) * y1
    truth = [loss1 > loss0, s0 - s1 > 3 * (r1 - r0)]
    assert truth == [False, True]
    return {
        "title": "鲜果转运与冷链改进",
        "prompt": (
            "甲、乙、丙三港交易同一种鲜果。当地每吨价格依次为 p、r、s，均非负。"
            "本地供给量依次为 p、r、0 吨，需求量依次为 max(12−p,0)、"
            "max(21−2r,0)、max(20−s,0) 吨。只可由甲运往乙、由乙运往丙，乙允许转运。"
            "每段每发出一吨另付运费 1，途中损耗没有残值。甲乙段到货比例为 0.8，"
            "乙丙段为 λ。竞争商人接受各港价格，自选非负发运量，运力不限。"
            "两种情景仅 λ 不同，基准为 0.5，冷链改进后为 0.9。"
            "求各港市场同时出清时，甲乙段的发运吨数 first、乙丙段的发运吨数 second、"
            "乙港单价 middle 和丙港单价 endprice。"
        ),
        "fields": fields,
        "claims": [
            "冷链改进后，两段运输合计损耗的吨数增加。",
            "冷链改进后，丙港每吨降价额超过乙港每吨涨价额的三倍。",
        ],
        "truth": truth,
        "values": _values(fields, base, alt),
        "criteria": [
            "各港按自己的价格确定本地居民需求和本地生产者供给。",
            "实物平衡区分发货与到货，乙港可将本地产出和实际到货用于消费或转运。",
            "商人按每吨发货的实际到货收入与购货、运费之和比较，发货线路零利润，停运线路无正利润。",
        ],
        "reasoning": (
            "记两段发运量为 x、y。若 y=0，丙价至少为 20，乙地供给加到货由本地吸收，"
            "故 r≤7，此时向丙发货有利可图。因此 y>0，λs=r+1。甲不外运时 p=6，"
            "外运时 p=0.8r−1。两档根都在 7<r<10，各地需求均为正，"
            "于是 x=2max(0.8r−7,0)，y=0.8x+3r−21，s=20−λy。"
            "令 r+1−λ(20−λy)=0 即得解。乙港本地净供给随 r 严格增加，甲港发货不减，"
            "而丙港需要的发运量随 r 减少，故根唯一。损耗为 0.2x+(1−λ)y。"
        ),
    }


def _occupations():
    def equilibrium(a):
        def outputs(t):
            return 12 * a * (1.5 - t - t**2 / 2), 12 * (2 * t - t**2 / 2)

        def gap(t):
            x, y = outputs(t)
            return a * (13 - x / 2) * (1 + t) - (12 - y / 2) * (2 - t)

        t = _root(gap, 0.4, 0.8)
        x, y = outputs(t)
        p, r = 13 - x / 2, 12 - y / 2
        wa, wb = a * p, r
        n = 12 * (1 - t)
        payroll = wa * n * (1 + (t + 1) / 2) + wb * (12 - n) * (2 - t / 2)
        assert 0 < n < 12 and p > 0 and r > 0
        assert wa < 2 * wb and 2 * wa > wb
        _check(wa * (1 + t), wb * (2 - t))
        _check(2 * (13 - p), x)
        _check(2 * (12 - r), y)
        _check(payroll, p * x + r * y)
        return n, p, r, payroll

    fields = ["jobs", "price_a", "price_b", "payroll"]
    a0, a1 = 1, 2
    base, alt = equilibrium(a0), equilibrium(a1)
    n0, p0, r0, total0 = base
    n1, p1, r1, total1 = alt
    assert n1 < 6 < n0
    pay_b0, pay_b1 = 2 * r0 * (12 - r0), 2 * r1 * (12 - r1)
    _check(pay_b0, total0 - 2 * p0 * (13 - p0))
    _check(pay_b1, total1 - 2 * p1 * (13 - p1))
    real0 = max(1.5 * a0 * p0, 1.5 * r0) / r0
    real1 = max(1.5 * a1 * p1, 1.5 * r1) / r1
    truth = [pay_b1 > pay_b0, real1 > real0]
    assert truth == [True, False]
    return {
        "title": "技术进步与跨行业择业",
        "prompt": (
            "工人总量为 12，能力指标 z 在 [0,1] 上均匀分布。每人每天只选一个行业，"
            "在甲能提供 1+z 单位有效劳动，在乙能提供 2−z 单位。工人选择日工资较高的行业，"
            "同酬选乙。各业企业自由进入，按本行业每单位有效劳动的统一工资雇工，"
            "没有其他成本。甲每单位有效劳动生产 a 单位产品，乙生产 1 单位。"
            "甲乙产品单价分别为 p、r，外部买方日需求量分别为 2max(13−p,0)、2max(12−r,0)。"
            "所有主体均接受价格和工资。两种情景只有 a 不同，基准为 1，改进后为 2。"
            "求产品和劳动市场同时出清时，甲业工人总量 jobs、甲乙产品单价 price_a 和 price_b、"
            "两业合计日工资总额 payroll。"
        ),
        "fields": fields,
        "claims": [
            "甲业技术进步后，乙业全体工人的日工资总额增加。",
            "甲业技术进步后，以乙产品计量，z=0.5 的工人实际日工资上升。",
        ],
        "truth": truth,
        "values": _values(fields, base, alt),
        "criteria": [
            "企业根据产品价格和每单位有效劳动的产量出价雇工，经营行业没有超额利润。",
            "每名工人比较个人在两业的日收入，据此划分两业就业人群。",
            "分别汇总两业工人的有效劳动并换算成产品供给，使两个产品市场同时出清。",
        ],
        "reasoning": (
            "两业每单位有效劳动的工资为 ap、r。日工资之差 ap(1+z)−r(2−z) 随 z 递增，"
            "设分界为 t，甲业雇用 z>t 的工人，共 12(1−t)。积分得两业产量"
            " X=12a(1.5−t−t²/2)，Y=12(2t−t²/2)。代入 p=13−X/2、r=12−Y/2，"
            "由 ap(1+t)=r(2−t) 求 t。正价格范围内左侧严格递增、右侧严格递减，"
            "两档根均在 (0.4,0.8)。若所有人只在一业，另一业的空缺会使擅长该业的工人转入。"
            "总工资为 pX+rY，乙业工资为 rY。z=0.5 的实际工资为 1.5max(ap,r)/r。"
        ),
    }


def _services():
    def equilibrium(tax):
        h = _root(lambda q: q**3 / (1 + tax) ** 2 + q**2 / 2 - 16, 0, sqrt(32))
        labor = h**2 / 2
        exports = 16 - labor
        m = h**3 / (1 + tax) ** 2
        price = h
        rebate = tax * m
        profit = price * h - labor
        utility = sqrt(m) + sqrt(h)
        assert 0 < labor < 16 and m > 0 and profit > 0
        _check(exports, m)
        _check(sqrt(h / m), (1 + tax) / price)
        _check((1 + tax) * m + price * h, 16 + profit + rebate)
        return price, m, rebate, utility

    fields = ["price", "imports", "rebate", "utility"]
    base, alt = equilibrium(0.2), equilibrium(0.75)
    p0, m0, rebate0, u0 = base
    p1, m1, rebate1, u1 = alt
    assert p1 > p0 and m1 < m0 and rebate1 > rebate0
    truth = [u1 > u0, m1 + rebate1 > m0 + rebate0]
    assert truth == [False, True]
    return {
        "title": "关税返还与非贸易服务",
        "prompt": (
            "小国有总量为 1 的同质家庭，每户固定供给 16 单位劳动，消费进口品 m 和本地服务 h，"
            "效用为 √m+√h，消费量均非负。进口品和专供出口的产品世界单价均为 1，"
            "对外贸易平衡。出口业自由进入，1 单位劳动生产 1 单位出口品。"
            "本地服务不可进出口，服务商总量固定为 1，单家生产 q≥0 单位服务需 q²/2 单位劳动。"
            "劳动可在两业自由流动，是唯一投入。进口按世界价征从价税 t，税款和服务业利润分别均分给各户。"
            "各方均接受市场价格，家庭视分配所得为既定，在预算内追求效用最大。无其他收支、储蓄或借贷。"
            "两种情景只改变 t，基准为 0.2，另一情景为 0.75。求竞争均衡下服务单价 price、"
            "进口总量 imports、每户收到的关税返还 rebate 和每户效用 utility。"
        ),
        "fields": fields,
        "claims": [
            "关税提高后，家庭的均衡效用提高。",
            "关税提高后，家庭购买进口品的含税总支出增加。",
        ],
        "truth": truth,
        "values": _values(fields, base, alt),
        "criteria": [
            "劳动可跨业流动，出口生产和服务商的用工决策须与同一工资相容。",
            "家庭按含税进口价选择消费，在收入中计入服务利润和按户返还的税款。",
            "本地服务的供需与两业用工同时平衡，出口收入按世界价格支付进口货款。",
        ],
        "reasoning": (
            "两种消费均有正需求，贸易平衡要求有出口，出口业零利润使工资为 1。"
            "服务商最大化 pq−q²/2，出清时 p=q=h，利润为 h²/2。"
            "家庭预算为 (1+t)m+ph=16+h²/2+tm，右端的利润和返还在选择时给定。"
            "效用最大化要求 √(h/m)=(1+t)/p，故 m=h³/(1+t)²。"
            "服务业用工 h²/2，剩余劳动生产的出口品与进口等量，故 h³/(1+t)²+h²/2=16。"
            "左侧在正半轴严格递增，解唯一。返还额为 tm，含税进口支出为 m+tm。"
        ),
    }


def _certificates():
    def equilibrium(a):
        # 先检验凭证自由弃置、凭证价格为零的候选均衡。
        material = (40 + 2 * 2 + 5) / (2 + 2 + 1)
        credit = 0.0
        x, y = 2 * (material - 2), material - 5
        if y < a * (x + y):
            quantity = (20 - (1 - a) * 2 - a * 5) / (0.5 + (1 - a) ** 2 / 2 + a**2)
            x, y = (1 - a) * quantity, a * quantity
            material = 2 + x / 2
            credit = 5 + y - material
        price = material + a * credit
        assert x > 0 and y > 0 and credit >= 0 and y + 1e-12 >= a * (x + y)
        _check(credit * (y - a * (x + y)), 0)
        _check(x, 2 * (material - 2))
        _check(y, material + credit - 5)
        _check(x + y, 40 - 2 * price)
        _check(price * (x + y), material * x + (material + credit) * y)
        return price, x, y, credit

    def profits(row):
        p, x, y, _ = row
        earnings = p * (x + y) - (2 * x + x**2 / 4) - (5 * y + y**2 / 2)
        _check(earnings, x**2 / 4 + y**2 / 2)
        return earnings

    fields = ["price", "virgin", "recycled", "credit"]
    a0, a1 = 0.15, 0.45
    base, alt = equilibrium(a0), equilibrium(a1)
    p0, x0, y0, k0 = base
    p1, x1, y1, k1 = alt
    assert k0 == 0 < k1 and y0 > a0 * (x0 + y0)
    assert x0 > x1 and y1 > y0 and p1 > p0
    truth = [p1 - p0 < (a1 * k1 - a0 * k0) / 2, profits(alt) > profits(base)]
    assert truth == [True, False]
    return {
        "title": "再生料凭证的价格传导",
        "prompt": (
            "原生料和再生料完全等质，同价交易。两类原料各有总量为 1 的同质厂商。"
            "单家原生厂供给 x 吨的成本为 2x+x²/4，单家再生厂供给 y 吨的成本为 5y+y²/2，"
            "产量均非负。每生产一吨再生料，生产者另获一张可单独出售的凭证。"
            "加工商自由进入，每吨任一种原料均可无成本加工成一吨成品。"
            "无论用哪种原料，每吨成品都须缴销 a 张凭证。凭证可分割，可免费作废，不可结转，无其他来源和用途。"
            "各市场完全竞争，成品单价为 p 时需求为 max(40−2p,0) 吨。"
            "两种情景仅 a 不同，基准为 0.15，另一情景为 0.45。求均衡成品单价 price、"
            "原生料总产量 virgin、再生料总产量 recycled 和每张凭证市价 credit。"
        ),
        "fields": fields,
        "claims": [
            "提高缴销要求后，每吨成品的涨价额不足加工商每吨成品凭证支出增量的一半。",
            "提高缴销要求后，两类原料厂商的合计利润上升。",
        ],
        "truth": truth,
        "values": _values(fields, base, alt),
        "criteria": [
            "两类厂商面对同一原料价格，只有再生厂在生产时额外取得可出售的凭证。",
            "加工商按全部成品缴销凭证，竞争使成品单价恰好覆盖原料和凭证的单位成本。",
            "原料总供给满足成品需求，凭证总量必须足够缴销，若有剩余则凭证价格为零。",
        ],
        "reasoning": (
            "令原料价为 b、凭证价为 k。两类厂商的供给分别为 x=2max(b−2,0)、y=max(b+k−5,0)。"
            "令 Q=x+y，出清要求 p=20−Q/2=b+ak，k≥0，y≥aQ，k(y−aQ)=0。"
            "先令 k=0，解 2(b−2)+b−5=40−2b，两类供给均为正。若凭证足够即成立。"
            "若不足，则 y=aQ、x=(1−a)Q，b=2+x/2，k=5+y−b。"
            "代入得 Q=[20−2(1−a)−5a]/[1/2+(1−a)²/2+a²]，须检验 k>0。"
            "两档各只有一个可行分支。每吨缴证支出为 ak，原料厂合计利润为 x²/4+y²/2。"
        ),
    }


def build():
    items = [_workshops(), _ports(), _occupations(), _services(), _certificates()]
    assert all(sum(item["truth"]) == 1 for item in items)
    assert sum(item["truth"][0] for item in items) in (2, 3)
    return items
