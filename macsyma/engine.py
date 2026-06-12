"""Integration engine and rule dispatch."""

from __future__ import annotations

from typing import List, Optional, Sequence, Tuple

from . import core
from . import rules_atomic


_LAST_ENGINE_PATH = "unparsed"
_LAST_UNRESOLVED_TERMS: List[str] = []


def last_engine_path() -> str:
    return _LAST_ENGINE_PATH


def _set_last_engine_path(path: str) -> None:
    global _LAST_ENGINE_PATH
    _LAST_ENGINE_PATH = path


def last_integration_complete() -> bool:
    """Whether the most recent I/I_norm/I_or_none call integrated every term."""
    return not _LAST_UNRESOLVED_TERMS


def last_unresolved_terms() -> Tuple[str, ...]:
    return tuple(_LAST_UNRESOLVED_TERMS)


def apply_ast_rules_once(node: core.ASTNode, rules: Sequence[core.RuleAstNode]):
    expr = core.simplify_ast(node)
    for rule in rules:
        out = rule(expr)
        if out is not None:
            return out
    return None


def _candidate_ast_rules(node: core.ASTNode) -> Sequence[core.RuleAstNode]:
    expr = core.simplify_ast(node)
    if isinstance(expr, core.BinOpNode) and expr.op == "/":
        return (
            rules_atomic.r_derivative_factor_ast,
            rules_atomic.r_radical_template_ast,
            rules_atomic.r_rational_partial_fraction_ast,
            rules_atomic.r_one_over_x_ast,
            rules_atomic.r_one_over_linear_ast,
            rules_atomic.r_c_times_f_ast,
        )
    if isinstance(expr, core.BinOpNode) and expr.op == "^":
        return (
            rules_atomic.r_trig_power_ast,
            rules_atomic.r_linear_pow_ast,
            rules_atomic.r_pow_ast,
            rules_atomic.r_c_times_f_ast,
        )
    if isinstance(expr, core.BinOpNode) and expr.op == "*":
        return (
            rules_atomic.r_derivative_factor_ast,
            rules_atomic.r_exp_trig_product_ast,
            rules_atomic.r_trig_product_ast,
            rules_atomic.r_parts_x_pow_call_ast,
            rules_atomic.r_c_times_f_ast,
        )
    if isinstance(expr, core.CallNode):
        if expr.func == "exp":
            return (rules_atomic.r_exp_linear_ast, rules_atomic.r_c_times_f_ast)
        if expr.func == "sin":
            return (rules_atomic.r_sin_linear_ast, rules_atomic.r_c_times_f_ast)
        if expr.func == "cos":
            return (rules_atomic.r_cos_linear_ast, rules_atomic.r_c_times_f_ast)
        if expr.func == "tan":
            return (rules_atomic.r_tan_linear_ast, rules_atomic.r_c_times_f_ast)
        if expr.func == "cot":
            return (rules_atomic.r_cot_linear_ast, rules_atomic.r_c_times_f_ast)
    if isinstance(expr, core.NumberNode):
        return (rules_atomic.r_const_ast,)
    return rules_atomic.AST_RULES_PRIMARY


def split_add_terms_ast(node: core.ASTNode) -> List[Tuple[int, core.ASTNode]]:
    expr = core.simplify_ast(node)
    parts: List[Tuple[int, core.ASTNode]] = []
    core._collect_add_terms(expr, parts, 1)
    if not parts:
        return [(1, expr)]
    return [(sign, core.simplify_ast(term)) for sign, term in parts]


def integrate_term_ast(node: core.ASTNode):
    return apply_ast_rules_once(node, _candidate_ast_rules(node))


def integrate_expr_ast(node: core.ASTNode, mode: core.OutputMode = "compat") -> str:
    _LAST_UNRESOLVED_TERMS.clear()
    parts = split_add_terms_ast(node)
    integrated_terms: List[Tuple[int, core.ASTNode]] = []
    for sign, term in parts:
        out = integrate_term_ast(term)
        if out is None:
            term_str = core.ast_to_string(core.simplify_ast(term))
            _LAST_UNRESOLVED_TERMS.append(term_str)
            out = core.simplify_ast(term)
        integrated_terms.append((sign, out))
    return core.format_signed_terms_mode(integrated_terms, mode)


def integrate_term(expr: str, mode: core.OutputMode = "compat") -> str:
    s = core.strip_outer_parens(expr)
    tree = core.parse_ast(s)
    if tree is None:
        _LAST_UNRESOLVED_TERMS.clear()
        _LAST_UNRESOLVED_TERMS.append(s)
        return s

    out = integrate_term_ast(tree)
    if out is not None:
        return core.ast_to_string_mode(out, mode)
    _LAST_UNRESOLVED_TERMS.clear()
    _LAST_UNRESOLVED_TERMS.append(core.ast_to_string(core.simplify_ast(tree)))
    return core.ast_to_string_mode(core.simplify_ast(tree), mode)


def integrate_expr(expr: str, mode: core.OutputMode = "compat") -> str:
    s = core.strip_outer_parens(expr)
    tree = core.parse_ast(s)
    if tree is None:
        _LAST_UNRESOLVED_TERMS.clear()
        _LAST_UNRESOLVED_TERMS.append(s)
        return s
    return integrate_expr_ast(tree, mode)


def _integrate_with_mode(expr: str, mode: core.OutputMode) -> str:
    normalized = core.N(expr)
    tree = core.parse_ast(normalized)
    if tree is None:
        _set_last_engine_path("unparsed")
        _LAST_UNRESOLVED_TERMS.clear()
        _LAST_UNRESOLVED_TERMS.append(normalized)
        return normalized

    _set_last_engine_path("ast")
    return integrate_expr_ast(tree, mode)


def I(expr: str) -> str:
    return _integrate_with_mode(expr, "compat")


def I_norm(expr: str) -> str:
    return _integrate_with_mode(expr, "norm")


def I_or_none(expr: str) -> Optional[str]:
    """Like I(), but returns None when any term could not be integrated."""
    out = _integrate_with_mode(expr, "compat")
    if not last_integration_complete():
        return None
    return out


__all__ = [
    "I",
    "I_norm",
    "I_or_none",
    "last_integration_complete",
    "last_unresolved_terms",
    "apply_ast_rules_once",
    "integrate_term",
    "integrate_expr",
    "integrate_term_ast",
    "integrate_expr_ast",
    "split_add_terms_ast",
    "last_engine_path",
]
