"""五道动态问题的独立复算。调用 build()，不依赖外部输入。"""

from fractions import Fraction as F
from math import isclose, sqrt


def securities(a):
    total = (4, 8, 12)
    endow = (a, 2, 8)
    pa = (F(5, 10), F(3, 10), F(2, 10))
    pb = pa[::-1]

    # 令 t 为甲占总财富的比例。对数效用下，状态支出等于财富乘概率。
    # 以总财富暂定为 1，甲禀赋的市值须满足 t = A*t + D*(1-t)。
    def share(prob):
        return sum(p * x / y for p, x, y in zip(prob, endow, total))

    A, D = share(pa), share(pb)
    assert 0 < A < 1 and 0 < D < 1
    t = D / (1 - A + D)
    price = [(t * u + (1 - t) * v) / y for u, v, y in zip(pa, pb, total)]
    ca = [t * p / q for p, q in zip(pa, price)]
    cb = [(1 - t) * p / q for p, q in zip(pb, price)]
    assert all(x > 0 and y > 0 and x + y == z for x, y, z in zip(ca, cb, total))
    assert sum(q * (x - y) for q, x, y in zip(price, ca, endow)) == 0
    # 无风险证券价格归一化。
    unit = sum(price)
    return price[0] / unit, (price[1] + 4 * price[2]) / unit, ca[0] - a, cb[2]


def research(k):
    # 信号各占一半，后验均值为 4±6e，最优产量取其正部。
    # e≤2/3 时净利润导数为 e(36-ke)，之后为 12+18e-ke²。
    # 两段导数连续，第二段导数严格递减，故以下内点为唯一全局最优。
    assert 18 - 2 * k * (2 / 3) < 0 and 30 - k < 0
    if 36 / k <= 2 / 3:
        e = 36 / k
    else:
        e = (18 + sqrt(18**2 + 48 * k)) / (2 * k)
    high, low = 4 + 6 * e, max(0, 4 - 6 * e)
    assert 0 < e < 1 and isclose(3 * (high - low), k * e**2)
    fee = k * e**3 / 3
    uninformative = 4**2 / 2
    gain = (high**2 + low**2) / 4 - fee - uninformative
    assert gain > 0
    return e, low, fee, gain


def storage(cap):
    # 容量约束前，个体入库量为 0.8p_{t+1} - p_t - 1/2 的正部。
    # 总质量为 1。代入出清价格后，内点方程的矩阵对角为 h、非对角为 -d。
    # h>d>0 保证正定，带上下界的最优性条件也至多有一个解。
    d, fee = F(4, 5), F(1, 2)
    h = 2 + d**2
    c1, c2 = d * 10 - 4 - fee, d * 17 - 10 - fee
    assert h > d > 0 and min(c1, c2) > 0
    x = min(cap, (h * c1 + d * c2) / (h**2 - d**2))
    y = (c2 + d * x) / h
    p1, p2, p3 = 4 + x, 10 - d * x + y, 17 - d * y
    m1, m2 = d * p2 - p1 - fee, d * p3 - p2 - fee
    assert 0 < x == min(cap, m1) and 0 < y == m2
    assert all(0 < p < 20 for p in (p1, p2, p3))
    profit = m1 * x - fee * x**2 + m2 * y - fee * y**2
    return x, y, p3, profit


def job_search(B):
    beta, quit_prob = 0.9, 0.2
    restart = beta * quit_prob
    m = 1 - beta * (1 - quit_prob)
    delta = m * (B - 2)

    # V 为新一轮首月期初价值，工作价值 J(w)=(w+restart*V)/m。
    # 两个拒绝价值仅差 B-2，故保留工资之差为 delta。
    # 在 [0,10] 内，g(t)/m 是相对拒绝的事前邀约收益。
    def g(t):
        return 0.8 * (10 - t) ** 2 / 20

    def residual(t):
        return t - 2 + restart * (B - 2) - (beta * g(t) - restart * g(t + delta)) / m

    # 消去两个期初价值后，对后续保留工资求根。因 g' 非正且递增，
    # 残差严格递增。内点根还原后满足贴现贝尔曼方程，价值函数唯一。
    lo, hi = 0.0, 10 - delta
    assert 0 < delta < 10 and residual(lo) < 0 < residual(hi)
    for _ in range(64):
        mid = (lo + hi) / 2
        if residual(mid) < 0:
            lo = mid
        else:
            hi = mid
    later = (lo + hi) / 2
    first = later + delta
    subsequent = (2 + g(later) / m) / (1 - beta)
    V = B + beta * subsequent + g(first) / m
    for t, b in ((first, B), (later, 2)):
        assert 0 < t < 10 and isclose((t + restart * V) / m, b + beta * subsequent)

    # 若首月未接受，计入该月及其后几何分布的失败次数。
    p, q = 0.08 * (10 - first), 0.08 * (10 - later)
    wait = (1 - p) / q
    wage = p * (10 + first) / 2 + (1 - p) * (10 + later) / 2
    return first, later, wait, wage


def policy(r):
    # 令 z=x2，x=x1，则 z≤1，x≤3z/2+r。损失含正定项 x²/4+2z²/5。
    # 先令 i1=0，沿边界对 z 的导数为 4.57z+1.9r+0.92。
    # 再用两项利率的边际损失和互补条件核验全局最优。
    z = min(F(1), -(190 * r + 92) / F(457))
    x = F(3, 2) * z + r
    pi = F(2, 5) * z + x / 2 + F(2, 5)
    i2 = 1 - z
    di1 = -pi - x / 2
    di2 = -(F(23, 10) * pi + F(3, 4) * x + F(4, 5) * z)
    assert di1 >= 0 and i2 >= 0 and di2 >= 0 and i2 * di2 == 0
    return x, pi, i2, pi**2 + x**2 / 4 + F(2, 5) * z**2


def build():
    results = []

    def add(fields, base, alt, claims):
        # 先用原精度判定，再把有理数统一转换为普通浮点数。
        truth = claims(base, alt)
        values = {
            prefix + field: float(value)
            for prefix, row in (("base_", base), ("alt_", alt))
            for field, value in zip(fields.split(), row, strict=True)
        }
        results.append({"values": values, "truth": truth})

    add(
        "low_price basket net_low high_b",
        securities(1),
        securities(F(7, 2)),
        lambda b, a: [b[1] > 1 > a[1], 4 * a[3] < 3 * b[3]],
    )
    add(
        "effort low_output fee gain",
        research(72),
        research(40),
        lambda b, a: [a[2] < b[2], a[3] > 2 * b[3]],
    )
    add(
        "stock1 stock2 price3 profit",
        storage(1),
        storage(3),
        lambda b, a: [a[1] > b[1], a[3] > b[3]],
    )
    add(
        "first later wait wage",
        job_search(4),
        job_search(8),
        lambda b, a: [a[0] > b[0] and a[1] < b[1], a[3] < b[3]],
    )
    add(
        "gap1 inflation1 rate2 loss",
        policy(-1),
        policy(F(-7, 2)),
        lambda b, a: [0 < a[2] < b[2], b[1] > 0 > a[1]],
    )
    return results
