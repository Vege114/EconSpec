"""Reviewable, local timing templates for innovation compute subsidies."""

from __future__ import annotations

import json
import re

from . import knowledge_growth
from .model import SpecError, rational
from .resources import bundled_dir

_WIDTH = str.maketrans("０１２３４５６７８９．％＝：－＋／", "0123456789.%=:-+/")
_OBJECT = (
    r"(?:(?:创新|研发)(?:部门)?(?:的)?算力(?:支出)?补贴(?:率|比例)?|"
    r"(?<![a-z])(?:innovation|r&d) comput(?:e|ing) subsidy(?: rate)?(?![a-z]))"
)
_RATE = r"(?P<value>[+-]?(?:[0-9]+/[0-9]+|[0-9]+(?:\.[0-9]+)?|\.[0-9]+))\s*(?P<unit>%|percent\b)?"
_FORWARD = re.compile(rf"{_OBJECT}\s*(?:为|是|设为|=|:|of|at|is)?\s*{_RATE}")
_BACKWARD = re.compile(rf"(?<![a-z0-9./+-]){_RATE}\s*(?:的)?{_OBJECT}")
_START = re.compile(
    r"(?:从|自)?第\s*(?P<cn>[0-9]+)\s*期(?:开始|起|生效)|"
    r"\b(?:starting in|starting at|from|in) period (?P<en>[0-9]+)\b|"
    r"立即|当期|即刻|\b(?:immediate|immediately|today)\b"
)
_DURATION = re.compile(
    r"(?:持续|连续|实施|为期|共)\s*(?P<cn>[0-9]+)\s*期|"
    r"\bfor (?P<en>[0-9]+) periods?\b|永久(?:实施|执行)?|\bpermanent(?:ly)?\b"
)
# A date must be connected to the policy, without crossing into a question
# about consumption, welfare or any other outcome.
_POLICY_LINKS = re.compile(
    r"[\s,，。.?？、!！]|政府|定额税筹资|实施|实行|发放|的|和|与|"
    r"\b(?:and|of|the|a|an)\b"
)
_OUTCOME_NOUN = re.compile(
    r"\s*(?:的?(?:消费|产出|投资|知识|福利|增长)|"
    r"(?:consumption|output|investment|knowledge|welfare|growth|what|how)\b)"
)
_OUTCOME_VERB = re.compile(
    r"\s*(?:提高|改善|影响|改变|增加|减少|下降|上升|(?:increase|reduce|change|affect)\b)"
)
_CHANGE_BEFORE = re.compile(
    r"(?:(?:提高|增加|降低|下降|减少|增长|上升|改善|提升|下调|上调|扩大|改变)了?|"
    r"(?:福利|投资|消费|产出|增长率|知识积累|知识存量|共享量)(?:目标|增幅)?|"
    r"\b(?:increase|decrease|reduce|raise|cut|change|rise)(?:\s+(?:by|of|a|an|the))*|"
    r"\b(?:welfare|consumption|output|investment|growth|data sharing)(?:\s+by)?)$",
    re.IGNORECASE,
)
# Remove only known words. Unknown numbers, negation, other tax arrangements
# and unsupported timing remain visible to the reader and prevent execution.
_CONNECTORS = re.compile(
    r"[\s,，。.?？、!！]|政府|由当期定额税筹资|定额税筹资|"
    r"长期|短期|增长率|增长|知识存量|知识积累|消费|投资|研发|福利|产出|"
    r"能否|是否|如何|怎样|带来|影响|提高|改善|改变|增加|减少|下降|上升|对|有何|"
    r"实施|实行|发放|的|了|和|与|会|吗|有|什么|"
    r"\b(?:what|how|would|will|do|does|can|is|the|a|an|of|and|on|affect|increase|"
    r"change|reduce|impact|effect|knowledge|investment|consumption|output|welfare|"
    r"long[- ]run|long[- ]term|growth|rate|accumulation|stock)\b"
)


def _time(match):
    value = match["cn"] or match["en"]
    return None if value is None else int(value)


def mentions_schedule(text: str) -> bool:
    """Recognize the same calendar markers at the static entry point."""
    normalized = text.translate(_WIDTH).lower()
    return bool(_START.search(normalized) or _DURATION.search(normalized))


def ambiguous_rate_prefix(text: str) -> bool:
    """Do not turn a target gain or a change to an existing subsidy into its level."""
    # The static parser sometimes matches just the word 'subsidy' at the
    # end of the longer policy label. Look at the words before that label.
    prefix = re.sub(
        r"(?:(?:创新|研发)(?:部门)?的?(?:算力|计算资源)(?:支出)?|"
        r"(?:innovation|r&d) comput(?:e|ing))\s*$",
        "",
        text.rstrip(),
        flags=re.IGNORECASE,
    ).rstrip()
    return bool(_CHANGE_BEFORE.search(prefix))


def _policy_date(text, original, rate, date):
    # All calendar and rate spans have been blanked out without moving offsets.
    left, right = sorted((date, rate), key=lambda match: match.start())
    if _POLICY_LINKS.sub("", text[left.end() : right.start()]):
        return False
    # In "当期消费" and "permanently increase welfare" the apparent calendar
    # word modifies the outcome even when it immediately follows the policy.
    following = original[date.end() :]
    if _OUTCOME_NOUN.match(following):
        return False
    if date[0] in ("当期", "立即", "即刻", "永久", "immediately", "permanently"):
        return not _OUTCOME_VERB.match(following)
    return True


def plan(question: str) -> dict:
    if (
        not isinstance(question, str)
        or not question.isprintable()
        or not 1 <= len(question.strip()) <= 500
    ):
        raise SpecError("invalid_question", "question", "请用 1–500 个可打印字符描述问题。")
    text = question.translate(_WIDTH).lower()
    # "当期" in the financing clause describes taxes, never the start date.
    text = re.sub(
        r"(?:由|以)?(?:家庭)?当期\s*(?:征收的?\s*)?定额税筹资",
        lambda m: " " * len(m[0]),
        text,
    )
    original = text
    issues = []
    provenance = {}

    def issue(key, reason):
        issues.append({"field": key, "message": reason})

    def consume(key, matches, hint):
        nonlocal text
        if len(matches) != 1:
            issue(key, hint if not matches else "同一字段出现多次，请一次只提出一种主设定。")
            return None
        match = matches[0]
        provenance[key] = {
            "source": "question",
            "text": question[match.start() : match.end()].strip(),
        }
        text = text[: match.start()] + " " * (match.end() - match.start()) + text[match.end() :]
        return match

    rates = [*_FORWARD.finditer(text), *_BACKWARD.finditer(text)]
    rate = consume("rate", rates, "请写明创新算力补贴率，例如“创新算力补贴率为 25%”。")
    if rate:
        if ambiguous_rate_prefix(text[: rate.start()]):
            provenance.pop("rate")
            issue("rate", "请明确写出政策水平，例如“创新算力补贴率25%”，请勿把目标增幅作为补贴率。")
        try:
            value = rational(rate["value"], "question", digits=40) / (100 if rate["unit"] else 1)
            if not 0 <= value < 1:
                issue("rate", "补贴率须在 0（含）到 1（不含）之间。")
        except SpecError as exc:
            issue("rate", exc.message)
    duration = consume("duration", list(_DURATION.finditer(text)), "请写明“永久”或“持续 4 期”。")
    start = consume("delay", list(_START.finditer(text)), "请写明“立即”或“第 3 期开始”。")
    for key, date in (("delay", start), ("duration", duration)):
        if date and rate and not _policy_date(text, original, rate, date):
            provenance.pop(key)
            issue(key, f"“{date[0]}”可能指结果的观察期，请把补贴生效期和持续时间与补贴率写在一起。")
    if duration and start:
        length = _time(duration)
        delay = _time(start) or 0
        if length == 0:
            issue("duration", "有限补贴至少持续 1 期。")
        switch = delay + (length or 0)
        if switch >= knowledge_growth.MAX_PERIODS:
            issue("periods", "最后一次政策切换最迟为第 79 期。")
    remainder = _CONNECTORS.sub("", text)
    if remainder:
        issue("unrecognized", f"尚未解释“{remainder}”。请核对目标、筹资方式、数字和政策时点。")
    model = None
    if not issues:
        template = json.loads((bundled_dir("examples") / "knowledge_growth.json").read_bytes())
        timing = (
            ("announced" if delay else "permanent")
            if length is None
            else ("announced_temporary" if delay else "temporary")
        )
        template["policy"] = {
            "timing": timing,
            "delay": delay,
            "duration": length or 4,
            "rate": str(value),
        }
        template["periods"] = max(template["periods"], switch + 1)
        template["source"] = "由中英文问题指定主政策，技术与偏好沿用知识积累教学算例。"
        try:
            model = knowledge_growth.parse(template).to_dict()
        except SpecError as exc:
            issue(exc.path, exc.message)
        provenance["timing"] = {"source": "derived", "value": timing}
        provenance["parameters"] = {"source": "example", "file": "examples/knowledge_growth.json"}
        provenance["periods"] = {"source": "derived", "value": template["periods"]}
        if length is None:
            provenance["comparison_duration"] = {"source": "example", "value": 4}
    return {
        "question": question,
        "ready": model is not None,
        "status": "needs_review" if model else "needs_clarification",
        "model": model,
        "issues": issues,
        "provenance": provenance,
        "assumptions": [
            "政策从第 0 期起完全预见，家庭按市场价格决策，政府以当期定额税筹资。",
            "采用自拟的知识外部性和专利市场，沿用教学算例的技术、初始知识和偏好。",
            "最后一次政策变化后沿平衡增长路径延续。若主政策永久实施，另以四期临时补贴作对照。",
        ],
    }
