"""Schema builder shared by the local tool catalog and MCP."""

from .model import MAX_AGENTS, MAX_GOODS, NAME_PATTERN, NUMBER_PATTERN
from .static_model import DOMAINS, KIND, MAX_FIRMS


def schema(obj, array):
    name = {"type": "string", "pattern": NAME_PATTERN}
    source = {"type": "string", "minLength": 1, "maxLength": 500}
    numeric = [{"type": "number"}, {"type": "string", "pattern": NUMBER_PATTERN}]
    scalar = {"anyOf": [*numeric, {"type": "string", "pattern": r"^\$.+$"}]}
    vector = {"type": "object", "additionalProperties": scalar}
    parameter = obj(
        {"domain": {"enum": list(DOMAINS)}, "value": {"anyOf": numeric}, "source": source},
        ("source",),
    )
    preferences = obj({"kind": {"const": "cobb_douglas"}, "shares": vector})
    household = obj(
        {"id": name, "preferences": preferences, "endowment": vector, "source": source}, ("source",)
    )
    technology = obj(
        {"kind": {"const": "sqrt"}, "input": name, "output": name, "productivity": scalar}
    )
    firm = obj(
        {"id": name, "technology": technology, "owners": vector, "source": source}, ("source",)
    )
    return obj(
        {
            "kind": {"const": KIND},
            "goods": array(name, 2, MAX_GOODS, unique=True),
            "numeraire": name,
            "parameters": {"type": "object", "additionalProperties": parameter},
            "resources": vector,
            "households": array(household, 1, MAX_AGENTS),
            "firms": array(firm, 0, MAX_FIRMS),
            "markets": array(name, 2, MAX_GOODS, unique=True),
            "market_sources": {"type": "object", "additionalProperties": source},
            "source": source,
        },
        ("parameters", "source", "market_sources"),
    )
