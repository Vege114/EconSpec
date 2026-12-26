from fractions import Fraction as F
from math import isfinite, isqrt


def _question(title, prompt, fields, claims, truth, criteria, reasoning, base, alt):
    assert len(fields) == len(set(fields)) == 4
    assert len(claims) == len(truth) == 2 and sum(truth) == 1
    assert len(criteria) == 3
    values = {
        prefix + field: float(case[field])
        for prefix, case in (("base_", base), ("alt_", alt))
        for field in fields
    }
    assert len(values) == 8 and all(isfinite(x) for x in values.values())
    return {
        "title": title,
        "prompt": prompt,
        "fields": fields,
        "claims": claims,
        "truth": truth,
        "values": values,
        "criteria": criteria,
        "reasoning": reasoning,
    }


def _franchise_case(limit):
    intercept, slope, cost, handling = map(F, (42, 2, 6, 4))
    margin = intercept - cost - handling
    joint_optimum = margin / (2 * slope)
    wholesale_optimum = margin / (4 * slope)
    cutoff = F(isqrt(limit // slope))
    assert slope * cutoff**2 == limit
    sales = min(joint_optimum, max(wholesale_optimum, cutoff))
    wholesale = intercept - handling - 2 * slope * sales
    price = intercept - slope * sales
    retail_gross = (price - handling - wholesale) * sales
    fee = min(F(limit), retail_gross)
    profit = (wholesale - cost) * sales + fee
    cs = slope * sales**2 / 2
    assert 0 < sales < intercept / slope and wholesale >= cost
    assert retail_gross == slope * sales**2 and 0 <= fee <= retail_gross
    assert profit > 0 and profit + retail_gross - fee == (price - cost - handling) * sales
    left = min(cutoff, joint_optimum)
    assert profit >= margin * left - slope * left**2
    if cutoff <= joint_optimum:
        right = max(cutoff, wholesale_optimum)
        assert profit >= margin * right - 2 * slope * right**2 + limit
    return {"wholesale": wholesale, "fee": fee, "sales": sales, "profit": profit, "cs": cs}


def _franchise():
    base, alt = _franchise_case(72), _franchise_case(162)
    assert base["fee"] == 72 and alt["fee"] < 162
    truth = [
        alt["sales"] / base["sales"] > alt["fee"] / base["fee"],
        alt["cs"] - base["cs"] > alt["profit"] - base["profit"],
    ]
    assert truth == [False, True]
    return _question(
        "加盟费的融资上限",
        "一家生产商通过唯一的零售商销售产品。销售 q 件时，终端单价为 p=42−2q 元，q 可连续取值于 [0,21]。"
        "生产商每件成本 6 元，零售商每件另付 4 元销售费用。生产商先提出每件批发价 w≥6 元和一次性加盟费 F 元。"
        "加盟费须全额预付，受零售商融资限制，0≤F≤L。货款和销售费用可在售后结算。若零售商拒绝合同，双方利润均为零。"
        "接受后零售商自行决定销量，按实销量进货，无差异时接受合同。双方均最大化自身利润。"
        "比较两个独立市场，仅加盟费上限 L 从基准的 72 元提高至备选的 162 元。"
        "求子博弈精炼均衡下的批发价 wholesale、实际加盟费 fee、终端销量 sales 和含加盟费的生产商利润 profit。",
        ["wholesale", "fee", "sales", "profit"],
        [
            "上限提高后，销量的百分比增幅大于实际加盟费的百分比增幅。",
            "上限提高后，终端消费者剩余的增加额超过生产商利润的增加额。",
        ],
        truth,
        [
            "零售商接受合同后按批发价和单位销售费用决定销量，加盟费不随销量变化。",
            "生产商收取加盟费时兼顾零售商的参与意愿和预付能力。",
            "生产商选择批发价时计入销量对可收加盟费的影响，并比较不同收费约束下的利润。",
        ],
        "正销量时零售商最大化 (38−w−2q)q−F，故 w=38−4q，扣费前利润为 2q²。"
        "w≥6 使可实施的销量为 0≤q≤8。生产商取 F=min(L,2q²)，利润为 (32−4q)q+F。"
        "令 t=√(L/2)。在 q≤t 时利润为 32q−2q²，在 q≥t 时为 32q−4q²+L，"
        "两段在 t 处连续，顶点分别为 8 和 4。故最优 q=min(8,max(4,t))，利润为正，优于不成交。"
        "按逆需求曲线算得消费者剩余为 q²。",
        base,
        alt,
    )


def _gap_case(limit):
    curvature = F(2, 3) + F(1, 4)
    total = F(40 - 6) / (2 * curvature)
    gap = min(F(limit), F(30, 2))
    qa = (30 + total - gap) / 3
    qb = total - qa
    pa, pb = 60 - 2 * qa, 30 - qb
    revenue_a = pa * qa
    profit = revenue_a + pb * qb - 6 * total - total**2 / 4
    cs = qa**2 + qb**2 / 2
    assert 0 < pa < 60 and 0 < pb < 30 and qa > 0 and qb > 0
    assert pa - pb == gap and abs(gap) <= limit
    assert (limit - gap) * (30 - 2 * gap) == 0 and 30 - 2 * gap >= 0
    assert profit == 34 * total - curvature * total**2 + (30 * gap - gap**2) / 3
    assert cs == total**2 / 3 + (30 - gap) ** 2 / 6
    return {"pa": pa, "pb": pb, "profit": profit, "cs": cs, "revenue_a": revenue_a}


def _price_gap():
    base, alt = _gap_case(4), _gap_case(20)
    assert base["pa"] - base["pb"] == 4 and alt["pa"] - alt["pb"] < 20
    truth = [
        base["cs"] - alt["cs"] > alt["profit"] - base["profit"] > 0,
        alt["revenue_a"] > base["revenue_a"],
    ]
    assert truth == [True, False]
    return _question(
        "两地定价的价差限制",
        "同一家独家供应商在甲、乙两地销售同一商品，顾客只能在本地购买，不能转售。"
        "甲地单价为 p甲 元时需求量为 (60−p甲)/2 件，乙地单价为 p乙 元时需求量为 30−p乙 件。"
        "供应商必须同时报价并满足全部需求，甲地报价在 [0,60] 元内，乙地报价在 [0,30] 元内，价格和数量均连续。"
        "两地合计销售 Q 件的总成本为 6Q+Q²/4 元。供应商选择两地单价使总利润最大，但两报价之差的绝对值不得超过 D 元。"
        "两个独立情景仅有 D 不同，基准为 4 元，备选为 20 元。"
        "求甲地单价 pa、乙地单价 pb、供应商总利润 profit 和两地消费者剩余之和 cs，均以元计。",
        ["pa", "pb", "profit", "cs"],
        [
            "放宽价差限制后，两地消费者剩余之和的减少额超过供应商利润的增加额。",
            "放宽价差限制后，供应商在甲地的销售收入增加。",
        ],
        truth,
        [
            "供应商按两地销量之和承担生产成本，两地收入分别按各自实际价格计算。",
            "供应商联合选择两地报价，需判断价差上限是否限制了最优报价。",
            "消费者剩余按两地各自的需求曲线和成交价分别计算后加总。",
        ],
        "记 d=p甲−p乙，甲、乙销量分别为 x、y。由需求关系得 x=(30+Q−d)/3，y=Q−x。"
        "将两地收入减去总成本，得利润 34Q−(11/12)Q²+(30d−d²)/3。"
        "先仅保留 |d|≤D，两项严格凹二次式分别在 Q=34/(11/6)、d=min(15,D) 处最大。"
        "两种情景代回均为正销量且单价在报价区间内，故也是原问题唯一最优解。"
        "两地合计消费者剩余为 x²+y²/2，甲地销售收入为 (60−2x)x。",
        base,
        alt,
    )


def _capacity_case(capacity):
    k = F(capacity)
    switch = 46 - 2 * k
    x_bound = (50 - k) / 2
    x_free = F(27)
    assert 0 < x_bound < switch < x_free < 40
    bound_profit = (50 - k - x_bound) * x_bound
    free_profit = (27 - x_free / 2) * x_free
    assert bound_profit != free_profit
    x = x_bound if bound_profit > free_profit else x_free
    y = min(k, (46 - x) / 2)
    price = 60 - x - y
    first, second = (price - 10) * x, (price - 14) * y
    assert first == max(bound_profit, free_profit)
    assert first > (50 - switch - k) * switch
    assert 0 < y <= k and 46 - x - 2 * y >= 0
    assert (k - y) * (46 - x - 2 * y) == 0
    return {"x": x, "y": y, "first_profit": first, "second_profit": second}


def _capacity():
    base, alt = _capacity_case(11), _capacity_case(13)
    assert base["y"] == 11 and alt["y"] < 13
    truth = [
        alt["y"] < base["y"],
        alt["first_profit"] > base["first_profit"],
    ]
    assert truth == [True, False]
    return _question(
        "后行厂商的产能扩张",
        "两厂生产同质原料。甲厂先公开承诺产量 x 吨，乙厂观察后选产量 y 吨，双方都不能再调整。"
        "全部产量在同一市场售出，统一成交价为每吨 60−x−y 元。甲、乙的每吨生产成本分别为 10 元和 14 元，无其他成本。"
        "甲厂产能为 40 吨，乙厂产能为 K 吨。各厂可在零与自身产能之间连续选量，均最大化自身利润，所有条件为双方所知。"
        "比较两个独立情景，仅乙厂已有产能 K 从基准的 11 吨提高到备选的 13 吨，扩容费用不计入本期。"
        "求子博弈精炼均衡中的甲厂产量 x、乙厂产量 y、甲厂利润 first_profit 和乙厂利润 second_profit，利润以元计。",
        ["x", "y", "first_profit", "second_profit"],
        [
            "乙厂扩容后，乙厂实际产量反而减少。",
            "乙厂扩容后，甲厂的利润增加。",
        ],
        truth,
        [
            "乙厂观察到甲厂的产量后，按剩余需求和自己的产能选择产量。",
            "甲厂承诺产量时预见乙厂可能满产，也可能主动留出闲置产能，并比较两种情况下可得的最高利润。",
            "两厂用合计实际产量确定共同成交价，分别扣除自身的生产成本。",
        ],
        "给定 x，乙厂最大化 (46−x−y)y，因 x≤40，最优 y=min(K,(46−x)/2)。"
        "当 x≤46−2K 时甲厂利润为 (50−K−x)x，当 x≥46−2K 时为 (27−x/2)x。"
        "两段各自严格凹，顶点分别为 (50−K)/2 和 27，在两个情景下都落在各自区间内部。"
        "比较 (50−K)²/4 与 27²/2，选较高利润对应的承诺产量。"
        "代回乙厂反应函数，按共同价格 p=60−x−y 算得乙厂利润 (p−14)y。",
        base,
        alt,
    )


def _menu_case(share):
    def value(q):
        return 4 * q - q**2 / 2

    low, high, unit = map(F, (3, 5, 4))
    weight = low - (high - low) * share / (1 - share)
    ql, qh = 4 - unit / weight, 4 - unit / high
    tl = low * value(ql)
    th = high * value(qh) - (high - low) * value(ql)
    ul = low * value(ql) - tl
    uh = high * value(qh) - th
    profit = (1 - share) * (tl - unit * ql) + share * (th - unit * qh)
    usage = (1 - share) * ql + share * qh
    utility = (1 - share) * ul + share * uh
    assert 0 < ql < qh < 4 and 0 < tl < th
    assert ul == 0 > low * value(qh) - th
    assert uh == high * value(ql) - tl > 0
    assert weight * (4 - ql) == high * (4 - qh) == unit
    assert profit == (
        (1 - share) * (weight * value(ql) - unit * ql) + share * (high * value(qh) - unit * qh)
    )
    return {
        "low_q": ql,
        "high_fee": th,
        "high_net": uh,
        "profit": profit,
        "usage": usage,
        "utility": utility,
    }


def _menu():
    base, alt = _menu_case(F(1, 4)), _menu_case(F(2, 5))
    truth = [
        alt["usage"] > base["usage"],
        alt["utility"] > base["utility"],
    ]
    assert truth == [False, True]
    return _question(
        "私人偏好与服务套餐",
        "独家培训机构面对两类学员。高类型占比为 a，偏好参数 θ=5，其余为低类型，θ=3。"
        "学员知道自己的类型，机构只知道占比。上课 q 小时并交总费 T 元的净效用为 θ(4q−q²/2)−T 元，不参加为零。"
        "机构每提供一小时课程成本为 4 元，无其他成本。机构按学员自报的类型各设计一个确定套餐，"
        "时长 q 可连续取值于 [0,4]，T≥0，允许提供零时长零收费的套餐。每人至多选一个套餐，不可转让。"
        "机构最大化人均利润，须使两类学员如实申报都不劣于冒报或退出，无差异时按实参加。"
        "两个独立情景只改变 a，基准为 1/4，备选为 2/5。求低类型课时 low_q、高类型总费 high_fee、"
        "每名高类型的净效用 high_net 及按全体潜在学员计算的机构人均利润 profit。",
        ["low_q", "high_fee", "high_net", "profit"],
        [
            "高类型占比提高后，全体潜在学员的人均课时增加。",
            "高类型占比提高后，全体潜在学员的人均净效用增加。",
        ],
        truth,
        [
            "两个套餐同时满足两类学员的参加意愿和如实申报意愿。",
            "确定低类型课时时，机构计入该套餐对高类型愿意支付的总费的影响。",
            "计算机构人均利润和全体学员的人均结果时，使用各情景相应的类型占比。",
        ],
        "令 v(q)=4q−q²/2，低、高类型课时分别为 l、h。两类申报约束相加推出 l≤h。"
        "低类型净效用至少为零，高类型净效用至少比低类型多 2v(l)。"
        "因 v(h)≥v(l)，同时取这两个下界满足其余约束，且使收费最大，故总费依次为 3v(l)、5v(h)−2v(l)。"
        "令 b=3−2a/(1−a)，人均利润为 (1−a)[bv(l)−4l]+a[5v(h)−4h]。"
        "两个情景均有 b>1，两项的唯一顶点 l=4−4/b、h=4−4/5 满足 0<l<h<4。"
        "人均课时为 (1−a)l+ah，人均净效用为 2av(l)。",
        base,
        alt,
    )


def _wage_case(floor):
    floor = F(floor)
    kink = floor - 4
    low_qty = min(kink, (56 - floor) / 4)
    high_qty = max(kink, F(56 - 4, 6))
    assert 0 < low_qty <= kink <= high_qty < 20
    low_profit = (56 - floor - 2 * low_qty) * low_qty
    high_profit = (52 - 3 * high_qty) * high_qty
    assert low_profit != high_profit
    employment = low_qty if low_profit > high_profit else high_qty
    wage = max(floor, 4 + employment)
    applicants = wage - 4
    price = 56 - 2 * employment
    profit = (price - wage) * employment
    worker_net = employment * (wage - (4 + wage) / 2)
    cs = employment**2
    surplus = cs + profit + worker_net
    assert profit == max(low_profit, high_profit) > 0
    assert 0 < employment <= applicants <= 20 and floor <= wage <= 24
    assert worker_net == employment / applicants * (wage - 4) ** 2 / 2
    assert surplus == 56 * employment - employment**2 - employment * (4 + wage) / 2
    return {"employment": employment, "wage": wage, "worker_net": worker_net, "surplus": surplus}


def _wage():
    base, alt = _wage_case(6), _wage_case(19)
    assert base["wage"] > 6 and alt["employment"] < alt["wage"] - 4
    truth = [
        alt["surplus"] > base["surplus"],
        alt["employment"] > base["employment"],
    ]
    assert truth == [False, True]
    return _question(
        "统一工资与随机录用",
        "当地唯一雇主也是产品的唯一卖家。工人总量为 20，按连续人口计。工人的保留工资 r 均匀分布于 [4,24] 元。"
        "企业自行确定统一工资 w∈[m,24] 元和雇用量 n。所有 r≤w 的工人都应聘，应聘无成本。"
        "雇用量不能超过应聘量，人数有余时在全部应聘者中等概率随机录用。录用者净收益为 w−r，未录用者为零。"
        "每单位用工生产一件产品，全部产品按每件 56−2n 元售出，除工资外无成本。企业最大化利润。"
        "比较两个独立情景，仅最低工资 m 从基准的 6 元提高到备选的 19 元。"
        "求实际雇用量 employment、工资 wage、全体工人预期净收益之和 worker_net，"
        "以及消费者剩余、企业利润和工人预期净收益合计的总剩余 surplus，金额均以元计。",
        ["employment", "wage", "worker_net", "surplus"],
        [
            "提高最低工资后，总剩余上升。",
            "提高最低工资后，实际雇用量增加。",
        ],
        truth,
        [
            "企业在满足最低工资的同时须吸引足够多的应聘者，允许只录用其中一部分。",
            "选择用工量时，企业同时考虑扩大产量对产品价格的影响和增加用工对统一工资的影响。",
            "随机录用时按整个应聘人群的保留工资分布计算录用者的预期净收益。",
        ],
        "工资为 w 时有 w−4 单位工人应聘。给定正用工量 n，最低可行工资为 max(m,4+n)。"
        "在 0≤n≤m−4 上利润为 (56−m−2n)n，在 m−4≤n≤20 上利润为 (52−3n)n。"
        "将各段顶点 (56−m)/4 和 52/6 分别限制到相应区间，再比较两段最大利润。"
        "随机录用使每单位录用者的预期保留工资为 (4+w)/2，工人预期净收益之和为 n(w−4)/2。"
        "消费者剩余为 n²，加上企业利润与工人预期净收益即为总剩余。",
        base,
        alt,
    )


def build():
    questions = [_franchise(), _price_gap(), _capacity(), _menu(), _wage()]
    assert len(questions) == 5 and sum(q["truth"][0] for q in questions) in (2, 3)
    return questions
