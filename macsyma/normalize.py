"""Algebraic normalization for AST expressions."""

from __future__ import annotations

from fractions import Fraction
import re
from typing import List, Optional, Sequence, Tuple

from .ast_nodes import ASTNode, BinOpNode, CallNode, NumberNode, RawTextNode, SymbolNode, UnaryNode
from .formatting import format_number, number_value


def _ast_to_string(node: ASTNode) -> str:
    from .core import ast_to_string

    return ast_to_string(node)


def _parse_simple_rational_text(text: str) -> Optional[Fraction]:
    token = text.strip()
    if re.fullmatch(r"-?\d+", token):
        return Fraction(int(token), 1)

    match = re.fullmatch(r"(-?\d+)/(\d+)", token)
    if match is None:
        return None

    numerator = int(match.group(1))
    denominator = int(match.group(2))
    if denominator == 0:
        return None
    return Fraction(numerator, denominator)


def _fraction_to_ast(value: Fraction) -> ASTNode:
    if value == 0:
        return NumberNode("0")
    if value.denominator == 1:
        return NumberNode(str(value.numerator))
    num = NumberNode(str(abs(value.numerator)))
    den = NumberNode(str(value.denominator))
    frac: ASTNode = BinOpNode("/", num, den)
    if value < 0:
        frac = UnaryNode("-", frac)
    return frac


def _as_number(node: ASTNode) -> Optional[float]:
    if isinstance(node, NumberNode):
        return number_value(node.value)
    return None


def _is_int_number(node: ASTNode) -> bool:
    return isinstance(node, NumberNode) and re.fullmatch(r"-?\d+", node.value) is not None


def _as_int(node: ASTNode) -> Optional[int]:
    if not _is_int_number(node):
        return None
    return int(node.value) if isinstance(node, NumberNode) else None


def _as_exact_fraction(node: ASTNode) -> Optional[Fraction]:
    n = simplify_ast(node)
    if isinstance(n, NumberNode):
        return _parse_simple_rational_text(n.value)

    if isinstance(n, UnaryNode):
        inner = _as_exact_fraction(n.operand)
        if inner is None:
            return None
        if n.op == "+":
            return inner
        if n.op == "-":
            return -inner
        return None

    if not isinstance(n, BinOpNode):
        return None

    if n.op == "^":
        base = _as_exact_fraction(n.left)
        exp = _as_int(simplify_ast(n.right))
        if base is None or exp is None:
            return None
        if exp < 0 and base == 0:
            return None
        return base**exp

    left = _as_exact_fraction(n.left)
    right = _as_exact_fraction(n.right)
    if left is None or right is None:
        return None

    if n.op == "+":
        return left + right
    if n.op == "-":
        return left - right
    if n.op == "*":
        return left * right
    if n.op == "/":
        if right == 0:
            return None
        return left / right
    return None


def _snap_float(v: float) -> float:
    rounded = round(v)
    if abs(v - rounded) < 1e-12:
        return float(rounded)
    return v


def _make_number(v: float) -> NumberNode:
    v = _snap_float(v)
    if abs(v) < 1e-15:
        return NumberNode("0")
    abs_v = abs(v)
    raw = f"{v:.15e}" if (0 < abs_v <= 1e-3 or abs_v >= 1e6) else f"{v:.15g}"
    return NumberNode(format_number(raw))


def _collect_mul_nodes(node: ASTNode, out: List[ASTNode]) -> None:
    if isinstance(node, UnaryNode):
        if node.op == "+":
            _collect_mul_nodes(node.operand, out)
            return
        if node.op == "-":
            out.append(NumberNode("-1"))
            _collect_mul_nodes(node.operand, out)
            return

    if isinstance(node, BinOpNode) and node.op == "*":
        _collect_mul_nodes(node.left, out)
        _collect_mul_nodes(node.right, out)
        return

    out.append(node)


def _collect_add_terms(node: ASTNode, out: List[Tuple[int, ASTNode]], sign: int = 1) -> None:
    if isinstance(node, UnaryNode):
        if node.op == "+":
            _collect_add_terms(node.operand, out, sign)
            return
        if node.op == "-":
            _collect_add_terms(node.operand, out, -sign)
            return

    if isinstance(node, BinOpNode) and node.op == "+":
        _collect_add_terms(node.left, out, sign)
        _collect_add_terms(node.right, out, sign)
        return

    if isinstance(node, BinOpNode) and node.op == "-":
        _collect_add_terms(node.left, out, sign)
        _collect_add_terms(node.right, out, -sign)
        return

    out.append((sign, node))


def _split_coeff_and_base(node: ASTNode) -> Tuple[float, ASTNode]:
    n = simplify_ast(node)
    num = _as_number(n)
    if num is not None:
        return num, NumberNode("1")

    if isinstance(n, BinOpNode) and n.op == "/":
        den = _as_number(n.right)
        if den is not None and den != 0:
            c, b = _split_coeff_and_base(n.left)
            return c / den, b

    factors: List[ASTNode] = []
    _collect_mul_nodes(n, factors)
    coeff = 1.0
    bases: List[ASTNode] = []
    for factor in factors:
        fv = _as_number(factor)
        if fv is not None:
            coeff *= fv
        else:
            bases.append(factor)
    base = build_mul(bases) if bases else NumberNode("1")
    return coeff, base


def _split_coeff_and_base_exact(node: ASTNode) -> Optional[Tuple[Fraction, ASTNode]]:
    n = simplify_ast(node)
    num = _as_exact_fraction(n)
    if num is not None:
        return num, NumberNode("1")

    if isinstance(n, BinOpNode) and n.op == "/":
        den = _as_exact_fraction(n.right)
        if den is not None and den != 0:
            left = _split_coeff_and_base_exact(n.left)
            if left is None:
                return None
            coeff, base = left
            return coeff / den, base

    factors: List[ASTNode] = []
    _collect_mul_nodes(n, factors)
    coeff = Fraction(1, 1)
    bases: List[ASTNode] = []
    for factor in factors:
        fv = _as_exact_fraction(factor)
        if fv is not None:
            coeff *= fv
        elif _as_number(factor) is not None:
            return None
        else:
            bases.append(factor)
    base = build_mul(bases) if bases else NumberNode("1")
    return coeff, base


def _build_term_with_abs_coeff(base: ASTNode, abs_coeff: float) -> ASTNode:
    if ast_equiv(base, NumberNode("1")):
        return _make_number(abs_coeff)
    if abs(abs_coeff - 1.0) < 1e-12:
        return base
    return simplify_ast(BinOpNode("*", _make_number(abs_coeff), base))


def _build_term_with_abs_coeff_exact(base: ASTNode, abs_coeff: Fraction) -> ASTNode:
    if ast_equiv(base, NumberNode("1")):
        return _fraction_to_ast(abs_coeff)
    if abs_coeff == 1:
        return base
    return BinOpNode("*", _fraction_to_ast(abs_coeff), base)


def simplify_ast(node: ASTNode) -> ASTNode:
    if isinstance(node, (NumberNode, SymbolNode, RawTextNode)):
        if isinstance(node, NumberNode):
            return NumberNode(format_number(node.value))
        return node

    if isinstance(node, CallNode):
        return CallNode(node.func, simplify_ast(node.arg))

    if isinstance(node, UnaryNode):
        operand = simplify_ast(node.operand)
        if node.op == "+":
            return operand
        if isinstance(operand, NumberNode):
            if operand.value.startswith("-"):
                return NumberNode(operand.value[1:])
            return NumberNode(format_number(f"-{operand.value}"))
        if isinstance(operand, UnaryNode) and operand.op == "-":
            return simplify_ast(operand.operand)
        return UnaryNode("-", operand)

    if not isinstance(node, BinOpNode):
        return node

    left = simplify_ast(node.left)
    right = simplify_ast(node.right)
    ln = _as_number(left)
    rn = _as_number(right)

    if node.op in {"+", "-"}:
        signed_terms: List[Tuple[int, ASTNode]] = []
        _collect_add_terms(left, signed_terms, 1)
        _collect_add_terms(right, signed_terms, 1 if node.op == "+" else -1)

        exact_merged: dict[str, Tuple[ASTNode, Fraction, int]] = {}
        exact_ok = True
        for idx, (sign, term) in enumerate(signed_terms):
            split = _split_coeff_and_base_exact(term)
            if split is None:
                exact_ok = False
                break
            coeff, base = split
            key = _ast_to_string(base)
            delta = coeff if sign > 0 else -coeff
            if key not in exact_merged:
                exact_merged[key] = (base, delta, idx)
            else:
                prev_base, prev_coeff, first_idx = exact_merged[key]
                exact_merged[key] = (prev_base, prev_coeff + delta, first_idx)

        result_terms: List[Tuple[int, ASTNode]] = []
        if exact_ok:
            ordered_exact = sorted(exact_merged.values(), key=lambda item: item[2])
            for base, coeff, _ in ordered_exact:
                if coeff == 0:
                    continue
                sign = 1 if coeff > 0 else -1
                term = _build_term_with_abs_coeff_exact(base, abs(coeff))
                result_terms.append((sign, term))
        else:
            merged: dict[str, Tuple[ASTNode, float, int]] = {}
            for idx, (sign, term) in enumerate(signed_terms):
                coeff, base = _split_coeff_and_base(term)
                key = _ast_to_string(base)
                delta = sign * coeff
                if key not in merged:
                    merged[key] = (base, delta, idx)
                else:
                    prev_base, prev_coeff, first_idx = merged[key]
                    merged[key] = (prev_base, prev_coeff + delta, first_idx)

            ordered = sorted(merged.values(), key=lambda item: item[2])
            for base, coeff, _ in ordered:
                if abs(coeff) < 1e-12:
                    continue
                sign = 1 if coeff > 0 else -1
                term = _build_term_with_abs_coeff(base, abs(coeff))
                result_terms.append((sign, term))

        if not result_terms:
            return NumberNode("0")

        out = result_terms[0][1]
        if result_terms[0][0] < 0:
            out = UnaryNode("-", out)
        for sign, term in result_terms[1:]:
            if sign > 0:
                out = BinOpNode("+", out, term)
            else:
                out = BinOpNode("-", out, term)
        return out

    if node.op == "*":
        factors: List[ASTNode] = []
        _collect_mul_nodes(left, factors)
        _collect_mul_nodes(right, factors)

        exact_coeff = Fraction(1, 1)
        exact_factor_map: dict[str, Tuple[ASTNode, int, int]] = {}
        exact_order = 0
        exact_ok = True
        for factor in factors:
            # Preserve a non-numeric denominator as an AST base while moving an
            # exact numeric numerator into the shared coefficient.  This lets
            # products such as ``1/2 * (2/sqrt(q))`` normalize to
            # ``1/sqrt(q)`` instead of leaving a cosmetically different but
            # mathematically equal derivative.
            if (
                isinstance(factor, BinOpNode)
                and factor.op == "/"
                and _as_exact_fraction(factor.right) is None
            ):
                numerator = _as_exact_fraction(factor.left)
                if numerator is not None:
                    exact_coeff *= numerator
                    bases_inverse = BinOpNode("/", NumberNode("1"), factor.right)
                    base = simplify_ast(bases_inverse)
                    key = _ast_to_string(base)
                    if key not in exact_factor_map:
                        exact_factor_map[key] = (base, 1, exact_order)
                        exact_order += 1
                    else:
                        prev_base, prev_exp, first_idx = exact_factor_map[key]
                        exact_factor_map[key] = (prev_base, prev_exp + 1, first_idx)
                    continue
            exact_num = _as_exact_fraction(factor)
            if exact_num is not None:
                exact_coeff *= exact_num
                continue
            if _as_number(factor) is not None:
                exact_ok = False
                break

            base = factor
            exp = 1
            if isinstance(factor, BinOpNode) and factor.op == "^" and _is_int_number(factor.right):
                base = simplify_ast(factor.left)
                exp = int(factor.right.value)

            key = _ast_to_string(base)
            if key not in exact_factor_map:
                exact_factor_map[key] = (base, exp, exact_order)
                exact_order += 1
            else:
                prev_base, prev_exp, first_idx = exact_factor_map[key]
                exact_factor_map[key] = (prev_base, prev_exp + exp, first_idx)

        if exact_ok:
            if exact_coeff == 0:
                return NumberNode("0")

            ordered_factors = sorted(exact_factor_map.values(), key=lambda item: item[2])
            rebuilt: List[ASTNode] = []
            for base, exp, _ in ordered_factors:
                if exp == 0:
                    continue
                if exp == 1:
                    rebuilt.append(base)
                else:
                    rebuilt.append(BinOpNode("^", base, NumberNode(str(exp))))

            if not rebuilt:
                return _fraction_to_ast(exact_coeff)

            product = rebuilt[0]
            for factor in rebuilt[1:]:
                product = BinOpNode("*", product, factor)

            if exact_coeff == 1:
                return product
            if exact_coeff == -1:
                return UnaryNode("-", product)
            return BinOpNode("*", _fraction_to_ast(exact_coeff), product)

        coeff = 1.0
        factor_map: dict[str, Tuple[ASTNode, int, int]] = {}
        order = 0
        for factor in factors:
            num = _as_number(factor)
            if num is not None:
                coeff *= num
                continue

            base = factor
            exp = 1
            if isinstance(factor, BinOpNode) and factor.op == "^" and _is_int_number(factor.right):
                base = simplify_ast(factor.left)
                exp = int(factor.right.value)

            key = _ast_to_string(base)
            if key not in factor_map:
                factor_map[key] = (base, exp, order)
                order += 1
            else:
                prev_base, prev_exp, first_idx = factor_map[key]
                factor_map[key] = (prev_base, prev_exp + exp, first_idx)

        if abs(coeff) < 1e-15:
            return NumberNode("0")

        ordered_factors = sorted(factor_map.values(), key=lambda item: item[2])
        rebuilt: List[ASTNode] = []
        for base, exp, _ in ordered_factors:
            if exp == 0:
                continue
            if exp == 1:
                rebuilt.append(base)
            else:
                rebuilt.append(BinOpNode("^", base, NumberNode(str(exp))))

        if not rebuilt:
            return _make_number(coeff)

        product = rebuilt[0]
        for factor in rebuilt[1:]:
            product = BinOpNode("*", product, factor)

        if abs(coeff - 1.0) < 1e-12:
            return product
        if abs(coeff + 1.0) < 1e-12:
            return UnaryNode("-", product)
        return BinOpNode("*", _make_number(coeff), product)

    if node.op == "/":
        if ln == 0:
            return NumberNode("0")
        if rn == 1:
            return left
        exact_left = _as_exact_fraction(left)
        exact_right = _as_exact_fraction(right)
        if exact_left is not None and exact_right is not None and exact_right != 0:
            return _fraction_to_ast(exact_left / exact_right)
        if ln is not None and rn is not None and rn != 0:
            return _make_number(ln / rn)
        return BinOpNode("/", left, right)

    if node.op == "^":
        if rn == 1:
            return left
        if rn == 0:
            return NumberNode("1")
        if ln is not None and rn is not None and abs(rn - round(rn)) < 1e-12:
            exp = int(round(rn))
            try:
                return _make_number(ln**exp)
            except (OverflowError, ValueError):
                pass
        return BinOpNode("^", left, right)

    return BinOpNode(node.op, left, right)


def ast_equiv(a: ASTNode, b: ASTNode) -> bool:
    return _ast_to_string(simplify_ast(a)) == _ast_to_string(simplify_ast(b))


def flatten_mul(node: ASTNode) -> List[ASTNode]:
    n = simplify_ast(node)
    out: List[ASTNode] = []
    _collect_mul_nodes(n, out)
    return out


def build_mul(factors: Sequence[ASTNode]) -> ASTNode:
    if not factors:
        return NumberNode("1")
    out = factors[0]
    for factor in factors[1:]:
        out = BinOpNode("*", out, factor)
    return simplify_ast(out)


__all__ = [
    "simplify_ast",
    "flatten_mul",
    "build_mul",
    "ast_equiv",
    "_as_number",
    "_as_exact_fraction",
    "_is_int_number",
    "_snap_float",
    "_make_number",
    "_collect_mul_nodes",
    "_collect_add_terms",
    "_split_coeff_and_base",
    "_split_coeff_and_base_exact",
]
