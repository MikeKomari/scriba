"""Safe arithmetic for the agent's `calc` tool. A tiny parser, never `eval`.

Grammar: numbers, `+ - * /`, unary minus and parentheses. Numbers are plain
decimals (`1234567.50`); no thousands separators, exponents or names. Results
are `Decimal`, so money never passes through binary floats.
"""

from __future__ import annotations

import re
from decimal import Decimal, DivisionByZero, InvalidOperation, localcontext

MAX_LENGTH = 200
MAX_DEPTH = 20
_TOKEN = re.compile(r"\s*(?:(\d+(?:\.\d+)?)|(.))")


class CalcError(ValueError):
    """The expression is not allowed or cannot be computed."""


def _tokens(expr: str) -> list[str]:
    out: list[str] = []
    for m in _TOKEN.finditer(expr):
        num, op = m.group(1), m.group(2)
        if num is not None:
            out.append(num)
        elif op is not None:
            if op not in "+-*/()":
                raise CalcError(f"character {op!r} is not allowed")
            out.append(op)
    return out


class _Parser:
    def __init__(self, tokens: list[str]) -> None:
        self.t = tokens
        self.i = 0
        self.depth = 0

    def peek(self) -> str | None:
        return self.t[self.i] if self.i < len(self.t) else None

    def take(self) -> str:
        tok = self.peek()
        if tok is None:
            raise CalcError("expression ends too early")
        self.i += 1
        return tok

    def expr(self) -> Decimal:
        value = self.term()
        while self.peek() in ("+", "-"):
            value = value + self.term() if self.take() == "+" else value - self.term()
        return value

    def term(self) -> Decimal:
        value = self.unary()
        while self.peek() in ("*", "/"):
            if self.take() == "*":
                value *= self.unary()
            else:
                divisor = self.unary()
                if divisor == 0:
                    raise CalcError("division by zero")
                value /= divisor
        return value

    def unary(self) -> Decimal:
        if self.peek() == "-":
            self.take()
            return -self.unary()
        if self.peek() == "+":
            self.take()
            return self.unary()
        return self.atom()

    def atom(self) -> Decimal:
        tok = self.take()
        if tok == "(":
            self.depth += 1
            if self.depth > MAX_DEPTH:
                raise CalcError("too many nested parentheses")
            value = self.expr()
            if self.take() != ")":
                raise CalcError("missing ')'")
            self.depth -= 1
            return value
        if tok[0].isdigit():
            return Decimal(tok)
        raise CalcError(f"unexpected {tok!r}")


def calc(expression: str) -> Decimal:
    """Evaluate `expression`. Raises `CalcError` on anything outside the grammar."""
    if len(expression) > MAX_LENGTH:
        raise CalcError(f"expression longer than {MAX_LENGTH} characters")
    tokens = _tokens(expression)
    if not tokens:
        raise CalcError("empty expression")
    with localcontext() as ctx:
        ctx.prec = 34
        ctx.traps[DivisionByZero] = True
        try:
            parser = _Parser(tokens)
            value = parser.expr()
        except (InvalidOperation, DivisionByZero) as exc:
            raise CalcError("cannot compute") from exc
        if parser.peek() is not None:
            raise CalcError(f"unexpected {parser.peek()!r}")
    return value.normalize() if value != value.to_integral_value() else value.quantize(Decimal(1))
