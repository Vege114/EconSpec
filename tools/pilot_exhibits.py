"""Reconstruct descriptive pilot exhibits directly from the published first deliveries."""

import argparse
import csv
import hashlib
import io
import json
import math
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parents[1]
PILOT = ROOT / "docs/evidence/v1.4"
OUTPUT = ROOT / "docs/evidence/protocol-v2/pilot"


def require(test):
    if not test:
        raise ValueError("Inconsistent pilot inputs, evidence or totals")


def exhibit(base=PILOT):
    source = json.loads((base / "trials.json").read_bytes())["result"]
    rules = source["tolerance"]
    tasks = source["reference"]
    rows = []
    times = {}
    for arm in "ABC":
        observed = []
        samples = []
        nbytes = {"program": 0, "input": 0, "certificate": 0}
        for repeat in "12":
            run = arm + repeat
            folder = base / "submissions" / run
            meta = source["runs"][run]
            for name, sha in meta["files"].items():
                require(name == Path(name).name)
                data = (folder / name).read_bytes()
                require(hashlib.sha256(data).hexdigest() == sha)
                if name != "submission.json":
                    key = (
                        "program"
                        if name == "run.py"
                        else "certificate"
                        if name.endswith(".certificate.json") or name.startswith("certificate_")
                        else "input"
                    )
                    nbytes[key] += len(data)
            duration = meta["cost"]["seconds"]
            require(len(duration) == 3 and all(type(t) is float and t > 0 for t in duration))
            samples.extend(duration)
            submissions = json.loads((folder / "submission.json").read_bytes())
            require(submissions.keys() == tasks.keys())
            for name, task in tasks.items():
                response = submissions[name]
                (audit,) = [c for c in source["cases"] if c["run"] == run and c["task"] == name]
                require(response["values"].keys() == task["values"].keys())
                hits = sum(
                    type(response["values"][k]) in (float, int)
                    and math.isclose(
                        response["values"][k],
                        ref,
                        rel_tol=rules["relative"],
                        abs_tol=rules["absolute"],
                    )
                    for k, ref in task["values"].items()
                )
                require(hits == audit["matched"] and len(task["values"]) == audit["required"])
                truth = task["claims"]
                answers = response["claims"]
                require(answers == audit["selected"] and truth == audit["expected"])
                require(len(answers) == len(truth) == 2 and all(type(x) is bool for x in truth))
                require(len(task["requirements"]) == 3 and sum(truth) == 1)
                observed.append(
                    {
                        "run": run,
                        "task": name,
                        "numeric": hits,
                        "required": len(task["values"]),
                        "true_accept": int(answers[truth.index(True)] is True),
                        "false_accept": int(answers[truth.index(False)] is True),
                        "abstain": sum(x is None for x in answers),
                        "omitted": audit["assumptions_omitted"],
                        "eligible": int(audit["certificate_eligible"]),
                        "historical_pass": int(audit["first_submission_pass"]),
                    }
                )
        totals = source["arms"][arm]
        require(len(observed) == totals["tasks"] == 12)
        for name, field in (
            ("historical_pass", "first_pass"),
            ("numeric", "matched_values"),
            ("required", "required_values"),
            ("true_accept", "true_accepted"),
            ("false_accept", "false_accepted"),
            ("abstain", "abstentions"),
            ("omitted", "omitted"),
        ):
            require(sum(r[name] for r in observed) == totals[field])
        require(all(totals[key + "_bytes"] == value for key, value in nbytes.items()))
        require(median(samples) == totals["median_replay_seconds"])
        rows.extend(observed)
        times[arm] = samples
    return rows, times


def chart(times):
    """Plot all historical samples for one six-question run. Common logarithmic scale."""

    def x(t):
        return 168 + 705 * math.log10(t / 0.01) / 3

    content = [
        """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1020 342" width="1020" height="342" role="img" aria-labelledby="t d">
<title id="t">先导试验，整套六题复算时间</title>
<desc id="d">每种方法两份程序，每份各复算三次。三组中位数分别为 0.0176、0.1254、4.2473 秒。C 组含三次 Lean 检查。</desc>
<rect width="1020" height="342" fill="#faf9f5" rx="12"/>
<g font-family="system-ui,sans-serif" font-size="15" fill="#193e42">
<text x="24" y="34" font-size="21" font-weight="650">六道题一起复算需要多久？</text>
<text x="24" y="63">每个圆点是一次计时，短线表示该组中位数。横轴为秒，采用对数刻度。</text>
<text x="980" y="87" text-anchor="end" font-weight="600">中位数</text>"""
    ]
    for tick in (0.01, 0.02, 0.05, 0.1, 0.2, 0.5, 1, 2, 5, 10):
        content.append(
            f'<path d="M{x(tick):.2f} 91v163" stroke="#dde3df"/><text x="{x(tick):.2f}" y="276" text-anchor="middle">{tick:g}</text>'
        )
    for n, (name, label, color) in enumerate(
        [("A", "直接编程", "#365494"), ("B", "声明建模", "#006e62"), ("C", "另加核验", "#ad4a24")]
    ):
        y = 115 + n * 58
        content.append(
            f'<text x="24" y="{y + 5}">{name}　{label}</text><path d="M168 {y}h705" stroke="#c3d1cf"/>'
        )
        for j, t in enumerate(times[name]):
            content.append(
                f'<circle cx="{x(t):.2f}" cy="{y + 7 * (j - 2.5):.1f}" r="3.5" fill="{color}"><title>{name}{1 + j // 3} 第 {j % 3 + 1} 次，{t:.6f} 秒</title></circle>'
            )
        m = median(times[name])
        content.append(
            f'<path d="M{x(m):.2f} {y - 23}v46" stroke="{color}" stroke-width="1.8"/><text x="980" y="{y + 5}" text-anchor="end" font-weight="600">{m:.4f} 秒</text>'
        )
    content.append(
        '<text x="24" y="317" fill="#425e61">每组两份程序，每份运行三次。C 组每次含三项 Lean 检查。计时不含模型生成、开发与审阅。</text></g></svg>\n'
    )
    return "\n".join(content)


def build():
    rows, times = exhibit()
    f = io.StringIO()
    writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    data = "run,repeat,six_task_seconds\n" + "".join(
        f"{label}{1 + i // 3},{1 + i % 3},{t:.6f}\n"
        for label, values in times.items()
        for i, t in enumerate(values)
    )
    return {"cases.csv": f.getvalue(), "times.csv": data, "times.svg": chart(times)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    opts = parser.parse_args()
    files = build()
    if opts.output:
        opts.output.mkdir(parents=True, exist_ok=False)
    for key, value in files.items():
        if opts.output:
            (opts.output / key).write_bytes(value.encode())
        else:
            require((OUTPUT / key).read_bytes() == value.encode())
    print("Verified 36 pilot cases, 414 fields, 72 judgments and 18 historical timings.")


if __name__ == "__main__":
    main()
