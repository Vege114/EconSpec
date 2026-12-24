"""Offline delivery authoring and review. Read JSON only, never submitted programs."""


def register(commands):
    command = commands.add_parser("delivery", help="Prepare or check a multi-scenario answer.")
    modes = command.add_subparsers(dest="operation", required=True)
    prompt = modes.add_parser("prompt", help="Print the first-turn instructions and example.")
    prompt.add_argument("--arm", choices=("B", "C"), default="B")
    prompt.add_argument("--task", help="Public JSON with prompt, fields and claims.")
    modes.add_parser("example", help="Print the packaged two-scenario Python example.")
    build = modes.add_parser("build", help="Solve named models and derive each output.")
    build.add_argument("plan", help="JSON with models, sources and optional claims, or -.")
    records = modes.add_parser("records", help="Replay model records only, without scoring.")
    records.add_argument("answer", help="JSON containing a record field, or -.")
    check = modes.add_parser("verify", help="Recompute and check all reported values.")
    check.add_argument("answer", help="Delivery JSON, or -.")
    check.add_argument("--receipt", help="Optional separate JSON with first values and claims.")
    check.add_argument("--task", help="Require the fields and claim count of this task.")
    review = modes.add_parser("review", help="Check receipt, replay, and record reviewer findings.")
    review.add_argument("answer", help="Delivery JSON, or -.")
    review.add_argument("--receipt", required=True, help="Separate first values and claims.")
    review.add_argument("--assessment", required=True, help="Independent reviewer's JSON.")
    review.add_argument("--task", help="Require the fields and claim count of this task.")


def run(args, read):
    from .api import call_tool
    from .delivery import replay_records, review_delivery, verify_delivery
    from .delivery_prompt import example, instructions
    from .model import SpecError

    task = read(args.task) if getattr(args, "task", None) is not None else None
    if args.operation == "prompt":
        return instructions(args.arm, task=task)
    if args.operation == "example":
        return example().rstrip()
    if args.operation == "build":
        return call_tool("build_delivery", read(args.plan))
    answer = read(args.answer)
    if args.operation == "records":
        if "record" not in answer:
            raise SpecError("missing_field", "record", "Provide the delivery's record field.")
        return replay_records(answer["record"])
    receipt = read(args.receipt) if args.receipt is not None else None
    if args.operation == "verify":
        return verify_delivery(answer, expected=receipt, task=task)
    return review_delivery(answer, expected=receipt, assessment=read(args.assessment), task=task)
