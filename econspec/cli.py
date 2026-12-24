"""Command-line entry point for the lab, exact tools and optional Lean checker."""

import argparse
import sys
from fractions import Fraction
from pathlib import Path

from . import __version__, catalog, delivery_cli, study_cli
from .analyses import ANALYSES, BY_COMMAND
from .api import call_tool, example_model, tool_definitions
from .experiments import CONDITIONS, EFFECTS
from .jsonio import MAX_INPUT, decode_json, encode_json
from .model import SpecError, parse_model
from .proof import check_lean
from .records import make_record, validate_record
from .replay import replay, restore_research

_SIMPLE = {
    "export": "export_experiment",
    "solve": "solve_equilibrium",
    "validate": "validate_model",
    "compile": "compile_model",
}
_SCENARIOS = {
    "transfer": "counterfactual",
    "scan": "comparative_statics",
    "search": "search_counterexample",
    "lean": "export_lean",
}


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="econspec", description="Compile, solve and independently verify economic models."
    )
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", required=True)
    study_cli.register(commands)
    delivery_cli.register(commands)
    commands.add_parser("demo", help="Run the two-household redistribution experiment.")
    lab = commands.add_parser("serve", help="Start the local interactive lab on 127.0.0.1.")
    from .server import PAGES

    lab.add_argument(
        "--page",
        choices=PAGES,
        default="",
        help="Start at a specific lab page, for example paths or library.",
    )
    lab.add_argument("--port", type=int, default=8765, help="Use 0 to select an available port.")
    lab.add_argument(
        "--open", action="store_true", help="Open the local lab in your default browser."
    )
    commands.add_parser("tools", help="Print the machine-readable tool catalog.")
    library = commands.add_parser("library", help="Browse bundled models and experiments.")
    library.add_argument("query", nargs="?", help="Chinese or English keywords.")
    for key, schema in catalog.SCHEMA["properties"].items():
        if key != "query":
            library.add_argument("--" + key, choices=schema["enum"], metavar=key.upper())
    mode = library.add_mutually_exclusive_group()
    mode.add_argument(
        "--arguments", action="store_true", help="Print only the tool input for one --id."
    )
    mode.add_argument(
        "--record", action="store_true", help="Run one --id and export a replayable record."
    )
    ask = commands.add_parser(
        "ask", help="Draft or confirm a question and audit a PAYG comparison."
    )
    source = ask.add_mutually_exclusive_group(required=True)
    source.add_argument("question", nargs="?", help="A Chinese or English research question.")
    source.add_argument("--draft", help="Reviewed draft JSON file or - for stdin.")
    ask.add_argument(
        "--confirm", action="store_true", help="Confirm all reviewed assumptions and edits."
    )
    dest = ask.add_mutually_exclusive_group()
    dest.add_argument(
        "--record", action="store_true", help="Export a replayable confirmed comparison."
    )
    dest.add_argument("--output", type=Path, help="Save the offline report in a new directory.")
    for analysis in ANALYSES:
        experiment = commands.add_parser(analysis.name, help=analysis.description)
        experiment.add_argument("input", help="Experiment JSON file or - for stdin.")
        if analysis.name == "portfolio":
            experiment.add_argument(
                "--confirm",
                action="store_true",
                help="Use the policy specification from a reviewed plan-policies draft.",
            )
        output = experiment.add_mutually_exclusive_group()
        output.add_argument("--record", action="store_true", help="Include replayable inputs.")
        output.add_argument("--output", type=Path, help="Save a new offline report directory.")
    paths = commands.add_parser(
        "paths", help="Summarize a dynamic model or save its trajectories and comparisons."
    )
    paths.add_argument("model", help="Dynamic model JSON or - for stdin.")
    output = paths.add_mutually_exclusive_group()
    output.add_argument("--record", action="store_true", help="Print a replayable model record.")
    output.add_argument("--output", type=Path, help="Save an offline report in a new directory.")
    report = commands.add_parser(
        "verify-report", help="Replay and verify an offline analysis report."
    )
    report.add_argument("directory", type=Path)
    paper = commands.add_parser(
        "reproduce", help="Recompute the tables and figures of Xie, Wei & Li (2026)."
    )
    paper.add_argument(
        "--output",
        type=Path,
        help="Write an offline HTML report, JSON and CSV files in this directory.",
    )
    paper.add_argument(
        "--check", action="store_true", help="Run Lean on the bundled algebraic checks."
    )
    paper.add_argument(
        "--json", action="store_true", help="Write a compact, machine-readable summary to stdout."
    )
    plan = commands.add_parser(
        "plan", help="Draft an innovation compute subsidy study without running it."
    )
    plan.add_argument("question", help="Chinese or English research question.")
    growth = commands.add_parser(
        "plan-growth", help="Draft a subsidy schedule for knowledge growth."
    )
    growth.add_argument(
        "question", help="Specify a subsidy rate, start date and duration in Chinese or English."
    )
    growth.add_argument(
        "--model", action="store_true", help="Print just the model for a complete question."
    )
    mix = commands.add_parser(
        "plan-policies", help="Draft a policy portfolio for review, without solving."
    )
    mix.add_argument("question", help="Chinese or English question about policy instruments.")
    study = commands.add_parser(
        "research", help="Run a reviewed plan and save a reproducible study."
    )
    study.add_argument("input", help="Plan, draft, saved research record, or - for stdin.")
    study.add_argument(
        "--confirm", action="store_true", help="Confirm the proposed assumptions after review."
    )
    study.add_argument(
        "--output",
        type=Path,
        help="Create a new study directory with charts, CSV and replay records.",
    )
    study.add_argument(
        "--check", action="store_true", help="Run the Lean fiscal proofs with --output."
    )
    verify = commands.add_parser(
        "verify-study", help="Recompute and verify a study directory or downloaded ZIP file."
    )
    verify.add_argument("bundle", type=Path, help="A study directory or ZIP file.")
    verify.add_argument(
        "--check", action="store_true", help="Also check Lean for an unchecked export."
    )
    trials = commands.add_parser(
        "trials", help="Rescore the blind pilot or compare your own answers."
    )
    option = trials.add_mutually_exclusive_group()
    option.add_argument("--questions", action="store_true", help="Print the six tasks.")
    option.add_argument("--submission", help="Score the numbers and judgments in a JSON file or -.")
    option.add_argument("--record", action="store_true", help="Return a replayable study record.")
    benchmark = commands.add_parser(
        "benchmark", help="Run the fixed paper and mechanism benchmarks."
    )
    benchmark.add_argument(
        "--record", action="store_true", help="Write a replayable record to stdout."
    )
    verify = commands.add_parser("verify-box", help="Recheck a saved interval certificate.")
    verify.add_argument("record", help="Record saved by enclose --record, or - for stdin.")
    verify.add_argument(
        "--independent",
        action="store_true",
        help="Also check geometry and interval estimates with integers and fractions.",
    )
    for name, desc, source in (
        ("certificate", "Export a model-bound Lean record.", "Model JSON or {model, transfer}."),
        ("cover", "Export a continuous region coverage theorem.", "Policy boxes JSON."),
    ):
        certificate = commands.add_parser(name, help=desc)
        certificate.add_argument("input", help=source)
        certificate.add_argument("--check", action="store_true", help="Run Lean and audit axioms.")
        certificate.add_argument(
            "--output", type=Path, help="Create a new directory with sources and the record."
        )
    claim = commands.add_parser(
        "claim", help="Test a cross-model proposition on its declared grid."
    )
    claim.add_argument("input", help="Proposition JSON file or - for stdin.")
    claim.add_argument("--record", action="store_true", help="Include replayable inputs.")
    rerun = commands.add_parser(
        "replay", help="Recompute and compare a JSON record exported by the lab."
    )
    rerun.add_argument("record", help="Saved JSON file or - for stdin.")
    call = commands.add_parser("call", help="Invoke a tool on a JSON arguments object.")
    call.add_argument("name")
    call.add_argument("input", nargs="?", help="Arguments JSON file or - for stdin.")
    for name, tool in _SIMPLE.items():
        p = commands.add_parser(name, help=f"Run {tool} on a model.")
        p.add_argument("model", help="Model JSON file or - for stdin.")
    for name, tool in _SCENARIOS.items():
        p = commands.add_parser(name, help=f"Run {tool} on an endowment transfer.")
        p.add_argument(
            "model", nargs="?", help="Model file, - for stdin, or omit for the built-in example."
        )
        p.add_argument("--from", dest="donor", default="B")
        p.add_argument("--to", default="A")
        p.add_argument("--good", default="y")
        if name == "scan":
            p.add_argument("--amounts", nargs="+", default=["0", "1", "2", "3", "4", "5"])
        else:
            p.add_argument("--amount", default="2")
        if name == "search":
            p.add_argument("--effect", choices=EFFECTS, default="increases")
            p.add_argument("--when", choices=CONDITIONS, default="any")
            p.add_argument("--grid", nargs="+", default=["0.2", "0.5", "0.8"])
        if name == "lean":
            p.add_argument(
                "--check", action="store_true", help="Compile both Lean files and audit axioms."
            )
            p.add_argument("--lean-bin", help="Lean executable (default: current venv or PATH).")
    return parser


def _read(path: str) -> dict:
    if path == "-":
        return decode_json(sys.stdin.buffer.read(MAX_INPUT + 1))
    with Path(path).open("rb") as file:
        return decode_json(file.read(MAX_INPUT + 1))


def _demo() -> str:
    args = example_model()
    trial = call_tool("counterfactual", args)
    claim = {"effect": "increases", "when": "any"}
    grid = ["0.2", "0.5", "0.8"]
    search = call_tool("search_counterexample", {**args, "claim": claim, "grid": grid})
    witness = search["witness"]
    before, after = trial["baseline"], trial["after"]
    percent = Fraction(trial["relative_price_changes"]["x"]) * 100
    direction = "上涨" if percent > 0 else "下降" if percent < 0 else "变化"

    def shares(data: dict) -> str:
        return "、".join(
            f"{a['id']} 取 {100 * Fraction(a['shares']['x'])}%" for a in data["model"]["agents"]
        )

    bundles = {
        i: "(" + ", ".join(bundle.values()) + ")" for i, bundle in after["allocations"].items()
    }
    stocks = "，".join(
        f"{a['id']} 持有 ({a['endowment']['x']}, {a['endowment']['y']})"
        for a in trial["model"]["agents"]
    )
    return "\n".join(
        (
            f"EconSpec {__version__}  ·  两人两商品纯交换经济，pᵧ = 1",
            f"{stocks}。对 x 的支出份额，{shares(trial)}。",
            f"从 B 向 A 转移 {trial['transfer']['amount']} 单位 y，pₓ 从 {before['prices']['x']} 变为 {after['prices']['x']}，{direction} {abs(percent)}%。",
            f"转移后 A 的消费束为 {bundles['A']}，B 为 {bundles['B']}。",
            "两组均衡的预算、最优支出份额、市场出清和 Walras 残差均为 0。",
            f"扫描 {search['checked']} 组份额，{search['violations']} 组不满足“总会上涨”。",
            f"反例中，{shares(witness)}，pₓ 从 {witness['baseline']['prices']['x']} 降至 {witness['after']['prices']['x']}。",
            "运行 python3 -m econspec serve 即可交互实验。",
        )
    )


def _execute(args: argparse.Namespace) -> dict | list | str | None:
    cmd = args.command
    if cmd == "study":
        return study_cli.run(args)
    if cmd == "delivery":
        return delivery_cli.run(args, _read)
    if cmd == "demo":
        return _demo()
    if cmd == "serve":
        from .server import serve

        serve(args.port, open_browser=args.open, page=args.page)
        return None
    if cmd == "tools":
        return tool_definitions()
    if cmd == "ask":
        if args.draft is None:
            if args.confirm or args.output or args.record:
                raise SpecError(
                    "review_required", "--draft", "Draft the question first and review the model."
                )
            return call_tool("ask", {"question": args.question})
        if not args.confirm:
            raise SpecError(
                "confirmation_required",
                "--confirm",
                "Review the model and confirm its assumptions.",
            )
        raw = _read(args.draft)
        for key in ("question", "model", "assumptions"):
            if key not in raw:
                raise SpecError("missing_field", key, "Expected an editable question draft.")
        review = {"confirmed": True, "model": raw["model"], "assumptions": raw["assumptions"]}
        record = call_tool("export_ask", {"question": raw["question"], "review": review})
        if args.output:
            from .analysis_report import save_report

            return save_report(args.output, record)
        return record if args.record else record["result"]
    if cmd == "library":
        spec = {
            k: getattr(args, k)
            for k in catalog.SCHEMA["properties"]
            if getattr(args, k) is not None
        }
        result = call_tool("search_library", spec)
        if args.arguments or args.record:
            if result["arguments"] is None:
                raise SpecError("missing_selection", "id", "Select one matching example with --id.")
            if args.arguments:
                return result["arguments"]
            return call_tool("export_library", {"id": args.id})
        return result
    if cmd == "paths":
        from .analysis_report import save_report as save_paths
        from .path_report import KINDS, render

        model = _read(args.model)
        if model.get("kind") not in KINDS:
            raise SpecError(
                "unsupported_report",
                "model.kind",
                "Select a Ramsey, overlapping generations or knowledge growth model.",
            )
        record = call_tool("export_experiment", {"model": model})
        if args.output:
            return save_paths(args.output, record)
        return record if args.record else render(record["result"], brief=True)
    if cmd == "verify-report":
        from .analysis_report import verify_report

        return verify_report(args.directory)
    if cmd in BY_COMMAND:
        from .analysis_report import save_report as save_analysis

        entry = BY_COMMAND[cmd]
        if args.output and args.output.exists():
            raise SpecError("output_exists", "--output", "Choose a new report directory.")
        tool = entry.export if args.record or args.output else entry.tool
        inputs = _read(args.input)
        if cmd == "portfolio" and ("question" in inputs or args.confirm):
            if not args.confirm:
                raise SpecError(
                    "confirmation_required", "--confirm", "Review the draft before running it."
                )
            if inputs.get("ready") is not True or not isinstance(inputs.get("spec"), dict):
                raise SpecError(
                    "incomplete_plan", "spec", "Resolve the draft's issues before solving."
                )
            original = call_tool("plan_policies", {"question": inputs.get("question")})
            if not original["ready"]:
                raise SpecError(
                    "incomplete_plan", "question", "Resolve the ambiguous question first."
                )
            # The user's edited specification is authoritative. The exported record
            # carries the exact economic inputs, independent of parser revisions.
            inputs = inputs["spec"]
        result = call_tool(tool, inputs)
        return save_analysis(args.output, result) if args.output else result
    if cmd == "reproduce":
        from .report import describe, lab_data, save_report

        data = lab_data(check=args.check)
        if args.output:
            save_report(args.output, data)
        if args.json:
            return {
                **data["summary"],
                "proof": {k: v for k, v in data["proof"].items() if k != "source"},
            }
        return describe(data) + (
            f"\n离线报告    {(args.output / 'index.html').resolve()}" if args.output else ""
        )
    if cmd == "plan-growth":
        draft = call_tool("plan_growth", {"question": args.question})
        if args.model:
            if not draft["ready"]:
                raise SpecError(
                    "incomplete_plan",
                    "question",
                    " ".join(item["message"] for item in draft["issues"]),
                )
            return draft["model"]
        return draft
    if cmd == "plan-policies":
        return call_tool("plan_policies", {"question": args.question})
    if cmd == "plan":
        return call_tool("plan_research", {"question": args.question})
    if cmd == "research":
        from .model import fields
        from .research_report import save_study

        raw = _read(args.input)
        if args.check and not args.output:
            raise SpecError(
                "missing_output", "--output", "Provide a new study directory for the checked proof."
            )
        if raw.get("tool") == "run_research":
            # A flag cannot retroactively confirm an invalid record.
            record = restore_research(raw)
        else:
            if "plan" in raw:
                fields(raw, "input", ("plan",), ("questions", "status", "provenance"))
                raw = raw["plan"]
            if args.confirm and isinstance(raw, dict):
                raw = {**raw, "confirmed": True}
            record = call_tool("export_research", {"plan": raw})
        return save_study(args.output, record, check=args.check) if args.output else record
    if cmd == "verify-study":
        from .research_report import verify_study

        return verify_study(args.bundle, check=args.check)
    if cmd == "trials":
        if args.questions:
            return call_tool("trial_brief", {})["questions"].rstrip()
        if args.submission:
            return call_tool("score_trial", {"submission": _read(args.submission)})
        report = call_tool("run_trials", {})
        return make_record("run_trials", {}, report) if args.record else report
    if cmd == "benchmark":
        result = call_tool("run_benchmarks", {})
        if args.record:
            return make_record("run_benchmarks", {}, result)
        return result
    if cmd == "verify-box":
        record = _read(args.record)
        validate_record(record)
        if record["tool"] != "certify_box" or "comparative_statics" in record:
            raise SpecError("wrong_record", "record.tool", "Expected an enclose --record export.")
        return call_tool(
            "audit_box" if args.independent else "verify_box",
            {"spec": record["arguments"], "certificate": record["result"]},
        )
    if cmd in ("certificate", "cover"):
        raw = _read(args.input)
        if cmd == "cover":
            inputs = {"spec": raw}
        else:
            inputs = raw if "model" in raw else {"model": raw}
        tool = ("check_" if args.check else "export_") + cmd
        result = call_tool(tool, inputs)
        record = make_record(tool, inputs, result)
        if args.output:
            directory = args.output
            directory.mkdir(parents=True, exist_ok=False)
            for name, content in {
                "lean-toolchain": result["toolchain"] + "\n",
                result["library"] + ".lean": result["library_source"],
                "Instance.lean": result["source"],
                "certificate.json": encode_json(record, pretty=True) + "\n",
            }.items():
                (directory / name).write_text(content, encoding="utf-8")
            return {
                "path": str(directory / "certificate.json"),
                "status": result["status"],
                "theorem": result["theorem"],
            }
        return record
    if cmd == "claim":
        return call_tool(
            "export_proposition" if args.record else "test_proposition", _read(args.input)
        )
    if cmd == "replay":
        return replay(_read(args.record))
    if cmd == "call":
        if (
            args.name
            in (
                "search_library",
                "example_model",
                "data_compute_example",
                "check_paper_lean",
                "run_benchmarks",
                "run_trials",
                "trial_brief",
                "check_fiscal_lean",
                "export_fiscal_lean",
            )
            and args.input is None
        ):
            return call_tool(args.name, {})
        return call_tool(args.name, _read(args.input or "-"))
    if cmd in _SIMPLE:
        return call_tool(_SIMPLE[cmd], {"model": _read(args.model)})
    model = _read(args.model) if args.model else example_model()["model"]
    route = {"good": args.good, "from": args.donor, "to": args.to}
    payload = {"model": model, "transfer": route}
    if cmd == "scan":
        payload["amounts"] = args.amounts
    else:
        route["amount"] = args.amount
    if cmd == "search":
        payload.update(grid=args.grid, claim={"effect": args.effect, "when": args.when})
    if cmd == "lean":
        if args.check:
            return check_lean(parse_model(model), route, executable=args.lean_bin)
        return call_tool("export_lean", payload)["source"]
    return call_tool(_SCENARIOS[cmd], payload)


def main() -> None:
    # Redirected reports and JSON must round-trip through the UTF-8 reader
    # even when the shell uses a legacy code page for pipes.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure") and not stream.isatty():
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    args = _parser().parse_args()
    try:
        result = _execute(args)
        if result is not None:
            if isinstance(result, str):
                print(result)
            elif isinstance(result, dict) and "record" in result and "sources" in result:
                # Redirected deliveries must fit through the same CLI's JSON reader.
                text = encode_json(result)
                if len(text.encode("utf-8", errors="backslashreplace")) + 2 > MAX_INPUT:
                    raise SpecError("delivery_too_large", "record", "Split into smaller studies.")
                print(text)
            else:
                print(encode_json(result, pretty=True))
    except (SpecError, OSError) as exc:
        error = (
            exc.to_dict()
            if isinstance(exc, SpecError)
            else {"code": "io_error", "path": "input", "message": str(exc)}
        )
        print(encode_json({"error": error}), file=sys.stderr)
        raise SystemExit(2) from None
    except KeyboardInterrupt:
        raise SystemExit(130) from None
