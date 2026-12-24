"""The same model and tool contracts back Python, JSON, MCP and the local lab."""

from __future__ import annotations

import json
from copy import deepcopy

from . import (
    ask,
    branches,
    capacity,
    catalog,
    certificates,
    data_compute,
    dynamic_claim,
    enclosures,
    instruments,
    knowledge_growth,
    olg,
    optimization,
    policy,
    policy_plan,
    production,
    propositions,
    replication,
    research,
    static_model,
    static_schema,
)
from .analyses import BY_TOOL
from .backends import BY_KIND, CHECKERS, FAMILIES
from .experiments import (
    CONDITIONS,
    EFFECTS,
    MAX_AMOUNTS,
    MAX_GRID,
    comparative_statics,
    counterfactual,
    search_counterexample,
)
from .extensions import EXTENSIONS, run_extension
from .model import (
    KIND,
    MAX_AGENTS,
    MAX_GOODS,
    NAME_PATTERN,
    NUMBER_PATTERN,
    Economy,
    SpecError,
    fields,
    parse_model,
    rational,
)
from .proof import check_lean, check_paper_lean, export_lean, fiscal_proof
from .records import make_record
from .resources import bundled_dir
from .solver import compile_model, solve_equilibrium, verify_equilibrium
from .static_compile import compile_static


def example_model() -> dict:
    raw = json.loads((bundled_dir("examples") / "redistribution.json").read_text(encoding="utf-8"))
    return {
        "model": raw,
        "transfer": {"good": "y", "from": "B", "to": "A", "amount": "2"},
    }


def _object(properties: dict, optional: tuple = ()) -> dict:
    return {
        "type": "object",
        "properties": properties,
        "required": [k for k in properties if k not in optional],
        "additionalProperties": False,
    }


def _array(items: dict, low: int, high: int, *, unique: bool = False) -> dict:
    schema = {"type": "array", "minItems": low, "maxItems": high, "items": items}
    if unique:
        schema["uniqueItems"] = True
    return schema


_ID = {"type": "string", "pattern": NAME_PATTERN}
_NUMBER = {"anyOf": [{"type": "number"}, {"type": "string", "pattern": NUMBER_PATTERN}]}
_VECTOR = {"type": "object", "additionalProperties": _NUMBER}
_AGENT = _object(
    {
        "id": _ID,
        "shares": {
            **_VECTOR,
            "description": "All goods, strictly positive shares summing exactly to 1.",
        },
        "endowment": {
            **_VECTOR,
            "description": "All goods, nonnegative quantities; positive wealth.",
        },
    }
)
_MODEL = _object(
    {
        "kind": {"const": KIND, "type": "string"},
        "goods": _array(_ID, 2, MAX_GOODS, unique=True),
        "numeraire": {**_ID, "description": "A listed good with price fixed at 1."},
        "agents": _array(_AGENT, 1, MAX_AGENTS),
    },
    optional=("kind",),
)
_PAPER_MODEL = _object(
    {
        "kind": {"const": data_compute.KIND, "type": "string"},
        "parameters": {
            **_object(
                {key: _NUMBER for key in data_compute.PARAMETERS}, optional=data_compute.PARAMETERS
            ),
            "description": "Table 1 defaults for omitted parameters. eta1, eta2 in (0,1), gamma>1, theta in [0,1], phi≥0, N and chi_s, chi_c positive.",
        },
    }
)
_STATIC_MODEL = static_schema.schema(_object, _array)
_CAPACITY_MODEL = _object(
    {
        "kind": {"const": capacity.KIND},
        "parameters": _object(dict.fromkeys(capacity.PARAMETERS, _NUMBER)),
    }
)
_ASSUMPTIONS = _object(
    {
        k: {"enum": list(research.SHARING)} if k == "sharing" else {"const": value}
        for k, value in research.ASSUMPTIONS.items()
    }
)
_POLICY_MODEL = _object(
    {
        "kind": {"const": policy.KIND},
        "base": _PAPER_MODEL,
        "rate": _NUMBER,
        "assumptions": _ASSUMPTIONS,
    }
)
_QUESTION = {"type": "string", "minLength": 1, "maxLength": 500}
_PLAN = _object(
    {
        "question": _QUESTION,
        "assumptions": _ASSUMPTIONS,
        "confirmed": {"type": "boolean", "const": True},
        "model": _PAPER_MODEL,
        "focus_rate": _NUMBER,
        "rates": _array(_NUMBER, 2, research.MAX_RATES, unique=True),
        "alternative_elasticities": _array(
            _object({"eta1": _NUMBER, "eta2": _NUMBER}), 0, research.MAX_ALTERNATIVES
        ),
    }
)
_SUPPORTED_MODEL = {
    "oneOf": [
        _MODEL,
        _PAPER_MODEL,
        _STATIC_MODEL,
        optimization.MODEL_SCHEMA,
        _CAPACITY_MODEL,
        _POLICY_MODEL,
        *(family.backend.MODEL_SCHEMA for family in FAMILIES),
    ]
}


def _extension_schema(only=None) -> dict:
    choices = []
    for name, (_, options) in EXTENSIONS.items():
        if only and name not in only:
            continue
        settings = {}
        for k, domain in options.items():
            if domain is float:
                settings[k] = _NUMBER
            elif domain is bool:
                settings[k] = {"type": "boolean"}
            else:
                settings[k] = {"type": "string", "enum": list(domain)}
        props = {"kind": {"const": name, "type": "string"}, "settings": _object(settings)}
        if name != "growth":
            props["model"] = _PAPER_MODEL
        choices.append(_object(props))
    return {"type": "object", "oneOf": choices}


_ROUTE = {"good": _ID, "from": _ID, "to": _ID}
_TRANSFER = _object({**_ROUTE, "amount": _NUMBER})
_SCENARIO = {"model": _MODEL, "transfer": _TRANSFER}
_CLAIM = _object(
    {
        "effect": {"type": "string", "enum": list(EFFECTS)},
        "when": {"type": "string", "enum": list(CONDITIONS)},
    }
)

_PROPOSITION = {
    "model": {
        "oneOf": [
            _MODEL,
            _PAPER_MODEL,
            _CAPACITY_MODEL,
            *(m.MODEL_SCHEMA for m in dynamic_claim.BACKENDS.values()),
        ]
    },
    "transfer": _TRANSFER,
    "domain": _object(
        {
            "parameter": _ID,
            "values": _array(_NUMBER, 1, propositions.MAX_POINTS, unique=True),
            "precision": _NUMBER,
            "enclose": {"type": "boolean"},
        },
        ("enclose",),
    ),
    "comparison": _object(
        {
            "quantifier": {"enum": list(propositions.QUANTIFIERS)},
            "left": _ID,
            "right": _ID,
            "metric": _ID,
            "relation": {"enum": list(propositions.RELATIONS)},
            "tolerance": _NUMBER,
            "observation": dynamic_claim.OBSERVATION,
            "conjecture": {"type": "string", "minLength": 1, "maxLength": 1000},
        },
        ("tolerance", "observation", "conjecture"),
    ),
}

# Keep descriptions close to their schemas. Numeric strings preserve exact decimals.
_PROOF_MODEL = {
    "oneOf": [
        _MODEL,
        _STATIC_MODEL,
        _PAPER_MODEL,
        instruments.MODEL_SCHEMA,
        knowledge_growth.MODEL_SCHEMA,
        olg.MODEL_SCHEMA,
    ]
}
_BOX_EVIDENCE = {"spec": enclosures.SCHEMA, "certificate": {"type": "object"}}
_TOOLS = {
    "example_model": ("Get a runnable two-household economy and a transfer from B to A.", {}),
    "validate_model": (
        "Validate the declared model kind and economic assumptions. Return canonical inputs with applicable defaults.",
        {"model": _SUPPORTED_MODEL},
    ),
    "compile_model": (
        "Compile model equations, including source tags and closure diagnostics for static economies.",
        {"model": _SUPPORTED_MODEL},
    ),
    "solve_equilibrium": (
        "Solve a supported model. Inspect status, convergence and checks before using a solution. For economy.system inspect each first-order candidate and its per-agent optimality diagnostics. Exchange uses rational strings. Data-compute returns planner and market solutions.",
        {"model": _SUPPORTED_MODEL},
    ),
    "verify_equilibrium": (
        "Independently check candidate prices and allocations from primitives. Read valid and residuals.",
        {
            "model": {"oneOf": [_MODEL, _STATIC_MODEL]},
            "firms": {
                "type": "object",
                "additionalProperties": _object(
                    {key: _NUMBER for key in ("input", "output", "profit")}
                ),
            },
            "prices": _VECTOR,
            "allocations": {"type": "object", "additionalProperties": _VECTOR},
        },
    ),
    "run_model": ("Compile and solve a model together.", {"model": _SUPPORTED_MODEL}),
    "export_experiment": (
        "Return a portable run_model record with inputs, equations, solution and checks.",
        {"model": _SUPPORTED_MODEL},
    ),
    "delivery_instructions": (
        "Start here for multi-scenario answers. Get a worked Python example and review rules.",
        {"arm": {"type": "string", "enum": ["B", "C"]}, "task": {"type": "object"}},
    ),
    "build_delivery": (
        (
            "Solve named models together. Bind each output field to a path such as "
            "base.solution.candidate.values.x or a JSON calculation over paths."
        ),
        {
            "models": {"type": "object", "additionalProperties": {"type": "object"}},
            "sources": {"type": "object"},
            "claims": {"type": "array", "items": {"type": ["boolean", "null"]}},
        },
    ),
    "verify_delivery": (
        (
            "Replay every scenario, recompute derived fields and optionally compare values "
            "and claims with a separate receipt. Does not certify economic reasoning."
        ),
        {
            "delivery": {"type": "object"},
            "expected": {"type": "object"},
            "task": {"type": "object"},
        },
    ),
    "replay_experiment": (
        "Recompute a saved experiment and report the first mismatch.",
        {"record": {"type": "object"}},
    ),
    "verify_optimization": (
        "Check the primal, dual, stationarity and complementarity residuals of a candidate.",
        {"model": optimization.MODEL_SCHEMA, "candidate": optimization.CANDIDATE_SCHEMA},
    ),
    "verify_capacity": (
        "Check a capped competitive equilibrium against household and firm KKT conditions.",
        {
            "model": _CAPACITY_MODEL,
            "candidate": _object(dict.fromkeys(capacity.QUANTITIES, _NUMBER)),
        },
    ),
    "audit_branches": (
        "Separate equation, price and branch conditions for resale and synthesis.",
        {"scenario": _extension_schema(("resale", "synthesis"))},
    ),
    "test_proposition": (
        "Compare verified outcomes and bracket sign or branch changes. For path models compare policy and baseline at a birth, period, initial_old, steady or lifetime observation.",
        _PROPOSITION,
    ),
    "export_proposition": (
        "Return a replayable test_proposition record including search domain and verified witness, if found.",
        _PROPOSITION,
    ),
    "counterfactual": (
        "Transfer endowments before trade. Return both verified equilibria and exact price changes.",
        _SCENARIO,
    ),
    "comparative_statics": (
        "Re-solve each transfer amount independently, holding the original endowments as baseline.",
        {"model": _MODEL, "transfer": _object(_ROUTE), "amounts": _array(_NUMBER, 1, MAX_AMOUNTS)},
    ),
    "search_counterexample": (
        (
            "Test the non-numeraire price response to a positive numeraire transfer in a two-good economy. "
            "Vary both parties' non-numeraire shares over grid × grid. A clean grid is only finite evidence."
        ),
        {**_SCENARIO, "claim": _CLAIM, "grid": _array(_NUMBER, 1, MAX_GRID, unique=True)},
    ),
    "verify_box": (
        "Recheck complete coverage and the supplied root brackets without solving again.",
        _BOX_EVIDENCE,
    ),
    "audit_box": (
        "Cross-check a continuous policy certificate with rational geometry and fixed-point logarithms. Inspect skipped leaves and failures.",
        _BOX_EVIDENCE,
    ),
    "export_cover": (
        "Generate the Lean library and instance for exact box coverage and conditional policy bounds. Requires a uniform verdict per region.",
        {"spec": enclosures.SCHEMA},
    ),
    "check_cover": (
        "Run Lean and audit axioms for coverage, summary bounds and conditional policy conclusions. Local economic estimates remain assumptions.",
        {"spec": enclosures.SCHEMA},
    ),
    "export_certificate": (
        "Bind a two-good transfer, one-firm production, zero-privacy, policy mix or knowledge-growth model to an unchecked Lean instance and library.",
        {"model": _PROOF_MODEL, "transfer": _TRANSFER},
    ),
    "check_certificate": (
        "Generate and verify the model certificate in Lean with axiom audits.",
        {"model": _PROOF_MODEL, "transfer": _TRANSFER},
    ),
    "check_lean": (
        (
            "Run local Lean on a generated two-household, two-good transfer certificate and audit axioms. "
            "Pass only model and transfer. No custom code or executable paths."
        ),
        _SCENARIO,
    ),
    "export_lean": (
        "Generate an unchecked Lean 4 certificate for a two-household, two-good numeraire transfer.",
        _SCENARIO,
    ),
    "data_compute_example": (
        "Table 1 model of Xie, Wei & Li (2026), ready for solve_equilibrium.",
        {},
    ),
    "verify_data_compute": (
        "Check a complete planner or market row independently against the paper's equations.",
        {
            "model": _PAPER_MODEL,
            "regime": {"type": "string", "enum": list(data_compute.REGIMES)},
            "candidate": _object(
                {k: _NUMBER for k in (*data_compute.QUANTITIES, *data_compute.PRICES, "residual")},
                optional=(*data_compute.PRICES, "residual"),
            ),
        },
    ),
    "scan_data_compute": (
        "Vary a Table 1 parameter, solving both regimes at each value, including private costs as negative terms.",
        {
            "model": _PAPER_MODEL,
            "parameter": {"type": "string", "enum": list(data_compute.PARAMETERS)},
            "values": _array(_NUMBER, 1, 201),
        },
    ),
    "solve_extension": (
        "Run a section IV extension with explicit assumptions. Examine branch checks before interpreting candidates.",
        {"scenario": _extension_schema()},
    ),
    "plan_research": (
        "Draft an innovation compute subsidy study. Present assumptions and provenance for review. Clarify ambiguous numbers before proceeding.",
        {"question": _QUESTION},
    ),
    "run_research": (
        "Run a confirmed study. Report focus_answer for the requested rate first. answer and claim cover all positive rates on the grid.",
        {"plan": _PLAN},
    ),
    "export_research": (
        "Export a replayable run_research record. Set confirmed only after reviewing the assumptions.",
        {"plan": _PLAN},
    ),
    "verify_policy": (
        "Check policy equilibrium decisions, fiscal settlement and household accounts independently.",
        {
            "model": _POLICY_MODEL,
            "candidate": _object(
                dict.fromkeys((*policy.CANDIDATE_FIELDS, "residual"), _NUMBER), ("residual",)
            ),
        },
    ),
    "check_fiscal_lean": (
        "Audit the bundled fiscal, zero-rate and conditional comparative statics theorems. No user-supplied code.",
        {},
    ),
    "export_fiscal_lean": ("Export the unchecked fiscal theorems and their assumptions.", {}),
    "search_library": (
        "Search the local model library by mechanism, paper, solver, proof, category or keywords. Supply an id for runnable arguments. Search does not solve.",
        catalog.SCHEMA["properties"],
    ),
    "export_library": (
        "Run a bundled example by its library id and return a reproducible record of the underlying operation.",
        {"id": catalog.SCHEMA["properties"]["id"]},
    ),
    "run_trials": (
        "Rescore the six archived blinded submissions and compare two published columns. Timings and assumption reviews are archived observations. No submitted source is executed.",
        {},
    ),
    "trial_brief": ("Read the six published tasks without the numerical answer key.", {}),
    "score_trial": (
        "Compare a JSON submission with the numerical and claim keys. Does not inspect code or assess omitted assumptions.",
        {"submission": {"type": "object"}},
    ),
    "run_benchmarks": (
        "Compare the fixed benchmark models to independent programs, published data and invalid-input controls.",
        {},
    ),
    "reproduce_paper": (
        "Compare the supplied article's exhibits to recomputed outcomes. Begin with summary. Only printed uses Table 1 costs for figures 9 and 10.",
        {"section": {"type": "string", "enum": list(replication.SECTIONS)}},
    ),
    "check_paper_lean": (
        "Run bundled Lean proofs about Gamma, zero-privacy-cost allocation rankings, and four-decimal incompatibilities in tables 2 and 3. Does not certify the numeric solver.",
        {},
    ),
    **{name: (info[0], info[1]) for name, info in CHECKERS.items()},
    "ask": (
        "Draft a local research question. Review the editable model and four assumptions before providing a confirmed review. Never confirm on the researcher's behalf.",
        {"question": ask.QUESTION, "review": ask.REVIEW},
    ),
    "export_ask": (
        "Compile, solve, audit and archive an explicitly confirmed pension comparison and its edit history.",
        {"question": ask.QUESTION, "review": ask.REVIEW},
    ),
    "plan_growth": (
        "Draft an innovation compute subsidy schedule for knowledge accumulation. Specify a rate, start period, and duration or permanence. Review issues and assumptions before solving.",
        {"question": _QUESTION},
    ),
    "plan_policies": (
        "Draft a policy portfolio from a Chinese or English question. Check ready, issues and sources. Review the draft before solving.",
        {"question": _QUESTION},
    ),
}


_OPTIONAL = {
    "delivery_instructions": ("arm", "task"),
    "build_delivery": ("claims",),
    "verify_delivery": ("expected", "task"),
    "ask": ("review",),
    "search_library": tuple(catalog.SCHEMA["properties"]),
    "check_certificate": ("transfer",),
    "export_certificate": ("transfer",),
    "verify_equilibrium": ("firms",),
    "test_proposition": ("transfer",),
    "export_proposition": ("transfer",),
}


def tool_definitions() -> list[dict]:
    return [
        {
            "name": name,
            "description": desc,
            "inputSchema": _object(deepcopy(props), _OPTIONAL.get(name, ())),
        }
        for name, (desc, props) in _TOOLS.items()
    ] + [
        {
            "name": name,
            "description": task.description
            + (" Include the original inputs for replay." if name == task.export else ""),
            "inputSchema": deepcopy(task.schema),
        }
        for name, task in BY_TOOL.items()
    ]


def _verify(model: Economy, prices: dict, allocations: dict) -> dict:
    def vector(row: dict, path: str) -> tuple:
        fields(row, path, model.goods)
        # Computed determinants can have many more digits than the inputs.
        return tuple(rational(row[g], f"{path}.{g}", digits=4000) for g in model.goods)

    fields(allocations, "allocations", tuple(a.id for a in model.agents))
    return verify_equilibrium(
        model,
        vector(prices, "prices"),
        tuple(vector(allocations[a.id], f"allocations.{a.id}") for a in model.agents),
    )


def call_tool(name: str, arguments: dict) -> dict:
    """Invoke only an allowlisted, stateless operation on JSON data."""
    if isinstance(name, str) and name in BY_TOOL:
        analysis = BY_TOOL[name]
        return analysis.call(arguments, record=name == analysis.export)
    if not isinstance(name, str) or name not in _TOOLS:
        raise SpecError("unknown_tool", "name", "Select a tool from tool_definitions().")
    optional = _OPTIONAL.get(name, ())
    fields(arguments, "arguments", tuple(k for k in _TOOLS[name][1] if k not in optional), optional)
    if name in ("delivery_instructions", "verify_delivery") and arguments.get("task", {}) is None:
        raise SpecError("expected_object", "task", "Provide a question object.")
    if name == "delivery_instructions":
        from .delivery_prompt import instructions

        return {"instructions": instructions(**arguments)}
    if name in ("build_delivery", "verify_delivery"):
        from .delivery import build_delivery, verify_delivery

        if name == "build_delivery":
            if "claims" in arguments and arguments["claims"] is None:
                raise SpecError("invalid_claims", "claims", "Supply a list of judgments.")
            return build_delivery(**arguments)
        if "expected" in arguments and arguments["expected"] is None:
            raise SpecError("expected_object", "expected", "Provide the original receipt.")
        return verify_delivery(**arguments)
    if name in ("ask", "export_ask"):
        if "review" not in arguments:
            return ask.draft(arguments["question"])
        result = ask.run(arguments["question"], arguments["review"])
        return make_record("ask", arguments, result) if name == "export_ask" else result
    if name == "search_library":
        return catalog.search(arguments)
    if name == "export_library":
        detail = catalog.search(arguments)
        tool, inputs = detail["items"][0]["mcp"], detail["arguments"]
        return make_record(tool, inputs, call_tool(tool, inputs))
    if name == "verify_box":
        return enclosures.verify(arguments["spec"], arguments["certificate"])
    if name == "audit_box":
        from .box_audit import audit

        return audit(arguments["spec"], arguments["certificate"])
    if name in ("export_cover", "check_cover"):
        from . import cover_proof

        return cover_proof.proof(arguments["spec"], check=name == "check_cover")
    if name in ("check_certificate", "export_certificate"):
        return certificates.certificate(arguments, check=name == "check_certificate")
    if name == "test_proposition":
        return propositions.run(arguments)
    if name == "export_proposition":
        return make_record("test_proposition", arguments, propositions.run(arguments))
    if name == "replay_experiment":
        from .replay import replay

        return replay(arguments["record"])
    if name == "export_experiment":
        return make_record("run_model", arguments, call_tool("run_model", arguments))
    if name == "run_model":
        return {
            "compiled": call_tool("compile_model", arguments),
            "solution": call_tool("solve_equilibrium", arguments),
        }
    if name == "example_model":
        return example_model()
    if name == "data_compute_example":
        return {"model": data_compute.Parameters().to_dict()}
    if name == "plan_growth":
        from . import growth_plan

        return growth_plan.plan(arguments["question"])
    if name == "plan_policies":
        return policy_plan.plan(arguments["question"])
    if name == "plan_research":
        return research.plan_research(arguments["question"])
    if name == "run_research":
        return research.run(arguments["plan"])
    if name == "export_research":
        return make_record("run_research", arguments, research.run(arguments["plan"]))
    if name in ("check_fiscal_lean", "export_fiscal_lean"):
        return fiscal_proof(check=name == "check_fiscal_lean")
    if name in ("run_trials", "trial_brief", "score_trial"):
        from . import trials

        if name == "trial_brief":
            return trials.brief()
        if name == "score_trial":
            return trials.score(arguments["submission"])
        return trials.run()
    if name == "run_benchmarks":
        from .benchmark import run

        return run()
    if name == "reproduce_paper":
        return replication.section(arguments["section"])
    if name == "check_paper_lean":
        return check_paper_lean()
    if name == "audit_branches":
        return branches.audit(arguments["scenario"])
    if name == "solve_extension":
        return run_extension(arguments["scenario"])
    if name == "verify_data_compute":
        return data_compute.verify(
            data_compute.parse_spec(arguments["model"]), arguments["regime"], arguments["candidate"]
        )
    if name == "scan_data_compute":
        return data_compute.scan(
            data_compute.parse_spec(arguments["model"]), arguments["parameter"], arguments["values"]
        )
    obj = arguments["model"]
    if name in CHECKERS:
        _, _, parse, check = CHECKERS[name]
        return check(parse(obj), arguments["candidate"])
    if name == "verify_policy":
        return research.solve_model(obj, name, arguments["candidate"])
    if name == "verify_optimization":
        return optimization.verify(optimization.parse(obj), arguments["candidate"])
    if name == "verify_capacity":
        return capacity.verify(capacity.parse(obj), arguments["candidate"])
    if name in ("validate_model", "compile_model", "solve_equilibrium") and isinstance(obj, dict):
        kind = obj.get("kind")
        if isinstance(kind, str) and kind in BY_KIND:
            return BY_KIND[kind].run(name, obj)
        if kind == policy.KIND:
            return research.solve_model(obj, name)
        for backend in (optimization, capacity):
            if obj.get("kind") == backend.KIND:
                problem = backend.parse(obj)
                if name == "validate_model":
                    return {"valid": True, "model": problem.to_dict()}
                if name == "compile_model":
                    return backend.compile_problem(problem)
                return backend.solve(problem)
    if (
        name in ("validate_model", "compile_model", "solve_equilibrium", "verify_equilibrium")
        and isinstance(obj, dict)
        and obj.get("kind") == static_model.KIND
    ):
        economy = static_model.parse(obj)
        if name == "validate_model":
            return {"valid": True, "model": economy.to_dict()}
        if name == "compile_model":
            return compile_static(economy)
        if name == "solve_equilibrium":
            if economy.firms:
                return production.solve(economy)
            return solve_equilibrium(economy.exchange()).to_dict()
        if economy.firms:
            if "firms" not in arguments:
                raise SpecError("missing_field", "firms", "Include the firms' production plans.")
            return production.verify(
                economy, arguments["prices"], arguments["allocations"], arguments["firms"]
            )
        if "firms" in arguments:
            raise SpecError("unexpected_field", "firms", "No firms in pure exchange.")
        return _verify(economy.exchange(), arguments["prices"], arguments["allocations"])
    if "firms" in arguments:
        raise SpecError("unexpected_field", "firms", "Only production models have firm plans.")
    if (
        name in ("validate_model", "compile_model", "solve_equilibrium")
        and isinstance(obj, dict)
        and obj.get("kind") == data_compute.KIND
    ):
        p = data_compute.parse_spec(obj)
        if name == "validate_model":
            return {"valid": True, "model": p.to_dict()}
        if name == "compile_model":
            return data_compute.compile_spec(p)
        return data_compute.experiment(p)
    model = parse_model(arguments["model"])
    if name == "validate_model":
        return {"valid": True, "model": model.to_dict()}
    if name == "compile_model":
        return compile_model(model)
    if name == "solve_equilibrium":
        return solve_equilibrium(model).to_dict()
    if name == "verify_equilibrium":
        return _verify(model, arguments["prices"], arguments["allocations"])
    transfer = arguments["transfer"]
    if name == "counterfactual":
        return counterfactual(model, transfer)
    if name == "comparative_statics":
        return comparative_statics(model, transfer, arguments["amounts"])
    if name == "search_counterexample":
        return search_counterexample(model, transfer, arguments["claim"], arguments["grid"])
    if name == "export_lean":
        return export_lean(model, transfer)
    if name == "check_lean":
        return check_lean(model, transfer)
    raise RuntimeError(f"Missing handler for {name}")
