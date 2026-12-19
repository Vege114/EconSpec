"""Two households with equal endowments (1/2, 1/2) and Cobb-Douglas tastes."""

import json
import math
from decimal import Decimal
from numbers import Real


def _share(value, name):
    if isinstance(value, bool) or not isinstance(value, (Real, Decimal)):
        raise TypeError(f"{name} must be a real number")
    try:
        value = float(value)
    except (ValueError, OverflowError) as error:
        raise ValueError(f"{name} must be a finite share") from error
    if not 0.0 < value < 1.0:
        raise ValueError(f"{name} must lie strictly between 0 and 1")
    return value


def solve(a1=0.5, a2=0.25):
    """Return one equilibrium. Use solve(0.75) for the second specification."""
    shares = (_share(a1, "a1"), _share(a2, "a2"))
    # With common income m and p_y = 1, demands are a*m/p_x and (1-a)*m.
    # Clearing both markets gives m*sum(1-a) = 1 and p_x = m*sum(a).
    sx = math.fsum(shares)
    sy = math.fsum(1.0 - a for a in shares)
    px, py = sx / sy, 1.0
    income = 1.0 / sy
    households = [
        {"id": j, "a": a, "income": income, "x": a / sx, "y": (1.0 - a) / sy}
        for j, a in enumerate(shares, 1)
    ]

    # Substitute the reported numbers into the original constraints and
    # cross-multiplied interior optimality conditions, keeping signed errors.
    residuals = {"numeraire": py - 1.0}
    for good in ("x", "y"):
        residuals[f"market_{good}"] = math.fsum(h[good] for h in households) - 1.0
    for h in households:
        j, a, m = h["id"], h["a"], h["income"]
        x, y = h["x"], h["y"]
        if min(px, py, m, x, y) <= 0.0:
            raise ArithmeticError("The equilibrium is outside floating-point range")
        residuals[f"income_{j}"] = m - (0.5 * px + 0.5 * py)
        residuals[f"budget_{j}"] = px * x + py * y - m
        residuals[f"foc_{j}"] = a * py * y - (1.0 - a) * px * x

    for key, error in residuals.items():
        scale = max(1.0, income) if key.startswith(("income_", "budget_")) else 1.0
        if not math.isfinite(error) or abs(error) > 1e-12 * scale:
            raise ArithmeticError(f"Equilibrium check failed for {key}: {error}")
    return {
        "prices": {"x": px, "y": py},
        "households": households,
        "residuals": residuals,
        "max_abs_residual": max(map(abs, residuals.values())),
    }


if __name__ == "__main__":
    print(json.dumps({"baseline": solve(), "alternative": solve(0.75)}, indent=2, allow_nan=False))
