"""Bounded AST strategies used after direct integration rules.

The direct rule table remains the first and preferred integration path.  This
module hosts small, mechanically-checkable strategies for shapes that do not
belong in that table.  Every strategy spends from the same deterministic
budget, constructs AST nodes, and may decline a candidate without changing the
input expression.
"""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from math import comb
import re
from typing import Callable, Optional, Sequence, Tuple

from . import build, core
from .ast_nodes import ASTNode, BinOpNode, CallNode, NumberNode, UnaryNode
from .normalize import ast_equiv


DIRECT = "direct"
STRATEGY = "strategy"
NO_RULE = "no_rule"
BUDGET_EXHAUSTED = "budget_exhausted"


@dataclass(frozen=True)
class IntegrationAttempt:
    """Structured result for one AST integration attempt.

    This is the v5 equivalent of an ``Integral`` intermediate node: callers
    retain both partial AST progress and the reason a remaining term was not
    integrated, without encoding either fact in a rendered string.
    """

    result: Optional[ASTNode]
    status: str
    strategy: Optional[str] = None
    trace: Tuple[str, ...] = ()


@dataclass
class StrategyBudget:
    """Deterministic guardrails for strategy search and expansion."""

    max_depth: int = 4
    max_candidates: int = 24
    max_expansion_terms: int = 16
    depth: int = 0
    candidates_used: int = 0
    expansion_terms_used: int = 0
    exhausted: bool = False

    def __post_init__(self) -> None:
        if self.max_depth < 0 or self.max_candidates < 0 or self.max_expansion_terms < 0:
            raise ValueError("strategy budgets must be non-negative")

    def claim_candidate(self) -> bool:
        if self.candidates_used >= self.max_candidates:
            self.exhausted = True
            return False
        self.candidates_used += 1
        return True

    def claim_expansion(self, term_count: int) -> bool:
        if self.expansion_terms_used + term_count > self.max_expansion_terms:
            self.exhausted = True
            return False
        self.expansion_terms_used += term_count
        return True

    def descend(self) -> bool:
        """Reserve one recursive level for a future rewrite-and-recurse strategy."""
        if self.depth >= self.max_depth:
            self.exhausted = True
            return False
        self.depth += 1
        return True


def _attempt(result: ASTNode, strategy: str, trace: Optional[Tuple[str, ...]] = None) -> IntegrationAttempt:
    return IntegrationAttempt(
        result=core.simplify_ast(result),
        status=STRATEGY,
        strategy=strategy,
        trace=(strategy,) if trace is None else trace,
    )


def _budget_attempt(strategy: str) -> IntegrationAttempt:
    return IntegrationAttempt(
        result=None,
        status=BUDGET_EXHAUSTED,
        strategy=strategy,
        trace=(f"{strategy}:budget_exhausted",),
    )


def _scale_ratio(ratio, node: ASTNode) -> Optional[ASTNode]:
    if ratio is None:
        return None
    if isinstance(ratio, Fraction):
        return build.scale_merged(ratio, node)
    return core.simplify_ast(build.mul_node(core._make_number(float(ratio)), node))


def _power(base: ASTNode, exponent: int) -> ASTNode:
    if exponent == 0:
        return NumberNode("1")
    if exponent == 1:
        return base
    return BinOpNode("^", base, NumberNode(str(exponent)))


def _primitive_for_factor(node: ASTNode) -> Optional[Tuple[ASTNode, ASTNode]]:
    """Return ``(u, integral_of_outer_function(u))`` for safe primitive shapes."""
    n = core.simplify_ast(node)

    if isinstance(n, CallNode):
        u = n.arg
        if n.func == "exp":
            return u, CallNode("exp", u)
        if n.func == "sin":
            return u, UnaryNode("-", CallNode("cos", u))
        if n.func == "cos":
            return u, CallNode("sin", u)
        if n.func == "tan":
            return u, UnaryNode("-", build.ln_abs(CallNode("cos", u)))
        if n.func == "cot":
            return u, build.ln_abs(CallNode("sin", u))
        if n.func == "ln":
            return u, BinOpNode("-", BinOpNode("*", u, CallNode("ln", u)), u)
        if n.func == "sqrt":
            return u, build.mul_coeff(Fraction(2, 3), BinOpNode("*", u, CallNode("sqrt", u)))
        if n.func == "atan":
            denominator = BinOpNode("+", NumberNode("1"), _power(u, 2))
            return u, BinOpNode(
                "-",
                BinOpNode("*", u, CallNode("atan", u)),
                build.mul_coeff(Fraction(1, 2), build.ln_abs(denominator)),
            )
        if n.func == "asin":
            radicand = BinOpNode("-", NumberNode("1"), _power(u, 2))
            return u, BinOpNode("+", BinOpNode("*", u, CallNode("asin", u)), CallNode("sqrt", radicand))
        if n.func == "asinh":
            radicand = BinOpNode("+", NumberNode("1"), _power(u, 2))
            return u, BinOpNode("-", BinOpNode("*", u, CallNode("asinh", u)), CallNode("sqrt", radicand))

    if (
        isinstance(n, BinOpNode)
        and n.op == "^"
        and isinstance(n.right, NumberNode)
        and re.fullmatch(r"-?\d+", n.right.value)
    ):
        exponent = int(n.right.value)
        if exponent == -1:
            return n.left, build.ln_abs(n.left)
        return n.left, build.mul_coeff(Fraction(1, exponent + 1), _power(n.left, exponent + 1))

    return None


def general_u_substitution(
    node: ASTNode,
    budget: StrategyBudget,
    _integrate_candidate: "CandidateIntegrator",
) -> Optional[IntegrationAttempt]:
    """Integrate ``c * f(u) * u'`` after exact derivative-factor verification.

    Candidate ``u`` values are taken from function arguments and power bases.
    The strategy accepts a candidate only when the complete remaining product is
    an exact (or conservatively snapped decimal) constant multiple of ``u'``.
    """
    factors = core.flatten_mul(core.simplify_ast(node))
    for index, factor in enumerate(factors):
        primitive = _primitive_for_factor(factor)
        if primitive is None:
            continue
        if not budget.claim_candidate():
            return _budget_attempt("general_u_substitution")

        u, antiderivative = primitive
        du = core.derive_ast(u)
        if du is None:
            continue
        remaining = core.build_mul([*factors[:index], *factors[index + 1 :]]) if len(factors) > 1 else NumberNode("1")
        ratio = core.coefficient_ratio(remaining, du)
        out = _scale_ratio(ratio, antiderivative)
        if out is not None:
            return _attempt(out, "general_u_substitution")
    return None


def _trig_factor(node: ASTNode) -> Optional[Tuple[str, ASTNode, int]]:
    n = core.simplify_ast(node)
    if isinstance(n, CallNode) and n.func in {"sin", "cos"}:
        return n.func, n.arg, 1
    if (
        isinstance(n, BinOpNode)
        and n.op == "^"
        and isinstance(n.left, CallNode)
        and n.left.func in {"sin", "cos"}
        and isinstance(n.right, NumberNode)
        and re.fullmatch(r"[1-9]\d*", n.right.value)
    ):
        return n.left.func, n.left.arg, int(n.right.value)
    return None


def _trig_product(node: ASTNode) -> Optional[Tuple[Fraction, ASTNode, int, int]]:
    coefficient = Fraction(1)
    argument: Optional[ASTNode] = None
    sin_power = 0
    cos_power = 0

    for factor in core.flatten_mul(core.simplify_ast(node)):
        numeric = core._as_exact_fraction(factor)
        if numeric is not None:
            coefficient *= numeric
            continue
        trig = _trig_factor(factor)
        if trig is None:
            return None
        func, arg, power = trig
        if argument is None:
            argument = arg
        elif not ast_equiv(argument, arg):
            return None
        if func == "sin":
            sin_power += power
        else:
            cos_power += power

    if argument is None or sin_power == 0 or cos_power == 0:
        return None
    return coefficient, argument, sin_power, cos_power


def trig_odd_power_substitution(
    node: ASTNode,
    budget: StrategyBudget,
    _integrate_candidate: "CandidateIntegrator",
) -> Optional[IntegrationAttempt]:
    """Use ``sin²(u)+cos²(u)=1`` when one same-argument power is odd.

    The strategy is intentionally restricted to exact affine arguments and
    bounded binomial expansions.  That makes its transformation terminating and
    easy for the derivative harness to validate.
    """
    product = _trig_product(node)
    if product is None:
        return None
    if not budget.claim_candidate():
        return _budget_attempt("trig_odd_power_substitution")

    coefficient, argument, sin_power, cos_power = product
    linear = core._extract_linear_pair_exact(argument)
    if linear is None:
        return None
    slope, _ = linear
    if slope == 0:
        return None

    if cos_power % 2 == 1:
        base = CallNode("sin", argument)
        other_power = sin_power
        pairs = (cos_power - 1) // 2
        scale = coefficient / slope
    elif sin_power % 2 == 1:
        base = CallNode("cos", argument)
        other_power = cos_power
        pairs = (sin_power - 1) // 2
        scale = -coefficient / slope
    else:
        return None

    term_count = pairs + 1
    if not budget.claim_expansion(term_count):
        return _budget_attempt("trig_odd_power_substitution")

    terms = []
    for index in range(term_count):
        coefficient_i = Fraction(((-1) ** index) * comb(pairs, index), other_power + 2 * index + 1)
        terms.append(build.mul_coeff(coefficient_i, _power(base, other_power + 2 * index + 1)))
    return _attempt(build.scale_merged(scale, build.sum_terms(terms)), "trig_odd_power_substitution")


def _multiply_polynomial(coefficients: Sequence[Fraction], factor: Tuple[Fraction, Fraction]) -> list[Fraction]:
    """Multiply a polynomial in z by ``factor[0] + factor[1] * z``."""
    out = [Fraction(0)] * (len(coefficients) + 1)
    for index, coefficient in enumerate(coefficients):
        out[index] += coefficient * factor[0]
        out[index + 1] += coefficient * factor[1]
    return out


def trig_even_power_rewrite(
    node: ASTNode,
    budget: StrategyBudget,
    integrate_candidate: "CandidateIntegrator",
) -> Optional[IntegrationAttempt]:
    """Rewrite exact even trig products into a finite polynomial in ``cos(2u)``.

    ``sin(u)^(2m) * cos(u)^(2n)`` becomes
    ``(1-cos(2u))^m * (1+cos(2u))^n / 2^(m+n)``.  Each generated term is fed
    back through the same engine and budget, so this is a genuine bounded
    rewrite-and-recurse path rather than a separate string formatter.
    """
    product = _trig_product(node)
    if product is None:
        return None
    coefficient, argument, sin_power, cos_power = product
    if sin_power % 2 or cos_power % 2:
        return None
    if not budget.claim_candidate():
        return _budget_attempt("trig_even_power_rewrite")

    linear = core._extract_linear_pair_exact(argument)
    if linear is None or linear[0] == 0:
        return None

    sin_pairs = sin_power // 2
    cos_pairs = cos_power // 2
    term_count = sin_pairs + cos_pairs + 1
    if not budget.claim_expansion(term_count):
        return _budget_attempt("trig_even_power_rewrite")

    coefficients = [Fraction(1)]
    for _ in range(sin_pairs):
        coefficients = _multiply_polynomial(coefficients, (Fraction(1), Fraction(-1)))
    for _ in range(cos_pairs):
        coefficients = _multiply_polynomial(coefficients, (Fraction(1), Fraction(1)))

    double_argument = build.affine_ast(argument, Fraction(2), Fraction(0))
    cos_double = CallNode("cos", double_argument)
    integrated_terms = []
    nested_trace = []
    scale = coefficient / Fraction(2 ** (sin_pairs + cos_pairs))
    for exponent, coefficient_i in enumerate(coefficients):
        if coefficient_i == 0:
            continue
        # Integrate the unscaled rewritten basis first.  The direct layer owns
        # those primitives; scaling the result here also avoids treating a
        # constant polynomial term as a synthetic product such as ``1/4*1``.
        candidate = _power(cos_double, exponent)
        attempt = integrate_candidate(candidate, budget)
        nested_trace.extend(attempt.trace)
        if attempt.result is None:
            if attempt.status == BUDGET_EXHAUSTED:
                return IntegrationAttempt(
                    result=None,
                    status=BUDGET_EXHAUSTED,
                    strategy="trig_even_power_rewrite",
                    trace=("trig_even_power_rewrite", *nested_trace),
                )
            return None
        primitive_parts = []
        build.append_expr_terms(primitive_parts, attempt.result)
        for primitive_part in primitive_parts:
            integrated_terms.append(build.scale_merged(scale * coefficient_i, primitive_part))

    return _attempt(
        build.sum_terms(integrated_terms),
        "trig_even_power_rewrite",
        ("trig_even_power_rewrite", *nested_trace),
    )


CandidateIntegrator = Callable[[ASTNode, StrategyBudget], IntegrationAttempt]
Strategy = Callable[[ASTNode, StrategyBudget, CandidateIntegrator], Optional[IntegrationAttempt]]
STRATEGIES: Sequence[Strategy] = (
    general_u_substitution,
    trig_odd_power_substitution,
    trig_even_power_rewrite,
)


def run_strategies(
    node: ASTNode,
    budget: StrategyBudget,
    integrate_candidate: CandidateIntegrator,
) -> Optional[IntegrationAttempt]:
    if not budget.descend():
        return _budget_attempt("strategy_depth")
    try:
        for strategy in STRATEGIES:
            outcome = strategy(node, budget, integrate_candidate)
            if outcome is not None:
                return outcome
        return None
    finally:
        budget.depth -= 1


__all__ = [
    "DIRECT",
    "STRATEGY",
    "NO_RULE",
    "BUDGET_EXHAUSTED",
    "IntegrationAttempt",
    "StrategyBudget",
    "STRATEGIES",
    "general_u_substitution",
    "trig_odd_power_substitution",
    "trig_even_power_rewrite",
    "run_strategies",
]
