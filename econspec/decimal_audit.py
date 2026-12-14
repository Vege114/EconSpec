"""Independent high-precision audit of equations (15)–(18).

Use labor in storage and innovation as the two coordinates. Newton's method
on a strictly concave objective is independent of the logit/bisection solver.
This module intentionally imports no production solver or calibration data.
"""

from decimal import Decimal, localcontext


def reference(parameters: dict, regime: str) -> dict:
    """Return decimal strings for a conventional interior parameterization."""
    if regime not in ("planner", "market"):
        raise ValueError("Unknown regime")
    with localcontext() as ctx:
        ctx.prec = 60
        e, f, cs, cc, g, N, t, phi = (
            Decimal(str(parameters[k]))
            for k in ("eta1", "eta2", "chi_s", "chi_c", "gamma", "N", "theta", "phi")
        )
        a, b = (g / (g - 1) - (1 - e), Decimal(1)) if regime == "planner" else (1 / g, 1 - 1 / g)
        one = Decimal(1)
        target = Decimal("1e-45")
        q = b * (1 - e)
        h = 1 - f

        def technology(s: Decimal, j: Decimal):
            data = s / cs
            capital = (1 - s - j) / cc
            entry = (t * N.ln() + f * data.ln() + h * (j / cc).ln()).exp()
            loss = phi * data**2 / 2
            potential = a * (N + entry).ln() + b * e * data.ln() + q * capital.ln() - loss
            return potential, entry

        s = j = one / 3
        for iteration in range(1, 81):
            value, entry = technology(s, j)
            u = 1 - s - j
            r = entry / (N + entry)
            v = a * r * (1 - r)
            gs = (b * e + a * r * f) / s - q / u - phi * s / cs**2
            gj = a * r * h / j - q / u
            error = max(abs(gs), abs(gj))
            if error <= target:
                break
            ss = (v * f**2 - b * e - a * r * f) / s**2 - q / u**2 - phi / cs**2
            sj = v * f * h / (s * j) - q / u**2
            jj = (v * h**2 - a * r * h) / j**2 - q / u**2
            determinant = ss * jj - sj**2
            ds = (sj * gj - jj * gs) / determinant
            dj = (sj * gs - ss * gj) / determinant
            step = one
            while step > target:
                x, y = s + step * ds, j + step * dj
                if x > 0 and y > 0 and x + y < 1:
                    gain = (gs * ds + gj * dj) * step / 4
                    # In the quadratic convergence region the objective
                    # improvement can fall below the precision of its level.
                    if error < Decimal("1e-24") or technology(x, y)[0] >= value + gain:
                        s, j = x, y
                        break
                step /= 2
            else:
                raise ArithmeticError("Decimal line search failed")
        else:
            raise ArithmeticError("Decimal verification failed to converge")

        # Reconstruct CES output per variety, independently of Γ.
        d, K = s / cs, (1 - s) / cc
        M = N + entry
        y = d**e * (u / (cc * M)) ** (1 - e)
        c = (M * y ** ((g - 1) / g)) ** (g / (g - 1))
        cost = phi * d**2 / 2
        levels = {
            "d": d,
            "K_c": K,
            "kappa": j / (1 - s),
            "delta_N": entry,
            "log_c": c.ln(),
            "privacy": -cost,
            "W": c.ln() - cost,
        }
        return {
            "values": {k: str(v) for k, v in levels.items()},
            "gradient_norm": str(error),
            "iterations": iteration,
            "precision": ctx.prec,
        }
