"""五个独立的静态家庭决策问题。"""

from math import isclose, isfinite, sqrt


def _equal(a, b):
    return isclose(a, b, rel_tol=1e-12, abs_tol=1e-12)


def _decreasing_zero(f, lo, hi):
    assert f(lo) > 0 > f(hi)
    for _ in range(90):
        mid = (lo + hi) / 2
        if f(mid) > 0:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def _question(title, prompt, fields, base, alt, claims, truth, criteria, reasoning):
    assert len(set(fields)) == len(fields) == len(base) == len(alt) == 4
    assert len(claims) == len(truth) == 2 and sum(truth) == 1
    assert len(criteria) == 3
    values = {
        prefix + name: value
        for prefix, result in (("base_", base), ("alt_", alt))
        for name, value in zip(fields, result)
    }
    assert all(isfinite(v) for v in values.values())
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


def _housing():
    def solve(k):
        def accounts(d):
            r = 2 + 48 / (d + 2)
            c = k * d + d * d / 4
            return r, c, 100 - c - 2 * r

        def slope(d):
            r, _, surplus = accounts(d)
            dr = -48 / (d + 2) ** 2
            return 5 * (-k - d / 2 - 2 * dr) / surplus - 2 * dr / r

        assert min(accounts(0)[2], accounts(10)[2]) > 0
        d = _decreasing_zero(slope, 0, 10)
        r, c, surplus = accounts(d)
        h = 2 + 2 * surplus / (5 * r)
        z = 3 * surplus / 5
        assert 0 < d < 10 and h > 2 and z > 0
        assert _equal(r * h + c + z, 100)
        assert _equal(2 * z, 3 * r * (h - 2))
        assert _equal(k + d / 2, 48 * h / (d + 2) ** 2)
        return d, 10 * h, r * h, c

    base, alt = solve(1), solve(5)
    fixed_move_cost = (5 - 1) * base[0]
    truth = [
        alt[2] < base[2],
        fixed_move_cost - (alt[3] - base[3]) > fixed_move_cost / 2,
    ]
    assert truth == [False, True] and alt[1] < base[1] and alt[3] > base[3]
    return _question(
        "通勤涨价与住宅面积",
        "一家人按百元计账，每月预算为 100。家庭选择住处距工作地的距离 d（0 至 10 公里）和住房面积 h（以 10 平方米为一单位，h≥2）。"
        "沿线任一位置都能租到所需面积。每单位面积的月租为 2+48/(d+2) 百元，全家的月通勤支出为 kd+d²/4 百元。"
        "余款 z≥0 用于其他消费，也以百元计。家庭最大化 (h−2)²z³，距离与面积均可连续选择。"
        "基准情景 k=1，另一情景 k=5，其余条件不变。求最优通勤距离 distance（公里）、住房面积 area（平方米）、"
        "全屋月租 rent 和月通勤支出 commute（两笔支出均以百元计）。",
        ["distance", "area", "rent", "commute"],
        base,
        alt,
        [
            "另一情景下家庭支付的月租总额低于基准情景。",
            "若维持基准住址，通勤涨价会增加一笔月支出。重新选址抵消了这笔增支的一半以上，仅计通勤费。",
        ],
        truth,
        [
            "租金按整套住宅的面积支付，家庭只从超过最低面积的部分获得额外住房效用。",
            "家庭在同一笔月预算内支付租金和通勤费，余款才能用于其他消费。",
            "家庭可以同时调整面积和距离，选址须权衡远离工作地节省的租金和增加的通勤费。",
        ],
        "记单位租金为 r，通勤费为 c，扣掉最低住房和通勤后的收入为 D=100−c−2r。"
        "固定 d 时家庭把 D 的 2/5 用于额外住房，故 h=2+2D/(5r)，z=3D/5。"
        "代回后对数效用除常数外是 5ln D−2ln r。D 严格凹且两端为正，ln r 为凸函数，因而目标严格凹。"
        "两档下导数 5D′/D−2r′/r 均在左端为正、右端为负，唯一零点满足 c′=−hr′。"
        "面积换算为 10h 平方米，租金为 rh。按基准距离不动时通勤费将增加 4 倍基准距离。",
    )


def _bargain():
    def solve(w):
        budget = 36
        g = ((6 + 2) / 2) ** 2
        total = budget - g + 8 * sqrt(g) - 6 - 5
        x = w * total - 6 * sqrt(g) + 6
        if x < 0:
            x = 0.0
            g = (1 + sqrt((budget - 5 + 1) * w / (2 - w))) ** 2
        y = budget - x - g
        a = x + 6 * sqrt(g) - 6
        b = y + 2 * sqrt(g) - 5
        assert x >= 0 and min(y, g, a, b) > 0
        assert _equal(x + y + g, budget)
        dx, dy = w / a, (1 - w) / b
        assert _equal((3 * dx + dy) / sqrt(g), dy)
        assert _equal(dx, dy) if x > 0 else dx < dy
        return x, y, g, b

    base, alt = solve(3 / 5), solve(1 / 5)
    truth = [
        alt[1] - base[1] > base[0] - alt[0],
        alt[3] >= (4 / 5) * (alt[3] + alt[0] + 6 * sqrt(alt[2]) - 6),
    ]
    assert truth == [True, False] and base[0] > 0 == alt[0]
    return _question(
        "家庭隔音改造的议价分配",
        "同住的甲、乙协商分配 36 个货币单位，分别用于甲的私人消费 x、乙的私人消费 y 和两人共用的隔音改造 g。"
        "三项支出均为非负实数，合计不能超过 36，双方不能另作转账。达成协议后，甲的效用为 x+6√g，乙的效用为 y+2√g。"
        "若不达成协议，两人效用分别为 6 和 5。用 A、B 表示各自相对未达成协议的效用增量。"
        "两人从 A、B 均为正的方案中选取使 A^w·B^(1−w) 最大的方案。"
        "甲的议价权重 w 在基准情景为 3/5，在另一情景为 1/5，其他条件相同。"
        "求甲私人支出 first、乙私人支出 second、改造支出 shared 和乙的效用增量 gain。",
        ["first", "second", "shared", "gain"],
        base,
        alt,
        [
            "甲的议价权重降低后，乙的私人支出增加额超过甲的私人支出减少额。",
            "甲的议价权重降低后，乙获得的效用增量占两人效用增量之和的比重达到八成或以上。",
        ],
        truth,
        [
            "比较协议时，双方各自扣除未达成协议时能获得的效用，并且都从协议中获益。",
            "改造给双方带来效用，但家庭预算中只支付一次改造费用。",
            "双方的私人支出都有零下限，议价结果不能靠负的私人支出来实现。",
        ],
        "预算用尽。固定 g 时增量总和 S=36−g+8√g−11，若私人支出都为正，对数目标的最优分配为 A=wS、B=(1−w)S。"
        "此时选择使 S 最大的 √g=4，再由 x=A−6√g+6 检验可行性。较低权重下此解要求 x<0。"
        "检验 x=0 的情形，令 t=√g−1，则 A=6t，B=32−t²，对数目标的驻点给出 t²=32w/(2−w)。"
        "此处 y>0 且 w/A<(1−w)/B，从乙转给甲不能改进目标。"
        "代入 y=36−g−x 后，两项增量的加权对数和在可行域内严格凹，满足这些边际条件即为唯一最优。",
    )


def _nutrition():
    def solve(p):
        # a、b 是两项营养在最低支出问题中的边际价值。
        a, b = (3 * p - 5) / 11, (20 - p) / 11
        only_second = 2 * b / a < 1 / 3
        if only_second:
            a = 2 * 5 / 3
            b = (5 - a) / 3
        cost = 4 * 12 * (a * a * b / 4) ** 0.25
        protein, fiber, z = cost / (2 * a), cost / (4 * b), cost / 4
        x = 0.0 if only_second else (3 * protein - fiber) / 11
        y = (4 * fiber - protein) / 11
        assert x >= 0 and min(y, z, a, b) > 0
        assert _equal(4 * x + y, protein) and _equal(x + 3 * y, fiber)
        assert _equal(p * x + 5 * y + z, cost)
        assert _equal((protein * protein * fiber * z) ** 0.25, 12)
        assert _equal(2 * z / protein, a) and _equal(z / fiber, b)
        assert _equal(a + 3 * b, 5)
        assert _equal(4 * a + b, p) if x > 0 else 4 * a + b < p
        return x, y, cost, a

    base, alt = solve(6), solve(16)
    truth = [
        (16 - 6) * base[0] < 2 * (alt[2] - base[2]),
        alt[3] > 2 * base[3],
    ]
    assert truth == [False, True] and base[0] > 0 == alt[0]
    return _question(
        "搭配食品的最低生活费",
        "一家人购买甲、乙两种食品和其他消费品。甲每份提供 4 单位蛋白质和 1 单位膳食纤维，乙每份提供 1 单位蛋白质和 3 单位膳食纤维。"
        "用 A、B 依次表示获得的蛋白质和膳食纤维总量，z 表示其他消费支出（元）。家庭效用为 (A²Bz)^(1/4)。"
        "所有购买量和支出均可连续取非负值。乙每份 5 元，甲每份在基准情景为 6 元，在另一情景为 16 元，其他条件相同。"
        "求效用至少达到 12 时，使总支出最低的甲、乙份数 mix_a、mix_b 和最低总支出 cost（元）。"
        "若另免费提供 t 单位蛋白质供自用，家庭可重新选择整个篮子，记此时最低总支出为 E(t)。"
        "另求从零开始免费供应蛋白质时每单位的边际节省 saving，即 −E′(0+)。",
        ["mix_a", "mix_b", "cost", "saving"],
        base,
        alt,
        [
            "甲提价后，照原样购买基准篮子产生的增支不足重新优化篮子时增支的两倍。",
            "甲提价后，免费供应蛋白质带来的边际节省超过基准情景的两倍。",
        ],
        truth,
        [
            "家庭比较的是维持同一效用水平的最低总费用，其他消费也可随食品价格调整。",
            "蛋白质与膳食纤维按两种食品的配方同时取得，允许一种食品的最优购买量为零。",
            "免费供给只增加可用蛋白质，边际节省以允许调整全部购买量后的支出变化衡量。",
        ],
        "记甲、乙份数为 x、y，甲价为 p。以其他消费为计价物，两种营养的边际价值为 a=2z/A、b=z/B。"
        "最优时 4a+b≤p，a+3b≤5，购买的食品对应等号。两者都买时解得 a=(3p−5)/11、b=(20−p)/11。"
        "由 A/B=2b/a 检验能否用非负份数组合，范围是 [1/3,4]。若比值低于 1/3，改用 x=0、A/B=1/3、a+3b=5，"
        "并核实 4a+b<p。对数效用关于购买量严格凹，这些边际条件足以支持最低费用。"
        "无赠品时 E=aA+bB+z=4z，代入目标得 E=48(a²b/4)^(1/4)。"
        "由 4x+y=A 和 x+3y=B 还原份数。免费蛋白质的一阶支出节省等于其边际价值 a。",
    )


def _garden():
    def solve(cash):
        p = min(5, max(2, sqrt(cash) / 2))
        y = 2 * p
        x = 2 * (cash + p * p) / (5 * p) if p in (2, 5) else y
        z = cash - y * y / 4 + 2 * max(y - x, 0) - 5 * max(x - y, 0)
        assert min(x, y, z) > 0
        assert _equal(2 * z / (3 * x), p) and _equal(y / 2, p)
        assert _equal(z + p * x, cash + p * y - y * y / 4)
        assert (y > x and p == 2) or (y == x and 2 <= p <= 5) or (y < x and p == 5)
        return y, x, z, p

    base, alt = solve(10), solve(32)
    truth = [
        alt[2] / 32 < base[2] / 10,
        alt[3] == base[3] == 2,
    ]
    assert truth == [True, False] and base[0] > base[1] and alt[0] == alt[1]
    return _question(
        "家庭菜园的外销与自给",
        "一个家庭有现金 M 元，可花 y²/4 元在自家菜园种出 y 斤菜。同种蔬菜外购每斤 5 元，卖给收购商每斤只能得 2 元。"
        "若家庭食用 x 斤，超过自产量的部分须外购，少于自产量时将余菜全部卖出，恰好自给时没有交易。"
        "种植成本、买卖菜款同时结算，剩余现金 z 元用于其他消费。家庭自由选择连续的 y≥0、x>0，要求 z>0，最大化 2ln x+3ln z。"
        "基准情景 M=10，另一情景 M=32，其余条件相同。"
        "求最优产量 harvest 和食用量 eaten（斤）、其他消费支出 other（元），"
        "以及在最优消费点保持效用不变时，家庭为多吃一点菜愿意放弃的其他消费的边际金额 value（元/斤）。",
        ["harvest", "eaten", "other", "value"],
        base,
        alt,
        [
            "现金增加后，家庭用于其他消费的支出占初始现金的比重下降。",
            "现金增加前后，家庭对蔬菜的边际估值都等于收购价。",
        ],
        truth,
        [
            "种植量由家庭选择，种植成本由家庭负担，与家庭实际吃了多少菜分开计算。",
            "仅对净买入或净卖出的蔬菜按相应价格结算，家庭也可以恰好自给。",
            "蔬菜的边际估值由家庭在两种消费之间的取舍决定，自给时也要考虑买卖价差。",
        ],
        "设 p 为最优点上每斤菜的边际价值 2z/(3x)。净卖出时 p=2，净买入时 p=5，自给时 p 可在两价之间。"
        "生产边际成本 y/2=p，故 y=2p。在对应价格下，z+px=M+py−y²/4=M+p²，菜的支出份额为 2/5，"
        "即 x=2(M+p²)/(5p)。自给条件 x=y 给出 p=√M/2。若该值低于收购价就取收购价并核实净卖出，"
        "若高于零售价就取零售价并核实净买入。生产成本严格凸，按净买入量算的交易支出为凸分段线性函数，"
        "代入现金余额后的效用严格凹，按相应交易状态求出的最优解唯一。",
    )


def _club():
    cap, fee = 10, 12

    def utility(plan):
        x, y, z = plan
        return (sqrt(x) + sqrt(y)) ** 2 * z

    def member(n):
        if n <= 5 * cap / 2:
            x, y, z = 2 * n / 5, n / 40, n / 2
        elif n >= 13 * cap:
            x = y = (n + 3 * cap) / 16
            z = (n + 3 * cap) / 2
        else:
            x = cap
            y = ((sqrt(2 * n - cap) - sqrt(cap)) / 4) ** 2
            z = n - cap - 4 * y
        assert _equal(min(x, cap) + 4 * max(0, x - cap) + 4 * y + z, n)
        if n > 0:
            assert min(x, y, z) > 0
            assert _equal(z, 4 * sqrt(y) * (sqrt(x) + sqrt(y)))
            price = 4 * sqrt(y / x)
            if x == cap:
                assert 1 - 1e-12 <= price <= 4 + 1e-12
            else:
                assert _equal(price, 1 if x < cap else 4)
        return x, y, z

    def solve(m):
        regular = m / 16, m / 16, m / 2
        assert _equal(utility(regular), m * m / 8)
        assert fee < m
        gap = lambda f: utility(member(m - f)) - utility(regular)
        limit = _decreasing_zero(gap, 0, m)
        assert 0 < limit < m and _equal(utility(member(m - limit)), utility(regular))
        assert not _equal(fee, limit) and (fee < limit) == (gap(fee) > 0)
        if fee < limit:
            x, y, z = member(m - fee)
            bill = fee + min(x, cap) + 4 * max(x - cap, 0) + 4 * y
        else:
            x, y, z = regular
            bill = 4 * (x + y)
        assert _equal(bill + z, m)
        return x, y, bill, limit

    base, alt = solve(24), solve(60)
    truth = [
        alt[3] / base[3] < 60 / 24,
        alt[1] >= 2 * base[1],
    ]
    assert truth == [True, False] and base[3] < fee < alt[3] and alt[0] == cap
    return _question(
        "攀岩月卡的优惠时数上限",
        "某运动中心的攀岩和游泳原价均为每小时 4 个货币单位。顾客可先付 12 单位办月卡，持卡者当月前 10 小时攀岩每小时只付 1 单位，"
        "超出部分按原价，游泳价格不变。顾客将当月预算分配给卡费、攀岩 x 小时、游泳 y 小时和其他消费支出 z，最大化 (√x+√y)²z。"
        "x、y、z 为非负实数，不另设时间上限。月预算在基准情景为 24，在另一情景为 60，其他条件相同。"
        "求自由选择是否办卡时的最优攀岩时数 climb、游泳时数 swim 和在中心的总支出 bill（含实际支付的卡费）。"
        "另求最高愿付卡费 limit，即两种方案各自优化后，办卡与不办卡效用相同的卡费。",
        ["climb", "swim", "bill", "limit"],
        base,
        alt,
        [
            "从基准到另一情景，最高愿付卡费的百分比增幅低于月预算的百分比增幅。",
            "从基准到另一情景，顾客最优的游泳时数至少翻了一倍。",
        ],
        truth,
        [
            "顾客可选择按原价消费或先付卡费再消费，比较时两种方案都可自行调整运动与其他消费。",
            "月卡只给前十小时攀岩打折，顾客可以恰好用完优惠时数，游泳始终按原价收费。",
            "最高愿付卡费应使顾客对两种方案无差异，计算时卡费会挤占当月可用预算。",
        ],
        "预算为 M 时，不办卡的最优分配为 x=y=M/16、z=M/2，效用 M²/8。"
        "设卡费为 f，办卡后 n=M−f，优惠上限 H=10。在攀岩小时价格为 p 的光滑段上，"
        "边际替代关系给出 p=4√(y/x)、z=4√y(√x+√y)。"
        "若 n≤5H/2，解为 x=2n/5、y=n/40、z=n/2。若 n≥13H，原价段等效预算为 n+3H，按不办卡公式分配。"
        "中间区间的两段内点均超出对应区间，取 x=H，由 8y+4√(Hy)=n−H 得 √y=(√(2n−H)−√H)/4。"
        "对数效用严格凹且分段收费凸，各方案的最优分配唯一。办卡最优效用随 f 严格递减，与 M²/8 的交点是最高愿付卡费。"
        "按实际卡费比较两个方案，实际总支出为 M−z。",
    )


def build():
    return [_housing(), _bargain(), _nutrition(), _garden(), _club()]
