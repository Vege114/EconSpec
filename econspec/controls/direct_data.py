"""Independent, standard-library solver for the two interior equilibria.

Both shares eta1, eta2 must be strictly between 0 and 1. Costs chi_s and
chi_c and the initial stock N are positive, gamma > 1, phi >= 0. For a fixed
positive N any finite theta is admissible. This solves the stated equations
only, without imposing boundary or dynamic optimality conditions.
"""

from math import isfinite, log, log1p


def _root(f):
    """Solve a decreasing equation with limiting signs + and - on (0, 1)."""
    lo, hi = 0.0, 1.0
    while True:
        x = (lo + hi) / 2.0
        if x == lo or x == hi:
            if lo == 0.0 or hi == 1.0:
                raise ArithmeticError("Interior solution outside float resolution")
            return min((lo, hi), key=lambda z: abs(f(z)))
        y = f(x)
        if not isfinite(y):
            raise ArithmeticError("Nonfinite function value")
        if y == 0:
            return x
        if y > 0:
            lo = x
        else:
            hi = x


def solve(eta1=0.65, eta2=0.65, chi_s=0.2, chi_c=0.2, gamma=2.5, N=1, theta=0.85, phi=0.1):
    """Return planner and market allocations. residual = max(|FOC1|, |FOC2|)."""
    if not all(map(isfinite, (eta1, eta2, chi_s, chi_c, gamma, N, theta, phi))):
        raise ValueError("All parameters must be finite")
    if not (0 < eta1 < 1 and 0 < eta2 < 1):
        raise ValueError("Require 0 < eta1, eta2 < 1")
    if min(chi_s, chi_c, N) <= 0 or gamma <= 1 or phi < 0:
        raise ValueError("Require chi_s, chi_c, N > 0, gamma > 1 and phi >= 0")
    Gamma = 1.0 / (gamma - 1) + eta1

    def regime(alpha, beta):
        # Given r, the second equation determines k directly. The first
        # equation's left side minus right side decreases strictly in s.
        def allocations(r):
            a = alpha * r * eta2 + beta * eta1
            b = alpha * r * (1 - eta2) + beta * (1 - eta1)
            k = alpha * r * (1 - eta2) / b
            s = _root(lambda z: a / z - phi * (z / chi_s) / chi_s - b / (1 - z))
            d, K = s / chi_s, (1 - s) / chi_c
            dn = N**theta * d**eta2 * (k * K) ** (1 - eta2)
            if not (0 < k < 1 and 0 < dn < float("inf")):
                raise ArithmeticError("Allocation outside float range")
            return s, k, d, K, dn

        # Equate log(dn/N) and log(r/(1-r)), excluding the zero-growth
        # boundary. The gap goes from +infinity to -infinity for eta2 > 0.
        def gap(r):
            dn = allocations(r)[-1]
            return log(dn) - log(N) - log(r) + log1p(-r)

        s, k, d, K, dn = allocations(_root(gap))
        # Reconstruct r from the allocation and check both original equations.
        r = dn / (N + dn)
        eq1 = (
            (alpha * r * eta2 + beta * eta1) / s
            - phi * d / chi_s
            - (alpha * r * (1 - eta2) + beta * (1 - eta1)) / (1 - s)
        )
        eq2 = alpha * r * (1 - eta2) / k - beta * (1 - eta1) / (1 - k)
        log_c = Gamma * log(N + dn) + eta1 * log(d) + (1 - eta1) * log((1 - k) * K)
        result = {
            "L_s": s,
            "kappa": k,
            "d": d,
            "K_c": K,
            "delta_N": dn,
            "log_c": log_c,
            "W": log_c - phi * d * d / 2,
            "residual": max(abs(eq1), abs(eq2)),
        }
        if not (0 < r < 1 and all(map(isfinite, result.values()))):
            raise ArithmeticError("Solution outside float range")
        return result

    return {"planner": regime(Gamma, 1.0), "market": regime(1 / gamma, 1 - 1 / gamma)}


if __name__ == "__main__":
    import json

    print(json.dumps(solve(), indent=2))
