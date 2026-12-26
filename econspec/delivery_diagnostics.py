"""Advisory checks for a private decision accidentally left outside its objective."""

from . import algebra, system
from .model import SpecError


def _reachable(seed, links):
    """A private restriction can transmit incentives between its own controls."""
    reached = set(seed)
    while True:
        before = len(reached)
        for link in links:
            if reached.intersection(link):
                reached.update(link)
        if len(reached) == before:
            return reached


def _possibly_fixed(group, rules):
    # Do not presume a free margin in an allocation pinned by equalities or
    # matching upper and lower bounds. This is deliberately not a rank test.
    if sum(not row.inequality for row in rules) >= len(group):
        return True
    bounds = {
        (row.left, row.right) if row.sense == "<=" else (row.right, row.left)
        for row in rules
        if row.inequality
    }
    return any((right, left) in bounds for left, right in bounds)


def _agent_notes(model, agent, public):
    controls = set(agent.controls)
    objective = agent.objective.names() & model.initial.keys()
    if not objective:
        # A constant objective may encode a feasibility problem.
        return
    direct = {
        x for x in controls if agent.objective.derivative(x, model.parameters) != algebra.ZERO
    }
    private = [(c, c.slack.names() & controls) for c in agent.constraints]
    links = [names for _, names in private]
    unlinked = controls - _reachable(direct, links)
    while unlinked:
        group = _reachable({min(unlinked)}, links)
        unlinked -= group
        rules = [c for c, names in private if names & group]
        if _possibly_fixed(group, rules):
            continue
        names = "、".join(sorted(group))
        indirect = (objective - controls) & _reachable(group, public)
        bounded = len(group) == 1 and bool(rules) and all(row.inequality for row in rules)
        scope = "只有私人不等式约束" if bounded else "未通过私人约束连到目标"
        if indirect:
            targets = "、".join(sorted(indirect))
            yield (
                f"{names} {scope}，目标偏导为零。公共 equations 中的 {targets} 在私人求导时保持固定。"
                "若它们随决策变化，将其代入 objective，或加入 controls 并把相应关系移入私人 constraints。"
            )
        else:
            yield (
                f"{names} 未通过私人 constraints 连到目标，可能只返回可行值。"
                "请核对 controls 与 objective，确认该决策是否有意固定。"
            )


def _slope(expr, name, params):
    """Check structural dependence. A zero derivative at one start is not enough."""
    if name not in expr.names():
        return None

    def substitute(node):
        if node.op == "var" and node.atom in params:
            return algebra.number(params[node.atom])
        return algebra.Expression(node.op, tuple(map(substitute, node.args)), node.atom)

    # At a zero tax rate, for example, tax * sqrt(x) is constant for all x.
    if expr.names() & params.keys():
        expr = substitute(expr)
    derivative = expr.derivative(name, params)
    if derivative.names() <= params.keys():
        try:
            if derivative.evaluate(params)[0] == 0:
                return None
        except (ArithmeticError, ValueError):
            return None
    return derivative


def _free_controls(agent):
    controls = set(agent.controls)
    restrictions = [(row, row.slack.names() & controls) for row in agent.constraints]
    if sum(not row.inequality for row in agent.constraints) >= len(controls):
        return set()
    # Remove pinned choices before looking for any public channel.
    while True:
        pinned = {
            x
            for x in controls
            if _possibly_fixed({x}, [row for row, used in restrictions if used & controls == {x}])
        }
        if not pinned:
            return controls
        controls -= pinned


def _indirect_notes(model, agent):
    """Look only for explicit, one-step definitions returning to the same agent."""
    controls = set(agent.controls)
    free = _free_controls(agent)
    if not free or not (agent.objective.names() & controls):
        return
    private = [("objective", agent.objective)]
    private.extend((f"constraints.{c.id.rsplit('.', 1)[-1]}", c.slack) for c in agent.constraints)
    # Exclude other agents' decisions and shared prices, payments or aggregates.
    all_controls = {x for other in model.agents for x in other.controls}
    excluded = all_controls.copy()
    for other in model.agents:
        if other is not agent:
            excluded.update(other.objective.names())
            for row in other.constraints:
                excluded.update(row.slack.names())
    candidates = (model.initial.keys() - excluded) & set().union(*(e.names() for _, e in private))
    for row in model.equations:
        if row.check_only:
            continue
        for lhs, rhs in ((row.left, row.right), (row.right, row.left)):
            if lhs.op != "var" or lhs.atom not in candidates:
                continue
            target = lhs.atom
            inputs = rhs.names()
            if target in inputs or inputs & (all_controls - controls):
                continue
            used = [x for x in sorted(free & inputs) if _slope(rhs, x, model.parameters)]
            if not used:
                continue
            for location, expr in private:
                slope = _slope(expr, target, model.parameters)
                # Prices multiplying a choice are commonly taken as given.
                if slope is None or slope.names() & controls:
                    continue
                yield (
                    f"{location} 使用 {target}。公共方程 {row.id} 中 {target} 随 {'、'.join(used)} "
                    f"变化，私人求导时固定 {target}。若主体预见变化，请代入定义，或将 {target} "
                    "加入 controls 并把定义移入 constraints。给定的价格或返还可保留。"
                )
                break


def warnings(models: dict) -> list[str]:
    """Inspect named models without solving, changing, or grading a submission.

    Invalid input is left to the normal build/verify path. Only a parsed
    economy.system supplies the information needed for this diagnostic.
    """
    notes = []
    if not isinstance(models, dict):
        return notes
    for name, raw in models.items():
        if not isinstance(raw, dict) or raw.get("kind") != system.KIND:
            continue
        try:
            model = system.parse(raw)
        except SpecError:
            continue
        public = [
            (e.left.names() | e.right.names()) & model.initial.keys()
            for e in model.equations
            if not e.check_only
        ]
        for agent in model.agents:
            notes_for_agent = list(_agent_notes(model, agent, public))
            for note in notes_for_agent or _indirect_notes(model, agent):
                notes.append(f"{name}/{agent.id} 的 {note}")
    return notes
