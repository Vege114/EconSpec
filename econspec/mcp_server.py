"""Expose the shared EconSpec tool registry over MCP's stdio transport."""

import asyncio
import json

from . import __version__
from .api import call_tool, tool_definitions
from .model import SpecError


async def _serve() -> None:
    try:
        from mcp import MCPError, stdio_server, types
        from mcp.server import Server, ServerRequestContext
    except ImportError as exc:
        raise SystemExit(
            "The EconSpec MCP server requires the optional MCP 2.x SDK. "
            "From the repository, run python -m pip install -e '.[mcp]'."
        ) from exc

    hints = types.ToolAnnotations(
        read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False
    )
    tools = {
        spec["name"]: types.Tool.model_validate({**spec, "annotations": hints})
        for spec in tool_definitions()
    }

    async def list_tools(
        _ctx: ServerRequestContext, _params: types.PaginatedRequestParams | None
    ) -> types.ListToolsResult:
        return types.ListToolsResult(tools=list(tools.values()))

    async def invoke(
        _ctx: ServerRequestContext, params: types.CallToolRequestParams
    ) -> types.CallToolResult:
        if params.name not in tools:
            raise MCPError(types.INVALID_PARAMS, "Unknown tool. Try tools/list.")
        try:
            # Keep stdio responsive during longer exact-arithmetic experiments.
            result = await asyncio.to_thread(call_tool, params.name, params.arguments or {})
            failed = False
        except SpecError as exc:
            result = {"error": exc.to_dict()}
            failed = True
        text = json.dumps(result, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=text)],
            structured_content=result,
            is_error=failed,
        )

    server = Server(
        "econspec",
        version=__version__,
        instructions=(
            "To draft a timed innovation subsidy use plan_growth. Review assumptions, rates and dates. "
            "For long-run knowledge, intertemporal saving or pension questions, start with "
            "search_library using id knowledge_growth, ramsey or generations. Use export_experiment "
            "to save dynamic inputs, equations and paths. Check timing and terminal assumptions. "
            "For static innovation compute subsidy questions, begin with plan_research. Present the "
            "assumptions, provenance and proposed rates to the researcher. Only use confirmed=true after "
            "their approval. Use export_research for a portable, independently replayable study. "
            "Report focus_answer first and distinguish it from evidence for other grid points. "
            "For a mix of production, innovation or data subsidies, start with plan_policies. "
            "Review the sources, financing, ownership and spending cap. Use compare_portfolio "
            "only on a reviewed spec. Call finance_policy to solve for a data-income tax. "
            "Use scan_regions for joint parameter sweeps, choose_policy for budget-constrained "
            "numerical choices under specified scenarios. Neither proves global optimality. "
            "Use certify_box for continuous parameter intervals, audit_box to check local estimates "
            "and check_cover for conditional coverage claims. Treat unresolved regions separately. "
            "Start with example_model for a complete exchange economy. "
            "Include the model object in each subsequent call. Use strings for decimals, "
            "fractions and large integers. Keep exact prices and allocations when checking "
            "a solution. Grid searches cover only the tested parameters. "
            "Use check_lean for a machine-checked transfer certificate. export_lean only produces source. "
            "For Xie, Wei & Li (2026), begin with data_compute_example or reproduce_paper. "
            "That model uses floating-point solutions. check_paper_lean verifies fixed algebraic claims."
        ),
        on_list_tools=list_tools,
        on_call_tool=invoke,
    )
    async with stdio_server() as (reader, writer):
        await server.run(reader, writer, server.create_initialization_options())


def main() -> None:
    asyncio.run(_serve())


if __name__ == "__main__":
    main()
