"""Explicit scenario inputs for each of the nine extensions in section IV."""

from .algorithm import solve_algorithm
from .data_compute import REGIMES, Parameters, number, parse_spec
from .digital import solve_digital
from .energy import solve_energy
from .externalities import solve_privacy, solve_uncontrolled
from .growth import balanced_growth
from .knowledge import solve_knowledge
from .model import SpecError, fields
from .resale import solve_all
from .synthesis import solve_synthesis

# Require a choice where the publication leaves alternatives. Never silently
# switch the two labor costs to match a figure.
EXTENSIONS = {
    "resale": (solve_all, {}),
    "synthesis": (solve_synthesis, {"beta": float, "zeta1": float, "zeta2": float}),
    "growth": (
        balanced_growth,
        dict.fromkeys(("n", "rho", "delta", "eta", "beta", "alpha"), float),
    ),
    "privacy": (solve_privacy, {"regime": REGIMES, "exponent": float}),
    "uncontrolled": (
        solve_uncontrolled,
        dict.fromkeys(("D_hat", "eta1_hat", "eta2_hat", "phi_hat"), float),
    ),
    "digital": (
        solve_digital,
        {"regime": REGIMES, "intensity": float, "beta2": float, "literal": bool},
    ),
    "knowledge": (solve_knowledge, {"A": float, "omega": float, "variant": ("printed", "foc")}),
    "algorithm": (
        solve_algorithm,
        {
            "regime": ("closed", "open"),
            "efficiency": float,
            "A": float,
            "variant": ("printed", "figure", "foc"),
        },
    ),
    "energy": (solve_energy, {"E": float, "epsilon": float, "variant": ("printed", "all")}),
}


def run_extension(scenario: dict) -> dict:
    fields(scenario, "scenario", ("kind", "settings"), ("model",))
    kind = scenario["kind"]
    if not isinstance(kind, str) or kind not in EXTENSIONS:
        raise SpecError("invalid_extension", "scenario.kind", "Choose a section IV extension.")
    required = ("kind", "settings") + (() if kind == "growth" else ("model",))
    fields(scenario, "scenario", required)
    function, keys = EXTENSIONS[kind]
    settings = fields(scenario["settings"], "scenario.settings", tuple(keys))
    for key, domain in keys.items():
        path, value = f"scenario.settings.{key}", settings[key]
        if domain is float:
            number(value, path)
        elif domain is bool:
            if not isinstance(value, bool):
                raise SpecError("invalid_parameter", path, "Use a Boolean.")
        elif value not in domain:
            raise SpecError("invalid_parameter", path, f"Choose one of {domain}.")
    if kind == "growth":
        return function(**settings)
    return function(parse_spec(scenario["model"]), **settings)


def illustrations() -> list[dict]:
    """Additional examples for extensions without numerical exhibits."""
    cases = []

    def add(kind: str, **settings) -> None:
        scenario = {"kind": kind, "settings": settings}
        if kind != "growth":
            scenario["model"] = Parameters().to_dict()
        cases.append({"scenario": scenario, "result": run_extension(scenario)})

    for alpha in (0.03, 0.4, 0.1, 0.28):
        add("growth", n=0.02, rho=0.04, delta=0.05, eta=0.6, beta=0.5, alpha=alpha)
    for exponent in (-1, 1):
        for regime in REGIMES:
            add("privacy", regime=regime, exponent=exponent)
    for D in (0, 1, 4, 8):
        add("uncontrolled", D_hat=D, eta1_hat=0.3, eta2_hat=0.3, phi_hat=0.1)
    for variant in ("foc", "printed"):
        add("knowledge", A=1, omega=0.5, variant=variant)
    for E in (6, 2.5, 1):
        add("energy", E=E, epsilon=1, variant="all")
    add("energy", E=2.5, epsilon=1, variant="printed")
    return cases
