"""五道市场均衡题的独立复算。所有比较在转换输出格式之前完成。"""

from fractions import Fraction as F
from math import isclose, sqrt


def _zero(f, lo, hi):
    """在异号端点之间求递增函数的零点，迭代到浮点数精度。"""
    assert f(lo) < 0 < f(hi)
    for _ in range(80):
        mid = (lo + hi) / 2
        value = f(mid)
        if mid == lo or mid == hi or value == 0:
            break
        if value < 0:
            lo = mid
        else:
            hi = mid
    assert abs(f(mid)) < 1e-11
    return mid


def _result(fields, base, alt, truth):
    values = {
        prefix + key: float(value)
        for prefix, row in (("base_", base), ("alt_", alt))
        for key, value in zip(fields.split(), row, strict=True)
    }
    return {"values": values, "truth": truth}


def _workshops():
    def solve(fee):
        # 最优开工量 p-z，开工条件 z < p-k。供给不减，正需求严格递减。
        # 内点供给为 (p²-k²)/2，与需求相等后取正根并检验区间。
        k = sqrt(2 * fee)
        p = sqrt(84 + k * k) - 2
        n = p - k
        assert 0 < n < 8 and p < 20
        output = p * n - n * n / 2
        profit = (p**3 - k**3) / 6 - fee * n
        assert isclose(output, 40 - 2 * p, rel_tol=0, abs_tol=1e-12)
        return p, n, output, profit

    base, alt = solve(2), solve(8)
    p0, n0, _, profit0 = base
    p1, n1, _, profit1 = alt
    assert n1 < n0
    # 留存者在 [0,n1) 上各增产 p1-p0，退出者原产量按线性函数积分。
    gain = n1 * (p1 - p0)
    lost = (n0 - n1) * (p0 - (n0 + n1) / 2)
    assert isclose(gain - lost, alt[2] - base[2], rel_tol=0, abs_tol=1e-12)
    return _result(
        "price mass output profit", base, alt, [profit1 / n1 > profit0 / n0, gain > 3 * lost / 4]
    )


def _ports():
    arrival = F(4, 5)

    def solve(lam):
        # 若乙丙停运，r<=7 且 s>=20，会留下正利润，故 s=(r+1)/λ。
        # 乙可发货量随 r 严格递增，丙所需发货量严格递减，交点唯一。
        # 在本地需求均正的区间，甲的发运量 x=max(2*arrival*r-14,0)。
        for active in (0, 1):
            r = (21 + 14 * arrival * active + 20 / lam - 1 / lam**2) / (
                3 + 2 * arrival**2 * active + 1 / lam**2
            )
            if (arrival * r > 7) != bool(active):
                continue
            p = max(6, arrival * r - 1)
            x = 2 * p - 12
            s = (r + 1) / lam
            y = (20 - s) / lam
            assert p < 12 and 0 < 2 * r < 21 and 0 < s < 20
            assert x >= 0 and y > 0 and x * (arrival * r - p - 1) == 0
            assert r + arrival * x == 21 - 2 * r + y
            return (x, y, r, s), (1 - arrival) * x + (1 - lam) * y
        raise AssertionError("甲乙段的发运条件不成立")

    base, loss0 = solve(F(1, 2))
    alt, loss1 = solve(F(9, 10))
    return _result(
        "first second middle endprice",
        base,
        alt,
        [loss1 > loss0, base[3] - alt[3] > 3 * (alt[2] - base[2])],
    )


def _workers():
    def solve(a):
        # 两业都有人就业。全在乙时甲的高工资会吸引工人，全在甲时
        # 或甲产量超出需求上限，或乙的高工资会吸引工人。
        # 自由进入使每单位有效劳动工资为 ap 和 r。分界点 z 以下选乙。
        def allocation(z):
            labor_a = 18 - 12 * z - 6 * z**2
            labor_b = 24 * z - 6 * z**2
            p = 13 - a * labor_a / 2
            r = 12 - labor_b / 2
            return labor_a, labor_b, p, r

        def gap(z):
            _, _, p, r = allocation(z)
            return a * p * (1 + z) - r * (2 - z)

        # 工资差的导数 a(13-12a+9a(1+z)²)+9(2-z)² 在两档均正。
        z = _zero(gap, 0, 1)
        labor_a, labor_b, p, r = allocation(z)
        assert 0 < z < 1 and 0 < p < 13 and 0 < r < 12
        wage_a = a * p
        pay_b = r * labor_b
        payroll = wage_a * labor_a + pay_b
        real_wage = 1.5 * max(wage_a / r, 1)
        return (12 * (1 - z), p, r, payroll), pay_b, real_wage

    base, pay0, real0 = solve(1)
    alt, pay1, real1 = solve(2)
    return _result("jobs price_a price_b payroll", base, alt, [pay1 > pay0, real1 > real0])


def _tariff():
    def solve(t):
        # 家庭内点消费，贸易平衡要求有出口，自由进入固定工资为 1。
        # 服务供给 h=p，家庭一阶条件给出 m=p³/(1+t)²。
        # 劳动需求 m+p²/2 严格递增，与劳动禀赋的交点唯一。
        gross = 1 + t
        p = _zero(lambda v: v**3 / gross**2 + v**2 / 2 - 16, 0, sqrt(32))
        m = p**3 / gross**2
        rebate = t * m
        spending = gross * m
        income = 16 + rebate + p**2 / 2
        assert isclose(spending + p**2, income, rel_tol=1e-13)
        return (p, m, rebate, sqrt(m) + sqrt(p)), spending

    base, spending0 = solve(0.2)
    alt, spending1 = solve(0.75)
    return _result(
        "price imports rebate utility", base, alt, [alt[3] > base[3], spending1 > spending0]
    )


def _credits():
    def solve(a):
        # 记原料价 v，凭证价 c。若零产量，v<=2 且 v+c<=5，
        # 加工成本 v+ac 又低于零需求所需的 20，故均衡有正产量。
        # 先令 c=0，由 2(v-2)+(v-5)=40-2v 求唯一的无约束解。
        v = F(40 + 2 * 2 + 5, 2 + 1 + 2)
        x, y, c = 2 * (v - 2), v - 5, F(0)
        # 正价分支整理得 c=(51a-12)/(2-2a+3a²)，其正值区间与
        # 零价分支凭证短缺的区间恰好一致，排除两分支同时成立。
        binding_price = (51 * a - 12) / (2 - 2 * a + 3 * a**2)
        if y < a * (x + y):
            # c>0 时 y=aQ、x=(1-a)Q，两类均生产。将边际成本
            # v=2+x/2、v+c=5+y 代入 p=v+ac 和需求，得到唯一线性解。
            q = (36 - 6 * a) / (1 + (1 - a) ** 2 + 2 * a**2)
            x, y = (1 - a) * q, a * q
            v = 2 + x / 2
            c = 5 + y - v
        p = v + a * c
        surplus = y - a * (x + y)
        assert x > 0 and y > 0 and x + y == 40 - 2 * p
        assert c >= 0 and surplus >= 0 and c * surplus == 0
        assert c == max(0, binding_price)
        assert v == 2 + x / 2 and v + c == 5 + y
        # 再生厂利润包含凭证收入，按边际成本定价后各自只余二次项。
        return (p, x, y, c), a * c, x**2 / 4 + y**2 / 2

    base, expense0, profit0 = solve(F(15, 100))
    alt, expense1, profit1 = solve(F(45, 100))
    return _result(
        "price virgin recycled credit",
        base,
        alt,
        [2 * (alt[0] - base[0]) < expense1 - expense0, profit1 > profit0],
    )


def build():
    return [_workshops(), _ports(), _workers(), _tariff(), _credits()]
