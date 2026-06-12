"""Symbolic analysis helpers used by rule matching."""

from .core import (
    PatternVar,
    coefficient_for_multiple,
    derive_ast,
    match,
    parse_ast,
    poly_from_ast,
    poly_to_ast,
    pattern_var,
    simplify_ast,
)
from .rational import (
    extract_linear_factors_from_ast,
    integrate_rational_factored_ast,
    partial_fraction_decompose_factored,
)

__all__ = [
    "parse_ast",
    "simplify_ast",
    "derive_ast",
    "coefficient_for_multiple",
    "PatternVar",
    "pattern_var",
    "match",
    "poly_from_ast",
    "poly_to_ast",
    "extract_linear_factors_from_ast",
    "partial_fraction_decompose_factored",
    "integrate_rational_factored_ast",
]
