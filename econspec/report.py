"""Self-contained offline reader and machine-readable replication files."""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path

from .data_compute import METRICS
from .jsonio import encode_json
from .model import SpecError
from .replication import reproduce
from .resources import bundled_dir

STATIC = Path(__file__).with_name("static")
PROOF = bundled_dir("formal") / "DataCompute.lean"


def lab_data(*, check: bool = False) -> dict:
    data = reproduce()
    if check:
        from .proof import check_paper_lean

        proof = check_paper_lean()
    else:
        proof = {"status": "unchecked", "source": PROOF.read_text(encoding="utf-8")}
    return {**data, "proof": proof}


def offline_html(data: dict) -> str:
    def read(name: str) -> str:
        return (STATIC / name).read_text(encoding="utf-8")

    # Inert JSON contains only computed and bundled values. Escape all '<'
    # characters so even a Lean comment cannot terminate a script element.
    payload = encode_json(data).replace("<", "\\u003c")
    return (
        read("paper.html")
        .replace(
            '<link rel="stylesheet" href="/paper.css">', "<style>" + read("paper.css") + "</style>"
        )
        .replace('<img src="/mark.svg" alt="" width="32" height="32">', read("mark.svg"))
        .replace('<link rel="icon" href="/mark.svg">', "")
        .replace(
            '<script id="payload" type="application/json"></script>',
            f'<script id="payload" type="application/json">{payload}</script>',
        )
        .replace('<script src="/paper.js"></script>', "<script>" + read("paper.js") + "</script>")
    )


def _csv(rows: list[dict]) -> str:
    stream = io.StringIO(newline="")
    columns = dict.fromkeys(key for row in rows for key in row)
    writer = csv.DictWriter(stream, fieldnames=list(columns), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue()


def artifacts(data: dict) -> dict[str, str]:
    """Long-form CSVs keep the original model welfare and chart diagnostic distinct."""
    cells = [{"table": key, **c} for key, table in data["tables"].items() for c in table["cells"]]
    curves, checks = [], []
    for number, modes in data["figures"].items():
        for mode, fig in modes.items():
            checks.extend({"mode": mode, **c} for c in fig["checks"])
            for series in fig["series"]:
                for point in series["points"]:
                    for regime in fig["regimes"]:
                        row = point[regime]
                        curves.append(
                            {
                                "figure": number,
                                "mode": mode,
                                "parameter": series["parameter"],
                                "x": point["x"],
                                "regime": regime,
                                **row,
                                "W_plotted": row[fig["evaluated_keys"].get("W", "W")],
                            }
                        )
    record = {
        "tool": "solve_equilibrium",
        "arguments": {"model": data["model"]},
        "result": data["baseline"],
    }
    return {
        "index.html": offline_html(data),
        "baseline.json": encode_json(record, pretty=True) + "\n",
        "summary.json": encode_json(data["summary"], pretty=True) + "\n",
        "results.json": encode_json(data, pretty=True) + "\n",
        "tables.csv": _csv(cells),
        "curves.csv": _csv(curves),
        "figure_checks.csv": _csv(checks),
        "DataCompute.lean": data["proof"]["source"],
    }


def save_report(folder: Path, data: dict) -> None:
    files = artifacts(data)
    folder.mkdir(exist_ok=True, parents=True)
    # Refuse to clobber an unrelated index.html or user-edited outputs.
    import hashlib

    manifest = folder / "econspec-files.json"
    old = {}
    if manifest.is_file():
        try:
            old = json.loads(manifest.read_text(encoding="utf-8"))["sha256"]
            if not isinstance(old, dict):
                raise TypeError
        except (ValueError, TypeError, KeyError) as exc:
            raise SpecError(
                "invalid_manifest", str(manifest), "Choose another output folder."
            ) from exc
    hashes = {}
    for name, content in files.items():
        file = folder / name
        hashes[name] = hashlib.sha256(content.encode("utf-8")).hexdigest()
        if (
            file.is_symlink()
            or manifest.is_symlink()
            or (
                file.exists()
                and (
                    not file.is_file()
                    or hashlib.sha256(file.read_bytes()).hexdigest()
                    not in (hashes[name], old.get(name))
                )
            )
        ):
            raise SpecError(
                "output_conflict", str(file), "Choose a fresh folder to preserve local changes."
            )
    for name, content in files.items():
        (folder / name).write_bytes(content.encode("utf-8"))
    manifest.write_text(encode_json({"sha256": hashes}, pretty=True) + "\n", encoding="utf-8")


def describe(data: dict) -> str:
    base = data["baseline"]
    summary = data["summary"]
    names = (
        "数据量 d",
        "总算力 K_c",
        "创新算力占比",
        "新增知识 ΔN",
        "消费福利 ln c",
        "隐私成本项",
        "总福利 W",
    )
    rows = ["EconSpec · 数据与算力经济 · 社会最优 / 市场均衡"]
    for label, key in zip(names, METRICS, strict=True):
        rows.append(f"{label}    {base['planner'][key]:.6f}  /  {base['market'][key]:.6f}")
    rows.append("与论文四位小数吻合的项数")
    for key, name in [
        ("2", "表 2"),
        ("3", "表 3"),
        ("A1", "表 A1"),
        ("A1_inferred", "表 A1（推断成本）"),
    ]:
        counts = summary["tables"][key]
        rows.append(f"{name}    {counts['matched']}/{counts['total']}")
    rows.append("原图抽样点落在读图公差内的数量")
    for num, modes in summary["figures"].items():
        line = f"图 {num}    {modes['printed']['matched']}/{modes['printed']['total']}"
        if "figure" in modes:
            line += f"    另作条件重建 {modes['figure']['matched']}/{modes['figure']['total']}"
        rows.append(line)
    rows.append("图 9、10 分别补设 β₂=0.5、A=2。条件重建调整成本和部分公式，仅供核对。")
    rows.append("表 3 的混合分支存在超出舍入范围的差异。候选解还需检查价格条件。")
    if data["proof"]["status"] == "checked":
        rows.append("Lean 已核验 Γ、零隐私成本下的配置排序及表 2、表 3 的舍入条件。")
    return "\n".join(rows)
