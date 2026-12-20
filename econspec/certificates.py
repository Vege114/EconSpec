"""Bind a trusted Lean library and generated instance to the economic primitives.

Only the package libraries and rational literals enter the Lean subprocess.
The model and any archived text stay outside this trust boundary.
"""

from . import data_compute, instruments, knowledge_growth, olg, production, proof, static_model
from .experiments import counterfactual
from .model import KIND, SpecError, fields, parse_model, rational
from .production_instance import production_instance
from .resources import bundled_dir
from .solver import compile_model
from .static_compile import compile_static


def _exchange(raw, transfer):
    model = parse_model(raw)
    instance = proof.export_lean(model, transfer)
    trial = counterfactual(model, transfer)
    return {
        "library": "EconSpec",
        "binding": instance["binding"],
        "source": instance["source"],
        "assumptions": [
            "positive Cobb-Douglas shares",
            "nonnegative rational endowments",
            "positive aggregate supplies and individual wealth",
            "feasible numeraire transfer from b to a",
            "price of y equals one",
        ],
        "compiled": {
            "baseline": compile_model(model),
            "after": compile_model(parse_model(trial["model_after"])),
        },
        "solution": trial,
        "theorem": "EconSpec.certify",
        "claim": "Unique competitive equilibria, transfer effect, compiled coefficients and demands.",
    }


def _production(raw):
    model = static_model.parse(raw)
    if not model.firms:
        raise SpecError(
            "unsupported_proof", "model.firms", "Use a production model or a two-good transfer."
        )
    system = compile_static(model)
    solution = production.solve(model)
    source = production_instance(model, solution, system)
    firm, household = model.firms[0], model.households[0]
    return {
        "library": "Production",
        "binding": {
            "household": household.id,
            "firm": firm.id,
            "factor": model.factor,
            "numeraire": firm.output,
            "productivity": str(firm.productivity),
            "endowment": str(model.resources[model.factor]),
            "wage": f"p.{model.factor}",
            "input": f"input.{firm.id}",
            "output": f"output.{firm.id}",
            "profit": f"profit.{firm.id}",
            "income": f"I.{household.id}",
            "consumption": f"c.{household.id}.{firm.output}",
            "leisure": f"c.{household.id}.{model.factor}",
        },
        "assumptions": [
            "one price-taking firm with free disposal and y² ≤ A²L",
            "A > 0",
            "one household with full profit ownership",
            "only final consumption valued",
            "positive rational square factor endowment",
            "price of final good equals one",
        ],
        "compiled": system,
        "solution": solution,
        "source": source,
        "theorem": "EconSpec.Production.certify",
        "claim": "Unique rational equilibrium and equivalence of optimization, active equations and reduced system.",
    }


def _paper(raw):
    p = data_compute.parse_spec(raw)
    # Preserve rational literals as written, independently of the binary64 experiment.
    params = {
        k: rational(raw["parameters"].get(k, v), f"model.parameters.{k}", digits=64)
        for k, v in p.to_dict()["parameters"].items()
    }
    if params["eta1"] != params["eta2"] and p.eta1 == p.eta2:
        raise SpecError(
            "precision_loss",
            "model.parameters.eta2",
            "Distinct elasticities collapse to the same binary64 input. Rescale the comparison.",
        )
    if params["phi"] != 0:
        raise SpecError(
            "unsupported_proof",
            "model.parameters.phi",
            "The zero-privacy theorem requires phi = 0.",
        )
    declarations = "\n".join(
        f"def {k} : Rat := {proof._literal(params[k])}"
        for k in ("phi", "N", "eta1", "eta2", "gamma")
    )
    source = f"""import DataCompute
open EconSpec.DataCompute
{declarations}

theorem checked (tM tP sM sP kM kP nM nP : Rat) (G : Rat → Rat)
    (hG : ∀ a b : Rat, 0 < a → a ≤ b → G a ≤ G b)
    (hm : ZeroCost N eta1 eta2 G (1 / (gamma - 1)) tM sM kM nM)
    (hp : ZeroCost N eta1 eta2 G (gamma / (gamma - 1) - (1 - eta1)) tP sP kP nP) :
    phi = 0 ∧ kM < kP ∧ (sP < sM ↔ eta2 < eta1) ∧ (sM < sP ↔ eta1 < eta2) ∧ (sM = sP ↔ eta1 = eta2) := by
  exact ⟨by decide +kernel, zero_privacy N eta1 eta2 gamma tM tP sM sP kM kP nM nP G
    (by decide +kernel) (by decide +kernel) (by decide +kernel) (by decide +kernel) (by decide +kernel) hG hm hp⟩

#print axioms checked
"""
    return {
        "library": "DataCompute",
        "binding": {
            "parameters": {k: str(v) for k, v in params.items()},
            "sM": "market.L_s",
            "sP": "planner.L_s",
            "kM": "market.kappa",
            "kP": "planner.kappa",
            "nM": "market.delta_N",
            "nP": "planner.delta_N",
            "t": "v*r/(1+v*r), r=delta_N/(N+delta_N)",
            "G": "common reduced entry technology",
            "equations": [15, 16, 17, 18],
        },
        "assumptions": [
            "phi = 0",
            "N > 0",
            "gamma > 1",
            "0 < eta1, eta2 < 1",
            "both allocations satisfy ZeroCost, including interiority",
            "G is common and nondecreasing on positive inputs",
        ],
        "compiled": data_compute.compile_spec(p),
        "solution": data_compute.experiment(p),
        "theorem": "EconSpec.DataCompute.zero_privacy",
        "source": source,
        "claim": "Conditional order of storage labor and innovation compute shares. Numeric roots are not certified.",
    }


def certificate(inputs: dict, *, check: bool) -> dict:
    fields(inputs, "arguments", ("model",), ("transfer",))
    raw = inputs["model"]
    if not isinstance(raw, dict):
        raise SpecError("expected_object", "model", "Provide a model object.")
    kind = raw.get("kind", KIND)
    if kind == KIND:
        if "transfer" not in inputs:
            raise SpecError("missing_field", "transfer", "Specify a two-good transfer.")
        result = _exchange(raw, inputs["transfer"])
    elif "transfer" in inputs:
        raise SpecError("unexpected_field", "transfer", "A transfer only applies to exchange.")
    elif kind == olg.KIND:
        from . import pension_proof

        return pension_proof.proof(raw, check=check)
    elif kind == knowledge_growth.KIND:
        from . import growth_proof

        return growth_proof.proof(raw, check=check)
    elif kind == instruments.KIND:
        from . import mix_proof

        return mix_proof.proof(raw, check=check)
    elif kind == static_model.KIND:
        result = _production(raw)
    elif kind == data_compute.KIND:
        result = _paper(raw)
    else:
        raise SpecError("unsupported_proof", "model.kind", "No proof template for this economy.")
    formal = bundled_dir("formal")
    result.update(
        toolchain=(formal / "lean-toolchain").read_text().strip(),
        library_source=(formal / (result["library"] + ".lean")).read_text(encoding="utf-8"),
        status="unchecked",
        evidence={"calculation": "verified", "theorem": "undetermined"},
    )
    if check:
        checked = proof._check(result, None)
        result.update(checked)
        result["evidence"]["theorem"] = (
            "proved_conditional" if kind == data_compute.KIND else "proved"
        )
    return result
