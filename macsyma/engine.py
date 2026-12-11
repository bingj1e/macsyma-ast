"""Integration engine and rule dispatch."""

from __future__ import annotations

from typing import List, Optional, Sequence, Tuple

from . import core
from . import rules_atomic
from .domain import (
    ConditionalAntiderivative,
    IntegrationExplanation,
    RealDomain,
    analyze_real_domain,
    conditional_branches_for,
    real_domain_for,
)
from .parser import parse_raw_ast
from .strategy import (
    BUDGET_EXHAUSTED,
    DIRECT,
    NO_RULE,
    STRATEGY,
    IntegrationAttempt,
    StrategyBudget,
    run_strategies,
)


_LAST_ENGINE_PATH = "unparsed"
_LAST_UNRESOLVED_TERMS: List[str] = []
_LAST_INTEGRATION_STATUS = "unparsed"
_LAST_STRATEGY_TRACE: List[str] = []
_LAST_REAL_DOMAIN = RealDomain.unknown("no integration has been run")
_LAST_CONDITIONAL_BRANCHES: List[ConditionalAntiderivative] = []


def last_engine_path() -> str:
    return _LAST_ENGINE_PATH


def _set_last_engine_path(path: str) -> None:
    global _LAST_ENGINE_PATH
    _LAST_ENGINE_PATH = path


def last_integration_status() -> str:
    """Outcome of the most recent public integration call.

    Values are ``complete_direct``, ``complete_strategy``,
    ``incomplete_no_rule``, ``incomplete_budget_exhausted``, and ``unparsed``.
    """
    return _LAST_INTEGRATION_STATUS


def last_strategy_trace() -> Tuple[str, ...]:
    """Names of the strategies used (or exhausted) by the latest call."""
    return tuple(_LAST_STRATEGY_TRACE)


def last_real_domain() -> RealDomain:
    """Proven real-domain requirements for the latest public integration call."""
    return _LAST_REAL_DOMAIN


def last_conditional_branches() -> Tuple[ConditionalAntiderivative, ...]:
    """Branch-specific real antiderivatives proved for the latest call."""
    return tuple(_LAST_CONDITIONAL_BRANCHES)


def _set_last_integration_status(status: str) -> None:
    global _LAST_INTEGRATION_STATUS
    _LAST_INTEGRATION_STATUS = status


def _set_real_domain(domain: RealDomain, branches: Sequence[ConditionalAntiderivative]) -> None:
    global _LAST_REAL_DOMAIN
    _LAST_REAL_DOMAIN = domain
    _LAST_CONDITIONAL_BRANCHES.clear()
    _LAST_CONDITIONAL_BRANCHES.extend(branches)


def _set_unknown_real_domain(note: str) -> None:
    _set_real_domain(RealDomain.unknown(note), ())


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
        if expr.func == "ln":
            return (rules_atomic.r_ln_quadratic_ast, rules_atomic.r_c_times_f_ast)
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


def integrate_term_direct_ast(node: core.ASTNode):
    return apply_ast_rules_once(node, _candidate_ast_rules(node))


def attempt_integrate_term_ast(node: core.ASTNode, budget: Optional[StrategyBudget] = None) -> IntegrationAttempt:
    """Try direct rules first, then bounded v5 strategies for one AST term."""
    direct = integrate_term_direct_ast(node)
    if direct is not None:
        return IntegrationAttempt(result=direct, status=DIRECT)

    active_budget = budget if budget is not None else StrategyBudget()
    strategy = run_strategies(node, active_budget, attempt_integrate_term_ast)
    if strategy is not None:
        return strategy
    if active_budget.exhausted:
        return IntegrationAttempt(result=None, status=BUDGET_EXHAUSTED, trace=("strategy_budget_exhausted",))
    return IntegrationAttempt(result=None, status=NO_RULE)


def integrate_term_ast(node: core.ASTNode):
    """Compatibility wrapper returning only a solved AST, if one exists."""
    return attempt_integrate_term_ast(node).result


def integrate_expr_ast(node: core.ASTNode, mode: core.OutputMode = "compat") -> str:
    _LAST_UNRESOLVED_TERMS.clear()
    _LAST_STRATEGY_TRACE.clear()
    # Restrictions belong to the source, branch primitives to integrated terms.
    real_domain = real_domain_for(node)
    parts = split_add_terms_ast(node)
    integrated_terms: List[Tuple[int, core.ASTNode]] = []
    statuses: List[str] = []
    branches: List[ConditionalAntiderivative] = []
    budget = StrategyBudget()
    for sign, term in parts:
        term_branches = conditional_branches_for(term)
        if sign < 0:
            term_branches = tuple(
                ConditionalAntiderivative(
                    term=core.simplify_ast(core.UnaryNode("-", branch.term)),
                    conditions=branch.conditions,
                    antiderivative=core.simplify_ast(core.UnaryNode("-", branch.antiderivative)),
                )
                for branch in term_branches
            )
        branches.extend(term_branches)
        attempt = attempt_integrate_term_ast(term, budget)
        statuses.append(attempt.status)
        _LAST_STRATEGY_TRACE.extend(attempt.trace)
        out = attempt.result
        if out is None:
            term_str = core.ast_to_string(core.simplify_ast(term))
            _LAST_UNRESOLVED_TERMS.append(term_str)
            out = core.simplify_ast(term)
        integrated_terms.append((sign, out))

    if BUDGET_EXHAUSTED in statuses:
        _set_last_integration_status("incomplete_budget_exhausted")
    elif NO_RULE in statuses:
        _set_last_integration_status("incomplete_no_rule")
    elif STRATEGY in statuses:
        _set_last_integration_status("complete_strategy")
    else:
        _set_last_integration_status("complete_direct")
    _set_real_domain(real_domain, branches)
    return core.format_signed_terms_mode(integrated_terms, mode)


def integrate_term(expr: str, mode: core.OutputMode = "compat") -> str:
    s = core.strip_outer_parens(expr)
    tree = parse_raw_ast(s)
    if tree is None:
        _LAST_UNRESOLVED_TERMS.clear()
        _LAST_STRATEGY_TRACE.clear()
        _LAST_UNRESOLVED_TERMS.append(s)
        _set_last_integration_status("unparsed")
        _set_unknown_real_domain("input could not be parsed")
        return s

    _LAST_UNRESOLVED_TERMS.clear()
    _LAST_STRATEGY_TRACE.clear()
    attempt = attempt_integrate_term_ast(tree)
    real_domain, branches = analyze_real_domain(tree)
    _set_real_domain(real_domain, branches)
    _LAST_STRATEGY_TRACE.extend(attempt.trace)
    out = attempt.result
    if out is not None:
        _set_last_integration_status("complete_strategy" if attempt.status == STRATEGY else "complete_direct")
        return core.ast_to_string_mode(out, mode)
    _LAST_UNRESOLVED_TERMS.append(core.ast_to_string(core.simplify_ast(tree)))
    _set_last_integration_status(
        "incomplete_budget_exhausted" if attempt.status == BUDGET_EXHAUSTED else "incomplete_no_rule"
    )
    return core.ast_to_string_mode(core.simplify_ast(tree), mode)


def integrate_expr(expr: str, mode: core.OutputMode = "compat") -> str:
    s = core.strip_outer_parens(expr)
    tree = parse_raw_ast(s)
    if tree is None:
        _LAST_UNRESOLVED_TERMS.clear()
        _LAST_STRATEGY_TRACE.clear()
        _LAST_UNRESOLVED_TERMS.append(s)
        _set_last_integration_status("unparsed")
        _set_unknown_real_domain("input could not be parsed")
        return s
    return integrate_expr_ast(tree, mode)


def _integrate_with_mode(expr: str, mode: core.OutputMode) -> str:
    normalized = core._prepare_input(expr)
    tree = parse_raw_ast(normalized)
    if tree is None:
        _set_last_engine_path("unparsed")
        _LAST_UNRESOLVED_TERMS.clear()
        _LAST_STRATEGY_TRACE.clear()
        _LAST_UNRESOLVED_TERMS.append(normalized)
        _set_last_integration_status("unparsed")
        _set_unknown_real_domain("input could not be parsed")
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


def explain_integration(expr: str) -> IntegrationExplanation:
    """Integrate in compatibility mode and return structured evidence."""
    output = I(expr)
    return IntegrationExplanation(
        input_expression=expr,
        output_expression=output,
        complete=last_integration_complete(),
        status=last_integration_status(),
        real_domain=last_real_domain(),
        conditional_branches=last_conditional_branches(),
        strategy_trace=last_strategy_trace(),
        unresolved_terms=last_unresolved_terms(),
    )


__all__ = [
    "I",
    "I_norm",
    "I_or_none",
    "last_integration_complete",
    "last_unresolved_terms",
    "last_integration_status",
    "last_strategy_trace",
    "last_real_domain",
    "last_conditional_branches",
    "explain_integration",
    "apply_ast_rules_once",
    "integrate_term",
    "integrate_expr",
    "integrate_term_direct_ast",
    "attempt_integrate_term_ast",
    "integrate_term_ast",
    "integrate_expr_ast",
    "split_add_terms_ast",
    "last_engine_path",
]
