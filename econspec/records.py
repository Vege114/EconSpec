"""Portable evidence envelopes. Their format is independent of the engine release."""

from .model import SpecError, fields
from .static_model import portable

FORMAT_VERSION = "2"
STUDY_TEMPLATE = "2"


def make_record(tool: str, arguments: dict, result: dict) -> dict:
    """Keep exports deterministic across compatible releases and decimal parsers."""
    return {
        "format_version": FORMAT_VERSION,
        **({"template_version": STUDY_TEMPLATE} if tool == "run_research" else {}),
        "tool": tool,
        "arguments": portable(arguments),
        "result": result,
    }


def validate_record(record: dict) -> str:
    """Only the original schema omits versions. Never guess an unknown version."""
    fields(
        record,
        "record",
        ("tool", "arguments", "result"),
        ("comparative_statics", "format_version", "template_version"),
    )
    if "format_version" in record and record["format_version"] != FORMAT_VERSION:
        raise SpecError(
            "unsupported_format", "record.format_version", "Unsupported evidence format."
        )
    version = record.get("format_version", "1")
    if version == FORMAT_VERSION and record["tool"] == "run_research":
        if record.get("template_version") != STUDY_TEMPLATE:
            raise SpecError(
                "unsupported_template",
                "record.template_version",
                "Select a supported study template.",
            )
    elif "template_version" in record:
        raise SpecError("unexpected_field", "record.template_version", "Unexpected study template.")
    return version
