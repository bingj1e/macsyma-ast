"""Rational-function factorization and integration helpers."""

from __future__ import annotations

from fractions import Fraction
import math
import re
from typing import Dict, List, Optional, Sequence, Tuple

from .build import (
    append_expr_terms as _append_integral_expr_terms,
    append_term as _append_integral_term,
    linear_ast as _linear_factor_ast,
    ln_abs as _ln_abs_ast,
    mul_coeff as _mul_coeff_ast,
    mul_node as _mul_ast,
    sum_terms as _sum_integral_terms,
)
from .polynomial import (
    Poly,
    poly_coeff,
    poly_degree,
    poly_divmod,
    poly_mul,
    poly_monic,
    poly_normalize,
    poly_pow,
    solve_linear_system,
)


def _core():
    # Keep this module focused while AST/parser ownership still lives in core.
    from . import core

    return core


def _linear_factor_poly(a: Fraction, b: Fraction) -> Poly:
    return poly_normalize({1: a, 0: b})


def _quadratic_factor_poly(a: Fraction, b: Fraction, c: Fraction) -> Poly:
    return poly_normalize({2: a, 1: b, 0: c})


def _factor_key(a: Fraction, b: Fraction) -> str:
    return f"{a}:{b}"


def _quadratic_factor_key(a: Fraction, b: Fraction, c: Fraction) -> str:
    return f"{a}:{b}:{c}"


def extract_linear_factors_from_ast(node) -> Optional[List[Tuple[Fraction, Fraction, int]]]:
    core = _core()
    factors = core.flatten_mul(node)
    grouped: Dict[str, Tuple[Fraction, Fraction, int]] = {}
    for factor in factors:
        base = factor
        power = 1
        if isinstance(factor, core.BinOpNode) and factor.op == "^" and isinstance(factor.right, core.NumberNode):
            if not re.fullmatch(r"\d+", factor.right.value):
                return None
            power = int(factor.right.value)
            if power <= 0:
                return None
            base = factor.left

        base_poly = core.poly_from_ast(base)
        if base_poly is None or poly_degree(base_poly) != 1:
            return None
        a = base_poly.get(1, Fraction(0))
        b = base_poly.get(0, Fraction(0))
        if a == 0:
            return None
        key = _factor_key(a, b)
        if key in grouped:
            old_a, old_b, old_p = grouped[key]
            grouped[key] = (old_a, old_b, old_p + power)
        else:
            grouped[key] = (a, b, power)

    out = list(grouped.values())
    out.sort(key=lambda item: (item[0], item[1]))
    return out


def _positive_divisors(n: int) -> List[int]:
    value = abs(n)
    if value == 0:
        return []

    out: set[int] = set()
    d = 1
    while d * d <= value:
        if value % d == 0:
            out.add(d)
            out.add(value // d)
        d += 1
    return sorted(out)


def _poly_eval_fraction(poly: Poly, value: Fraction) -> Fraction:
    total = Fraction(0)
    for degree, coeff in poly_normalize(poly).items():
        total += coeff * (value**degree)
    return total


def _find_rational_root(poly: Poly) -> Optional[Fraction]:
    p = poly_normalize(poly)
    degree = poly_degree(p)
    if degree < 1:
        return None

    if p.get(0, Fraction(0)) == 0:
        return Fraction(0)

    scale = 1
    for coeff in p.values():
        scale = math.lcm(scale, coeff.denominator)

    int_poly = {deg: int(coeff * scale) for deg, coeff in p.items()}
    lead = abs(int_poly.get(degree, 0))
    constant = abs(int_poly.get(0, 0))
    if lead == 0 or constant == 0:
        return None

    candidates: set[Fraction] = set()
    for numerator in _positive_divisors(constant):
        for denominator in _positive_divisors(lead):
            root = Fraction(numerator, denominator)
            candidates.add(root)
            candidates.add(-root)

    for candidate in sorted(candidates, key=lambda item: (abs(item), item.denominator, item.numerator)):
        if _poly_eval_fraction(p, candidate) == 0:
            return candidate
    return None


def _factor_linear_polynomial_over_q(poly: Poly) -> Optional[Tuple[Fraction, List[Tuple[Fraction, Fraction, int]]]]:
    p = poly_normalize(poly)
    degree = poly_degree(p)
    if degree < 1:
        return None

    scalar = p.get(degree, Fraction(0))
    if scalar == 0:
        return None

    remaining = poly_monic(p)
    grouped: Dict[str, Tuple[Fraction, Fraction, int]] = {}

    while poly_degree(remaining) > 1:
        root = _find_rational_root(remaining)
        if root is None:
            return None

        factor = _linear_factor_poly(Fraction(1), -root)
        multiplicity = 0
        while True:
            quotient, remainder = poly_divmod(remaining, factor)
            if remainder:
                break
            multiplicity += 1
            remaining = poly_normalize(quotient)

        if multiplicity == 0:
            return None

        key = _factor_key(Fraction(1), -root)
        if key in grouped:
            old_a, old_b, old_p = grouped[key]
            grouped[key] = (old_a, old_b, old_p + multiplicity)
        else:
            grouped[key] = (Fraction(1), -root, multiplicity)

    remaining_degree = poly_degree(remaining)
    if remaining_degree == 1:
        a = remaining.get(1, Fraction(0))
        b = remaining.get(0, Fraction(0))
        if a == 0:
            return None
        key = _factor_key(a, b)
        if key in grouped:
            old_a, old_b, old_p = grouped[key]
            grouped[key] = (old_a, old_b, old_p + 1)
        else:
            grouped[key] = (a, b, 1)
    elif remaining_degree == 0:
        constant = remaining.get(0, Fraction(0))
        if constant == 0:
            return None
        scalar *= constant
    else:
        return None

    out = list(grouped.values())
    out.sort(key=lambda item: (item[0], item[1]))
    return scalar, out


def _factor_linear_quadratic_polynomial_over_q(
    poly: Poly,
) -> Optional[
    Tuple[
        Fraction,
        List[Tuple[Fraction, Fraction, int]],
        List[Tuple[Fraction, Fraction, Fraction, int]],
    ]
]:
    p = poly_normalize(poly)
    degree = poly_degree(p)
    if degree < 1:
        return None

    scalar = p.get(degree, Fraction(0))
    if scalar == 0:
        return None

    remaining = poly_monic(p)
    linears: Dict[str, Tuple[Fraction, Fraction, int]] = {}
    quadratics: Dict[str, Tuple[Fraction, Fraction, Fraction, int]] = {}

    while poly_degree(remaining) > 0:
        remaining_degree = poly_degree(remaining)
        if remaining_degree == 1:
            a = remaining.get(1, Fraction(0))
            b = remaining.get(0, Fraction(0))
            if a == 0:
                return None
            key = _factor_key(a, b)
            if key in linears:
                old_a, old_b, old_p = linears[key]
                linears[key] = (old_a, old_b, old_p + 1)
            else:
                linears[key] = (a, b, 1)
            remaining = {0: Fraction(1)}
            continue

        root = _find_rational_root(remaining)
        if root is not None:
            factor = _linear_factor_poly(Fraction(1), -root)
            multiplicity = 0
            while True:
                quotient, remainder = poly_divmod(remaining, factor)
                if remainder:
                    break
                multiplicity += 1
                remaining = poly_normalize(quotient)

            if multiplicity == 0:
                return None

            key = _factor_key(Fraction(1), -root)
            if key in linears:
                old_a, old_b, old_p = linears[key]
                linears[key] = (old_a, old_b, old_p + multiplicity)
            else:
                linears[key] = (Fraction(1), -root, multiplicity)
            continue

        if remaining_degree != 2:
            square = _factor_monic_quartic_square(remaining)
            if square is None:
                return None
            a, b, c = square
            key = _quadratic_factor_key(a, b, c)
            quadratics[key] = (a, b, c, quadratics.get(key, (a, b, c, 0))[3] + 2)
            remaining = {0: Fraction(1)}
            continue

        a = remaining.get(2, Fraction(0))
        b = remaining.get(1, Fraction(0))
        c = remaining.get(0, Fraction(0))
        if a == 0 or b * b - 4 * a * c >= 0:
            return None
        key = _quadratic_factor_key(a, b, c)
        quadratics[key] = (a, b, c, quadratics.get(key, (a, b, c, 0))[3] + 1)
        remaining = {0: Fraction(1)}

    constant = remaining.get(0, Fraction(1))
    if constant == 0:
        return None
    scalar *= constant

    linear_out = list(linears.values())
    linear_out.sort(key=lambda item: (item[0], item[1]))
    quadratic_out = list(quadratics.values())
    quadratic_out.sort(key=lambda item: (item[0], item[1], item[2]))
    return scalar, linear_out, quadratic_out


def _factor_monic_quartic_square(poly: Poly) -> Optional[Tuple[Fraction, Fraction, Fraction]]:
    """Return q for monic quartic q(x)^2 when q is irreducible quadratic."""
    p = poly_normalize(poly)
    if poly_degree(p) != 4 or p.get(4, Fraction(0)) != 1:
        return None

    b = p.get(3, Fraction(0)) / 2
    c = (p.get(2, Fraction(0)) - b * b) / 2
    q = _quadratic_factor_poly(Fraction(1), b, c)
    if poly_mul(q, q) != p:
        return None
    if b * b - 4 * c >= 0:
        return None
    return Fraction(1), b, c


def _extract_linear_factorization_from_ast(node) -> Optional[Tuple[Fraction, List[Tuple[Fraction, Fraction, int]]]]:
    poly = _core().poly_from_ast(node)
    if poly is None or poly_degree(poly) < 2:
        return None
    return _factor_linear_polynomial_over_q(poly)


def _extract_linear_quadratic_factorization_from_ast(
    node,
) -> Optional[
    Tuple[
        Fraction,
        List[Tuple[Fraction, Fraction, int]],
        List[Tuple[Fraction, Fraction, Fraction, int]],
    ]
]:
    poly = _core().poly_from_ast(node)
    if poly is None or poly_degree(poly) < 2:
        return None
    return _factor_linear_quadratic_polynomial_over_q(poly)


def extract_linear_quadratic_factors_from_ast(
    node,
) -> Optional[
    Tuple[
        Fraction,
        List[Tuple[Fraction, Fraction, int]],
        List[Tuple[Fraction, Fraction, Fraction, int]],
    ]
]:
    """Read linear and irreducible-quadratic factors directly from a product AST.

    Unlike the expanded-polynomial path, this keeps already-factored quadratic
    denominators (e.g. (x^2+1)*(x^2+2*x+2)) without requiring quartic factorization.
    """
    core = _core()
    factors = core.flatten_mul(core.simplify_ast(node))
    scalar = Fraction(1)
    linears: Dict[str, Tuple[Fraction, Fraction, int]] = {}
    quadratics: Dict[str, Tuple[Fraction, Fraction, Fraction, int]] = {}

    def _add_linear(a: Fraction, b: Fraction, power: int) -> None:
        key = _factor_key(a, b)
        if key in linears:
            old_a, old_b, old_p = linears[key]
            linears[key] = (old_a, old_b, old_p + power)
        else:
            linears[key] = (a, b, power)

    def _add_quadratic(a: Fraction, b: Fraction, c: Fraction, power: int) -> None:
        key = _quadratic_factor_key(a, b, c)
        if key in quadratics:
            old_a, old_b, old_c, old_p = quadratics[key]
            quadratics[key] = (old_a, old_b, old_c, old_p + power)
        else:
            quadratics[key] = (a, b, c, power)

    for factor in factors:
        base = factor
        power = 1
        if isinstance(factor, core.BinOpNode) and factor.op == "^" and isinstance(factor.right, core.NumberNode):
            if not re.fullmatch(r"\d+", factor.right.value):
                return None
            power = int(factor.right.value)
            if power <= 0:
                return None
            base = factor.left

        base_poly = core.poly_from_ast(base)
        if base_poly is None:
            return None
        degree = poly_degree(base_poly)

        if degree == 0:
            constant = base_poly.get(0, Fraction(0))
            if constant == 0:
                return None
            scalar *= constant**power
            continue

        if degree == 1:
            _add_linear(base_poly.get(1, Fraction(0)), base_poly.get(0, Fraction(0)), power)
            continue

        sub = _factor_linear_quadratic_polynomial_over_q(base_poly)
        if sub is None:
            return None
        sub_scalar, sub_linears, sub_quadratics = sub
        scalar *= sub_scalar**power
        for a, b, multiplicity in sub_linears:
            _add_linear(a, b, multiplicity * power)
        for a, b, c, multiplicity in sub_quadratics:
            _add_quadratic(a, b, c, multiplicity * power)

    if not quadratics:
        return None

    linear_out = list(linears.values())
    linear_out.sort(key=lambda item: (item[0], item[1]))
    quadratic_out = list(quadratics.values())
    quadratic_out.sort(key=lambda item: (item[0], item[1], item[2]))
    return scalar, linear_out, quadratic_out


def partial_fraction_decompose_factored(
    numerator: Poly, factors: Sequence[Tuple[Fraction, Fraction, int]]
) -> Optional[Tuple[Poly, List[Tuple[Fraction, Fraction, int, Fraction]]]]:
    if not factors:
        return None

    den: Poly = {0: Fraction(1)}
    for a, b, p in factors:
        den = poly_mul(den, poly_pow(_linear_factor_poly(a, b), p))
    if not den:
        return None

    q, r = poly_divmod(numerator, den)
    r = poly_normalize(r)
    specs: List[Tuple[Fraction, Fraction, int]] = []
    for a, b, p in factors:
        for k in range(1, p + 1):
            specs.append((a, b, k))
    if not specs:
        return q, []

    n = len(specs)
    cols: List[Poly] = []
    for a, b, k in specs:
        divisor = poly_pow(_linear_factor_poly(a, b), k)
        quotient, rem = poly_divmod(den, divisor)
        if rem:
            return None
        cols.append(quotient)

    matrix: List[List[Fraction]] = []
    vector: List[Fraction] = []
    for degree in range(n):
        matrix.append([poly_coeff(col, degree) for col in cols])
        vector.append(poly_coeff(r, degree))

    try:
        coeffs = solve_linear_system(matrix, vector)
    except ValueError:
        return None

    terms: List[Tuple[Fraction, Fraction, int, Fraction]] = []
    for (a, b, k), c in zip(specs, coeffs):
        if c != 0:
            terms.append((a, b, k, c))
    return q, terms


def partial_fraction_decompose_linear_quadratic(
    numerator: Poly,
    linear_factors: Sequence[Tuple[Fraction, Fraction, int]],
    quadratic_factors: Sequence[Tuple[Fraction, Fraction, Fraction, int]],
) -> Optional[
    Tuple[
        Poly,
        List[Tuple[Fraction, Fraction, int, Fraction]],
        List[Tuple[Fraction, Fraction, Fraction, int, Fraction, Fraction]],
    ]
]:
    if not linear_factors and not quadratic_factors:
        return None

    den: Poly = {0: Fraction(1)}
    for a, b, power in linear_factors:
        den = poly_mul(den, poly_pow(_linear_factor_poly(a, b), power))
    for a, b, c, power in quadratic_factors:
        den = poly_mul(den, poly_pow(_quadratic_factor_poly(a, b, c), power))
    if not den:
        return None

    q, r = poly_divmod(numerator, den)
    r = poly_normalize(r)

    linear_specs: List[Tuple[Fraction, Fraction, int]] = []
    for a, b, power in linear_factors:
        for k in range(1, power + 1):
            linear_specs.append((a, b, k))

    quadratic_specs: List[Tuple[Fraction, Fraction, Fraction, int]] = []
    for a, b, c, power in quadratic_factors:
        for k in range(1, power + 1):
            quadratic_specs.append((a, b, c, k))

    cols: List[Poly] = []
    labels: List[Tuple[str, int]] = []
    for idx, (a, b, k) in enumerate(linear_specs):
        divisor = poly_pow(_linear_factor_poly(a, b), k)
        quotient, rem = poly_divmod(den, divisor)
        if rem:
            return None
        cols.append(quotient)
        labels.append(("linear", idx))

    for idx, (a, b, c, k) in enumerate(quadratic_specs):
        divisor = poly_pow(_quadratic_factor_poly(a, b, c), k)
        quotient, rem = poly_divmod(den, divisor)
        if rem:
            return None
        cols.append(poly_mul({1: Fraction(1)}, quotient))
        labels.append(("quadratic_x", idx))
        cols.append(quotient)
        labels.append(("quadratic_const", idx))

    n = len(cols)
    if n == 0:
        return q, [], []

    matrix: List[List[Fraction]] = []
    vector: List[Fraction] = []
    for degree in range(n):
        matrix.append([poly_coeff(col, degree) for col in cols])
        vector.append(poly_coeff(r, degree))

    try:
        coeffs = solve_linear_system(matrix, vector)
    except ValueError:
        return None

    linear_terms: List[Tuple[Fraction, Fraction, int, Fraction]] = []
    quadratic_coeffs = [[Fraction(0), Fraction(0)] for _ in quadratic_specs]
    for label, coeff in zip(labels, coeffs):
        kind, idx = label
        if kind == "linear":
            a, b, k = linear_specs[idx]
            if coeff != 0:
                linear_terms.append((a, b, k, coeff))
        elif kind == "quadratic_x":
            quadratic_coeffs[idx][0] = coeff
        else:
            quadratic_coeffs[idx][1] = coeff

    quadratic_terms: List[Tuple[Fraction, Fraction, Fraction, int, Fraction, Fraction]] = []
    for (a, b, c, k), (x_coeff, const_coeff) in zip(quadratic_specs, quadratic_coeffs):
        if x_coeff != 0 or const_coeff != 0:
            quadratic_terms.append((a, b, c, k, x_coeff, const_coeff))

    return q, linear_terms, quadratic_terms


def _integrate_poly_ast(poly: Poly):
    core = _core()
    p = poly_normalize(poly)
    if not p:
        return core.NumberNode("0")

    terms = []
    for degree in sorted(p.keys(), reverse=True):
        coeff = p[degree]
        new_degree = degree + 1
        new_coeff = coeff / Fraction(new_degree)
        term = _mul_coeff_ast(new_coeff, core._poly_term_ast(Fraction(1), new_degree))
        terms.append(term)

    return _sum_integral_terms(terms)


def _perfect_square_int(value: int) -> Optional[int]:
    if value < 0:
        return None
    root = math.isqrt(value)
    return root if root * root == value else None


def _sqrt_fraction_exact(value: Fraction) -> Optional[Fraction]:
    if value < 0:
        return None
    num_root = _perfect_square_int(value.numerator)
    den_root = _perfect_square_int(value.denominator)
    if num_root is None or den_root is None:
        return None
    return Fraction(num_root, den_root)


def _sqrt_fraction_ast(value: Fraction):
    core = _core()
    exact = _sqrt_fraction_exact(value)
    if exact is not None:
        return core._fraction_to_ast(exact)
    return core.CallNode("sqrt", core._fraction_to_ast(value))


def _integrate_reciprocal_quadratic_ast(a: Fraction, b: Fraction, c: Fraction):
    core = _core()
    delta = 4 * a * c - b * b
    if a == 0 or delta <= 0:
        return None

    sqrt_delta_exact = _sqrt_fraction_exact(delta)
    linear = _linear_factor_ast(2 * a, b)
    if sqrt_delta_exact is not None:
        coeff = Fraction(2, 1) / sqrt_delta_exact
        arg = _linear_factor_ast((2 * a) / sqrt_delta_exact, b / sqrt_delta_exact)
        return _mul_coeff_ast(coeff, core.CallNode("atan", arg))

    sqrt_delta = _sqrt_fraction_ast(delta)
    coeff_ast = core.BinOpNode("/", core.NumberNode("2"), sqrt_delta)
    arg = core.BinOpNode("/", linear, sqrt_delta)
    return _mul_ast(coeff_ast, core.CallNode("atan", arg))


def _integrate_reciprocal_quadratic_power_ast(a: Fraction, b: Fraction, c: Fraction, k: int):
    """Hermite-style reduction for the integral of 1/(a*x^2+b*x+c)^k, k >= 1."""
    delta = 4 * a * c - b * b
    if a == 0 or delta <= 0:
        return None
    if k == 1:
        return _integrate_reciprocal_quadratic_ast(a, b, c)

    core = _core()
    q_ast = core.poly_to_ast(_quadratic_factor_poly(a, b, c))
    denom = Fraction(k - 1) * delta
    first = _mul_coeff_ast(
        Fraction(1) / denom,
        core.BinOpNode(
            "*",
            _linear_factor_ast(2 * a, b),
            core.BinOpNode("^", q_ast, core.NumberNode(str(1 - k))),
        ),
    )
    rest = _integrate_reciprocal_quadratic_power_ast(a, b, c, k - 1)
    if rest is None:
        return None
    second_coeff = Fraction(2 * (2 * k - 3)) * a / denom
    second = _mul_coeff_ast(second_coeff, rest)
    return _sum_integral_terms([first, second])


def _integrate_linear_over_quadratic_power_ast(
    m: Fraction, n: Fraction, a: Fraction, b: Fraction, c: Fraction, k: int
):
    """Integral of (m*x+n)/(a*x^2+b*x+c)^k for irreducible quadratic, k >= 1."""
    if k == 1:
        return integrate_rational_quadratic_ast({1: m, 0: n}, _quadratic_factor_poly(a, b, c))

    core = _core()
    terms: List = []
    derivative_coeff = m / (2 * a)
    if derivative_coeff != 0:
        # integral of q'/q^k = q^(1-k)/(1-k)
        q_ast = core.poly_to_ast(_quadratic_factor_poly(a, b, c))
        power = core.BinOpNode("^", q_ast, core.NumberNode(str(1 - k)))
        _append_integral_term(terms, _mul_coeff_ast(derivative_coeff / Fraction(1 - k), power))

    residual = n - derivative_coeff * b
    if residual != 0:
        reciprocal = _integrate_reciprocal_quadratic_power_ast(a, b, c, k)
        if reciprocal is None:
            return None
        _append_integral_expr_terms(terms, _mul_coeff_ast(residual, reciprocal))

    return _sum_integral_terms(terms)


def integrate_rational_quadratic_ast(numerator: Poly, denominator: Poly):
    core = _core()
    den = poly_normalize(denominator)
    if poly_degree(den) != 2:
        return None

    a = poly_coeff(den, 2)
    b = poly_coeff(den, 1)
    c = poly_coeff(den, 0)
    if a == 0 or b * b - 4 * a * c >= 0:
        return None

    quotient, remainder = poly_divmod(numerator, den)
    remainder = poly_normalize(remainder)
    m = poly_coeff(remainder, 1)
    n = poly_coeff(remainder, 0)

    terms = []
    _append_integral_term(terms, _integrate_poly_ast(quotient))

    derivative_coeff = m / (2 * a)
    if derivative_coeff != 0:
        _append_integral_term(terms, _mul_coeff_ast(derivative_coeff, _ln_abs_ast(core.poly_to_ast(den))))

    residual = n - derivative_coeff * b
    if residual != 0:
        reciprocal = _integrate_reciprocal_quadratic_ast(a, b, c)
        if reciprocal is None:
            return None
        _append_integral_term(terms, _mul_coeff_ast(residual, reciprocal))

    return _sum_integral_terms(terms)


def _integrate_mixed_partial_fractions(
    num_poly: Poly,
    denominator_scale: Fraction,
    linear_factors: Sequence[Tuple[Fraction, Fraction, int]],
    quadratic_factors: Sequence[Tuple[Fraction, Fraction, Fraction, int]],
):
    core = _core()
    if denominator_scale == 0 or not quadratic_factors:
        return None

    scaled_num = num_poly
    if denominator_scale != 1:
        scaled_num = poly_normalize({degree: coeff / denominator_scale for degree, coeff in num_poly.items()})

    mixed_decomp = partial_fraction_decompose_linear_quadratic(scaled_num, linear_factors, quadratic_factors)
    if mixed_decomp is None:
        return None

    quotient, linear_terms, quadratic_terms = mixed_decomp
    terms = []
    _append_integral_term(terms, _integrate_poly_ast(quotient))

    for a, b, k, c in linear_terms:
        linear = _linear_factor_ast(a, b)
        if k == 1:
            _append_integral_term(terms, _mul_coeff_ast(c / a, _ln_abs_ast(linear)))
            continue
        coeff = c / (a * Fraction(1 - k))
        power = core.BinOpNode("^", linear, core.NumberNode(str(1 - k)))
        _append_integral_term(terms, _mul_coeff_ast(coeff, power))

    for a, b, c, k, x_coeff, const_coeff in quadratic_terms:
        quad_int = _integrate_linear_over_quadratic_power_ast(x_coeff, const_coeff, a, b, c, k)
        if quad_int is None:
            return None
        _append_integral_expr_terms(terms, quad_int)

    return _sum_integral_terms(terms)


def integrate_rational_factored_ast(node):
    core = _core()
    expr = core.simplify_ast(node)
    if not isinstance(expr, core.BinOpNode) or expr.op != "/":
        return None

    num_poly = core.poly_from_ast(expr.left)
    if num_poly is None:
        return None

    den_poly = core.poly_from_ast(expr.right)
    if den_poly is not None:
        quadratic = integrate_rational_quadratic_ast(num_poly, den_poly)
        if quadratic is not None:
            return quadratic

    mixed_factorization = _extract_linear_quadratic_factorization_from_ast(expr.right)
    if mixed_factorization is None:
        mixed_factorization = extract_linear_quadratic_factors_from_ast(expr.right)
    if mixed_factorization is not None:
        denominator_scale, linear_factors, quadratic_factors = mixed_factorization
        mixed = _integrate_mixed_partial_fractions(
            num_poly, denominator_scale, linear_factors, quadratic_factors
        )
        if mixed is not None:
            return mixed

    factorization = _extract_linear_factorization_from_ast(expr.right)
    if factorization is None:
        return None

    denominator_scale, factors = factorization
    if denominator_scale == 0 or not factors:
        return None
    if denominator_scale != 1:
        num_poly = poly_normalize({degree: coeff / denominator_scale for degree, coeff in num_poly.items()})

    decomp = partial_fraction_decompose_factored(num_poly, factors)
    if decomp is None:
        return None
    quotient, pf_terms = decomp

    terms = []
    _append_integral_term(terms, _integrate_poly_ast(quotient))

    for a, b, k, c in pf_terms:
        linear = _linear_factor_ast(a, b)
        if k == 1:
            _append_integral_term(terms, _mul_coeff_ast(c / a, _ln_abs_ast(linear)))
            continue
        coeff = c / (a * Fraction(1 - k))
        power = core.BinOpNode("^", linear, core.NumberNode(str(1 - k)))
        _append_integral_term(terms, _mul_coeff_ast(coeff, power))

    return _sum_integral_terms(terms)


__all__ = [
    "extract_linear_factors_from_ast",
    "extract_linear_quadratic_factors_from_ast",
    "partial_fraction_decompose_factored",
    "partial_fraction_decompose_linear_quadratic",
    "integrate_rational_quadratic_ast",
    "integrate_rational_factored_ast",
]
