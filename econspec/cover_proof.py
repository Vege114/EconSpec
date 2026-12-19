"""Kernel-checked partitions and conditional continuous-domain implications."""

from fractions import Fraction

from . import enclosures
from . import proof as lean
from .jsonio import MAX_INPUT, encode_json
from .model import SpecError, rational
from .records import make_record
from .resources import bundled_dir

_LIBRARY = "PolicyCover"
_LAWS = (
    "closed_split",
    "coverage",
    "inner_subset",
    "disjoint_interiors",
    "leaf_checks",
    "band_transfer",
    "leaf_decision",
    "uniform",
)
_AXES = {"eta1": "e", "eta2": "f", "rate": "rate", "phi": "phi"}
_CONSTANTS = ("N", "theta", "gamma", "chi_s", "chi_c")
_METRICS = ("delta_W", "delta_d", "gap_gain")


def _unsupported(path, message):
    return SpecError("unsupported_proof", path, message)


def _lit(value):
    return lean._literal(rational(value, "certificate.bound", digits=512))


def _pair(span):
    return "⟨" + ", ".join(map(_lit, span)) + "⟩"


def _box(cell, fixed):
    return "⟨" + ", ".join(_pair(cell.get(k, (fixed[k], fixed[k]))) for k in _AXES) + "⟩"


def _limits(row):
    return "⟨" + ", ".join(_pair(row["bounds"][k]) for k in _METRICS) + "⟩"


def _tree(region, fixed):
    """Reconstruct internal nodes. Retain each actual published leaf independently."""
    leaves = {entry["path"]: entry for entry in region["leaves"]}

    def visit(path, box):
        pad = "  " * (len(path) + 1)
        if path in leaves:
            item = leaves[path]
            return f"{pad}(.leaf {_box(item['box'], fixed)} {_limits(item)})"
        key = max(_AXES, key=lambda k: box[k][1] - box[k][0])
        lo, hi = box[key]
        mid = (lo + hi) / 2
        left = visit(path + "0", {**box, key: (lo, mid)})
        right = visit(path + "1", {**box, key: (mid, hi)})
        return f"{pad}(.split .{_AXES[key]} {_lit(mid)}\n{left}\n{right})"

    root = {
        k: tuple(Fraction(s) for s in region["box"].get(k, (fixed[k], fixed[k]))) for k in _AXES
    }
    return visit("", root)


def _fragment(region, fixed, index):
    axis = "gap" if fixed["closer"] else "quantity"
    root = f"domain{index}"
    tree = f"partition{index}"
    bounds = f"bounds{index}"
    joint = "true" if region["joint"] else "false"
    meta, valid, union, separated, margins, statement = (
        f"{k}{index}" for k in ("summary", "verified", "covered", "separated", "margins", "checked")
    )
    size = len(region["leaves"])
    sign = (
        f" ∧\n    tol < {bounds}.welfare.lo ∧ tol < {bounds}.{axis}.lo" if region["joint"] else ""
    )
    signs = (
        f"tol < b.welfare.lo ∧ tol < b.{axis}.lo"
        if region["joint"]
        else f"b.welfare.hi < -tol ∨ b.{axis}.hi < -tol"
    )
    result = (
        f"0 < (solve model x).welfare ∧ 0 < (solve model x).{axis} ∧\n"
        f"    i.val tol < (solve model x).welfare ∧ i.val tol < (solve model x).{axis}"
        if region["joint"]
        else f"(((solve model x).welfare < 0 ∧ (solve model x).welfare < i.val (-tol)) ∨\n"
        f"     ((solve model x).{axis} < 0 ∧ (solve model x).{axis} < i.val (-tol)))"
    )
    source = f"""def {root} : Box := {_box(region["box"], fixed)}
def {bounds} : Limits := {_limits(region)}
def {tree} : Tree :=
{_tree(region, fixed)}

theorem {meta} : {root}.valid = true ∧ {tree}.count = {size} ∧
    {tree}.hull = {bounds}{sign} := by
  decide +kernel

theorem {valid} : {tree}.accept model.closer {joint} {bounds} {root} = true := by
  decide +kernel

theorem {union} (i : Embed R) (x : Point R) :
    {root}.inside i x ↔ ∃ cell limits, {tree}.has cell limits ∧ cell.inside i x :=
  coverage {valid} i x

theorem {separated} (i : Embed R) (x : Point R) (c d : Box) (a b : Limits)
    (hc : {tree}.has c a) (hd : {tree}.has d b) (hx : c.inner i x) (hy : d.inside i x) :
    c = d ∧ a = b :=
  disjoint_interiors {valid} hc hd hx hy

theorem {margins} (c : Box) (b : Limits) (h : {tree}.has c b) :
    {bounds}.encloses b = true ∧ ({signs}) := by
  obtain ⟨inc, sign⟩ := leaf_checks {valid} h
  exact ⟨inc, of_decide_eq_true sign⟩

theorem {statement} (i : Embed R) (solve : Constants → Point R → Outcome R)
    (h : Estimates {tree} model i solve) (x : Point R) (hx : {root}.inside i x) :
    {bounds}.inside i (solve model x) ∧
    {result} :=
  uniform {valid} h x hx
"""
    return source, [meta, valid, union, separated, margins, statement]


def _instance(certificate):
    mode = certificate["sharing"] == "closer_to_planner"
    fixed = {**certificate["base"]["parameters"], "rate": certificate["rate"], "closer": mode}
    args = ", ".join([*(_lit(fixed[k]) for k in _CONSTANTS), str(mode).lower()])
    source = f"""import PolicyCover
open EconSpec.PolicyCover
open Lean.Grind

def model : Constants := ⟨{args}⟩
theorem settings : model.valid = true ∧ tol = {_lit(certificate["settings"]["sign_tolerance"])} := by
  decide +kernel

variable {{R : Type u}} [Field R] [LE R] [LT R] [Std.IsLinearOrder R]
  [Std.LawfulOrderLT R] [OrderedRing R]
"""
    regions = []
    audits = ["settings"]
    for j, region in enumerate(certificate["regions"]):
        if region["joint"] is None:
            raise _unsupported(f"boxes[{j}]", "Use a box with a uniform decision, or split it.")
        fragment, names = _fragment(region, fixed, j)
        source += "\n" + fragment
        audits.extend(names)
        regions.append(
            {
                "id": region["id"],
                "status": region["status"],
                "joint": region["joint"],
                "box": {k: region["box"].get(k, [fixed[k], fixed[k]]) for k in _AXES},
                "leaves": len(region["leaves"]),
                "bounds": {k: region["bounds"][k] for k in (*_METRICS, "sharing_gain")},
                "leaf_order": sorted(row["path"] for row in region["leaves"]),
                "theorems": names,
            }
        )
    source += "\n" + "".join(f"#print axioms {name}\n" for name in audits)
    binding = {
        "constants": {k: fixed[k] for k in _CONSTANTS},
        "axes": list(_AXES),
        "sharing": certificate["sharing"],
        "sign_tolerance": certificate["settings"]["sign_tolerance"],
        "regions": regions,
        "theorems": ["EconSpec.PolicyCover." + k for k in _LAWS] + audits,
    }
    return source, binding


def proof(spec: dict, *, check: bool) -> dict:
    """Build a fresh interval certificate. Only checked rational literals enter Lean."""
    certificate = enclosures.run(spec)
    verification = enclosures.verify(spec, certificate)
    if not verification["valid"]:
        if verification["reason"] == "incomplete":
            raise _unsupported(
                "boxes", "Resolve every leaf before exporting a continuous-domain theorem."
            )
        raise SpecError("invalid_certificate", "boxes", "The interval recheck failed.")
    source, binding = _instance(certificate)
    formal = bundled_dir("formal")
    library = (formal / (_LIBRARY + ".lean")).read_text(encoding="utf-8")
    result = {
        "status": "unchecked",
        "library": _LIBRARY,
        "source": source,
        "library_source": library,
        "toolchain": (formal / "lean-toolchain").read_text().strip(),
        "theorem": "EconSpec.PolicyCover.uniform",
        "evidence": {
            "calculation": "verified",
            "coverage": "undetermined",
            "theorem": "undetermined",
        },
        "assumptions": [
            "Rational endpoints are interpreted in a linearly ordered field by an order-preserving, zero-preserving embedding.",
            "At every point of each closed leaf, the stated welfare, data and gap-gain intervals enclose the corresponding policy effects.",
            "The model equations, the interval estimates and directed rounding are checked outside Lean.",
        ],
        "claim": (
            "The closed leaves cover exactly the requested regions. Under the uniform local estimates, "
            "the aggregate bounds and each region's strict improvement or failure hold at every point."
        ),
        "binding": binding,
        "certificate": certificate,
        "verification": verification,
    }
    if check:
        unit = {
            "source": library + "\n" + source.removeprefix("import PolicyCover\n"),
            "binding": binding,
            "toolchain": result["toolchain"],
        }
        checked = lean._check(unit, None, paper=True)
        result.update({k: checked[k] for k in ("status", "lean", "axioms")})
        result["evidence"].update(coverage="proved", theorem="proved_conditional")
    tool = "check_cover" if check else "export_cover"
    record = make_record(tool, {"spec": spec}, result)
    if len(encode_json(record, pretty=True).encode()) + 1 > MAX_INPUT:
        raise SpecError(
            "record_too_large", "max_leaves", "Reduce the leaf budget or split the regions."
        )
    return result
