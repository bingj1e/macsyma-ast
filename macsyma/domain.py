"""Structured real-domain and conditional-antiderivative analysis for v5.3.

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
    """One strict inequality over a normalized AST expression."""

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
    """Public v5.3 explanation report, separate from the compatibility string."""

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


@dataclass(frozen=True)
class _ReciprocalSqrtQuadratic:
    family: str
    normalized_argument: ASTNode
    coefficient: Fraction


def _sqrt_fraction_exact(value: Fraction) -> Optional[Fraction]:
    if value < 0:
        return None
    numerator = math.isqrt(value.numerator)
    denominator = math.isqrt(value.denominator)
    if numerator * numerator != value.numerator or denominator * denominator != value.denominator:
        return None
    return Fraction(numerator, denominator)


def _classify_reciprocal_sqrt_quadratic(node: ASTNode) -> Optional[_ReciprocalSqrtQuadratic]:
    """Classify the exact reciprocal-root quadratics supported by radical rules."""
    n = core.simplify_ast(node)
    if not isinstance(n, BinOpNode) or n.op != "/":
        return None
    denominator = core.simplify_ast(n.right)
    if not isinstance(denominator, CallNode) or denominator.func != "sqrt":
        return None
    numerator = core._as_exact_fraction(n.left)
    if numerator is None:
        return None

    poly = core.poly_from_ast(denominator.arg)
    if poly is None or max(poly.keys(), default=0) != 2:
        return None
    a = poly.get(2, Fraction(0))
    b = poly.get(1, Fraction(0))
    c = poly.get(0, Fraction(0))
    if a == 0:
        return None

    completed_square = 4 * a * c - b * b
    if a < 0:
        sqrt_scale = _sqrt_fraction_exact(-a)
        sqrt_discriminant = _sqrt_fraction_exact(-completed_square)
        if sqrt_scale is None or sqrt_discriminant is None or sqrt_scale == 0 or sqrt_discriminant == 0:
            return None
        argument = build.linear_ast((-2 * a) / sqrt_discriminant, (-b) / sqrt_discriminant)
        return _ReciprocalSqrtQuadratic("asin", argument, numerator / sqrt_scale)

    sqrt_scale = _sqrt_fraction_exact(a)
    if sqrt_scale is None or sqrt_scale == 0:
        return None
    if completed_square > 0:
        sqrt_gap = _sqrt_fraction_exact(completed_square)
        if sqrt_gap is None or sqrt_gap == 0:
            return None
        argument = build.linear_ast((2 * a) / sqrt_gap, b / sqrt_gap)
        return _ReciprocalSqrtQuadratic("asinh", argument, numerator / sqrt_scale)
    if completed_square < 0:
        sqrt_gap = _sqrt_fraction_exact(-completed_square)
        if sqrt_gap is None or sqrt_gap == 0:
            return None
        argument = build.linear_ast((2 * a) / sqrt_gap, b / sqrt_gap)
        return _ReciprocalSqrtQuadratic("acosh_log", argument, numerator / sqrt_scale)
    return None


def _affine_constraint(subject: ASTNode, relation: str, bound: Fraction) -> RealConstraint:
    """Solve an exact affine inequality to an ``x`` inequality when possible."""
    pair = core._extract_linear_pair_exact(subject)
    if pair is None:
        return RealConstraint(subject, relation, bound)
    slope, intercept = pair
    if slope == 0:
        return RealConstraint(subject, relation, bound)
    solved_bound = (bound - intercept) / slope
    solved_relation = relation
    if slope < 0:
        solved_relation = ">" if relation == "<" else "<"
    return RealConstraint(SymbolNode("x"), solved_relation, solved_bound)


def analyze_real_domain(node: ASTNode) -> Tuple[RealDomain, Tuple[ConditionalAntiderivative, ...]]:
    """Return proven real-domain facts and optional branch antiderivatives."""
    profile = _classify_reciprocal_sqrt_quadratic(node)
    if profile is None:
        n = core.simplify_ast(node)
        if (
            isinstance(n, BinOpNode)
            and n.op == "/"
            and isinstance(core.simplify_ast(n.right), CallNode)
            and core.simplify_ast(n.right).func == "sqrt"
        ):
            return RealDomain.unknown("reciprocal-square-root domain not proven exactly"), ()
        return RealDomain.unknown("real-domain analysis not implemented for this term"), ()

    argument = profile.normalized_argument
    lower = _affine_constraint(argument, ">", Fraction(-1))
    upper = _affine_constraint(argument, "<", Fraction(1))
    if profile.family == "asin":
        return RealDomain(((lower, upper),)), ()
    if profile.family == "asinh":
        return RealDomain.all_real(), ()

    negative = _affine_constraint(argument, "<", Fraction(-1))
    positive = _affine_constraint(argument, ">", Fraction(1))
    negative_argument = core.simplify_ast(UnaryNode("-", argument))
    negative_branch = build.scale_merged(
        -profile.coefficient,
        CallNode("acosh", negative_argument),
    )
    positive_branch = build.scale_merged(
        profile.coefficient,
        CallNode("acosh", argument),
    )
    branches = (
        ConditionalAntiderivative(node, (negative,), negative_branch),
        ConditionalAntiderivative(node, (positive,), positive_branch),
    )
    return RealDomain(((negative,), (positive,))), branches


__all__ = [
    "RealConstraint",
    "RealDomain",
    "ConditionalAntiderivative",
    "IntegrationExplanation",
    "analyze_real_domain",
]
