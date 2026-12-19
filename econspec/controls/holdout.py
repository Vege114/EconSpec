"""Independent answers for six held-out exercises, using the standard library."""

from decimal import Decimal, localcontext
from fractions import Fraction as F

# Each part is assessed against the actual submitted files, not a claim by the author.
REQUIREMENTS = {
    "E": [
        "Asymmetric Cobb-Douglas shares and original bundles",
        "Transfer 5/4 of y from B to A before trade",
        "Competitive clearing and two distinct price normalizations",
    ],
    "P": [
        "Fixed labor with both endowment and productivity changed",
        "Price-taking square-root producer, consumption numeraire",
        "Full profit ownership, household budget and goods clearing",
    ],
    "Q": [
        "Common inverse demand, distinct quadratic costs",
        "Individual strategic quantity choice under n",
        "Joint objective under j and own operating profits before transfers",
    ],
    "S": [
        "Subsistence is a physical x requirement paid at the market price",
        "Only A's minimum changes, not the resources",
        "Both goods clear with strictly positive discretionary demand",
    ],
    "V": [
        "Continuous unnormalized CES with a competitive outside good",
        "Price taking on the index, markup and zero profit",
        "Base compliance retained, fee rebated only in f and real labor added in r",
    ],
    "G": [
        "External unit and simultaneous contributions with own marginal effect",
        "Nonnegative gifts and feasible private consumption",
        "Two separate redistributions of original wealth from 1 to 2",
    ],
}

PUBLISHED = {
    "q1n": "0.15385",
    "q2n": "0.38462",
    "totaln": "0.53847",
    "profit1n": "0.04734",
    "profit2n": "0.16272",
    "jointn": "0.21006",
    "q1j": "0.04167",
    "q2j": "0.41667",
    "totalj": "0.45834",
    "profit1j": "0.02083",
    "profit2j": "0.20833",
    "jointj": "0.22916",
}


def _suffix(results, state, **values):
    results.update({name + str(state): v for name, v in values.items()})


def _exchange():
    r = {}
    for t in (0, 1):
        # Clear x in value units, preserving the exact rational normalization.
        a, b = F(2, 5), F(3, 4)
        e, h = 7 + t * F(5, 4), 3 - t * F(5, 4)
        p = (a * e + b * h) / ((1 - a) * 2 + (1 - b) * 8)
        ia, ib = 2 * p + e, 8 * p + h
        _suffix(r, t, p=p, norm=p / (p + 1), xa=a * ia / p, yb=(1 - b) * ib, ia=ia)
    return r, [r["p1"] > r["p0"], r["xa1"] > r["xa0"]]


def _production():
    r = {}
    for t, (root, a) in enumerate(((F(7, 3), F(18, 7)), (F(3, 2), F(19, 5)))):
        # Homogeneity gives the wage bill as one half the output.
        y = root * a
        _suffix(r, t, w=y / (2 * root * root), y=y, profit=y / 2, income=y, c=y)
    return r, [r["w1"] > r["w0"], r["c1"] > r["c0"]]


def _duopoly():
    r = {}
    # Independent systems of linear first-order conditions [4,b;b,11/5]q=1.
    for state, b in (("n", 1), ("j", 2)):
        det = F(44, 5) - b * b
        x = (F(11, 5) - b) / det
        y = (4 - b) / det
        p = 1 - x - y
        f1, f2 = (p - x) * x, (p - y / 10) * y
        _suffix(r, state, q1=x, q2=y, total=x + y, profit1=f1, profit2=f2, joint=f1 + f2)
    return r, [r["q1n"] > r["q1j"] and r["q2n"] > r["q2j"], r["profit1n"] > r["profit1j"]]


def _subsistence():
    r = {}
    for t, minimum in enumerate((F(3, 2), F(7, 2))):
        # Write clearing in y. X wealth is net of the minimum in units of x.
        p = F(13, 2) / (F(2, 5) * (2 - minimum) + F(3, 4) * F(15, 2))
        ya = F(2, 5) * (10 + p * (2 - minimum))
        xa = 2 + (10 - ya) / p
        _suffix(r, t, p=p, xa=xa, ya=ya, xb=10 - xa, yb=12 - ya)
    return r, [r["p1"] > r["p0"], r["xb1"] > r["xb0"]]


def _varieties():
    r = {}
    with localcontext(prec=60):
        s, sigma, c, F0, B, f = (
            Decimal(9) / 25,
            Decimal("3.5"),
            Decimal("0.8"),
            Decimal("4.5"),
            Decimal("1.25"),
            Decimal("2.75"),
        )
        price = sigma * c / (sigma - 1)
        x = (F0 + B + f) / (price - c)
        for rule, fee in (("f", f), ("r", Decimal(0))):
            # Balance labor demand, including competitive good consumption.
            real = (F0 + B + f - fee) + c * x
            n = s * 1973 / (real + (1 - s) * fee)
            outside = 1973 - n * real
            W = (1 - s) * outside.ln() + s * (x.ln() + sigma / (sigma - 1) * n.ln())
            _suffix(r, rule, n=n, output=x, price=price, outside=outside, rebate=n * fee, W=W)
    return r, [r["nf"] == r["nr"], r["Wf"] > r["Wr"]]


def _provision():
    r = {}
    tastes = (F(1), F(2), F(1, 2))
    for t in (0, 2, 5):
        wealth = (9 - t, 6 + t, 2)
        candidates = []
        # Conditional on a contributing subset, private consumption is G/a_i.
        for mask in range(8):
            active = [i for i in range(3) if mask & (1 << i)]
            g = F(1 + sum(wealth[i] for i in active)) / (1 + sum(1 / tastes[i] for i in active))
            gifts = [w - g / a for w, a in zip(wealth, tastes)]
            if all((i in active) == (amount > 0) for i, amount in enumerate(gifts)):
                candidates.append((g, [max(F(0), v) for v in gifts]))
        ((total, (x, y, z)),) = candidates
        _suffix(r, t, g1=x, g2=y, g3=z, G=total, c1=wealth[0] - x)
    return r, [r["G2"] == r["G0"], r["G5"] == r["G0"]]


def answers():
    key = {}
    for name, question in zip(
        REQUIREMENTS,
        (_exchange, _production, _duopoly, _subsistence, _varieties, _provision),
        strict=True,
    ):
        values, claims = question()
        key[name] = {
            "values": {k: float(v) for k, v in values.items()},
            "claims": claims,
            "requirements": REQUIREMENTS[name],
        }
    return key


def paper_comparison():
    exact = _duopoly()[0]
    rows = []
    for field, reported in PUBLISHED.items():
        half_unit = F(1, 2 * 10 ** len(reported.split(".")[1]))
        error = abs(exact[field] - F(reported))
        rows.append(
            {
                "field": field,
                "exact": str(exact[field]),
                "published": reported,
                "within_rounding": error <= half_unit,
            }
        )
    return rows
