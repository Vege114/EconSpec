#!/usr/bin/env python3
"""Separate economic checks for the families of the examples and five disputed items.

No submitted program or archived reference implementation is imported or run.
These checks are diagnostic only. They never feed back into registered scores.
"""
import argparse
import hashlib
import io
import json
import re
import zipfile
from collections import Counter
from decimal import Decimal as D, localcontext
from pathlib import Path

BUNDLE = "c190da2316e8b04228dcfa58004b33f9fa129d5dd151d7ef48d976e2440a2959"
TINY = D("1e-50")


def check(test, message):
    if not test:
        raise ValueError(message)


def risk(income, p, low, wage, high, beta, h):
    # Strict concavity. Search for the unique sign change without dividing by c.
    def slope(s):
        return beta * (income-s) * (p*low/(wage+low*s) + (1-p)*high/(h+high*s)) - 1

    a, b = D(0), income
    check(slope(a) > 0 > slope(b), "interior investment")
    for _ in range(210):
        m = (a+b) / 2
        if slope(m) > 0:
            a = m
        else:
            b = m
    s = (a+b)/2
    check(abs(slope(s)) < TINY, "marginal condition")
    return dict(c=income-s, s=s, bad=wage+low*s, good=h+high*s)


def exchange(a, future_a, b, future_b, beta, gamma, cap):
    # Equate the two inverse loan schedules, then check the borrowing limit.
    numerator = future_a*gamma*b - future_b*beta*a
    denominator = future_a*(1+gamma) + future_b*(1+beta)
    x = min(cap, numerator/denominator)
    r = future_b / (gamma*b-(1+gamma)*x)
    a0, a1, b0, b1 = a+x, future_a-r*x, b-x, future_b+r*x
    slack = a1-beta*r*a0
    check(min(a0, a1, b0, b1, r) > 0 and abs(b1-gamma*r*b0) < TINY, "lender")
    check(slack >= -TINY and abs((cap-x)*slack) < TINY, "borrower")
    check(abs(a0+b0-a-b) < TINY and abs(a1+b1-future_a-future_b) < TINY, "clearing")
    return dict(R=r, loan=x, A0=a0, A1=a1, B0=b0, B1=b1)


def production(l0, a0, l1, a1, discount, fee):
    # The firm's problem in sqrt(labour) is a concave quadratic.
    def sector(labour, a):
        w = a/(2*labour.sqrt())
        profit = a*a/(4*w)
        c = w*labour + profit
        check(abs(c-a*labour.sqrt()) < TINY, "goods market")
        return w, profit, c

    w0, pi0, c0 = sector(l0, a0)
    w1, pi1, c1 = sector(l1, a1)
    gain = (c1-c0)/discount - fee
    return dict(w0=w0, pi0=pi0, w1=w1, pi1=pi1, gain=gain, accept=D(gain > 0))


def claim(text, base, alt):
    direct = re.fullmatch(r"另一情景的 (\w+) 严格(高|低)于基准。", text)
    if direct:
        k, sign = direct.groups()
        return alt[k] > base[k] if sign == "高" else alt[k] < base[k]
    ratio = re.fullmatch(r"(\w+) 的变动绝对值(大|小)于其基准绝对值的 (\d+)%。", text)
    check(ratio is not None, "unknown statement")
    k, sign, pct = ratio.groups()
    diff, threshold = abs(alt[k] - base[k]), abs(base[k])*D(pct)/100
    return diff > threshold if sign == "大" else diff < threshold


def counterexample(family, nums):
    if family == "i11":
        n, price, cost, low, high = nums
        # The same two admissible cost assumptions reverse the choice in both cases.
        margins = [(price-cost)*v/n for v in (low, high)]
        fixed = max(margins) + 1
        check(all(0 < m < fixed for m in margins), "entry decision")
        return "clarify"
    n, tail, regular, z1, z2 = nums
    check(n > tail > 0 and 0 < regular < min(z1, z2), "observed wage")
    # Keep one underlying population at both reporting thresholds in each world.
    def statistics(top):
        total = tail*top + (n-tail)*regular
        return top, total/n, total, top/total
    x, y = statistics(max(z1, z2)+1), statistics(max(z1, z2)*3)
    check(all(v != w for v, w in zip(x, y)) and 0 < x[-1] < y[-1] < 1, "wage vector")
    return "unsupported"


def verify(z):
    examples = {"H01374a69936891bb", "He232be736ccb2865", "H004d30ca0c584384",
                "H05c5626fd2da1206", "H08f134f1fd21d813"}
    disputed = set(json.loads(z.read("disputed-ids.json")))
    models = dict(c06=risk, c07=exchange, c14=production)
    families, counts = Counter(), Counter()
    worst, reviewed = D(0), set()
    for name in sorted(z.namelist()):
        if not re.fullmatch(r"opening/questions/H[0-9a-f]{16}\.json", name):
            continue
        q = json.loads(z.read(name))
        ref = json.loads(z.read(name.replace("questions/", "references/")), parse_float=D, parse_int=D)
        family = ref["family"]
        if family not in (*models, "i11", "u05"):
            continue
        reviewed.add(q["id"])
        families[family] += 1
        nums = [D(v) for v in re.findall(r"(?<![A-Za-z0-9])\d+(?:\.\d+)?", q["prompt"])]
        if family not in models:
            check(counterexample(family, nums) == ref["status"], "scope verdict")
            counts["counterexample_items"] += 1
            continue
        model = models[family]
        if family == "c14":
            # Four binary labels in the instructions (accept and regime indices).
            check(nums[5:-2] == [1, 0, 0, 1], "regime labels")
            nums = nums[:5] + nums[-2:]
        base, alt = (model(*nums[:-2], h) for h in nums[-2:])
        values = {s+k: v for s, bundle in (("base_", base), ("alt_", alt)) for k, v in bundle.items()}
        truths = [claim(t, base, alt) for t in q["claims"]]
        check(values.keys() == ref["values"].keys() == set(q["fields"]), "fields")
        check(truths == ref["claims"] and ref["status"] == "solved", "claim or status")
        worst = max(worst, *(abs(v-ref["values"][k]) for k, v in values.items()))
        counts["values"] += len(values)
        counts["claims"] += len(truths)
        if q["id"] in disputed:
            counts["disputed_values"] += len(values)
            counts["disputed_claims"] += len(truths)
    check(families == dict(c06=10, c07=10, c14=10, i11=5, u05=5), "family coverage")
    check((examples | disputed) <= reviewed and worst < D("1e-9"), "example validation")
    return dict(families=families, counts=counts, max_absolute_error=f"{worst:.8E}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence", type=Path)
    data = (parser.parse_args().evidence / "replication.zip").read_bytes()
    check(hashlib.sha256(data).hexdigest() == BUNDLE, "bundle digest")
    with zipfile.ZipFile(io.BytesIO(data)) as z, localcontext() as ctx:
        ctx.prec = 70
        print(json.dumps(verify(z), indent=2, sort_keys=True))

