# 采集入口存档

以下是本轮封存的本机采集入口。代码块内文件名为 `output/fresh25/launch.py`，最后一行含换行符。用于核对发卷程序，其 SHA-256 见登记文件的 `launcher_sha256`。运行需专用隔离环境、密封资料和未公开的本机授权适配器。复算公开结果不需要运行此程序或调用 API。

```python
"""Private entry point. Requires audited macOS sandbox and a previously checked wheel."""

from pathlib import Path
import sys, os, fcntl, zipfile, tempfile, json, hashlib

assert __debug__ and sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode
os.umask(0o077)
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.append(str(HERE))
sys.path.append(str(ROOT))
from tools import fresh_design as d, compact_session as s, compact_batch as b
from tools import (
    trial_sandbox as sb,
    trial_session,
    trial_transport as wire,
    trial_budget,
    trial_manual,
)

os.environ["PATH"] = str(ROOT / ".venv/bin") + ":/usr/local/bin:/usr/bin:/bin"


def sha(p):
    return wire.digest(p.read_bytes())


def ensure(value, why):
    if not value:
        raise ValueError(why)


def preflight(install, phase):
    import econspec
    from econspec.delivery_prompt import example

    ensure(
        econspec.__version__ == version and Path(econspec.__file__).is_relative_to(install), "wheel"
    )
    for p in (ROOT / "econspec").rglob("*.py"):
        ensure(sha(p) == sha(install / p.relative_to(ROOT)), "sources changed " + p.name)
    tree = sb.engine_digest(install)
    engine = dict(engine_root=install, engine_sha256=tree)
    config = {
        "phase": phase,
        "version": version,
        "wheel": pin,
        "tree": tree,
        "models": wire.SYSTEMS,
        "cap_usd": b.CAP / trial_budget.PICO,
        **commitment,
        "schedule": d.digest(rows),
        "budget": s.study.BUDGET,
        "workers": b.WORKERS,
        "repetitions": b.REPETITIONS,
        "software": {
            p.name: sha(p)
            for pat in ["compact_*.py", "trial_*.py", "protocol_v2.py", "fresh_design.py"]
            for p in sorted((ROOT / "tools").glob(pat))
        },
        "treatment": {
            arm: {"instructions": guide, "manual_sha256": trial_manual.manual_digest(docs)}
            for arm, (guide, docs) in treatments.items()
        },
    }
    for row in rows:
        arm = row["arm"]
        q = questions[row["id"]]
        model = wire.SYSTEMS[row["system"]]["model"]
        guide, docs = treatments[arm]
        payload = trial_session._configure(model, arm, q, docs, None)
        wire.validate_request(
            payload
            | {
                "instructions": guide,
                "input": [],
                "max_output_tokens": 16384,
                "tool_choice": "auto",
            },
            model,
            arm,
        )
    for arm in d.ARMS:
        out = sb.run_python(
            "print('offline')" if arm == "A" else example(),
            arm=arm,
            **({} if arm == "A" else engine),
        )
        ensure(out["status"] == "ok", arm + " sandbox")
        if arm != "A":
            from econspec.delivery import verify_delivery

            ensure(verify_delivery(json.loads(out["stdout"]))["status"] == "reproduced", "replay")
        print(arm, "offline ok", flush=True)
    config["plan_sha256"] = sha(d.ROOT / "plan.md")
    config["review_sha256"] = sha(ROOT / "docs/trial-ballots.md")
    config["technical_guide_sha256"] = sha(d.ROOT / "technical-guide.md")
    config["launcher_sha256"] = sha(Path(__file__))
    config_path = stage / "preflight.json"
    if config_path.exists():
        ensure(b.read(config_path) == config, "preflight differs")
    else:
        ensure(action == "--check", "must preflight before distribution")
        wire.write(config_path, config)
    if action == "--run":
        ensure(b.read(d.ROOT / "registration.json") == config, "Remote registration mismatch")
    print("locked", len(rows), tree, sha(config_path), flush=True)
    return engine


if __name__ == "__main__":
    (action,) = sys.argv[1:]
    phase = "holdout"
    assert action in ("--check", "--run")
    version, pin = "3.3.2", "fe794801605f61cffdb6f8084b1fe97e2daf342302217e650803a2f09be21e98"
    wheel = ROOT / "dist" / ("v" + version) / f"econspec-{version}-py3-none-any.whl"
    assert not wheel.is_symlink() and sha(wheel) == pin
    lock = (HERE / "batch.lock").open("a")
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    stages = HERE / "stages"
    stage = stages / phase
    stage.mkdir(mode=0o700, exist_ok=True)
    folder = HERE / "private"
    rows, questions, commitment = [
        d.read(k, folder) for k in ["schedule", "questions", "commitment"]
    ]
    meta = commitment["meta"]["holdout"]
    assert len(rows) == meta["sessions"] == 100 and len(questions) == meta["items"] == 25
    assert (
        d.digest(rows) == meta["schedule_sha256"]
        and d.digest(questions) == meta["questions_sha256"]
    )
    assert d.digest(sorted(questions)) == meta["ids_sha256"]
    with tempfile.TemporaryDirectory(dir="/private/tmp", prefix="econspec-trial-") as tmp:
        install = Path(tmp)
        with zipfile.ZipFile(wheel) as z:
            z.extractall(install)
        sys.path.insert(0, tmp)
        treatments = {arm: s.treatment(arm) for arm in d.ARMS}
        engine = preflight(install, phase)
        if action == "--run":
            from connection import client

            conn = client()
            ensure(all(conn.available().values()), "availability")
            used = b.collect(stages, phase, rows, questions, treatments, engine, conn.send)
            assert all((stage / "sessions" / r["run"] / "result.json").is_file() for r in rows)
            print("complete", phase, len(rows), "reserved & metered USD", used / trial_budget.PICO)
```
