"""家庭选择五题。所有金额与数量均按题面单位返回，判断使用未舍入的数。"""

from math import isclose, sqrt


def _root(f, lo, hi):
    """求连续严格递增函数的唯一零点。"""
    assert f(lo) < 0 < f(hi)
    for _ in range(70):
        mid = (lo + hi) / 2
        if f(mid) < 0:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def _result(names, base, alt, c1, c2):
    values = {}
    for prefix, row in (("base_", base), ("alt_", alt)):
        for name, number in zip(names.split(), row, strict=True):
            values[prefix + name] = number
    return {"values": values, "truth": [c1, c2]}


def _commute(k, d):
    return k * d + d * d / 4


def _home(k):
    # 扣除通勤和最低住房开支，剩余 R 按 2:3 分给额外住房和其他消费。
    # R 严格凹且两端为正，log p = 常数 + log(d+26) - log(d+2) 严格凸。
    # 因此 5 log R - 2 log p 严格凹，以下负导数的零点给出唯一最大值。
    def accounts(d):
        p = 2 + 48 / (d + 2)
        return p, 100 - _commute(k, d) - 2 * p

    def slope(d):
        p, r = accounts(d)
        dp = -48 / (d + 2) ** 2
        dr = -k - d / 2 - 2 * dp
        return 2 * dp / p - 5 * dr / r

    d = _root(slope, 0, 10)
    p, r = accounts(d)
    h = 2 + 2 * r / (5 * p)
    assert h > 2 and r > 0 and abs(slope(d)) < 1e-12
    return d, 10 * h, p * h, _commute(k, d)


def _bargain(w):
    # 预算用尽。令 t=√g，总增量为 41-(t-4)²。固定总增量时最优 A 占 w。
    # 以 (x,t) 为变量，B=31+2t-t²-x，目标取对数后严格凹。
    t = 4
    x = 41 * w + 6 - 6 * t
    if x < 0:
        # 在 x=0 上，A=6(t-1)，B=32-(t-1)²。对 t 求导取零。
        x = 0
        t = 1 + sqrt(32 * w / (2 - w))
    g = t * t
    y = 36 - x - g
    a, b = x + 6 * t - 6, y + 2 * t - 5
    assert min(a, b, y, t) > 0
    dx = w / a - (1 - w) / b
    dt = 6 * w / a + (2 - 2 * t) * (1 - w) / b
    assert abs(dt) < 1e-12
    assert (x == 0 and dx < 0) or (x > 0 and abs(dx) < 1e-12)
    return x, y, g, b


def _basket(p):
    # 消去 z=12⁴/(A²B)，得严格凸目标（log z 对两种份数严格凸）。
    # 营养素的隐含价格为 u,v。内点时 uA/2=vB=z，由效用约束解出 z。
    u, v = (3 * p - 5) / 11, (20 - p) / 11
    z = 12 * ((u / 2) ** 2 * v) ** 0.25
    a, b = 2 * z / u, z / v
    x, y = (3 * a - b) / 11, (4 * b - a) / 11
    if x < 0:
        # 甲为零时，5y=3z，3y³z=12⁴。
        x = 0
        y = 12 / 5**0.25
        z = 5 * y / 3
    a, b = 4 * x + y, x + 3 * y
    assert y > 0 and isclose(a * a * b * z, 12**4, rel_tol=1e-13)
    dx = p - z * (8 / a + 1 / b)
    dy = 5 - z * (2 / a + 3 / b)
    assert (x == 0 and dx > 0) or (x > 0 and abs(dx) < 1e-12)
    assert abs(dy) < 1e-12
    # 在唯一最优解处对免费蛋白质求偏导，只有 z 中的 A 变为 A+t。
    return x, y, p * x + 5 * y + z, 2 * z / a


def _garden(m):
    # 给定 x，最省钱的 y 是把 x 限制在 [4,10]，两端对应边际成本 2 和 5。
    # 净成本 C 依次为 2x-4、x²/4、5x-25，凸且连续可微。
    # 效用严格凹，按各段解 2(m-C)=3xC'，切换处 x=4 或 10。
    if m < 4**2:
        x = (m + 4) / 5
    elif m <= 10**2:
        x = sqrt(m)
    else:
        x = 2 * (m + 25) / 25
    y = min(10, max(4, x))
    z = m - y * y / 4 - (5 if x > y else 2) * (x - y)
    # 三段均满足边际估值等于种植边际成本，用后者保留与收购价的精确相等。
    value = y / 2
    assert z > 0 and x > 0 and isclose(value, 2 * z / (3 * x), rel_tol=1e-13)
    return y, x, z, value


def _sports(m):
    # m 为扣费后预算。各线性价格段内用柯西不等式分配运动支出，
    # 再将该段有效预算平分给运动和 z。不办卡时 x=y=m/16。
    # 持卡两段的无约束解分别为 x=2m/5、x=(m+30)/16。
    # 目标取对数后严格凹，两解若均越界，最优 x=10。
    def card(net):
        if net <= 25:
            x, y = 2 * net / 5, net / 40
        elif net >= 130:
            x = y = (net + 30) / 16
        else:
            # 固定 x=10，令 s=√(y/10)。一阶条件为 80s²+40s=net-10。
            s = (sqrt(net / 5 - 1) - 1) / 4
            x, y = 10, 10 * s * s
        z = net - min(x, 10) - 4 * max(0, x - 10) - 4 * y
        return (sqrt(x) + sqrt(y)) ** 2 * z, x, y, z

    plain = m * m / 8
    # 持卡效用随扣费后预算严格增加，等效预算唯一。
    limit = m - _root(lambda net: card(net)[0] - plain, 0, m)
    utility, x, y, z = card(m - 12)
    assert isclose(card(m - limit)[0], plain, rel_tol=1e-13)
    assert utility != plain and (utility > plain) == (limit > 12)
    if utility < plain:
        x = y = m / 16
        z = m / 2
    return x, y, m - z, limit


def build():
    rows = []
    b, a = _home(1), _home(5)
    fixed = _commute(5, b[0])
    rows.append(
        _result("distance area rent commute", b, a, a[2] < b[2], 2 * (fixed - a[3]) >= fixed - b[3])
    )

    b, a = _bargain(3 / 5), _bargain(1 / 5)
    first_gain = a[0] + 6 * sqrt(a[2]) - 6
    rows.append(
        _result(
            "first second shared gain",
            b,
            a,
            a[1] - b[1] > b[0] - a[0],
            5 * a[3] >= 4 * (first_gain + a[3]),
        )
    )

    b, a = _basket(6), _basket(16)
    rows.append(
        _result(
            "mix_a mix_b cost saving", b, a, (16 - 6) * b[0] < 2 * (a[2] - b[2]), a[3] > 2 * b[3]
        )
    )

    b, a = _garden(10), _garden(32)
    rows.append(
        _result("harvest eaten other value", b, a, a[2] / 32 < b[2] / 10, b[3] == 2 and a[3] == 2)
    )

    b, a = _sports(24), _sports(60)
    rows.append(_result("climb swim bill limit", b, a, a[3] * 24 < b[3] * 60, a[1] >= 2 * b[1]))
    return rows
