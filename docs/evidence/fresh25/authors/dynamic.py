import itertools
from fractions import Fraction as F
from math import isclose, isfinite, sqrt


def _values(base, alt):
    assert len(base) == 4 and list(base) == list(alt)
    values = {
        f"{prefix}_{name}": float(value)
        for prefix, case in (("base", base), ("alt", alt))
        for name, value in case.items()
    }
    assert len(values) == 8 and all(isfinite(v) for v in values.values())
    return values


def _close(x, y):
    return isclose(x, y, rel_tol=1e-12, abs_tol=1e-12)


def _state_prices():
    def solve(a):
        total = (4, 8, 12)
        endow = (a, 2, 8)
        pa = (F(1, 2), F(3, 10), F(1, 5))
        pb = pa[::-1]
        assert sum(pa) == sum(pb) == 1
        share = [F(e, t) for e, t in zip(endow, total)]
        assert all(0 < s < 1 for s in share)
        aa = sum(p * s for p, s in zip(pa, share))
        ab = sum(p * s for p, s in zip(pb, share))
        w = ab / (1 - aa + ab)
        assert 0 < w < 1 and w == w * aa + (1 - w) * ab
        raw = [(w * p + (1 - w) * r) / t for p, r, t in zip(pa, pb, total)]
        q = [v / sum(raw) for v in raw]
        assert sum(q) == 1 and min(q) > 0
        wealth = sum(p * t for p, t in zip(q, total))
        wa = sum(p * e for p, e in zip(q, endow))
        wb = wealth - wa
        assert wa == w * wealth and wb > 0
        ca = [wa * p / price for p, price in zip(pa, q)]
        cb = [wb * p / price for p, price in zip(pb, q)]
        assert min(ca + cb) > 0
        assert all(x + y == t for x, y, t in zip(ca, cb, total))
        assert sum(p * (x - e) for p, x, e in zip(q, ca, endow)) == 0
        assert sum(p * y for p, y in zip(q, cb)) == wb
        return {"low_price": q[0], "basket": q[1] + 4 * q[2], "net_low": ca[0] - a, "high_b": cb[2]}

    base, alt = solve(1), solve(F(7, 2))
    truth = [base["basket"] > 1 > alt["basket"], alt["high_b"] < F(3, 4) * base["high_b"]]
    assert truth == [True, False]
    return {
        "title": "异质信念下的状态证券定价",
        "prompt": (
            "明天有低、中、高三种产出状态，消费品总禀赋依次为(4,8,12)。甲的禀赋为(a,2,8)，"
            "其余归乙。甲对三种状态的主观概率为(0.5,0.3,0.2)，乙为(0.2,0.3,0.5)。"
            "两人只在明天消费，各自最大化消费量自然对数的主观期望。今天有三种状态证券，"
            "各只在对应状态交付一单位消费品。双方按竞争价格自由交易，净买入支出不得为正，"
            "各状态最终消费须为正，市场出清。以各状态均交付一单位的无风险证券为计价单位。"
            "基准a=1，另一情景仅将a改为3.5。求低产状态证券价格 low_price，按低、中、高"
            "顺序交付(0,1,4)的组合价格 basket，甲净买入低产状态证券的数量 net_low"
            "（负值表示净卖出），以及乙在高产状态的消费量 high_b。"
        ),
        "fields": list(base),
        "claims": [
            "重新分配低产状态的禀赋后，该组合的价格从高于无风险证券价格变为低于它。",
            "乙在高产状态的消费量较基准下降超过四分之一。",
        ],
        "truth": truth,
        "values": _values(base, alt),
        "criteria": [
            "两人各按自己的主观概率安排各状态消费，交易预算以各自禀赋的市值为限。",
            "各状态消费之和等于该状态总禀赋，三种证券价格之和等于一。",
            "组合按交付量计价，甲的低产状态净买入量扣除其在该状态的原有禀赋。",
        ],
        "reasoning": (
            "记总禀赋为T，甲的禀赋为e，两人的概率为p、r。价格q下甲的财富为W甲=q·e，"
            "乙同理。对数效用严格凹，甲在状态s的最优消费为p_s W甲/q_s，乙相应使用r。"
            "令w为甲占总财富的比例，逐状态出清给出q_s正比于[w p_s+(1−w)r_s]/T_s。"
            "记A=Σp_s e_s/T_s，B=Σr_s e_s/T_s，则w=wA+(1−w)B，唯一解为"
            "B/(1−A+B)，在0和1之间。将价格归一到总和为一，组合价格为q中+4q高，"
            "甲净买入为其低产消费减a。"
        ),
    }


def _research():
    def solve(k):
        def choices(e):
            good = (1 + e) / 2
            bad = (1 - e) / 2
            return max(0, 10 * good - 2 * bad), max(0, 10 * bad - 2 * good)

        def profit(e):
            h, l = choices(e)
            return (h * h + l * l) / 4 - k * e**3 / 3

        cut = 2 / 3
        inner = 36 / k
        corner = (18 + sqrt(18**2 + 48 * k)) / (2 * k)
        candidates = [0, cut, 1]
        if 0 < inner < cut:
            candidates.append(inner)
        if cut < corner < 1:
            candidates.append(corner)
        e = max(candidates, key=profit)
        assert 0 < e < 1 and all(profit(e) > profit(x) for x in candidates if x != e)
        h, l = choices(e)
        assert h > 0 and l >= 0 and _close(3 * (h - l), k * e**2)
        assert (l > 0) == (e < cut)
        cost = k * e**3 / 3
        gross = 0.0
        for theta, matched, mismatched in ((10, h, l), (-2, l, h)):
            for prob, q in (((1 + e) / 2, matched), ((1 - e) / 2, mismatched)):
                gross += 0.5 * prob * (theta * q - q * q / 2)
        assert _close(gross - cost, profit(e)) and profit(e) > profit(0)
        return {"effort": e, "low_output": l, "fee": cost, "gain": profit(e) - profit(0)}

    base, alt = solve(72), solve(40)
    truth = [alt["fee"] < base["fee"], alt["gain"] > 2 * base["gain"]]
    assert truth == [False, True]
    return {
        "title": "市场调研精度与停产选择",
        "prompt": (
            "一家风险中性企业面对未知的市场状况。旺市和淡市各有一半概率，分别对应θ=10和θ=−2。"
            "企业先选调研强度e∈[0,1]，支付调研费 k e³/3，随后观察一个报旺或报淡的信号。"
            "在每一种真实状况下，信号报对的概率都是(1+e)/2。企业只根据信号决定连续产量q≥0，"
            "再得知真实状况，取得未扣调研费的利润 θq−q²/2。企业最大化事前预期净利润。"
            "基准k=72，另一情景仅将k降为40。求最优调研强度 effort，收到报淡信号时的最优产量"
            " low_output，实际调研费 fee，以及相对于不调研且事前最优定产的预期净利润增量 gain。"
        ),
        "fields": list(base),
        "claims": [
            "调研成本系数降低后，企业实际支付的调研费也下降。",
            "调研相对于不调研带来的预期净利润增量超过基准的两倍。",
        ],
        "truth": truth,
        "values": _values(base, alt),
        "criteria": [
            "分别根据信号更新市场状况的概率，按条件期望利润决定产量。",
            "调研强度在观察信号前统一选择，计入报淡后可停产的选择和调研费用。",
            "调研的净收益以没有信息时企业自行选择的最优固定产量为比较基准。",
        ],
        "reasoning": (
            "两种信号各占一半。由贝叶斯法则，报旺、报淡后θ的条件均值分别为4+6e和4−6e。"
            "最优产量为均值的正部，记为h、l，条件最优毛利润为相应产量平方的一半。"
            "事前净利润为(h²+l²)/4−ke³/3。不调研时产量4，利润8。"
            "在e≤2/3段，净利润导数为e(36−ke)，在e≥2/3段为12+18e−ke²。"
            "比较区间内驻点、分界点与两端点的净利润，取唯一最大者，减去8即为增量。"
        ),
    }


def _storage():
    def solve(cap):
        keep = F(4, 5)
        unit = F(1, 2)
        harvest = (16, 10, 3)
        spot = [20 - x for x in harvest]
        a = 2 + keep**2
        b = keep * spot[1] - spot[0] - unit
        c = keep * spot[2] - spot[1] - unit
        det = a * a - keep**2
        assert det > 0
        x = min(cap, (a * b + keep * c) / det)
        y = (c + keep * x) / a
        sold = [harvest[0] - x, harvest[1] + keep * x - y, harvest[2] + keep * y]
        prices = [20 - q for q in sold]
        assert min(prices) > 0 and min(sold) > 0
        assert sum(sold) + (1 - keep) * (x + y) == sum(harvest)
        margins = [keep * later - now - unit for now, later in itertools.pairwise(prices)]
        assert 0 < x <= cap and y > 0 and margins[1] == y
        assert margins[0] >= x and (cap - x) * (margins[0] - x) == 0
        profit = sum(m * s - F(1, 2) * s**2 for m, s in zip(margins, (x, y)))
        assert profit == F(1, 2) * (x**2 + y**2) + (margins[0] - x) * x
        return {"stock1": x, "stock2": y, "price3": prices[2], "profit": profit}

    base, alt = solve(1), solve(3)
    truth = [alt["stock2"] > base["stock2"], alt["profit"] > base["profit"]]
    assert truth == [True, False]
    return {
        "title": "易损粮食的跨期仓储与库容扩建",
        "prompt": (
            "某地连续三期的新粮供给依次为16、10、3，均全部上市。各期消费者的逆需求为"
            " p=20−Q，Q为当期消费量，p为每单位粮价。只有仓储商能跨期存粮。仓储商完全相同，"
            "总质量为1，均按已知的各期价格交易并最大化总利润，不贴现。前两期均可从现货市场"
            "买粮入库，单个仓储商每期入库s≥0的仓储费为s/2+s²/2，次期仅剩0.8s，全部上市，"
            "也可按市价购回再存。每家第一期入库上限为K，第二期不限，期初无存粮，第三期末不留粮。"
            "基准K=1，另一情景仅将K提高到3，仓储商无需另付扩建费。求竞争均衡下第一、二期"
            "入库总量 stock1、stock2，第三期粮价 price3 及仓储业三期合计净利润 profit。"
        ),
        "fields": list(base),
        "claims": [
            "放宽第一期库容限制提高了第二期入库总量。",
            "仓储业在扩建后的三期合计净利润高于基准。",
        ],
        "truth": truth,
        "values": _values(base, alt),
        "criteria": [
            "各期现货出清区分新粮、上一期存粮扣损后的到货量与本期入库量。",
            "仓储商以市场价格比较跨期售粮收入、购粮支出与仓储成本，并遵守第一期库容限制。",
            "利润按两次入库的实际买卖收入和费用合计，卖出后购回的粮食也按当期价格结算。",
        ],
        "reasoning": (
            "记两期入库量为x、y，留存率d=0.8。出清给出p₁=4+x，p₂=10−dx+y，p₃=17−dy。"
            "按给定价格，每期入库的净利润为(dp下一期−p当期−0.5)s−s²/2。"
            "两期边际利润代入价格后为3.5−Ax+dy与3.1+dx−Ay，A=2+d²。"
            "均衡两期入库均为正，第二式为零，第一式在x<K时为零、在x=K时非负。"
            "代出y=(3.1+dx)/A后第一式严格递减，故x为K与(3.5A+3.1d)/(A²−d²)"
            "的较小者。两式在各自入库量为零时均为正，排除了其他边界。按均衡价格合计利润。"
        ),
    }


def _search():
    def solve(first_benefit):
        beta, delta, offer, top, regular = 0.9, 0.2, 0.8, 10, 2
        k = 1 - beta + beta * delta
        d = k * (first_benefit - regular)

        def surplus(r):
            return offer * (top - r) ** 2 / (2 * top)

        def gap(r):
            return k * (r - regular) - beta * surplus(r) + beta * delta * (d + surplus(r + d))

        lo, hi = 0, top - d
        assert gap(lo) < 0 < gap(hi)
        for _ in range(90):
            mid = (lo + hi) / 2
            if gap(mid) < 0:
                lo = mid
            else:
                hi = mid
        r = (lo + hi) / 2
        a = r + d
        assert 0 < r < a < top and _close(gap(r), 0)
        v0 = (a + surplus(a)) / (1 - beta)
        v1 = (regular + surplus(r) / k) / (1 - beta)

        def employed(w):
            return (w + beta * delta * v0) / k

        def accept_prob(x):
            return offer * (1 - x / top)

        for t, benefit, v in ((a, first_benefit, v0), (r, regular, v1)):
            reject = benefit + beta * v1
            p = accept_prob(t)
            assert 0 < p < 1 and _close(employed(t), reject)
            assert _close(v, (1 - p) * reject + p * employed((t + top) / 2))
        p0, p1 = accept_prob(a), accept_prob(r)
        wait = (1 - p0) / p1
        wage = p0 * (a + top) / 2 + (1 - p0) * (r + top) / 2
        assert _close(wait, (1 - p0) * (1 + (1 - p1) / p1))
        assert (r + top) / 2 < wage < (a + top) / 2
        return {"first": a, "later": r, "wait": wait, "wage": wage}

    base, alt = solve(4), solve(8)
    truth = [
        alt["first"] > base["first"] and alt["later"] < base["later"],
        alt["wage"] < base["wage"],
    ]
    assert truth == [True, False]
    return {
        "title": "失业补助期限与再就业保留工资",
        "prompt": (
            "一名风险中性劳动者最大化无限期工资和失业补助的期望贴现和，月贴现因子为0.9。"
            "每个求职月初以0.8的概率收到一个月薪在[0,10]上均匀分布的工作邀约，各月独立，"
            "邀约当月有效。接受即当月上班，月薪固定，在岗时不求职。每个工作月末（含首月）"
            "独立地以0.2的概率失业，失业则次月重新开始一轮求职。拒绝或没有邀约时，当月只领补助，"
            "下月继续求职。每轮首月补助为B，以后各月为2。在保留工资处接受。基准B=4，另一情景"
            "仅将B提高到8。求每轮首月和其后求职月的保留工资 first、later，以及从本轮首月起至"
            "首次上班前领取补助的期望月数 wait（上班当月不计）和本轮最终接受的月薪期望 wage。"
        ),
        "fields": list(base),
        "claims": [
            "提高首月补助使首月保留工资上升，后续求职月的保留工资下降。",
            "从每轮求职开始看，最终接受的月薪期望低于基准。",
        ],
        "truth": truth,
        "values": _values(base, alt),
        "criteria": [
            "就业价值计入当月工资和未来可能失业后重新获得首月补助资格的价值。",
            "两类求职月份拒绝邀约后的下一期均进入普通补助阶段，无邀约月份也会领补助。",
            "等候月数只计未就业月份，入职月薪按首月和后续月份分别被接受的工资分布加权。",
        ],
        "reasoning": (
            "写β=0.9、δ=0.2、k=1−β+βδ。首月、后续月在邀约前的价值为U、V，"
            "首月、后续月的保留工资为a、r。就业价值J(w)=(w+βδU)/k。"
            "由J(a)=B+βV、J(r)=2+βV得a=r+d，d=k(B−2)。阈值在(0,10)时，"
            "记H(t)=0.8(10−t)²/20，邀约带来的期望价值增量为H(t)/k。"
            "因此U=J(a)+H(a)/k，V=J(r)+H(r)/k。消去价值后得"
            "k(r−2)−βH(r)+βδ[d+H(r+d)]=0。左边在[0,10−d]严格递增且两端异号，"
            "所得内点满足原价值方程，贴现保证最优价值唯一。令p(t)=0.8(1−t/10)，"
            "领取补助的期望月数为[1−p(a)]/p(r)，平均入职月薪为"
            "p(a)(10+a)/2+[1−p(a)](10+r)/2。"
        ),
    }


def _policy():
    def solve(r):
        beta, weight, slope = F(4, 5), F(1, 4), F(1, 2)
        shock, natural2 = F(2, 5), 1
        # 当第一期利率为零时，第一期缺口和通胀均是第二期缺口的线性函数。
        gap_slope = 1 + slope
        pi_slope = slope * (gap_slope + beta)
        linear = (slope * r + shock) * pi_slope + weight * r * gap_slope
        quadratic = pi_slope**2 + weight * gap_slope**2 + beta * (slope**2 + weight)
        z = min(natural2, -linear / quadratic)
        x = r + gap_slope * z
        pi2 = slope * z
        pi1 = beta * pi2 + slope * x + shock
        rate1 = r + z + pi2 - x
        rate2 = natural2 - z
        assert rate1 == 0 and rate2 >= 0
        assert x == z - (rate1 - pi2 - r) and z == -(rate2 - natural2)
        loss = pi1**2 + weight * x**2 + beta * (pi2**2 + weight * z**2)
        dx = 2 * (slope * pi1 + weight * x)
        dz = 2 * beta * (slope * pi1 + slope * pi2 + weight * z)
        mu1 = -dx
        mu2 = -(1 + slope) * dx - dz
        assert mu1 > 0 and mu2 >= 0 and mu1 * rate1 == mu2 * rate2 == 0
        assert loss > 0 and loss == pi1**2 + weight * x**2 + F(2, 5) * z**2
        return {"gap1": x, "inflation1": pi1, "rate2": rate2, "loss": loss}

    base, alt = solve(-1), solve(F(-7, 2))
    truth = [base["rate2"] > alt["rate2"] > 0, base["inflation1"] > 0 > alt["inflation1"]]
    assert truth == [False, True]
    return {
        "title": "利率下限与央行跨期承诺",
        "prompt": (
            "一个完全预见的经济体有两期，产出缺口x、通胀率π、名义政策利率i和自然实际利率r"
            "均以百分点计。每期t=1,2满足需求关系 x_t=x_(t+1)−(i_t−π_(t+1)−r_t)"
            " 与定价关系 π_t=0.8π_(t+1)+0.5x_t+u_t。第三期起x与π均为0。"
            "已知r_2=1，成本冲击u_1=0.4、u_2=0。央行在第一期开始时可信地承诺两期利率，"
            "均不得为负。目标是最小化总损失 π_1²+0.25x_1²+0.8(π_2²+0.25x_2²)。"
            "基准r_1=−1，另一情景仅将r_1降至−3.5。求最优承诺下的第一期产出缺口 gap1、"
            "第一期通胀率 inflation1、第二期名义政策利率 rate2 及总损失 loss。"
        ),
        "fields": list(base),
        "claims": [
            "第一期自然实际利率下调后，第二期政策利率低于基准但仍为正。",
            "第一期通胀率由基准下的正值转为负值。",
        ],
        "truth": truth,
        "values": _values(base, alt),
        "criteria": [
            "由终端条件和两期需求关系确定两期产出缺口，第一期实际利率扣除第二期通胀。",
            "第二期通胀会传入第一期定价，成本冲击仅在第一期直接出现。",
            "央行同时权衡两期损失，选择的两期名义利率都须满足下限。",
        ],
        "reasoning": (
            "记x=x₁、z=x₂、r=r₁、u=0.4，则π₂=0.5z，π₁=0.5x+0.4z+u，"
            "i₂=1−z，i₁=r+1.5z−x。总损失L=π₁²+0.25x²+0.4z²严格凸，"
            "可行域为x≤r+1.5z、z≤1。先取第一项约束等号，在该直线上损失对z的导数为"
            "1.9r+4.57z+2.3u，故z取1与−(1.9r+2.3u)/4.57的较小者。"
            "两种情景下均有L_x=x+0.4z+u<0，第一项约束的乘子为−L_x>0，"
            "第二项乘子为−(1.5L_x+L_z)，非负且仅在z=1时可为正，故该候选解全局唯一。"
        ),
    }


def build():
    questions = [_state_prices(), _research(), _storage(), _search(), _policy()]
    assert all(sum(q["truth"]) == 1 for q in questions)
    assert sum(q["truth"][0] for q in questions) == 3
    return questions
