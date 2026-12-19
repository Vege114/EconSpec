"""Restricted scalar expressions for economic primitives.

The parser builds data only. There is no name resolution against Python,
attribute access, external code, or execution of the input as a program.
Derivative expressions and numerical first derivatives use different rules.
"""

from __future__ import annotations

import ast
import math
import re
from dataclasses import dataclass

from .model import SpecError

FUNCTIONS = ("log", "sqrt", "exp")
MAX_LENGTH = 400
MAX_NODES = 96
MAX_DEPTH = 20
MAX_POWER = 64
_BINARY = {ast.Add: "+", ast.Sub: "-", ast.Mult: "*", ast.Div: "/", ast.Pow: "**"}


@dataclass(frozen=True, slots=True)
class Expression:
    op: str
    args: tuple[Expression, ...] = ()
    atom: str | float = ""

    def show(self):
        if self.op == "num":
            return (
                str(int(self.atom))
                if abs(self.atom) < 1e12 and self.atom.is_integer()
                else str(self.atom)
            )
        if self.op == "var":
            return self.atom
        if self.op in FUNCTIONS:
            return f"{self.op}({self.args[0].show()})"
        if self.op == "neg":
            return f"(-{self.args[0].show()})"
        a, b = self.args
        return f"({a.show()} {self.op} {b.show()})"

    def names(self) -> set[str]:
        if self.op == "var":
            return {self.atom}
        return set().union(*(a.names() for a in self.args))

    def derivative(self, name: str, parameters: dict[str, float] | None = None):
        """Build the symbolic stationarity conditions without evaluating inputs."""
        if self.op == "num" or name not in self.names():
            return ZERO
        if self.op == "var":
            return ONE
        a = self.args[0]
        da = a.derivative(name, parameters)
        if self.op == "neg":
            return form("-", ZERO, da)
        if self.op == "log":
            return form("/", da, a)
        if self.op == "exp":
            return form("*", self, da)
        if self.op == "sqrt":
            return form("/", da, form("*", number(2), self))
        b = self.args[1]
        db = b.derivative(name, parameters)
        if self.op in ("+", "-"):
            return form(self.op, da, db)
        if self.op == "*":
            return form("+", form("*", da, b), form("*", a, db))
        if self.op == "/":
            return form("/", form("-", form("*", da, b), form("*", a, db)), form("*", b, b))
        # Exponents are exogenous and have zero derivative with respect to a control.
        assert self.op == "**" and db == ZERO
        if parameters is not None and b.evaluate(parameters)[0] == 0:
            # x**0 is the constant 1 even at x=0. Avoid evaluating 0 * x**(-1).
            return ZERO
        return form("*", form("*", b, form("**", a, form("-", b, ONE))), da)

    def size(self) -> int:
        return 1 + sum(a.size() for a in self.args)

    def evaluate(self, env: dict, variables: set[str] | frozenset[str] = frozenset()):
        """Forward differentiation at one point, on the original expression tree."""
        op = self.op
        if op == "num":
            return self.atom, {}
        if op == "var":
            return env[self.atom], ({self.atom: 1.0} if self.atom in variables else {})
        x, dx = self.args[0].evaluate(env, variables)
        dy = {}
        v = 0.0
        if op == "neg":
            z, u = -x, -1.0
        elif op == "log":
            z = math.log(x)
            u = 1 / x if dx else 0.0
        elif op == "sqrt":
            z = math.sqrt(x)
            u = 0.5 / z if dx else 0.0
        elif op == "exp":
            z = math.exp(x)
            if not z:
                raise ArithmeticError("Exponential underflow.")
            u = z
        else:
            y, dy = self.args[1].evaluate(env, variables)
            if op == "+":
                z, u, v = x + y, 1.0, 1.0
            elif op == "-":
                z, u, v = x - y, 1.0, -1.0
            elif op == "*":
                z, u, v = x * y, y, x
                if z == 0 and x and y:
                    raise ArithmeticError("Product underflow.")
            elif op == "/":
                z = x / y
                if not z and x:
                    raise ArithmeticError("Ratio underflow.")
                u, v = (1 / y if dx else 0.0), (-z / y if dy else 0.0)
            else:
                if dy or abs(y) > MAX_POWER + 1 or (x < 0 and not float(y).is_integer()):
                    raise ArithmeticError("Outside the supported power domain.")
                z = math.pow(x, y)
                if not z and x:
                    raise ArithmeticError("Power underflow.")
                u = y * math.pow(x, y - 1) if dx and y else 0.0
        gradient = {k: u * dx.get(k, 0.0) + v * dy.get(k, 0.0) for k in dx.keys() | dy.keys()}
        if not math.isfinite(z) or not all(map(math.isfinite, gradient.values())):
            raise ArithmeticError("Nonfinite expression or derivative.")
        return z, gradient


def number(x):
    return Expression("num", atom=float(x))


def variable(name):
    return Expression("var", atom=name)


ZERO = number(0)
ONE = number(1)


def form(op, a, b):
    """Only simplify derived expressions. Check the original domains separately."""
    if op in ("+", "-") and b == ZERO:
        return a
    if op == "+" and a == ZERO:
        return b
    if op in ("*", "/") and a == ZERO or op == "*" and b == ZERO:
        return ZERO
    if op in ("*", "/", "**") and b == ONE:
        return a
    if op == "*" and a == ONE:
        return b
    if op == "**" and b == ZERO:
        return ONE
    if op == "-" and a.op == "num" and b.op == "num":
        return number(a.atom - b.atom)
    return Expression(op, (a, b))


def parse(text, variables: set[str], parameters: dict[str, float], path: str) -> Expression:
    def error(message):
        return SpecError("invalid_expression", path, message)

    if (
        not isinstance(text, str)
        or not 1 <= len(text) <= MAX_LENGTH
        or not re.fullmatch(r"[a-zA-Z_0-9 .()+*/-]+", text)
    ):
        raise error(f"Use at most {MAX_LENGTH} characters of arithmetic, log, sqrt and exp.")
    source = text.strip()
    try:
        root = ast.parse(source, mode="eval").body
    except (ValueError, SyntaxError, RecursionError) as exc:
        raise error("Enter a scalar arithmetic expression.") from exc
    if sum(1 for _ in ast.walk(root)) > MAX_NODES:
        raise error("Expression has too many terms.")

    def visit(node, depth=0):
        if depth > MAX_DEPTH:
            raise error("Expression too deeply nested.")
        if isinstance(node, ast.Name):
            if node.id not in variables and node.id not in parameters:
                raise SpecError(
                    "unknown_symbol", path, f"Unknown variable or parameter {node.id!r}."
                )
            return variable(node.id)
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            literal = ast.get_source_segment(source, node)
            if not re.fullmatch(r"(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?", literal):
                raise error("Use decimal numeric literals.")
            try:
                x = float(node.value)
            except OverflowError as exc:
                raise error("Constant exceeds the permitted range.") from exc
            if not math.isfinite(x) or (
                x == 0 and re.search("[1-9]", literal.lower().split("e")[0])
            ):
                raise error("Constant outside floating-point range.")
            return number(x)
        if isinstance(node, ast.BinOp) and type(node.op) in _BINARY:
            op = _BINARY[type(node.op)]
            a, b = visit(node.left, depth + 1), visit(node.right, depth + 1)
            if op == "**":
                if b.names() & variables:
                    raise error("Use only constants or parameters in the exponent.")
                try:
                    y = b.evaluate(parameters)[0]
                except (ArithmeticError, ValueError) as exc:
                    raise error("Undefined exponent.") from exc
                if abs(y) > MAX_POWER:
                    raise error(f"Exponent must lie in [-{MAX_POWER},{MAX_POWER}].")
            return Expression(op, (a, b))
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
            a = visit(node.operand, depth + 1)
            return a if isinstance(node.op, ast.UAdd) else Expression("neg", (a,))
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id in FUNCTIONS
            and len(node.args) == 1
            and not node.keywords
        ):
            return Expression(node.func.id, (visit(node.args[0], depth + 1),))
        raise error("Only scalar arithmetic, log(x), exp(x) and sqrt(x) are allowed.")

    return visit(root)
