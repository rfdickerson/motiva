"""Motiva grammar. Tokenize handles line continuations and comments, not evaluation."""
from __future__ import annotations

import ast
from dataclasses import dataclass
import io
import math
import operator
import tokenize as tok

from .dynamics import Spring


class Diagnostic(ValueError):
    """Location in a .motiva source, one-based."""


@dataclass
class Call:
    name: str
    args: list
    kwargs: dict
    line: int


def number(v):
    if type(v) not in (int, float) or not math.isfinite(v) or abs(v) > 1e12:
        raise ValueError("expected a finite number of magnitude <= 1e12")
    return float(v)


OPS = {"+": operator.add, "-": operator.sub, "*": operator.mul, "/": operator.truediv}
FUNCTIONS = {"sin": math.sin, "cos": math.cos, "radians": math.radians, "sqrt": math.sqrt}
LITERALS = {"x": (1, 0, 0), "y": (0, 1, 0), "z": (0, 0, 1), "pi": math.pi,
            "True": True, "False": False, "true": True, "false": False}


class Parser:
    def __init__(self, source: str, anchor):
        if len(source) > 128_000:
            raise ValueError("motion source exceeds 128000 characters")
        self.constants = LITERALS.copy()
        self.anchor = anchor
        self.index = 0
        try:
            self.tokens = [t for t in tok.generate_tokens(io.StringIO(source).readline)
                           if t.type not in (tok.NL, tok.COMMENT, tok.INDENT, tok.DEDENT)]
        except (tok.TokenError, IndentationError, SyntaxError) as e:
            raise Diagnostic(f"motion syntax: {e}") from None

    @property
    def token(self):
        return self.tokens[self.index]

    def error(self, message):
        line, column = self.token.start
        raise Diagnostic(f"line {line}:{column + 1}: {message}")

    def pop(self):
        t = self.token
        if t.type == tok.ENDMARKER:
            self.error("unexpected end of motion")
        self.index += 1
        return t.string

    def accept(self, symbol):
        if self.token.string == symbol:
            self.pop()
            return True
        return False

    def expect(self, symbol):
        if not self.accept(symbol):
            self.error(f"expected {symbol!r}, got {self.token.string!r}")

    def name(self):
        if self.token.type != tok.NAME or not self.token.string.isidentifier():
            self.error("expected an identifier")
        return self.pop()

    def call(self, name, line, depth=0):
        self.expect("(")
        args, kwargs = [], {}
        while not self.accept(")"):
            if self.token.type == tok.NAME and self.tokens[self.index + 1].string == "=":
                key = self.name()
                self.expect("=")
                if key in kwargs:
                    self.error(f"duplicate {key!r}")
                kwargs[key] = self.expr(depth + 1)
            elif kwargs:
                self.error("positional arguments must precede keyword arguments")
            else:
                args.append(self.expr(depth + 1))
            if not self.accept(","):
                self.expect(")")
                break
        return Call(name, args, kwargs, line)

    def expr(self, depth=0, precedence=0):
        if depth > 32:
            self.error("expression nesting exceeds 32")
        t = self.token
        if t.string in ("-", "+"):
            sign = -1 if self.pop() == "-" else 1
            v = sign * number(self.expr(depth + 1, 3))
        elif t.type == tok.NUMBER:
            v = number(float(self.pop()))
        elif t.type == tok.STRING and t.string.startswith(("'", '"')):
            v = ast.literal_eval(self.pop())  # a single string token
            v.encode("utf8")
        elif t.type == tok.NAME:
            name = self.name()
            if self.token.string == "(":
                c = self.call(name, t.start[0], depth)
                if name == "anchor":
                    v = self.anchor(*c.args, **c.kwargs)
                elif name == "event":
                    from .composition import event
                    v = event(self.program, *c.args, **c.kwargs)
                elif name == "spring":
                    v = Spring(*c.args, **c.kwargs)
                elif name in FUNCTIONS and len(c.args) == 1 and not c.kwargs:
                    v = FUNCTIONS[name](number(c.args[0]))
                else:
                    self.error(f"unknown expression or invalid arguments to {name}()")
            elif name in self.constants:
                v = self.constants[name]
            else:
                self.error(f"undefined name {name!r}, quote part selectors")
        elif t.string in ("(", "["):
            end = ")" if self.pop() == "(" else "]"
            items = []
            while not self.accept(end):
                items.append(self.expr(depth + 1))
                if not self.accept(","):
                    self.expect(end)
                    break
            v = items if end == "]" else items[0] if len(items) == 1 else tuple(items)
        else:
            self.error("expected a value")
        while self.token.string in OPS:
            level = 2 if self.token.string in ("*", "/") else 1
            if level <= precedence:
                break
            op = OPS[self.pop()]
            v = number(op(number(v), number(self.expr(depth + 1, level))))
        return v

    def parse(self, program):
        self.program = program
        while self.token.type != tok.ENDMARKER:
            line = self.token.start[0]
            try:
                name = self.name()
                if self.accept("="):
                    if name in ("joint", "units", "clip", "mark", "pose", "play", "sequence", "use"):
                        self.error(f"reserved name {name!r}")
                    if name in self.constants:
                        self.error(f"name {name!r} already defined")
                    if self.accept("joint"):
                        call = self.call("joint", line)
                        program.joint(name, *call.args, **call.kwargs)
                        self.constants[name] = name
                    else:
                        self.constants[name] = self.expr()
                elif name in ("units", "clip", "mark", "pose", "play", "sequence", "use"):
                    c = self.call(name, line)
                    program.statement(c)
                elif self.token.string == "|":
                    while self.accept("|"):
                        op = self.name()
                        program.motion(name, self.call(op, line))
                else:
                    self.error(f"unknown statement {name!r}, expected assignment, pipe or units/clip/mark")
                if self.token.type != tok.NEWLINE:
                    self.error("use one statement per line")
                self.pop()
            except Diagnostic:
                raise
            except (ValueError, ArithmeticError, TypeError, SyntaxError) as e:
                raise Diagnostic(f"line {line}: {e}") from None
