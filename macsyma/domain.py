"""Structured real-domain and conditional-antiderivative analysis.

The integration engine intentionally keeps its compatibility string API.  This
module adds a separate, inspectable representation for the real-domain facts
that selected AST-native templates can prove.  It does not guess about complex
branches or claim conditions it cannot derive exactly.
"""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
import math
from typing import Optional, Tuple

from . import build, core
from .ast_nodes import ASTNode, BinOpNode, CallNode, NumberNode, SymbolNode, UnaryNode


@dataclass(frozen=True)
class RealConstraint:
    """One strict bound or nonzero condition over an AST expression."""

    subject: ASTNode
    relation: str
    bound: Fraction

    def render(self) -> str:
        bound = core.ast_to_string(build.fraction_to_ast(self.bound))
        return f"{core.ast_to_string(core.simplify_ast(self.subject))} {self.relation} {bound}"


@dataclass(frozen=True)
class RealDomain:
    """Disjunctive normal form for real-domain requirements.

    Each tuple in ``alternatives`` is a conjunction; alternatives are joined by
    OR.  The unrestricted domain is represented by one empty conjunction.
    """

    alternatives: Tuple[Tuple[RealConstraint, ...], ...]
    complete: bool = True
    note: str = ""

    @classmethod
    def all_real(cls) -> "RealDomain":
        return cls(((),))

    @classmethod
    def unknown(cls, note: str) -> "RealDomain":
        return cls((), complete=False, note=note)

    def render(self) -> str:
        if not self.complete:
            return self.note or "unknown real domain"
        if not self.alternatives:
            return "no real domain"
        if self.alternatives == ((),):
            return "all real x"
        rendered = []
        for conjunction in self.alternatives:
            rendered.append(" AND ".join(constraint.render() for constraint in conjunction))
        return " OR ".join(rendered)

    def intersect(self, other: "RealDomain", max_alternatives: int = 16) -> "RealDomain":
        """Combine term domains without silently dropping disjunctive cases."""
        if self.complete and self.alternatives == ((),):
            return other
        if other.complete and other.alternatives == ((),):
            return self
        if not self.complete or not other.complete:
            notes = tuple(
                dict.fromkeys(
                    note
                    for note in (self.note, other.note)
                    if note
                )
            )
            return RealDomain.unknown("; ".join(notes) or "real-domain analysis incomplete")
        combined = []
        for left in self.alternatives:
            for right in other.alternatives:
                conjunction = _normalize_conjunction((*left, *right))
                if conjunction is None:
                    continue
                if conjunction not in combined:
                    combined.append(conjunction)
                if len(combined) > max_alternatives:
                    return RealDomain.unknown("real-domain alternative budget exhausted")
        return RealDomain(tuple(combined))


@dataclass(frozen=True)
class ConditionalAntiderivative:
    """A branch-specific real antiderivative for one integrated term."""

    term: ASTNode
    conditions: Tuple[RealConstraint, ...]
    antiderivative: ASTNode

    def condition_text(self) -> str:
        return " AND ".join(condition.render() for condition in self.conditions)

    def antiderivative_text(self) -> str:
        return core.ast_to_string(core.simplify_ast(self.antiderivative))


@dataclass(frozen=True)
class IntegrationExplanation:
    """Public explanation report, separate from the compatibility string."""

    input_expression: str
    output_expression: str
    complete: bool
    status: str
    real_domain: RealDomain
    conditional_branches: Tuple[ConditionalAntiderivative, ...]
    strategy_trace: Tuple[str, ...]
    unresolved_terms: Tuple[str, ...]


def _normalize_conjunction(
    constraints: Tuple[RealConstraint, ...],
) -> Optional[Tuple[RealConstraint, ...]]:
    """Keep the tightest exact bounds and remove impossible open intervals."""
    normalized: list[RealConstraint] = []
    positions: dict[Tuple[str, str], int] = {}
    lower_bounds: dict[str, RealConstraint] = {}
    upper_bounds: dict[str, RealConstraint] = {}

    for constraint in constraints:
        if constraint.relation == "!=":
            # Periodic pole exclusions are independent of interval bounds.
            if constraint not in normalized:
                normalized.append(constraint)
            continue
        subject_key = core.ast_to_string(core.simplify_ast(constraint.subject))
        relation_key = (subject_key, constraint.relation)
        prior = lower_bounds.get(subject_key) if constraint.relation == ">" else upper_bounds.get(subject_key)
        keep = prior is None
        if prior is not None:
            if constraint.relation == ">":
                keep = constraint.bound > prior.bound
            else:
                keep = constraint.bound < prior.bound
        if not keep:
            continue

        if prior is None:
            positions[relation_key] = len(normalized)
            normalized.append(constraint)
        else:
            normalized[positions[relation_key]] = constraint

        if constraint.relation == ">":
            lower_bounds[subject_key] = constraint
        else:
            upper_bounds[subject_key] = constraint

    for subject_key, lower in lower_bounds.items():
        upper = upper_bounds.get(subject_key)
        if upper is not None and lower.bound >= upper.bound:
            return None
    return tuple(normalized)


def _sqrt_fraction_exact(value: Fraction) -> Optional[Fraction]:
    if value < 0:
        return None
    numerator = math.isqrt(value.numerator)
    denominator = math.isqrt(value.denominator)
    if numerator * numerator != value.numerator or denominator * denominator != value.denominator:
        return None
    return Fraction(numerator, denominator)


def _x_bound(relation: str, value: Fraction) -> RealConstraint:
    return RealConstraint(SymbolNode("x"), relation, value)


def _positive_domain(argument: ASTNode) -> RealDomain:
    """Solve q(x) > 0 for ln(q) and denominators sqrt(q)."""
    poly = core.quadratic_or_lower(argument)
    if poly is None:
        return RealDomain.unknown("positivity not proven for this argument")
    a = poly.get(2, Fraction(0))
    b = poly.get(1, Fraction(0))
    c = poly.get(0, Fraction(0))
    if a == 0:
        if b == 0:
            return RealDomain.all_real() if c > 0 else RealDomain(())
        bound = _x_bound(">" if b > 0 else "<", -c / b)
        return RealDomain(((bound,),))

    discriminant = b * b - 4 * a * c
    if discriminant < 0:
        return RealDomain.all_real() if a > 0 else RealDomain(())
    if discriminant == 0 and a < 0:
        return RealDomain(())
    root = _sqrt_fraction_exact(discriminant)
    if root is None:
        # Keep an exact predicate when endpoints cannot be Fractions.
        condition = RealConstraint(core.poly_to_ast(poly), ">", Fraction(0))
        return RealDomain(((condition,),))

    center = -b / (2 * a)
    radius = root / (2 * abs(a))
    left, right = center - radius, center + radius
    if a > 0:
        return RealDomain(((_x_bound("<", left),), (_x_bound(">", right),)))
    return RealDomain(((_x_bound(">", left), _x_bound("<", right)),))


def real_domain_for(node: ASTNode) -> RealDomain:
    """Prove the domain of the input tree before combining or cancelling terms."""
    if isinstance(node, NumberNode) or node == SymbolNode("x"):
        return RealDomain.all_real()
    if isinstance(node, UnaryNode):
        return real_domain_for(node.operand)
    if isinstance(node, CallNode):
        if node.func == "ln":
            return _positive_domain(node.arg)
        if node.func in {"sin", "cos", "exp", "atan", "asinh"}:
            return real_domain_for(node.arg)
        if node.func in {"tan", "cot"}:
            poly = core.quadratic_or_lower(node.arg)
            if poly is not None:
                if not poly:
                    return RealDomain.all_real() if node.func == "tan" else RealDomain(())
                func = "cos" if node.func == "tan" else "sin"
                denominator = CallNode(func, core.poly_to_ast(poly))
                pole = RealConstraint(denominator, "!=", Fraction(0))
                return RealDomain(((pole,),))
    if isinstance(node, BinOpNode):
        if node.op in {"+", "-", "*"}:
            return real_domain_for(node.left).intersect(real_domain_for(node.right))
        if node.op == "^" and isinstance(node.right, NumberNode):
            exponent = Fraction(node.right.value)
            if exponent.denominator == 1 and exponent > 0:
                return real_domain_for(node.left)
        if node.op == "/":
            if isinstance(node.right, CallNode) and node.right.func == "sqrt":
                return real_domain_for(node.left).intersect(_positive_domain(node.right.arg))
            denominator = core.quadratic_or_lower(node.right)
            if denominator is not None and set(denominator) == {0}:
                return real_domain_for(node.left)
    return RealDomain.unknown("real-domain analysis not implemented for this term")


def conditional_branches_for(node: ASTNode) -> Tuple[ConditionalAntiderivative, ...]:
    """Build acosh branches only for the normalized reciprocal-root template."""
    n = core.simplify_ast(node)
    if not isinstance(n, BinOpNode) or n.op != "/":
        return ()
    if not isinstance(n.right, CallNode) or n.right.func != "sqrt":
        return ()
    numerator = core._as_exact_fraction(n.left)
    poly = core.quadratic_or_lower(n.right.arg)
    if numerator is None or not poly or poly.get(2, 0) <= 0:
        return ()
    a = poly[2]
    b = poly.get(1, Fraction(0))
    c = poly.get(0, Fraction(0))
    scale = _sqrt_fraction_exact(a)
    gap = _sqrt_fraction_exact(b * b - 4 * a * c)
    if not scale or not gap:
        return ()

    argument = build.linear_ast(2 * a / gap, b / gap)
    coefficient = numerator / scale
    negative = _x_bound("<", (-b - gap) / (2 * a))
    positive = _x_bound(">", (-b + gap) / (2 * a))
    negative_argument = core.simplify_ast(UnaryNode("-", argument))
    return (
        ConditionalAntiderivative(
            node, (negative,), build.scale_merged(-coefficient, CallNode("acosh", negative_argument))
        ),
        ConditionalAntiderivative(
            node, (positive,), build.scale_merged(coefficient, CallNode("acosh", argument))
        ),
    )


def analyze_real_domain(node: ASTNode) -> Tuple[RealDomain, Tuple[ConditionalAntiderivative, ...]]:
    """Return proven real-domain facts and optional branch antiderivatives."""
    return real_domain_for(node), conditional_branches_for(node)


__all__ = [
    "RealConstraint",
    "RealDomain",
    "ConditionalAntiderivative",
    "IntegrationExplanation",
    "analyze_real_domain",
]
