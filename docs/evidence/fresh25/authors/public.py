"""公共经济、环境、交通与规制的五个独立数值问题。"""

from math import isclose, isfinite, log, sqrt


def _close(a, b):
    return isclose(a, b, abs_tol=1e-11, rel_tol=1e-12)


def _question(title, prompt, fields, claims, truth, results, criteria, reasoning):
    assert len(fields) == len(set(fields)) == 4
    assert len(claims) == len(truth) == len(results) == 2
    assert sum(truth) == 1 and len(criteria) == 3
    values = {}
    for prefix, row in zip(("base_", "alt_"), results):
        for key in fields:
            value = row[key]
            assert type(value) in (int, float) and isfinite(value)
            values[prefix + key] = value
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


def _county(cap):
    # 补助尚未封顶、补助已固定和恰好用足额度三个区间的候选解。
    def marginal_cost(offset, weight):
        a = 1 + offset / 20
        return (a + sqrt(a * a + weight / 5)) / 2

    m = marginal_cost(0, 30)
    x = 24 / m
    if x > 2 * cap:
        m = marginal_cost(-cap, 30)
        x = 12 / m
        if x < 2 * cap:
            x = 2 * cap
            m = marginal_cost(cap, 18)
    y = 18 / m
    grant = min(x / 2, cap)
    z = x + y - grant
    assert min(x, y, z, grant) > 0 and grant <= cap
    assert _close(m, 1 + z / 20) and _close(18 / y, m)
    if x == 2 * cap:
        assert m / 2 < 12 / x < m
    else:
        assert _close(12 / x, m / 2 if x < 2 * cap else m)
    net = 12 * log(x) + 18 * log(y) - z - z * z / 40
    return {"care": x, "senior": y, "local": z, "net": net, "grant": grant}


def _grant_question():
    a, b = _county(5), _county(8)
    assert _close(a["grant"], 5) and b["grant"] < 8 and b["grant"] > a["grant"]
    truth = [b["senior"] < a["senior"], b["net"] - a["net"] > b["grant"] - a["grant"]]
    assert truth == [True, False]
    return _question(
        "托育配套补助与县级筹资",
        "某县在一年内决定托育支出 x>0、养老支出 y>0 和地方自筹额 z≥0，金额均以百万元计，可连续取值。"
        "上级按托育实际支出的一半拨款，但拨款总额最多为 C。养老没有补助。全部支出恰由上级拨款和地方自筹支付。"
        "两项服务给本县带来的总收益为 12 ln(x)+18 ln(y)，本县筹集 z 的总成本（含本金和筹资损失）为 z+z²/40。"
        "县政府最大化总收益减地方筹资总成本，拨款由上级负担。"
        "基准下 C=5，另一情景仅将 C 提至 8，两种情景独立决策。"
        "求最优托育支出 care、养老支出 senior、地方自筹额 local 和本县净收益 net，均以百万元计。",
        ["care", "senior", "local", "net"],
        [
            "提高补助上限后，养老支出下降。",
            "提高补助上限后，本县净收益的增加额大于上级实际拨款的增加额。",
        ],
        truth,
        (a, b),
        [
            "实际拨款受托育支出和拨款上限共同约束，地方自筹额覆盖两项支出的余额。",
            "县政府增支托育时考虑封顶前后地方承担的份额不同，并允许支出恰好用足补助额度。",
            "养老支出完全由地方承担，最优支出反映地方筹资成本随自筹额上升而增加。",
        ],
        "代入 z=x+y−min(x/2,C)，净收益严格凹，因为 z 凸且筹资成本递增凸。记 m=1+z/20。"
        "养老选择满足 y=18/m。若 x<2C，托育的地方边际成本为 m/2，故 x=24/m，z=30/m。"
        "若 x>2C，则 x=12/m，z=30/m−C。若 x=2C，则 z=C+18/m，还需 m/2≤12/x≤m。"
        "各段将 z 代入 m 取正根，并检验所属区间。C=5 时在折点，C=8 时补助未封顶。"
        "将最优支出和自筹额代回收益与总成本之差即可。",
    )


def _wetland(p):
    discount = 0.9
    low, high = 6, 18
    late_cost = 8
    high_target = high - late_cost
    x = ((10 - 9) + discount * ((1 - p) * low + p * late_cost)) / (1 + discount * (1 - p))
    q_low = max(x, low - late_cost)
    q_high = max(x, high_target)
    assert 0 < x == q_low < q_high < 12
    assert low - x < late_cost and _close(high - q_high, late_cost)
    assert _close(10 - x - 9 + discount * ((1 - p) * (low - x) + p * late_cost), 0)

    def continuation(slope, q):
        return slope * q - q * q / 2 - late_cost * (q - x)

    expected = (1 - p) * q_low + p * q_high
    value = (
        10 * x
        - x * x / 2
        - 9 * x
        + discount * ((1 - p) * continuation(low, q_low) + p * continuation(high, q_high))
    )
    later = (1 - p) * (q_low - x) + p * (q_high - x)
    assert _close(expected, x + later)
    return {
        "early": x,
        "flood_add": q_high - x,
        "area": expected,
        "value": value,
        "late_spend": late_cost * later,
    }


def _wetland_question():
    a, b = _wetland(0.25), _wetland(0.75)
    truth = [b["late_spend"] > a["late_spend"], b["early"] / b["area"] > a["early"] / a["area"]]
    assert truth == [True, False]
    return _question(
        "水情揭晓前后的湿地修复",
        "一块 12 公顷的退化湿地可分两期修复，面积可连续选择。第一期初先修复 x 公顷，每公顷花费 9 万元。"
        "第二期初观察到水位后，可按每公顷 8 万元的成本追加修复。已修复的面积不可撤销且不退化，两期累计不超过 12 公顷。"
        "当期施工立即生效。按万元计，第一期生态收益为 10x−x²/2，第二期按累计修复面积 Q 产生收益 sQ−Q²/2，"
        "高水位时 s=18，低水位时 s=6。两期后无残值。管理者最大化两期收益减施工费的期望现值，第二期折现因子为 0.9。"
        "高水位概率在基准中为 1/4，在另一独立情景中为 3/4，其他条件不变，决策前已知各自概率。"
        "求首期修复面积 early、高水位下第二期追加面积 flood_add、期初预计的最终面积 area（均为公顷），以及期望净现值 value（万元）。",
        ["early", "flood_add", "area", "value"],
        [
            "高水位概率上升后，第二期施工费的期望值增加。",
            "高水位概率上升后，首期修复面积与期望最终面积之比上升。",
        ],
        truth,
        (a, b),
        [
            "首期选择发生在观察水位之前，第二期可以根据水位分别决定追加量。",
            "第二期收益按累计面积计算，施工费只对新增面积收取，已修复的湿地必须保留。",
            "首期投入的价值同时反映当期净收益和两种水位下折现后的后续净收益。",
        ],
        "对给定的 x，第二期选择 Q∈[x,12] 最大化 sQ−Q²/2−8(Q−x)，故 Q=min(12,max(x,s−8))。"
        "设高水位概率为 p。在 0<x<10 时，低水位维持 x，高水位补至 10。"
        "首期多修一公顷，低水位下后续边际收益为 6−x，高水位下节省施工费 8。"
        "于是 1−x+0.9[(1−p)(6−x)+8p]=0，两组根均在该区间。可行集凸，原目标对各期面积严格凹，故解唯一。"
        "高水位追加 10−x，期望最终面积为 x+p(10−x)。净现值为 x−x²/2+0.9[(1−p)(6x−x²/2)+p(130−8(10−x))]。",
    )


def _roads(toll):
    r = max(0, (11 - 3 * toll) / 2)
    u = (10 - r) / 3
    v = 6 - u - r
    oa, bd = 2 + u + r, 2 + 2 * (v + r)
    upper, lower, link = oa + 12, 10 + bd, oa + 1 + bd
    cost = min(upper, lower, link + toll)
    assert u > 0 and v > 0 and r >= 0 and _close(u + v + r, 6)
    assert _close(cost, upper) and _close(cost, lower)
    assert _close(link + toll, cost) if r > 0 else link + toll > cost
    minutes = u * upper + v * lower + r * link
    assert _close(minutes, 6 * cost - toll * r)
    return {"direct": u, "link": r, "cost": cost, "minutes": minutes, "revenue": toll * r}


def _road_question():
    a, b = _roads(2.5), _roads(5)
    truth = [b["cost"] < a["cost"], b["revenue"] > a["revenue"]]
    assert truth == [True, False]
    return _question(
        "联络道收费与拥堵分流",
        "每个早高峰有 6 千辆车从 O 到 D。只有三条单向路线 O→A→D、O→B→D 和 O→A→B→D。"
        "流量可连续分割，以千辆计。对每一路段，f 指经过该段的全部车辆流量。"
        "各段通行时间以分钟计，OA 为 2+f，BD 为 2+2f，AD 为 12，OB 为 10，AB 为 1。"
        "仅 AB 每车收费 t 元，每辆车的时间价值均为每分钟 1 元。司机视路况为给定，选择时间成本与通行费之和最低的路线。"
        "均衡时所有有车行驶的路线均达到最低广义成本，允许某条路线无人使用。"
        "基准下 t=2.5，另一独立情景仅改为 t=5。"
        "求均衡中走 O→A→D 的流量 direct、走 AB 的流量 link（均为千辆）、每车最低广义成本 cost（元）及所有车实际行驶的总时间 minutes（千车分钟）。",
        ["direct", "link", "cost", "minutes"],
        [
            "提高收费后，均衡中的每车最低广义成本下降。",
            "提高收费后，联络道每个早高峰的通行费收入增加。",
        ],
        truth,
        (a, b),
        [
            "各路线的流量之和等于固定出行量，计算拥堵时将共用同一路段的车流相加。",
            "司机比较含通行费的广义成本，使用的路线成本相同，闲置路线没有更低的成本。",
            "总行驶时间按各路线的车流和实际耗时汇总，通行费只计入货币支出。",
        ],
        "依题中路线顺序记流量为 u、v、r，和为 6。广义成本依次为 14+u+r、12+2(v+r)、5+u+2v+3r+t。"
        "令前两条路线等成本，得 u=(10−r)/3，v=6−u−r。第三条相对第一条的成本差为 (2r−11+3t)/3，"
        "故 r=max(0,(11−3t)/2)。两组均有 u,v>0，并满足第三条路线的使用条件。"
        "OA、BD 上的时间均严格递增，两段流量又唯一决定三条路线流量，故均衡流量唯一。"
        "总实际时间为 6 倍最低广义成本减 tr，早高峰收费收入为 tr 千元。",
    )


def _lighting(income):
    incomes = (18, 30, income)
    weights = (1, 2, 1)
    shifts = (2, 6, 8)

    def prices(g):
        return [w * m / ((1 + w) * g + h) for m, w, h in zip(incomes, weights, shifts)]

    lo, hi = 0, sum(incomes) / 5
    assert sum(prices(lo)) > 5 > sum(prices(hi))
    for _ in range(90):
        mid = (lo + hi) / 2
        if sum(prices(mid)) > 5:
            lo = mid
        else:
            hi = mid
    g = (lo + hi) / 2
    rates = prices(g)
    private = [m - r * g for m, r in zip(incomes, rates)]
    assert g > 0 and min(private) > 0 and min(rates) > 0
    assert _close(sum(rates), 5)
    assert _close(sum(private) + 5 * g, sum(incomes))
    for c, r, w, h in zip(private, rates, weights, shifts):
        assert _close(w / (g + h), r / c)
    return {
        "light": g,
        "rate_a": rates[0],
        "bill_c": rates[2] * g,
        "private_b": private[1],
        "private_a": private[0],
        "utility_b": log(private[1]) + 2 * log(g + 6),
    }


def _lighting_question():
    a, b = _lighting(20), _lighting(32)
    truth = [b["private_a"] > a["private_a"], b["utility_b"] > a["utility_b"]]
    assert truth == [False, True]
    return _question(
        "庭院照明的个性化分摊",
        "三户人家共用庭院照明，亮度 G≥0 可连续调整，每单位亮度耗费 5 元。三户享受同一亮度，按各自每单位分摊价 p_i>0 支付 p_i G 元。"
        "各户将剩余收入用于单价为 1 元的私人品，消费量记为 c_i>0。第 i 户的效用为 ln(c_i)+b_i ln(G+h_i)。"
        "按甲、乙、丙的顺序，b 为 (1,2,1)，h 为 (2,6,8)，收入为 (18,30,M) 元。"
        "每户将自己的分摊价视为给定，在预算内选择最喜欢的亮度。均衡要求三户各自最喜欢的亮度一致，且三个单位分摊价之和等于单位成本。"
        "基准下 M=20，另一独立情景仅将 M 提至 32。"
        "求均衡亮度 light、甲的单位分摊价 rate_a（元）、丙的照明总账单 bill_c（元）及乙的私人品消费量 private_b。",
        ["light", "rate_a", "bill_c", "private_b"],
        ["丙收入提高后，甲的私人品消费量增加。", "丙收入提高后，乙的效用提高。"],
        truth,
        (a, b),
        [
            "各户享受的照明亮度相同，每户在给定个人分摊价下权衡私人品和照明。",
            "各户的单位分摊价共同覆盖单位照明成本，分摊价可以随收入情景调整。",
            "各户实际支付的账单等于个人单位分摊价乘以共同亮度，私人消费由扣除该账单后的收入决定。",
        ],
        "以 m_i 表示收入，将 c_i=m_i−p_i G 代入效用。内点最优要求 b_i/(G+h_i)=p_i/c_i，"
        "即 p_i=b_i m_i/[(1+b_i)G+h_i]，给定价格的目标严格凹。"
        "要使三户都选零亮度，所需单位分摊价之和至少为各户 b_i m_i/h_i 之和，两种情景都超过 5。"
        "正亮度下三项价格之和随 G 严格递减且趋于零，令其等于 5 得唯一均衡。"
        "按各户的均衡价格计算账单及私人消费，并将乙的消费和共同亮度代回效用比较。",
    )


def _contract(p):
    low, high = 2, 5
    gap = high - low
    ql = 18 / (1 + low)
    qh = 18 / (1 + high + gap * p / (1 - p))
    rent = gap * qh * qh / 2
    tl = low * ql * ql / 2 + rent
    th = high * qh * qh / 2
    assert ql > qh > 0 and tl > th > 0
    assert _close(tl - low * ql * ql / 2, rent) and rent > 0
    assert _close(th - high * qh * qh / 2, 0)
    assert _close(th - low * qh * qh / 2, rent)
    assert tl - high * ql * ql / 2 < 0
    assert _close(18 - (1 + low) * ql, 0)
    assert _close((1 - p) * (18 - (1 + high) * qh), p * gap * qh)
    quality = p * ql + (1 - p) * qh
    payment = p * tl + (1 - p) * th
    payoff = p * (18 * ql - ql * ql / 2 - tl) + (1 - p) * (18 * qh - qh * qh / 2 - th)
    assert _close(payoff, 18 * quality - (p * ql**2 + (1 - p) * qh**2) / 2 - payment)
    return {
        "high_q": qh,
        "low_pay": tl,
        "mean_q": quality,
        "payoff": payoff,
        "payment": payment,
        "rent": rent,
    }


def _contract_question():
    a, b = _contract(0.25), _contract(0.5)
    truth = [b["payment"] < a["payment"], b["rent"] < a["rent"]]
    assert truth == [False, True]
    return _question(
        "环卫采购中的私人成本信息",
        "市政府向一家企业采购可核实的环卫服务质量 q≥0，支付 T≥0，二者均可连续选择。金额以万元计。"
        "政府净收益为 18q−q²/2−T，企业利润为 T−θq²/2。企业私下知道自身成本参数 θ，低成本型为 2，高成本型为 5。"
        "政府只知道低成本型的概率 p，事先承诺按企业报告的两种类型分别给出确定的质量和付款。"
        "企业可拒绝并获零利润。政府最大化期望净收益，要求每种类型如实报告的利润均不低于拒绝或谎报所得，平局时企业接受并如实报告。"
        "基准下 p=1/4，另一独立情景仅改为 p=1/2，两种情景分别设计合同。"
        "求最优合同中高成本型的质量 high_q、低成本型的付款 low_pay（万元），以及签约前的期望质量 mean_q 和政府期望净收益 payoff（万元）。",
        ["high_q", "low_pay", "mean_q", "payoff"],
        [
            "低成本型出现的概率提高后，政府的期望付款下降。",
            "低成本型出现的概率提高后，低成本企业如实报告时获得的利润减少。",
        ],
        truth,
        (a, b),
        [
            "每种类型都可拒绝合同，也可按另一种类型的合同履约，比较利润时使用企业的真实成本。",
            "政府设计两档质量和付款时考虑高成本合同对低成本企业隐瞒信息所得利润的影响。",
            "政府按类型概率汇总各档服务收益减实际付款后的净收益。",
        ],
        "用 L、H 标识低、高成本型，令 U_i 为如实报告利润。两条不谎报约束等价于 "
        "3q_H²/2≤U_L−U_H≤3q_L²/2，故 q_L≥q_H。给定有序质量，满足参与约束的最低付款取 U_H=0、U_L=3q_H²/2。"
        "因此 T_H=5q_H²/2，T_L=q_L²+3q_H²/2。政府目标化为 "
        "p(18q_L−3q_L²/2)+(1−p)(18q_H−3q_H²)−3p q_H²/2。"
        "该式严格凹，分别优化得 q_L=18/3、q_H=18/[6+3p/(1−p)]，两组都满足严格排序和非负条件。"
        "代回付款公式，并按 p 和 1−p 分别加权计算期望质量及政府净收益。",
    )


def build():
    return [
        _grant_question(),
        _wetland_question(),
        _road_question(),
        _lighting_question(),
        _contract_question(),
    ]
