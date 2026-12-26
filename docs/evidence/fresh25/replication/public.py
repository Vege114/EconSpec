"""五道题的独立复算。每个情景返回四项答案及两项判断所比较的量。"""

from fractions import Fraction as F
from math import isclose, log, sqrt


def _county(cap):
    # 消去自筹额得 z=max(x/2,x-C)+y。成本凸且递增，收益严格凹，
    # 因此任一满足一阶条件（含拐点左右导数条件）的解均为唯一最优解。
    # 令 m=1+z/20，则 y=18/m。若 z=a+b/m，解对应正根。
    def marginal_cost(a, b):
        return (20 + a + sqrt((20 + a) ** 2 + 80 * b)) / 40

    m = marginal_cost(0, 30)
    x = 24 / m
    if x > 2 * cap:
        m = marginal_cost(-cap, 30)
        x = 12 / m
        if x < 2 * cap:
            x = 2 * cap
            m = marginal_cost(cap, 18)
            assert m / 2 <= 12 / x <= m
    y = 18 / m
    grant = min(x / 2, cap)
    z = x + y - grant
    assert x > 0 and y > 0 and z > 0 and isclose(1 + z / 20, m)
    net = 12 * log(x) + 18 * log(y) - z - z**2 / 40
    # 净收益增量减实际拨款增量，等于两个情景间 (net-grant) 的变化。
    return (x, y, z, net), (y, net - grant)


def _wetland(p):
    # 第二期净收益对累计面积的导数为 s-Q-8，故高水位选 max(x,10)，
    # 低水位保持 x。续值在 10 处光滑且凹，首期净收益严格凹。
    d = F(9, 10)
    x = (1 + d * (8 * p + 6 * (1 - p))) / (1 + d * (1 - p))
    assert 0 < x < 10  # 上式用的是高水位仍追加时的一阶条件
    add = 10 - x
    assert x + add <= 12
    area = x + p * add
    high = 18 * 10 - F(10**2, 2) - 8 * add
    low = 6 * x - x**2 / 2
    value = x - x**2 / 2 + d * (p * high + (1 - p) * low)
    return (x, add, area, value), (8 * p * add, x / area)


def _traffic(t):
    # u、v 分别为 OA、BD 流量。三条路径流量可由它们唯一还原。
    # 逐段积分广义成本所得势函数在 (u,v) 上的 Hessian 为 diag(1,2)，
    # 故可行域上满足最短路条件的解唯一。先令三条路的成本相同。
    u, v = 7 - t, (9 - t) / 2
    if u + v < 6:
        # 联络道流量取零，由 u+v=6 与 14+u=12+2v 求解。
        u = F(2 * 6 + 12 - 14, 3)
        v = 6 - u
    a, b, link = 6 - v, 6 - u, u + v - 6
    ca, cb, cl = 14 + u, 12 + 2 * v, 5 + u + 2 * v + t
    assert a > 0 and b > 0 and link >= 0 and a + b + link == 6
    assert ca == cb <= cl and (link == 0 or ca == cl)
    minutes = u * (2 + u) + v * (2 + 2 * v) + 12 * a + 10 * b + link
    assert minutes + t * link == 6 * ca
    return (a, link, ca, minutes), (ca, t * link)


def _lighting(income_c):
    # 固定价格时各户效用严格凹。内点一阶条件给出以下反需求。
    # 零亮度需各价格至少达到其零点反需求，三者之和超过成本。
    households = ((18, 1, 2), (30, 2, 6), (income_c, 1, 8))

    def rates(g):
        return [b * income / ((1 + b) * g + h) for income, b, h in households]

    # 反需求之和连续严格递减。总收入除以单位成本是亮度的上界。
    lo, hi = 0.0, sum(m for m, _, _ in households) / 5
    assert sum(rates(lo)) > 5 > sum(rates(hi))
    for _ in range(80):
        g = (lo + hi) / 2
        if sum(rates(g)) > 5:
            lo = g
        else:
            hi = g
    g = (lo + hi) / 2
    pa, pb, pc = rates(g)
    ca, cb, cc = 18 - pa * g, 30 - pb * g, income_c - pc * g
    assert min(g, pa, pb, pc, ca, cb, cc) > 0
    assert isclose(pa + pb + pc, 5, rel_tol=1e-14)
    # 交叉核对一阶条件。乙的效用亦可写为 ln[10(G+6)^3/(G+2)]。
    for c, rate, (_, b, h) in zip((ca, cb, cc), (pa, pb, pc), households):
        assert isclose(rate / c, b / (g + h), rel_tol=1e-14)
    return (g, pa, pc * g, cb), (ca, log(cb) + 2 * log(g + 6))


def _contract(p):
    # 两个激励约束相加得 qL>=qH。固定可行质量，高成本型参与约束及
    # 低成本型激励约束取等同时达到两笔付款下界，且其余约束满足。
    # 代入后目标为 p(18qL-3qL²/2)+(1-p)(18qH-3qH²)-3p qH²/2。
    # 严格凹，无约束驻点已满足质量单调性。
    low = F(18, 3)
    high = 18 * (1 - p) / (6 * (1 - p) + 3 * p)
    assert 0 < high < low
    th = 5 * high**2 / 2
    tl = low**2 + th - high**2
    rent = tl - low**2
    assert rent == th - high**2 > 0 and tl - 5 * low**2 / 2 <= 0
    mean_q = p * low + (1 - p) * high
    pay = p * tl + (1 - p) * th
    payoff = 18 * mean_q - (p * low**2 + (1 - p) * high**2) / 2 - pay
    return (high, tl, mean_q, payoff), (pay, rent)


def build():
    # 方向 +1 表示第二情景更大，-1 表示更小。判断用转换前的原值。
    cases = (
        (_county, (5, 8), "care senior local net", (-1, 1)),
        (_wetland, (F(1, 4), F(3, 4)), "early flood_add area value", (1, 1)),
        (_traffic, (F(5, 2), F(5)), "direct link cost minutes", (-1, 1)),
        (_lighting, (20, 32), "light rate_a bill_c private_b", (1, 1)),
        (_contract, (F(1, 4), F(1, 2)), "high_q low_pay mean_q payoff", (-1, -1)),
    )
    results = []
    for solve, params, fields, directions in cases:
        base, alt = (solve(param) for param in params)
        values = {
            prefix + key: float(value)
            for prefix, row in (("base_", base), ("alt_", alt))
            for key, value in zip(fields.split(), row[0], strict=True)
        }
        truth = [
            direction * (after - before) > 0
            for before, after, direction in zip(base[1], alt[1], directions, strict=True)
        ]
        results.append({"values": values, "truth": truth})
    return results
