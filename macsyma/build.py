"""AST result constructors shared by integration rules.

Rules built on this module produce real AST nodes instead of legacy
raw-text outputs; rendering happens only at the output boundary.
"""

from __future__ import annotations

from fractions import Fraction
from typing import List, Sequence, Tuple

from .ast_nodes import ASTNode, BinOpNode, CallNode, NumberNode, SymbolNode, UnaryNode
from .normalize import (
    _as_exact_fraction,
    _collect_add_terms,
    _fraction_to_ast,
    _split_coeff_and_base_exact,
    simplify_ast,
)


def fraction_to_ast(value: Fraction) -> ASTNode:
    return _fraction_to_ast(value)


def ln_abs(arg: ASTNode) -> ASTNode:
    return CallNode("ln", CallNode("abs", arg))


def mul_coeff(coeff: Fraction, expr: ASTNode) -> ASTNode:
    if coeff == 0:
        return NumberNode("0")
    if coeff == 1:
        return expr
    if coeff == -1:
        return UnaryNode("-", expr)
    return BinOpNode("*", _fraction_to_ast(coeff), expr)


def mul_node(left: ASTNode, right: ASTNode) -> ASTNode:
    exact_left = _as_exact_fraction(left)
    if exact_left == 0:
        return NumberNode("0")
    if exact_left == 1:
        return right
    if exact_left == -1:
        return UnaryNode("-", right)
    return BinOpNode("*", left, right)


def scale_merged(coeff: Fraction, expr: ASTNode) -> ASTNode:
    """coeff * expr, merging expr's own exact leading coefficient when possible."""
    split = _split_coeff_and_base_exact(expr)
    if split is not None:
        inner_coeff, base = split
        return mul_coeff(coeff * inner_coeff, base)
    return mul_coeff(coeff, expr)


def affine_ast(base: ASTNode, a: Fraction, b: Fraction) -> ASTNode:
    """a*base + b with conventional sign/identity handling."""
    if a == 0:
        return _fraction_to_ast(b)

    term: ASTNode = base
    if a == -1:
        term = UnaryNode("-", base)
    elif a != 1:
        term = BinOpNode("*", _fraction_to_ast(a), base)

    if b == 0:
        return term
    if b > 0:
        return BinOpNode("+", term, _fraction_to_ast(b))
    return BinOpNode("-", term, _fraction_to_ast(-b))


def linear_ast(a: Fraction, b: Fraction) -> ASTNode:
    return affine_ast(SymbolNode("x"), a, b)


def append_term(terms: List[ASTNode], term: ASTNode) -> None:
    if isinstance(term, NumberNode) and term.value == "0":
        return
    terms.append(term)


def append_expr_terms(terms: List[ASTNode], expr: ASTNode) -> None:
    parts: List[Tuple[int, ASTNode]] = []
    _collect_add_terms(simplify_ast(expr), parts, 1)
    if len(parts) <= 1:
        append_term(terms, expr)
        return

    for sign, term in parts:
        append_term(terms, term if sign > 0 else UnaryNode("-", term))


def sum_terms(terms: Sequence[ASTNode]) -> ASTNode:
    if not terms:
        return NumberNode("0")

    out = terms[0]
    for term in terms[1:]:
        if isinstance(term, UnaryNode) and term.op == "-":
            out = BinOpNode("-", out, term.operand)
        elif isinstance(term, NumberNode) and term.value.startswith("-"):
            out = BinOpNode("-", out, NumberNode(term.value[1:]))
        else:
            out = BinOpNode("+", out, term)
    return out


__all__ = [
    "fraction_to_ast",
    "ln_abs",
    "mul_coeff",
    "mul_node",
    "scale_merged",
    "affine_ast",
    "linear_ast",
    "append_term",
    "append_expr_terms",
    "sum_terms",
]
