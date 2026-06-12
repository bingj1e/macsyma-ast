"""AST node and pattern data structures."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional


class ParseError(ValueError):
    pass


@dataclass(frozen=True)
class Token:
    kind: str
    value: str


class ASTNode:
    pass


@dataclass(frozen=True)
class NumberNode(ASTNode):
    value: str


@dataclass(frozen=True)
class SymbolNode(ASTNode):
    name: str


@dataclass(frozen=True)
class UnaryNode(ASTNode):
    op: str
    operand: ASTNode


@dataclass(frozen=True)
class BinOpNode(ASTNode):
    op: str
    left: ASTNode
    right: ASTNode


@dataclass(frozen=True)
class CallNode(ASTNode):
    func: str
    arg: ASTNode


@dataclass(frozen=True)
class RawTextNode(ASTNode):
    text: str


@dataclass(frozen=True)
class PatternVar:
    name: str
    kind: str = "any"
    func: Optional[str] = None


__all__ = [
    "ParseError",
    "Token",
    "ASTNode",
    "PatternVar",
    "RawTextNode",
    "NumberNode",
    "SymbolNode",
    "UnaryNode",
    "BinOpNode",
    "CallNode",
]
