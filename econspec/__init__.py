"""General equilibrium modeling, numerical reproduction and proof tools."""

from .api import call_tool, example_model, tool_definitions
from .data_compute import Parameters as DataComputeParameters
from .data_compute import experiment as solve_data_compute
from .experiments import comparative_statics, counterfactual, search_counterexample
from .model import Agent, Economy, SpecError, parse_model
from .proof import check_lean, check_paper_lean, export_lean
from .replay import replay
from .replication import reproduce
from .solver import Solution, compile_model, solve_equilibrium, verify_equilibrium

__version__ = "2.0.2"
__all__ = [
    "Agent",
    "DataComputeParameters",
    "Economy",
    "Solution",
    "SpecError",
    "call_tool",
    "check_lean",
    "check_paper_lean",
    "comparative_statics",
    "compile_model",
    "counterfactual",
    "example_model",
    "export_lean",
    "parse_model",
    "replay",
    "reproduce",
    "search_counterexample",
    "solve_data_compute",
    "solve_equilibrium",
    "tool_definitions",
    "verify_equilibrium",
]
