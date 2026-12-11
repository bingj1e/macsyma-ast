"""Parsing and surface normalization."""

from __future__ import annotations

import re
from typing import List, Optional, Sequence

from .ast_nodes import (
    ASTNode,
    BinOpNode,
    CallNode,
    NumberNode,
    ParseError,
    SymbolNode,
    Token,
    UnaryNode,
)


NUM_UNSIGNED_RE = re.compile(r"(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?")


def _format_number(token: str) -> str:
    from .core import format_number

    return format_number(token)


def _simplify_ast(node: ASTNode) -> ASTNode:
    from .core import simplify_ast

    return simplify_ast(node)


class _Parser:
    def __init__(self, tokens: Sequence[Token]) -> None:
        self.tokens = list(tokens)
        self.pos = 0

    def _peek(self) -> Token:
        return self.tokens[self.pos]

    def _pop(self, expected: Optional[str] = None) -> Token:
        tok = self._peek()
        if expected is not None and tok.kind != expected:
            raise ParseError(f"expected {expected}, got {tok.kind}")
        self.pos += 1
        return tok

    @staticmethod
    def _starts_primary(tok: Token) -> bool:
        return tok.kind in {"NUMBER", "NAME", "LPAREN"}

    def parse(self) -> ASTNode:
        node = self._parse_sum()
        if self._peek().kind != "EOF":
            raise ParseError(f"unexpected token: {self._peek().value}")
        return node

    def _parse_sum(self) -> ASTNode:
        node = self._parse_product()
        while self._peek().kind in {"PLUS", "MINUS"}:
            op = "+" if self._pop().kind == "PLUS" else "-"
            node = BinOpNode(op, node, self._parse_product())
        return node

    def _parse_product(self) -> ASTNode:
        node = self._parse_unary()
        while True:
            tok = self._peek()
            if tok.kind == "STAR":
                self._pop("STAR")
                node = BinOpNode("*", node, self._parse_unary())
                continue
            if tok.kind == "SLASH":
                self._pop("SLASH")
                node = BinOpNode("/", node, self._parse_unary())
                continue
            if self._starts_primary(tok):
                node = BinOpNode("*", node, self._parse_unary())
                continue
            break
        return node

    def _parse_unary(self) -> ASTNode:
        tok = self._peek()
        if tok.kind == "PLUS":
            self._pop("PLUS")
            return UnaryNode("+", self._parse_unary())
        if tok.kind == "MINUS":
            self._pop("MINUS")
            return UnaryNode("-", self._parse_unary())
        return self._parse_power()

    def _parse_power(self) -> ASTNode:
        node = self._parse_atom()
        if self._peek().kind == "CARET":
            self._pop("CARET")
            node = BinOpNode("^", node, self._parse_unary())
        return node

    def _parse_atom(self) -> ASTNode:
        tok = self._peek()
        if tok.kind == "NUMBER":
            return NumberNode(_format_number(self._pop("NUMBER").value))
        if tok.kind == "NAME":
            name = self._pop("NAME").value
            if self._peek().kind == "LPAREN":
                self._pop("LPAREN")
                arg = self._parse_sum()
                self._pop("RPAREN")
                return CallNode(name, arg)
            return SymbolNode(name)
        if tok.kind == "LPAREN":
            self._pop("LPAREN")
            node = self._parse_sum()
            self._pop("RPAREN")
            return node
        raise ParseError(f"unexpected token: {tok.value}")


def tokenize(expr: str) -> List[Token]:
    tokens: List[Token] = []
    i = 0
    while i < len(expr):
        ch = expr[i]
        if ch.isspace():
            i += 1
            continue
        if ch.isdigit() or ch == ".":
            m = NUM_UNSIGNED_RE.match(expr, i)
            if not m:
                raise ParseError(f"invalid number at: {expr[i:]}")
            tokens.append(Token("NUMBER", m.group(0)))
            i = m.end()
            continue
        if ch.isalpha() or ch == "_":
            j = i + 1
            while j < len(expr) and (expr[j].isalnum() or expr[j] == "_"):
                j += 1
            tokens.append(Token("NAME", expr[i:j]))
            i = j
            continue

        if ch == "+":
            tokens.append(Token("PLUS", ch))
        elif ch == "-":
            tokens.append(Token("MINUS", ch))
        elif ch == "*":
            tokens.append(Token("STAR", ch))
        elif ch == "/":
            tokens.append(Token("SLASH", ch))
        elif ch == "^":
            tokens.append(Token("CARET", ch))
        elif ch == "(":
            tokens.append(Token("LPAREN", ch))
        elif ch == ")":
            tokens.append(Token("RPAREN", ch))
        else:
            raise ParseError(f"unexpected character: {ch}")
        i += 1
    tokens.append(Token("EOF", ""))
    return tokens


def parse_raw_ast(expr: str) -> Optional[ASTNode]:
    """Preserve restrictions that algebraic cancellation could erase."""
    if not expr or "|" in expr:
        return None
    try:
        return _Parser(tokenize(expr)).parse()
    except ParseError:
        return None


def parse_ast(expr: str) -> Optional[ASTNode]:
    tree = parse_raw_ast(expr)
    return _simplify_ast(tree) if tree is not None else None


def ast_to_string(node: ASTNode) -> str:
    from .core import ast_to_string as impl

    return impl(node)


def N(s: str) -> str:
    from .core import N as impl

    return impl(s)


__all__ = ["ParseError", "Token", "tokenize", "parse_ast", "ast_to_string", "N"]
