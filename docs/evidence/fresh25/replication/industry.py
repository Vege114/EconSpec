"""按题序独立复算。判断始终用精确分数，输出时才转为浮点数。"""

from fractions import Fraction as F
from math import isqrt


def _clip(z, lo, hi):
    return min(max(z, lo), hi)


def _compare(fn, lo, hi, tests):
    base, alt = fn(lo), fn(hi)
    values = {
        prefix + name: float(value)
        for prefix, row in (("base_", base), ("alt_", alt))
        for name, value in row.items()
        if not name.startswith("_")
    }
    return {"values": values, "truth": list(tests(base, alt))}


def _contract(limit):
    # 零售商最优正销量 q=(38-w)/4，扣费前利润 2q²。上游收尽可行费用。
    # 上游利润在分界点左侧为 32q-2q²，右侧为 32q-4q²+L。
    # 两档的分界点均在 4 右边，故右段递减，左段到 q=8 为止递增。
    kink = isqrt(limit // 2)
    assert 2 * kink**2 == limit and kink > 4
    q = min(kink, 8)
    w, fee = 38 - 4 * q, min(2 * q**2, limit)
    profit = (w - 6) * q + fee
    assert w >= 6 and 2 * q**2 >= fee and profit > 0
    return {"wholesale": w, "fee": fee, "sales": q, "profit": profit, "_cs": q**2}


def _regions(bound):
    # 改用总量 Q 和价差 d=pa-pb，利润为 34Q-11Q²/12+10d-d²/3。
    # 两项严格凹，分别取极大后验算原报价区间，确保解可行且唯一。
    Q, d = F(34 * 6, 11), min(bound, 15)
    pb = 40 - (2 * Q + d) / 3
    pa = pb + d
    qa, qb = (60 - pa) / 2, 30 - pb
    assert 0 <= pa <= 60 and 0 <= pb <= 30 and abs(d) <= bound and qa + qb == Q
    profit = pa * qa + pb * qb - 6 * Q - Q**2 / 4
    return {"pa": pa, "pb": pb, "profit": profit, "cs": qa**2 + qb**2 / 2, "_ra": pa * qa}


def _capacity(cap):
    # x≤40 时乙的无约束反应为 (46-x)/2>0。受限段、自由段的甲利润
    # 分别为 x(50-K-x) 和 x(27-x/2)，逐段比较各自区间内的最大值。
    kink = 46 - 2 * cap
    assert 0 < kink < 40
    candidates = {_clip(F(50 - cap, 2), 0, kink), _clip(27, kink, 40)}

    def best_y(x):
        return min(cap, F(46 - x, 2))

    scores = {x: x * (50 - x - best_y(x)) for x in candidates}
    x = max(scores, key=scores.get)
    assert sum(v == scores[x] for v in scores.values()) == 1
    y = best_y(x)
    return {"x": x, "y": y, "first_profit": scores[x], "second_profit": y * (46 - x - y)}


def _courses(a):
    def benefit(q):
        return 4 * q - q**2 / 2

    # 如实选择要求 q低≤q高。固定课时，最小可行净效用为 0 和 2B(q低)。
    # 代回后两类的单位权重目标均为 tB(q)-4q，低类型的 t 须扣除信息租。
    t = 3 - 2 * a / (1 - a)
    assert t > 0
    low, high = _clip(4 - 4 / t, 0, 4), F(4) - F(4, 5)
    low_fee = 3 * benefit(low)
    rent = 2 * benefit(low)
    high_fee = 5 * benefit(high) - rent
    assert 0 < low < high <= 4 and min(low_fee, high_fee) >= 0
    assert 3 * benefit(high) - high_fee <= 0 and 5 * benefit(low) - low_fee == rent
    hours = (1 - a) * low + a * high
    profit = (1 - a) * low_fee + a * high_fee - 4 * hours
    return {
        "low_q": low,
        "high_fee": high_fee,
        "high_net": rent,
        "profit": profit,
        "_hours": hours,
        "_net": a * rent,
    }


def _labor(m):
    # 给定正雇用量，最低可行工资为 max(m,4+n)。在 n=m-4 处分段，
    # 利润分别为 (56-m)n-2n² 和 52n-3n²，斜率向下跳，故整体严格凹。
    kink = m - 4
    assert 0 < kink < 20
    candidates = {_clip(F(56 - m, 4), 0, kink), _clip(F(52, 6), kink, 20)}

    def profit(n):
        return n * (56 - 2 * n - max(m, 4 + n))

    n = max(candidates, key=profit)
    w = max(m, 4 + n)
    assert 0 < n <= w - 4 <= 20 and profit(n) > 0
    # 等概率录用使被录用者的平均保留工资仍为 (4+w)/2，消费者剩余为 n²。
    net = n * F(w - 4, 2)
    return {"employment": n, "wage": w, "worker_net": net, "surplus": n**2 + profit(n) + net}


def build():
    return [
        _compare(
            _contract,
            72,
            162,
            lambda b, a: (
                a["sales"] * b["fee"] > b["sales"] * a["fee"],
                a["_cs"] - b["_cs"] > a["profit"] - b["profit"],
            ),
        ),
        _compare(
            _regions,
            4,
            20,
            lambda b, a: (b["cs"] - a["cs"] > a["profit"] - b["profit"], a["_ra"] > b["_ra"]),
        ),
        _compare(
            _capacity, 11, 13, lambda b, a: (a["y"] < b["y"], a["first_profit"] > b["first_profit"])
        ),
        _compare(
            _courses,
            F(1, 4),
            F(2, 5),
            lambda b, a: (a["_hours"] > b["_hours"], a["_net"] > b["_net"]),
        ),
        _compare(
            _labor,
            6,
            19,
            lambda b, a: (a["surplus"] > b["surplus"], a["employment"] > b["employment"]),
        ),
    ]
