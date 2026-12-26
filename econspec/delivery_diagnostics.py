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
            for note in _agent_notes(model, agent, public):
                notes.append(f"{name}/{agent.id} 的 {note}")
    return notes
