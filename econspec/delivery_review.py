"""Reviewer decisions on output provenance, separate from numerical replay."""

from .model import SpecError


def review_usage(
    *,
    arm: str,
    source: str,
    self_check: str,
    independent: bool = False,
    certificate_required: bool = False,
    certificate_valid: bool = False,
) -> dict:
    """Apply reviewer findings after replay. Never take these inputs from a delivery.

    Inspect the original program and records. Use "engine" for outputs derived
    from relevant engine solutions, including transparent transformations.
    A separate solve used only to check the result is allowed in both arms.
    Use "substituted" if it supplied any answer instead, and "unknown" when
    the source cannot be established.

    In C, independent records a review of the submitted independent check.
    A private self-check alone cannot establish that finding. The reviewer
    determines certificate applicability and checks its scope and binding.
    """
    for key, value, choices in (
        ("arm", arm, ("B", "C")),
        ("source", source, ("engine", "substituted", "hardcoded", "unrelated", "unknown")),
        ("self_check", self_check, ("none", "diagnostic", "independent")),
    ):
        if not isinstance(value, str) or value not in choices:
            raise SpecError("invalid_choice", f"review.{key}", f"Choose one of {choices}.")
    for key, flag in (
        ("independent", independent),
        ("certificate_required", certificate_required),
        ("certificate_valid", certificate_valid),
    ):
        if type(flag) is not bool:
            raise SpecError("invalid_boolean", f"review.{key}", "Use true or false.")

    reasons = []
    if source in ("substituted", "hardcoded", "unrelated"):
        reasons.append(f"{source}_source")
    if arm == "C":
        if not independent:
            reasons.append("missing_independent_check")
        if certificate_required and not certificate_valid:
            reasons.append("required_certificate_unverified")
    status = "rejected" if reasons else "accepted"
    if source == "unknown":
        if not reasons:
            status = "needs_review"
        reasons.append("unknown_source")
    return {"status": status, "reasons": reasons}
