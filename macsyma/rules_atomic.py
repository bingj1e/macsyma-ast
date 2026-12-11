"""Atomic/general integration rules."""

from __future__ import annotations

from fractions import Fraction
import math
import re
from typing import List, Optional, Sequence

from . import build
from . import core
from .ast_nodes import ASTNode, BinOpNode, CallNode, NumberNode, SymbolNode, UnaryNode
from .types import RuleAstNode


def _fraction_from_float(v: float) -> Fraction:
    snapped = core._snap_float(v)
    if snapped == int(snapped):
        return Fraction(int(snapped))
    return Fraction(str(snapped))


def _ratio_times(ratio, expr: ASTNode, *, extra: Fraction = Fraction(1)) -> Optional[ASTNode]:
    """ratio (Fraction | float | None) * extra * expr as AST; exact when possible."""
    if ratio is None:
        return None
    if isinstance(ratio, Fraction):
        return build.mul_coeff(ratio * extra, expr)
    v = core._snap_float(ratio * float(extra))
    if abs(v) < 1e-15:
        return NumberNode("0")
    return build.mul_node(core._make_number(v), expr)


def _linear_parts(arg: ASTNode) -> Optional[tuple]:
    """Match a*x+b with a != 0; return (a as Fraction, canonical arg node)."""
    pair = core._extract_linear_pair_exact(arg)
    if pair is not None:
        a, b = pair
        if a == 0:
            return None
        return a, build.linear_ast(a, b)

    fp = core._extract_linear_pair(arg)
    if fp is None:
        return None
    a_f, b_f = fp
    if abs(a_f) < 1e-12:
        return None
    a_f = core._snap_float(a_f)
    b_f = core._snap_float(b_f)

    x_term: ASTNode = SymbolNode("x")
    if a_f == -1.0:
        x_term = UnaryNode("-", x_term)
    elif a_f != 1.0:
        x_term = BinOpNode("*", core._make_number(a_f), x_term)
    if abs(b_f) < 1e-12:
        node = x_term
    elif b_f > 0:
        node = BinOpNode("+", x_term, core._make_number(b_f))
    else:
        node = BinOpNode("-", x_term, core._make_number(-b_f))
    return _fraction_from_float(a_f), node


def _sqrt_fraction_exact(value: Fraction) -> Optional[Fraction]:
    if value < 0:
        return None
    num_root = math.isqrt(value.numerator)
    den_root = math.isqrt(value.denominator)
    if num_root * num_root != value.numerator or den_root * den_root != value.denominator:
        return None
    return Fraction(num_root, den_root)


def _reciprocal_sqrt_quadratic_asin(num: Fraction, radicand: ASTNode) -> Optional[ASTNode]:
    """num / sqrt(a*x^2+b*x+c), for a < 0 and exact square normalization."""
    poly = core.poly_from_ast(radicand)
    if poly is None:
        return None
    if max(poly.keys(), default=0) != 2:
        return None
    a = poly.get(2, Fraction(0))
    b = poly.get(1, Fraction(0))
    c = poly.get(0, Fraction(0))
    if a >= 0:
        return None

    sqrt_neg_a = _sqrt_fraction_exact(-a)
    discriminant = b * b - 4 * a * c
    sqrt_discriminant = _sqrt_fraction_exact(discriminant)
    if sqrt_neg_a is None or sqrt_discriminant is None or sqrt_neg_a == 0 or sqrt_discriminant == 0:
        return None

    arg = build.linear_ast((-2 * a) / sqrt_discriminant, (-b) / sqrt_discriminant)
    return build.mul_coeff(num / sqrt_neg_a, CallNode("asin", arg))


def _reciprocal_sqrt_quadratic_asinh(num: Fraction, radicand: ASTNode) -> Optional[ASTNode]:
    """num / sqrt(a*x^2+b*x+c), for a > 0 and positive completed square.

    The exact-square restriction deliberately keeps the v5 template within the
    project's existing exact-rational rendering model.  ``acosh``-style forms
    remain out of scope until domain and branch semantics are represented.
    """
    poly = core.poly_from_ast(radicand)
    if poly is None or max(poly.keys(), default=0) != 2:
        return None
    a = poly.get(2, Fraction(0))
    b = poly.get(1, Fraction(0))
    c = poly.get(0, Fraction(0))
    if a <= 0:
        return None

    sqrt_a = _sqrt_fraction_exact(a)
    completed_square = 4 * a * c - b * b
    sqrt_completed_square = _sqrt_fraction_exact(completed_square)
    if (
        sqrt_a is None
        or sqrt_completed_square is None
        or sqrt_a == 0
        or sqrt_completed_square == 0
    ):
        return None

    arg = build.linear_ast((2 * a) / sqrt_completed_square, b / sqrt_completed_square)
    return build.mul_coeff(num / sqrt_a, CallNode("asinh", arg))


def _reciprocal_sqrt_quadratic_log_abs(num: Fraction, radicand: ASTNode) -> Optional[ASTNode]:
    """Exact real-domain antiderivative for upward ``sqrt(u^2-1)`` forms.

    On either connected real domain where ``|u| > 1``,
    ``d/dx ln|u + sqrt(u^2-1)| = u' / sqrt(u^2-1)``.  This avoids emitting
    ``acosh`` without a global branch/domain representation while still giving
    the mathematically valid real antiderivative on every valid interval.
    """
    poly = core.poly_from_ast(radicand)
    if poly is None or max(poly.keys(), default=0) != 2:
        return None
    a = poly.get(2, Fraction(0))
    b = poly.get(1, Fraction(0))
    c = poly.get(0, Fraction(0))
    if a <= 0:
        return None

    sqrt_a = _sqrt_fraction_exact(a)
    completed_square = 4 * a * c - b * b
    sqrt_gap = _sqrt_fraction_exact(-completed_square)
    if sqrt_a is None or sqrt_gap is None or sqrt_a == 0 or sqrt_gap == 0:
        return None

    arg = build.linear_ast((2 * a) / sqrt_gap, b / sqrt_gap)
    inside_root = BinOpNode("-", BinOpNode("^", arg, NumberNode("2")), NumberNode("1"))
    log_arg = BinOpNode("+", arg, CallNode("sqrt", inside_root))
    return build.mul_coeff(num / sqrt_a, build.ln_abs(log_arg))


def r_radical_template_ast(node: ASTNode) -> Optional[ASTNode]:
    """Small radical templates: q'/sqrt(q), asin, asinh, and log radicals."""
    n = core.simplify_ast(node)
    if not isinstance(n, BinOpNode) or n.op != "/":
        return None
    denominator = core.simplify_ast(n.right)
    if not isinstance(denominator, CallNode) or denominator.func != "sqrt":
        return None

    radicand = core.simplify_ast(denominator.arg)
    dradicand = core.derive_ast(radicand)
    if dradicand is not None:
        ratio = core.coefficient_ratio(n.left, dradicand)
        direct = _ratio_times(ratio, CallNode("sqrt", radicand), extra=Fraction(2))
        if direct is not None:
            return direct

    numerator = core._as_exact_fraction(n.left)
    if numerator is None:
        return None
    asin = _reciprocal_sqrt_quadratic_asin(numerator, radicand)
    if asin is not None:
        return asin
    asinh = _reciprocal_sqrt_quadratic_asinh(numerator, radicand)
    if asinh is not None:
        return asinh
    return _reciprocal_sqrt_quadratic_log_abs(numerator, radicand)


def r_const_ast(node: ASTNode) -> Optional[ASTNode]:
    n = core.simplify_ast(node)
    if not isinstance(n, NumberNode):
        return None
    coeff = core.format_number(n.value)
    if coeff == "0":
        return NumberNode("0")
    if coeff == "1":
        return SymbolNode("x")
    if coeff == "-1":
        return UnaryNode("-", SymbolNode("x"))
    return BinOpNode("*", NumberNode(coeff), SymbolNode("x"))


def r_pow_ast(node: ASTNode) -> Optional[ASTNode]:
    n = core.simplify_ast(node)
    if isinstance(n, SymbolNode) and n.name == "x":
        return build.mul_coeff(Fraction(1, 2), BinOpNode("^", SymbolNode("x"), NumberNode("2")))
    if not isinstance(n, BinOpNode) or n.op != "^":
        return None
    if not isinstance(n.left, SymbolNode) or n.left.name != "x":
        return None
    if not isinstance(n.right, NumberNode) or not re.fullmatch(r"-?\d+", n.right.value):
        return None
    power = int(n.right.value)
    if power == -1:
        return build.ln_abs(SymbolNode("x"))
    return build.mul_coeff(
        Fraction(1, power + 1),
        BinOpNode("^", SymbolNode("x"), NumberNode(str(power + 1))),
    )


def r_one_over_x_ast(node: ASTNode) -> Optional[ASTNode]:
    n = core.simplify_ast(node)
    if not isinstance(n, BinOpNode) or n.op != "/":
        return None
    if not isinstance(n.left, NumberNode) or n.left.value != "1":
        return None
    right = core.simplify_ast(n.right)
    if isinstance(right, SymbolNode) and right.name == "x":
        return build.ln_abs(SymbolNode("x"))
    return None


def r_one_over_linear_ast(node: ASTNode) -> Optional[ASTNode]:
    n = core.simplify_ast(node)
    if not isinstance(n, BinOpNode) or n.op != "/":
        return None
    num = core._as_exact_fraction(n.left)
    if num is None:
        num_f = core._as_number(core.simplify_ast(n.left))
        if num_f is None or abs(num_f) < 1e-15:
            return None
        num = _fraction_from_float(num_f)
    if num == 0:
        return None
    matched = _linear_parts(n.right)
    if matched is None:
        return None
    a, arg = matched
    return build.mul_coeff(num / a, build.ln_abs(arg))


def r_linear_pow_ast(node: ASTNode) -> Optional[ASTNode]:
    n = core.simplify_ast(node)
    if not isinstance(n, BinOpNode) or n.op != "^":
        return None
    power = core._as_int(core.simplify_ast(n.right))
    if power is None:
        return None
    matched = _linear_parts(n.left)
    if matched is None:
        return None
    a, arg = matched
    if a == 1 and isinstance(arg, SymbolNode):
        return None  # plain x^n belongs to r_pow_ast
    if power == -1:
        return build.mul_coeff(Fraction(1) / a, build.ln_abs(arg))
    return build.mul_coeff(
        Fraction(1) / (a * (power + 1)),
        BinOpNode("^", arg, NumberNode(str(power + 1))),
    )


def _integrate_scaled_inner_ast(coeff_factors: Sequence[ASTNode], inner_node: ASTNode) -> Optional[ASTNode]:
    """AST-engine path for c*f(x): integrate f via AST rules and merge exact coefficients."""
    exact = Fraction(1)
    coeff = 1.0
    exact_ok = True
    for factor in coeff_factors:
        exact_value = core._as_exact_fraction(factor)
        numeric_value = core._as_number(factor)
        if numeric_value is None:
            return None
        coeff *= numeric_value
        if exact_value is None:
            exact_ok = False
        else:
            exact *= exact_value

    from . import engine

    # Keep direct-rule recursion inside the direct layer.  Strategy dispatch is
    # performed once by the outer engine with a shared budget.
    inner_out = engine.integrate_term_direct_ast(inner_node)
    if inner_out is None:
        return None
    if exact_ok:
        return build.scale_merged(exact, inner_out)
    return core.simplify_ast(BinOpNode("*", core._make_number(coeff), inner_out))


def r_c_times_f_ast(node: ASTNode) -> Optional[ASTNode]:
    factors = core.flatten_mul(node)
    coeff = 1.0
    num_factors: List[ASTNode] = []
    non_num: List[ASTNode] = []
    for factor in factors:
        v = core._as_number(factor)
        if v is None:
            non_num.append(factor)
        else:
            num_factors.append(factor)
            coeff *= v

    if abs(coeff) < 1e-15:
        return NumberNode("0")
    if not non_num or not num_factors:
        return None

    inner_node = core.build_mul(non_num)
    scaled = _integrate_scaled_inner_ast(num_factors, inner_node)
    if scaled is not None:
        return scaled

    return None


def r_rational_partial_fraction_ast(node: ASTNode) -> Optional[ASTNode]:
    return core.integrate_rational_factored_ast(node)


def r_derivative_factor_ast(node: ASTNode) -> Optional[ASTNode]:
    expr = core.simplify_ast(node)
    if isinstance(expr, BinOpNode) and expr.op == "/":
        du = core.derive_ast(expr.right)
        if du is not None:
            ratio = core.coefficient_ratio(expr.left, du)
            out = _ratio_times(ratio, build.ln_abs(core.simplify_ast(expr.right)))
            if out is not None:
                return out

        affine_den_exact = core._extract_single_affine_base_exact(expr.right)
        if affine_den_exact is not None:
            base, a_exact, c_exact, _ = affine_den_exact
            db = core.derive_ast(base)
            if db is not None:
                ratio = core.coefficient_ratio(expr.left, db)
                if isinstance(ratio, Fraction) and a_exact != 0:
                    return build.mul_coeff(
                        ratio / a_exact,
                        build.ln_abs(build.affine_ast(base, a_exact, c_exact)),
                    )

        affine_den = core._extract_single_affine_base(expr.right)
        if affine_den is not None:
            base, a, c, _ = affine_den
            db = core.derive_ast(base)
            if db is not None:
                ratio = core.coefficient_ratio(expr.left, db)
                if ratio is not None and abs(a) >= 1e-15:
                    arg = build.affine_ast(base, _fraction_from_float(a), _fraction_from_float(c))
                    return _ratio_times(ratio, build.ln_abs(arg), extra=Fraction(1) / _fraction_from_float(a))

    factors = core.flatten_mul(expr)
    if len(factors) < 2:
        return None

    for idx, factor in enumerate(factors):
        remaining = core.build_mul([*factors[:idx], *factors[idx + 1 :]])

        for func in ("exp", "sin", "cos"):
            call_match = core.match(factor, CallNode(func, core.pattern_var("U")))
            if call_match is None:
                continue
            u_node = call_match["U"]
            du = core.derive_ast(u_node)
            if du is None:
                continue
            ratio = core.coefficient_ratio(remaining, du)
            if ratio is None:
                continue

            u = core.simplify_ast(u_node)
            if func == "exp":
                return _ratio_times(ratio, CallNode("exp", u))
            if func == "sin":
                return _ratio_times(ratio, CallNode("cos", u), extra=Fraction(-1))
            return _ratio_times(ratio, CallNode("sin", u))

        ln_match = core.match(factor, CallNode("ln", core.pattern_var("U")))
        if ln_match is not None:
            u_node = ln_match["U"]
            du = core.derive_ast(u_node)
            if du is not None:
                ratio = core.coefficient_ratio(remaining, du)
                if ratio is not None:
                    u = core.simplify_ast(u_node)
                    inner = BinOpNode("-", BinOpNode("*", u, CallNode("ln", u)), u)
                    return _ratio_times(ratio, inner)

        pow_match = core.match(
            factor,
            BinOpNode("^", core.pattern_var("U"), core.pattern_var("N", kind="int")),
        )
        if pow_match is not None:
            n_node = pow_match["N"]
            if isinstance(n_node, NumberNode):
                n = int(n_node.value)
                u_node = pow_match["U"]
                if isinstance(u_node, SymbolNode) and u_node.name == "x":
                    continue
                du = core.derive_ast(u_node)
                if du is not None:
                    ratio = core.coefficient_ratio(remaining, du)
                    if ratio is not None:
                        u = core.simplify_ast(u_node)
                        if n == -1:
                            return _ratio_times(ratio, build.ln_abs(u))
                        return _ratio_times(
                            ratio,
                            BinOpNode("^", u, NumberNode(str(n + 1))),
                            extra=Fraction(1, n + 1),
                        )

    return None


def _linear_call_match(node: ASTNode, func: str) -> Optional[tuple]:
    n = core.simplify_ast(node)
    if not isinstance(n, CallNode) or n.func != func:
        return None
    return _linear_parts(n.arg)


def r_ln_quadratic_ast(node: ASTNode) -> Optional[ASTNode]:
    """Integrate ln(q) on q > 0 by completing the square and using parts."""
    if not isinstance(node, CallNode) or node.func != "ln":
        return None
    poly = core.quadratic_or_lower(node.arg)
    if not poly or 2 not in poly:
        return None

    # q = a*(t^2 + h), t = x + offset. Differentiating t*ln(q) - 2*x
    # leaves a correction of 2*h/(t^2 + h) to integrate.
    a = poly[2]
    offset = poly.get(1, Fraction(0)) / (2 * a)
    h = poly.get(0, Fraction(0)) / a - offset**2
    if a < 0 and h >= 0:
        return None  # q is never positive.
    t = build.linear_ast(Fraction(1), offset)
    terms = [BinOpNode("*", t, node), build.mul_coeff(Fraction(-2), SymbolNode("x"))]
    if h == 0:
        return build.sum_terms(terms)

    exact = _sqrt_fraction_exact(abs(h))
    root = (
        build.fraction_to_ast(exact) if exact is not None
        else CallNode("sqrt", build.fraction_to_ast(abs(h)))
    )
    if h > 0:
        if exact is not None:
            argument = build.linear_ast(1 / exact, offset / exact)
            correction = build.mul_coeff(2 * exact, CallNode("atan", argument))
        else:
            angle = CallNode("atan", BinOpNode("/", t, root))
            correction = build.mul_coeff(Fraction(2), BinOpNode("*", root, angle))
    else:
        ratio = BinOpNode("/", BinOpNode("+", t, root), BinOpNode("-", t, root))
        correction = build.mul_node(root, build.ln_abs(core.simplify_ast(ratio)))
    return build.sum_terms([*terms, correction])


def r_exp_linear_ast(node: ASTNode) -> Optional[ASTNode]:
    matched = _linear_call_match(node, "exp")
    if matched is None:
        return None
    a, arg = matched
    return build.mul_coeff(Fraction(1) / a, CallNode("exp", arg))


def r_sin_linear_ast(node: ASTNode) -> Optional[ASTNode]:
    matched = _linear_call_match(node, "sin")
    if matched is None:
        return None
    a, arg = matched
    return build.mul_coeff(Fraction(-1) / a, CallNode("cos", arg))


def r_cos_linear_ast(node: ASTNode) -> Optional[ASTNode]:
    matched = _linear_call_match(node, "cos")
    if matched is None:
        return None
    a, arg = matched
    return build.mul_coeff(Fraction(1) / a, CallNode("sin", arg))


def r_tan_linear_ast(node: ASTNode) -> Optional[ASTNode]:
    matched = _linear_call_match(node, "tan")
    if matched is None:
        return None
    a, arg = matched
    return build.mul_coeff(Fraction(-1) / a, build.ln_abs(CallNode("cos", arg)))


def r_cot_linear_ast(node: ASTNode) -> Optional[ASTNode]:
    matched = _linear_call_match(node, "cot")
    if matched is None:
        return None
    a, arg = matched
    return build.mul_coeff(Fraction(1) / a, build.ln_abs(CallNode("sin", arg)))


def _integrate_sin_cos_power(n: int, a: Fraction, b: Fraction, func: str) -> ASTNode:
    """Recursive power reduction for sin/cos(a*x+b)^n."""
    arg = build.linear_ast(a, b)
    if n == 0:
        return SymbolNode("x")
    if n == 1:
        if func == "sin":
            return build.mul_coeff(Fraction(-1) / a, CallNode("cos", arg))
        return build.mul_coeff(Fraction(1) / a, CallNode("sin", arg))
    if n == 2:
        half_x = build.mul_coeff(Fraction(1, 2), SymbolNode("x"))
        osc_coeff = Fraction(1, 4) / a
        if func == "sin":
            osc_coeff = -osc_coeff
        osc = build.mul_coeff(osc_coeff, CallNode("sin", build.linear_ast(2 * a, 2 * b)))
        return build.sum_terms([half_x, osc])

    power = BinOpNode("^", CallNode(func, arg), NumberNode(str(n - 1)))
    if func == "sin":
        first = build.mul_coeff(Fraction(-1) / (a * n), BinOpNode("*", power, CallNode("cos", arg)))
    else:
        first = build.mul_coeff(Fraction(1) / (a * n), BinOpNode("*", power, CallNode("sin", arg)))
    rest = _integrate_sin_cos_power(n - 2, a, b, func)
    second = build.scale_merged(Fraction(n - 1, n), rest)
    return build.sum_terms([first, second])


def _integrate_tan_cot_power(n: int, a: Fraction, arg: ASTNode, func: str) -> ASTNode:
    """Recursive reduction for tan/cot(a*x+b)^n; closed under tan/cot."""
    if n == 0:
        return SymbolNode("x")
    if n == 1:
        if func == "tan":
            return build.mul_coeff(Fraction(-1) / a, build.ln_abs(CallNode("cos", arg)))
        return build.mul_coeff(Fraction(1) / a, build.ln_abs(CallNode("sin", arg)))

    power: ASTNode = CallNode(func, arg)
    if n > 2:
        power = BinOpNode("^", CallNode(func, arg), NumberNode(str(n - 1)))
    coeff = Fraction(1) / (a * (n - 1))
    if func == "cot":
        coeff = -coeff
    first = build.mul_coeff(coeff, power)
    rest = _integrate_tan_cot_power(n - 2, a, arg, func)
    return build.sum_terms([first, UnaryNode("-", rest)])


def r_trig_power_ast(node: ASTNode) -> Optional[ASTNode]:
    """sin/cos/tan/cot(a*x+b)^n for integer n >= 2."""
    n = core.simplify_ast(node)
    if not isinstance(n, BinOpNode) or n.op != "^":
        return None
    power = core._as_int(core.simplify_ast(n.right))
    if power is None or power < 2:
        return None
    base = core.simplify_ast(n.left)
    if not isinstance(base, CallNode) or base.func not in {"sin", "cos", "tan", "cot"}:
        return None

    if base.func in {"tan", "cot"}:
        matched = _linear_parts(base.arg)
        if matched is None:
            return None
        a, arg = matched
        return _integrate_tan_cot_power(power, a, arg, base.func)

    pair = core._extract_linear_pair_exact(base.arg)
    if pair is None:
        return None
    a, b = pair
    if a == 0:
        return None
    return _integrate_sin_cos_power(power, a, b, base.func)


def r_exp_trig_product_ast(node: ASTNode) -> Optional[ASTNode]:
    """Cyclic integration by parts closed form for exp(a*x+b)*sin/cos(c*x+d)."""
    expr = core.simplify_ast(node)
    factors = core.flatten_mul(expr)
    if len(factors) != 2:
        return None

    for exp_f, trig_f in ((factors[0], factors[1]), (factors[1], factors[0])):
        if not isinstance(exp_f, CallNode) or exp_f.func != "exp":
            continue
        if not isinstance(trig_f, CallNode) or trig_f.func not in {"sin", "cos"}:
            continue
        ep = core._extract_linear_pair_exact(exp_f.arg)
        tp = core._extract_linear_pair_exact(trig_f.arg)
        if ep is None or tp is None:
            return None
        a, b = ep
        c, d = tp
        if a == 0 or c == 0:
            return None

        exp_arg = build.linear_ast(a, b)
        trig_arg = build.linear_ast(c, d)
        if trig_f.func == "sin":
            inner = BinOpNode(
                "-",
                build.mul_coeff(a, CallNode("sin", trig_arg)),
                build.mul_coeff(c, CallNode("cos", trig_arg)),
            )
        else:
            inner = BinOpNode(
                "+",
                build.mul_coeff(a, CallNode("cos", trig_arg)),
                build.mul_coeff(c, CallNode("sin", trig_arg)),
            )
        return build.mul_coeff(
            Fraction(1) / (a * a + c * c),
            BinOpNode("*", CallNode("exp", exp_arg), inner),
        )

    return None


def _half_trig_integral(func: str, alpha: Fraction, beta: Fraction, k: Fraction) -> Optional[ASTNode]:
    """k * integral of func(alpha*x+beta); None when not expressible, 0-node when zero."""
    if alpha == 0:
        if beta != 0:
            return None  # cos/sin of a nonzero constant: bail
        if func == "sin":
            return NumberNode("0")
        return build.mul_coeff(k, SymbolNode("x"))  # cos(0) == 1
    arg = build.linear_ast(alpha, beta)
    if func == "cos":
        return build.mul_coeff(k / alpha, CallNode("sin", arg))
    return build.mul_coeff(-k / alpha, CallNode("cos", arg))


def r_trig_product_ast(node: ASTNode) -> Optional[ASTNode]:
    """Product-to-sum for sin/cos(a1*x+b1) * sin/cos(a2*x+b2)."""
    expr = core.simplify_ast(node)
    factors = core.flatten_mul(expr)
    if len(factors) != 2:
        return None
    f1, f2 = factors
    if not isinstance(f1, CallNode) or f1.func not in {"sin", "cos"}:
        return None
    if not isinstance(f2, CallNode) or f2.func not in {"sin", "cos"}:
        return None

    # orient so a mixed product is (sin, cos): sin(u)cos(v) = (sin(u+v)+sin(u-v))/2
    if f1.func == "cos" and f2.func == "sin":
        f1, f2 = f2, f1
    p1 = core._extract_linear_pair_exact(f1.arg)
    p2 = core._extract_linear_pair_exact(f2.arg)
    if p1 is None or p2 is None:
        return None
    (a1, b1), (a2, b2) = p1, p2
    if a1 == 0 or a2 == 0:
        return None

    half = Fraction(1, 2)
    plus = (a1 + a2, b1 + b2)
    minus = (a1 - a2, b1 - b2)
    if f1.func == "sin" and f2.func == "sin":
        parts = [
            _half_trig_integral("cos", minus[0], minus[1], half),
            _half_trig_integral("cos", plus[0], plus[1], -half),
        ]
    elif f1.func == "cos" and f2.func == "cos":
        parts = [
            _half_trig_integral("cos", minus[0], minus[1], half),
            _half_trig_integral("cos", plus[0], plus[1], half),
        ]
    else:
        parts = [
            _half_trig_integral("sin", plus[0], plus[1], half),
            _half_trig_integral("sin", minus[0], minus[1], half),
        ]

    terms: List[ASTNode] = []
    for part in parts:
        if part is None:
            return None
        build.append_term(terms, part)
    return build.sum_terms(terms)


def _x_pow_node(n: int) -> ASTNode:
    if n == 1:
        return SymbolNode("x")
    return BinOpNode("^", SymbolNode("x"), NumberNode(str(n)))


def _integrate_x_pow_linear_call(n: int, a: Fraction, arg: ASTNode, func: str) -> ASTNode:
    """Recursive integration by parts for x^n * func(a*x+b), func in exp/sin/cos."""
    inv = Fraction(1) / a
    if n == 0:
        if func == "exp":
            return build.mul_coeff(inv, CallNode("exp", arg))
        if func == "sin":
            return build.mul_coeff(-inv, CallNode("cos", arg))
        return build.mul_coeff(inv, CallNode("sin", arg))

    recur_coeff = Fraction(n) * inv
    if func == "exp":
        first = build.mul_coeff(inv, BinOpNode("*", _x_pow_node(n), CallNode("exp", arg)))
        rest = _integrate_x_pow_linear_call(n - 1, a, arg, "exp")
        return build.sum_terms([first, UnaryNode("-", build.scale_merged(recur_coeff, rest))])
    if func == "sin":
        first = build.mul_coeff(-inv, BinOpNode("*", _x_pow_node(n), CallNode("cos", arg)))
        rest = _integrate_x_pow_linear_call(n - 1, a, arg, "cos")
        return build.sum_terms([first, build.scale_merged(recur_coeff, rest)])
    first = build.mul_coeff(inv, BinOpNode("*", _x_pow_node(n), CallNode("sin", arg)))
    rest = _integrate_x_pow_linear_call(n - 1, a, arg, "sin")
    return build.sum_terms([first, UnaryNode("-", build.scale_merged(recur_coeff, rest))])


def r_parts_x_pow_call_ast(node: ASTNode) -> Optional[ASTNode]:
    expr = core.simplify_ast(node)
    factors = core.flatten_mul(expr)
    if len(factors) != 2:
        return None

    for x_factor, call_factor in ((factors[0], factors[1]), (factors[1], factors[0])):
        n = core._x_power_from_node(x_factor)
        if n is None:
            continue
        if not isinstance(call_factor, CallNode) or call_factor.func not in {"exp", "sin", "cos"}:
            continue
        matched = _linear_parts(call_factor.arg)
        if matched is None:
            return None
        a, arg = matched
        return _integrate_x_pow_linear_call(n, a, arg, call_factor.func)

    return None


AST_RULES_PRIMARY: Sequence[RuleAstNode] = (
    r_derivative_factor_ast,
    r_radical_template_ast,
    r_exp_trig_product_ast,
    r_trig_product_ast,
    r_parts_x_pow_call_ast,
    r_rational_partial_fraction_ast,
    r_ln_quadratic_ast,
    r_exp_linear_ast,
    r_sin_linear_ast,
    r_cos_linear_ast,
    r_tan_linear_ast,
    r_cot_linear_ast,
    r_trig_power_ast,
    r_one_over_x_ast,
    r_one_over_linear_ast,
    r_linear_pow_ast,
    r_pow_ast,
    r_const_ast,
    r_c_times_f_ast,
)


__all__ = [
    "AST_RULES_PRIMARY",
    "r_derivative_factor_ast",
    "r_radical_template_ast",
    "r_rational_partial_fraction_ast",
    "r_ln_quadratic_ast",
    "r_const_ast",
    "r_exp_linear_ast",
    "r_sin_linear_ast",
    "r_cos_linear_ast",
    "r_tan_linear_ast",
    "r_cot_linear_ast",
    "r_trig_power_ast",
    "r_exp_trig_product_ast",
    "r_trig_product_ast",
    "r_parts_x_pow_call_ast",
    "r_pow_ast",
    "r_one_over_x_ast",
    "r_one_over_linear_ast",
    "r_linear_pow_ast",
    "r_c_times_f_ast",
]
