"""Bind C-arm proof requests to replayed EconSpec records in the compact study.

The assigned question and proof eligibility stay outside this module.  A checked
result certifies the recorded instances, not the question or the full answer.
"""

import hashlib
import json
import time
from decimal import Decimal

from . import trial_proof as proof
from . import trial_reproduction as reproduction
from . import trial_submission as submission


def manual():
    """Replacement for checks/lean.md. It does not contain any answer keys."""
    return """# 逐记录申请 Lean 核证
程序构造 d = build_delivery(models, sources) 并核对 values、claims。
另写 independent。最后 d["lean_request"] 取值有两种。
1. 没有适用模板时写 None（JSON null），在交卷表 lean_scope 解释原因。
2. 有适用模板时用与 models 同名的字典，每条记录都要有单独的请求对象。不要传字符串或整条引擎记录。
预检时 lean 工具的 request_json 只传一条 json.dumps(请求)，每次一条。交卷后协调员会独立重新核对请求、数值模型、内核和公理。检查未通过前不得声称已获证明。

## 生产和其他无转移模型
requests = {k: {"model": m} for k, m in models.items()}
static.competitive 的 EconSpec.Production.certify 限单户、单厂、两商品、无容量上限 sqrt 技术，产品计价，家庭只消费产品、全额分红，正要素禀赋为有理数的平方。参考 examples/static.json，只消费产品时将 preferences.shares 改为 {"hours":0,"tea":1}。
一个情景若同时涉及多个独立经济体，为每个经济体各留记录，如 base_a、base_b、alt_a、alt_b。结果可读 base_a.solution.prices.hours、base_b.solution.firms.farm.profit 和 base_a.solution.incomes.home。不同经济体之间的比较和决策需另验。

## 交换与转移
exchange.cobb_douglas 的 EconSpec.certify 限两户两商品和可行的计价品转移。每个情景单独处理，先将其他已确定的实物交付记入各户禀赋，得到该档模型 m；t 是该档计价品的正额完整转移。不得把两档差额作为该档转移。
示例 m 见 examples/exchange.json。以下是一个情景，其他情景也要从各自的转移前模型开始。
from econspec import call_tool
t = {"good": "paper", "from": "east", "to": "west", "amount": "1/2"}
requests[name] = {"model": m, "transfer": t}
models[name] = call_tool("counterfactual", requests[name])["model_after"]
用转移后模型 build_delivery，读如 base.solution.allocations.east.paper。净购买要扣除进入现货市场时的禀赋。独立核验另一种商品的记账和合同金额。

## 其他模板
data_compute.xie_wei_li_2026 限零隐私成本和相应内点前提，policy.instrument_mix 限满额、正租金的容量分支，growth.knowledge_compute 对风险厌恶参数有有理数限制，olg.diamond 只覆盖特定队列和前提。条件定理不可外推。
请求只填经济数据，不填 source、market_sources、路径、程序、命令或证明源码。有理数可用分数字符串，避免舍入。
"""


class _Rejected(ValueError):
    pass


def _require(condition, code):
    if not condition:
        raise _Rejected(code)


def _bind(record, request):
    """Return the expected theorem and the digest of the exact kernel input."""
    from econspec.experiments import counterfactual
    from econspec.model import parse_model, rational

    # Apply the same allowlist and resource bounds as the isolated proof worker
    # before touching a submitted model or attempting any kernel invocation.
    payload = proof._request_bytes(request)
    model = request["model"]
    kind = model.get("kind", reproduction._EXCHANGE)
    recorded = record["arguments"]["model"]
    if kind == reproduction._EXCHANGE:
        # The transfer template proves both equilibria.  The new delivery API
        # records the post-transfer economy, not a counterfactual wrapper.
        t = request["transfer"]
        _require(
            t["good"] == model["numeraire"] and rational(t["amount"], "transfer.amount") > 0,
            "expected_positive_numeraire_transfer",
        )
        after = counterfactual(parse_model(model), t)["model_after"]
        _require(parse_model(after) == parse_model(recorded), "after_model_mismatch")
    else:
        _require(reproduction._same_inputs(recorded, model), "certificate_model_mismatch")
    return reproduction._TEMPLATES[kind][1], hashlib.sha256(payload).hexdigest()


def _prepare(data, raw):
    # Lazy imports let the coordinator install and pin its wheel first.
    from econspec.delivery import _records, replay_records

    original = submission._decode(raw)
    exact = json.loads(raw, parse_float=Decimal)
    requests = data["lean_request"]
    for k in ("record", "lean_request"):
        _require(reproduction._same_inputs(original[k], data[k]), "worker_payload_mismatch")
    _require(
        reproduction._same_inputs(exact["lean_request"], requests),
        "certificate_input_precision_loss",
    )
    records = _records(data["record"])
    unrounded = _records(exact["record"])
    _require(
        isinstance(requests, dict) and requests.keys() == records.keys(),
        "certificate_record_names",
    )
    bound = {}
    for name, record in records.items():
        _require(
            reproduction._same_inputs(unrounded[name]["arguments"], record["arguments"]),
            "record_input_precision_loss",
        )
        bound[name] = _bind(record, requests[name])
    # Even when used separately from the numerical scorer, never attest an
    # unreproducible result. Validate every binding before starting any kernel.
    replay_records(data["record"])
    return bound


def verify(data, *, engine_root, engine_sha256, raw, eligible=None):
    """Check all C-arm requests, independently of receipt and economic scoring.

    Pass the original worker stdout as raw.  Missing requests always report
    'missing', including when eligibility has not yet been disclosed.
    Only the caller chooses the pinned installation and optional eligibility.
    """
    if eligible is not None and type(eligible) is not bool:
        raise ValueError("invalid_eligibility")
    started = time.monotonic()
    reports = {}

    def finish(status, reason=None):
        checked = status == "checked"
        return {
            "status": status,
            "verified": checked,
            "reason": reason,
            "theorem": next(iter(reports.values()))["theorem"] if checked else None,
            "scenarios": reports,
            "seconds": time.monotonic() - started,
            "kernel_seconds": (
                sum(row["kernel_seconds"] for row in reports.values()) if checked else None
            ),
        }

    try:
        _require(isinstance(data, dict) and "lean_request" in data, "missing_lean_field")
        if data["lean_request"] is None:
            return finish("missing", "no_certificate_requested")
        _require(eligible is not False, "eligibility_mismatch")
        bound = _prepare(data, raw)
        _require(len({entry[0] for entry in bound.values()}) == 1, "mixed_theorems")
    except _Rejected as exc:
        return finish("rejected", str(exc))
    except (ValueError, ArithmeticError, LookupError, TypeError, RecursionError, AttributeError):
        return finish("rejected", "invalid_certificate_input_or_record")

    for name, (theorem, digest) in bound.items():
        report = proof.check_certificate(
            data["lean_request"][name], engine_root=engine_root, engine_sha256=engine_sha256
        )
        reports[name] = report
        if report["status"] != "checked":
            status = "rejected" if report["status"] == "rejected" else "error"
            return finish(status, report.get("reason") or report["status"])
        if (
            report.get("verified") is not True
            or report.get("request_sha256") != digest
            or report.get("engine_sha256") != engine_sha256
            or report.get("theorem") != theorem
        ):
            return finish("error", "unbound_kernel_result")
    return finish("checked")
