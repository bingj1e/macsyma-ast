"""Mini symbolic integrator using rule-based transformations."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from fractions import Fraction
import re
from typing import Callable, Dict, List, Literal, Optional, Sequence, Tuple

from .ast_nodes import (
    ASTNode,
    BinOpNode,
    CallNode,
    NumberNode,
    ParseError,
    PatternVar,
    RawTextNode,
    SymbolNode,
    Token,
    UnaryNode,
)
from .polynomial import (
    Poly,
    poly_add,
    poly_degree,
    poly_gcd,
    poly_mul,
    poly_normalize,
    poly_pow,
    poly_sub,
)


NUM = r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?"
SIGNED_OFFSET = r"[+-](?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?"
NUM_UNSIGNED_RE = re.compile(r"(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?")

Rule = Callable[[str], str]
RuleAstNode = Callable[["ASTNode"], Optional["ASTNode"]]
OutputMode = Literal["compat", "norm"]

PatternNode = ASTNode | PatternVar
MatchBindings = Dict[str, ASTNode]


def tokenize(expr: str) -> List[Token]:
    from .parser import tokenize as impl

    return impl(expr)


def parse_ast(expr: str) -> Optional[ASTNode]:
    from .parser import parse_ast as impl

    return impl(expr)


def last_engine_path() -> str:
    from .engine import last_engine_path as impl

    return impl()


def _set_last_engine_path(path: str) -> None:
    from .engine import _set_last_engine_path as impl

    impl(path)


def pattern_var(name: str, kind: str = "any", func: Optional[str] = None) -> PatternVar:
    return PatternVar(name=name, kind=kind, func=func)


def _pattern_var_accepts(node: ASTNode, var: PatternVar) -> bool:
    kind = var.kind
    if kind == "any":
        if var.func is None:
            return True
        return isinstance(node, CallNode) and node.func == var.func
    if kind == "number":
        return _as_number(node) is not None
    if kind == "int":
        return isinstance(node, NumberNode) and re.fullmatch(r"-?\d+", node.value) is not None
    if kind == "symbol":
        return isinstance(node, SymbolNode)
    if kind == "call":
        if not isinstance(node, CallNode):
            return False
        if var.func is None:
            return True
        return node.func == var.func
    return False


def _flatten_binop(node: ASTNode, op: str) -> List[ASTNode]:
    n = simplify_ast(node)
    if not isinstance(n, BinOpNode) or n.op != op:
        return [n]
    out: List[ASTNode] = []
    stack = [n]
    while stack:
        cur = stack.pop()
        if isinstance(cur, BinOpNode) and cur.op == op:
            stack.append(cur.right)
            stack.append(cur.left)
        else:
            out.append(simplify_ast(cur))
    return out


def _match_commutative_ac_lite(node: ASTNode, pattern: BinOpNode, bindings: MatchBindings) -> bool:
    n = simplify_ast(node)
    if not isinstance(n, BinOpNode) or n.op != pattern.op:
        return False

    # Binary swap fallback.
    left_first = dict(bindings)
    if _match_with_bindings(n.left, pattern.left, left_first) and _match_with_bindings(n.right, pattern.right, left_first):
        bindings.clear()
        bindings.update(left_first)
        return True

    right_first = dict(bindings)
    if _match_with_bindings(n.left, pattern.right, right_first) and _match_with_bindings(n.right, pattern.left, right_first):
        bindings.clear()
        bindings.update(right_first)
        return True

    # AC-lite for one-side variable capture on flattened * / +.
    terms_node = _flatten_binop(n, pattern.op)
    terms_pat = _flatten_binop(pattern, pattern.op)
    if len(terms_pat) != 2:
        return False
    var_idx = None
    if isinstance(terms_pat[0], PatternVar):
        var_idx = 0
    elif isinstance(terms_pat[1], PatternVar):
        var_idx = 1
    if var_idx is None:
        return False

    var_pat = terms_pat[var_idx]
    fixed_pat = terms_pat[1 - var_idx]
    assert isinstance(var_pat, PatternVar)

    for idx, term in enumerate(terms_node):
        local = dict(bindings)
        if not _match_with_bindings(term, fixed_pat, local):
            continue
        rest = [terms_node[i] for i in range(len(terms_node)) if i != idx]
        if not rest:
            captured: ASTNode = NumberNode("1") if pattern.op == "*" else NumberNode("0")
        else:
            captured = rest[0]
            for extra in rest[1:]:
                captured = BinOpNode(pattern.op, captured, extra)
            captured = simplify_ast(captured)
        if not _pattern_var_accepts(captured, var_pat):
            continue
        bound = local.get(var_pat.name)
        if bound is None:
            local[var_pat.name] = captured
        elif not ast_equiv(bound, captured):
            continue
        bindings.clear()
        bindings.update(local)
        return True
    return False


def _match_with_bindings(node: ASTNode, pattern: PatternNode, bindings: MatchBindings) -> bool:
    n = simplify_ast(node)
    if isinstance(pattern, PatternVar):
        if not _pattern_var_accepts(n, pattern):
            return False
        bound = bindings.get(pattern.name)
        if bound is None:
            bindings[pattern.name] = n
            return True
        return ast_equiv(bound, n)

    if isinstance(pattern, NumberNode):
        return isinstance(n, NumberNode) and format_number(n.value) == format_number(pattern.value)
    if isinstance(pattern, SymbolNode):
        return isinstance(n, SymbolNode) and n.name == pattern.name
    if isinstance(pattern, UnaryNode):
        if not isinstance(n, UnaryNode) or n.op != pattern.op:
            return False
        return _match_with_bindings(n.operand, pattern.operand, bindings)
    if isinstance(pattern, BinOpNode):
        if not isinstance(n, BinOpNode) or n.op != pattern.op:
            return False
        if pattern.op in {"+", "*"}:
            return _match_commutative_ac_lite(n, pattern, bindings)
        if not _match_with_bindings(n.left, pattern.left, bindings):
            return False
        return _match_with_bindings(n.right, pattern.right, bindings)
    if isinstance(pattern, CallNode):
        if not isinstance(n, CallNode) or n.func != pattern.func:
            return False
        return _match_with_bindings(n.arg, pattern.arg, bindings)
    return False


def match(node: ASTNode, pattern: PatternNode) -> Optional[MatchBindings]:
    bindings: MatchBindings = {}
    if _match_with_bindings(node, pattern, bindings):
        return bindings
    return None


def _node_prec(node: ASTNode) -> int:
    if isinstance(node, BinOpNode):
        if node.op in {"+", "-"}:
            return 1
        if node.op in {"*", "/"}:
            return 2
        if node.op == "^":
            return 3
    if isinstance(node, UnaryNode):
        return 4
    if isinstance(node, RawTextNode):
        return 5
    return 5


def _render_child(parent_op: str, child: ASTNode, *, is_right: bool) -> str:
    return _wrap_child(parent_op, child, ast_to_string(child), is_right=is_right)


def _wrap_child(parent_op: str, child: ASTNode, out: str, *, is_right: bool) -> str:
    cp = _node_prec(child)
    pp = 1 if parent_op in {"+", "-"} else 2 if parent_op in {"*", "/"} else 3

    need = cp < pp
    # Unary minus binds less tightly than exponentiation in the parser.
    if parent_op == "^" and not is_right and isinstance(child, (UnaryNode, NumberNode)):
        need = out.startswith("-")
    if isinstance(child, BinOpNode):
        if parent_op == "-" and is_right and child.op in {"+", "-"}:
            need = True
        if parent_op == "/" and is_right and child.op in {"+", "-", "*", "/"}:
            need = True
        if parent_op == "^" and not is_right and child.op == "^":
            need = True
        if parent_op == "^" and is_right and child.op in {"+", "-", "*", "/"}:
            need = True
    return f"({out})" if need else out


def ast_to_string(node: ASTNode) -> str:
    if isinstance(node, NumberNode):
        return node.value
    if isinstance(node, SymbolNode):
        return node.name
    if isinstance(node, RawTextNode):
        return node.text
    if isinstance(node, UnaryNode):
        if node.op == "+":
            return ast_to_string(node.operand)
        inner = ast_to_string(node.operand)
        if _node_prec(node.operand) < _node_prec(node):
            inner = f"({inner})"
        return f"-{inner}"
    if isinstance(node, BinOpNode):
        left = _render_child(node.op, node.left, is_right=False)
        right = _render_child(node.op, node.right, is_right=True)
        return f"{left}{node.op}{right}"
    if isinstance(node, CallNode):
        return f"{node.func}({ast_to_string(node.arg)})"
    raise TypeError(f"unsupported node type: {type(node)}")


def _replace_ln_abs_bars(text: str) -> str:
    out = text
    while True:
        m = re.search(r"ln\|([^|]+)\|", out)
        if not m:
            break
        inner = m.group(1)
        out = out[: m.start()] + f"ln(abs({inner}))" + out[m.end() :]
    return out


def _parse_output_node(text: str) -> ASTNode:
    converted = _replace_ln_abs_bars(text)
    tree = parse_ast(converted)
    if tree is not None:
        return tree
    return RawTextNode(text)


def _is_ln_abs(node: ASTNode) -> Optional[ASTNode]:
    n = simplify_ast(node)
    if not isinstance(n, CallNode) or n.func != "ln":
        return None
    arg = simplify_ast(n.arg)
    if isinstance(arg, CallNode) and arg.func == "abs":
        return arg.arg
    return None


def _render_child_mode(parent_op: str, child: ASTNode, *, is_right: bool, mode: OutputMode) -> str:
    return _wrap_child(parent_op, child, ast_to_string_mode(child, mode), is_right=is_right)


def _strip_unary_minus(node: ASTNode) -> Optional[ASTNode]:
    n = simplify_ast(node)
    if isinstance(n, UnaryNode) and n.op == "-":
        return n.operand
    if isinstance(n, NumberNode) and n.value.startswith("-"):
        body = n.value[1:] or "0"
        return NumberNode(body)
    if isinstance(n, BinOpNode) and n.op == "*":
        left_neg = _strip_unary_minus(n.left)
        if left_neg is not None:
            if ast_equiv(left_neg, NumberNode("1")):
                return n.right
            return BinOpNode("*", left_neg, n.right)
        right_neg = _strip_unary_minus(n.right)
        if right_neg is not None:
            if ast_equiv(right_neg, NumberNode("1")):
                return n.left
            return BinOpNode("*", n.left, right_neg)
        if isinstance(n.left, NumberNode) and n.left.value.startswith("-"):
            left_abs = NumberNode(n.left.value[1:] or "0")
            if left_abs.value == "1":
                return n.right
            return BinOpNode("*", left_abs, n.right)
        if isinstance(n.right, NumberNode) and n.right.value.startswith("-"):
            right_abs = NumberNode(n.right.value[1:] or "0")
            if right_abs.value == "1":
                return n.left
            return BinOpNode("*", n.left, right_abs)
    return None


def ast_to_string_mode(node: ASTNode, mode: OutputMode) -> str:
    if isinstance(node, RawTextNode):
        if mode == "compat":
            return node.text
        parsed = _parse_output_node(node.text)
        return ast_to_string_mode(parsed, mode) if not isinstance(parsed, RawTextNode) else node.text

    if isinstance(node, NumberNode):
        return node.value
    if isinstance(node, SymbolNode):
        return node.name
    if isinstance(node, UnaryNode):
        if node.op == "+":
            return ast_to_string_mode(node.operand, mode)
        inner = ast_to_string_mode(node.operand, mode)
        if _node_prec(node.operand) < _node_prec(node):
            inner = f"({inner})"
        return f"-{inner}"
    if isinstance(node, BinOpNode):
        neg_right = _strip_unary_minus(node.right)
        if node.op == "+" and neg_right is not None:
            left = _render_child_mode("+", node.left, is_right=False, mode=mode)
            right = _render_child_mode("-", neg_right, is_right=True, mode=mode)
            return f"{left}-{right}"
        if node.op == "-" and neg_right is not None:
            left = _render_child_mode("-", node.left, is_right=False, mode=mode)
            right = _render_child_mode("+", neg_right, is_right=True, mode=mode)
            return f"{left}+{right}"
        left = _render_child_mode(node.op, node.left, is_right=False, mode=mode)
        right = _render_child_mode(node.op, node.right, is_right=True, mode=mode)
        return f"{left}{node.op}{right}"
    if isinstance(node, CallNode):
        if mode == "compat":
            ln_inner = _is_ln_abs(node)
            if ln_inner is not None:
                return f"ln|{ast_to_string_mode(ln_inner, mode)}|"
        return f"{node.func}({ast_to_string_mode(node.arg, mode)})"
    raise TypeError(f"unsupported node type: {type(node)}")


def format_signed_terms_mode(terms: Sequence[Tuple[int, ASTNode]], mode: OutputMode) -> str:
    if mode == "compat":
        return format_signed_terms([(sign, ast_to_string_mode(expr, "compat")) for sign, expr in terms])

    # Stable normalized output: sort rendered terms and remove display spaces.
    rendered: List[Tuple[int, str]] = [(sign, ast_to_string_mode(expr, "norm")) for sign, expr in terms]
    rendered = sorted(rendered, key=lambda item: (item[1], item[0]))
    out = format_signed_terms(rendered)
    return out.replace(" ", "")


def number_value(s: str) -> Optional[float]:
    from .formatting import number_value as impl

    return impl(s)


def format_number(s: str) -> str:
    from .formatting import format_number as impl

    return impl(s)


def _fraction_from_number_token(token: str) -> Fraction:
    s = format_number(token)
    try:
        return Fraction(s)
    except ValueError:
        try:
            return Fraction(Decimal(s))
        except (InvalidOperation, ValueError) as exc:
            raise ValueError(f"invalid numeric token for Fraction: {token}") from exc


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


def _fraction_plain_string(value: Fraction) -> str:
    if value.denominator == 1:
        return str(value.numerator)
    return f"{value.numerator}/{value.denominator}"


def _fraction_factor_string(value: Fraction) -> str:
    if value.denominator == 1:
        return str(value.numerator)

    text = f"{abs(value.numerator)}/{value.denominator}"
    if value < 0:
        return f"-({text})"
    return f"({text})"


def _fraction_signed_offset(value: Fraction) -> str:
    if value == 0:
        return ""
    sign = "+" if value > 0 else "-"
    return f"{sign}{_fraction_plain_string(abs(value))}"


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


def _poly_term_ast(coeff: Fraction, degree: int) -> ASTNode:
    if degree < 0:
        raise ValueError("degree must be non-negative")
    base: ASTNode
    if degree == 0:
        base = NumberNode("1")
    elif degree == 1:
        base = SymbolNode("x")
    else:
        base = BinOpNode("^", SymbolNode("x"), NumberNode(str(degree)))

    if degree == 0:
        return _fraction_to_ast(coeff)
    if coeff == 1:
        return base
    if coeff == -1:
        return UnaryNode("-", base)
    return BinOpNode("*", _fraction_to_ast(coeff), base)


def poly_from_ast(node: ASTNode) -> Optional[Poly]:
    return _poly_from_ast(simplify_ast(node), max_degree=None)


def quadratic_or_lower(node: ASTNode) -> Optional[Poly]:
    """Read a polynomial of degree at most two without erasing domain holes."""
    return _poly_from_ast(node, max_degree=2)


def _poly_from_ast(n: ASTNode, max_degree: Optional[int]) -> Optional[Poly]:
    if isinstance(n, NumberNode):
        return poly_normalize({0: _fraction_from_number_token(n.value)})
    if isinstance(n, SymbolNode):
        if n.name == "x":
            return {1: Fraction(1)}
        return None
    if isinstance(n, RawTextNode):
        return None
    if isinstance(n, UnaryNode):
        inner = _poly_from_ast(n.operand, max_degree)
        if inner is None:
            return None
        if n.op == "+":
            return inner
        if n.op == "-":
            return {deg: -coeff for deg, coeff in inner.items()}
        return None
    if isinstance(n, BinOpNode):
        left = _poly_from_ast(n.left, max_degree)
        right = _poly_from_ast(n.right, max_degree)
        if left is None or right is None:
            return None
        if n.op == "+":
            return poly_add(left, right)
        if n.op == "-":
            return poly_sub(left, right)
        if n.op == "*":
            if max_degree is not None and poly_degree(left) + poly_degree(right) > max_degree:
                return None
            return poly_mul(left, right)
        if n.op == "/":
            if poly_degree(right) != 0:
                return None
            c = right.get(0, Fraction(0))
            if c == 0:
                return None
            return {deg: coeff / c for deg, coeff in left.items()}
        if n.op == "^":
            if poly_degree(right) != 0:
                return None
            exp = right.get(0, Fraction(0))
            if exp.denominator != 1:
                return None
            k = int(exp)
            if k < 0:
                return None
            # Reject a large power before expanding even a constant base.
            if max_degree is not None and k * max(1, poly_degree(left)) > max_degree:
                return None
            return poly_pow(left, k)
    return None


def poly_to_ast(poly: Poly) -> ASTNode:
    p = poly_normalize(poly)
    if not p:
        return NumberNode("0")
    terms: List[ASTNode] = []
    for degree in sorted(p.keys(), reverse=True):
        coeff = p[degree]
        terms.append(_poly_term_ast(coeff, degree))

    out = terms[0]
    for term in terms[1:]:
        if isinstance(term, UnaryNode) and term.op == "-":
            out = BinOpNode("-", out, term.operand)
        elif isinstance(term, NumberNode) and term.value.startswith("-"):
            out = BinOpNode("-", out, NumberNode(term.value[1:]))
        else:
            out = BinOpNode("+", out, term)
    return out


def extract_linear_factors_from_ast(node: ASTNode) -> Optional[List[Tuple[Fraction, Fraction, int]]]:
    from .rational import extract_linear_factors_from_ast as impl

    return impl(node)


def partial_fraction_decompose_factored(
    numerator: Poly, factors: Sequence[Tuple[Fraction, Fraction, int]]
) -> Optional[Tuple[Poly, List[Tuple[Fraction, Fraction, int, Fraction]]]]:
    from .rational import partial_fraction_decompose_factored as impl

    return impl(numerator, factors)


def integrate_rational_factored_ast(node: ASTNode) -> Optional[ASTNode]:
    from .rational import integrate_rational_factored_ast as impl

    return impl(node)


def _as_number(node: ASTNode) -> Optional[float]:
    from .normalize import _as_number as impl

    return impl(node)


def _as_exact_fraction(node: ASTNode) -> Optional[Fraction]:
    from .normalize import _as_exact_fraction as impl

    return impl(node)


def _is_int_number(node: ASTNode) -> bool:
    from .normalize import _is_int_number as impl

    return impl(node)


def _snap_float(v: float) -> float:
    from .normalize import _snap_float as impl

    return impl(v)


def _make_number(v: float) -> NumberNode:
    from .normalize import _make_number as impl

    return impl(v)


def _collect_mul_nodes(node: ASTNode, out: List[ASTNode]) -> None:
    from .normalize import _collect_mul_nodes as impl

    impl(node, out)


def _collect_add_terms(node: ASTNode, out: List[Tuple[int, ASTNode]], sign: int = 1) -> None:
    from .normalize import _collect_add_terms as impl

    impl(node, out, sign)


def _split_coeff_and_base(node: ASTNode) -> Tuple[float, ASTNode]:
    from .normalize import _split_coeff_and_base as impl

    return impl(node)


def _split_coeff_and_base_exact(node: ASTNode) -> Optional[Tuple[Fraction, ASTNode]]:
    from .normalize import _split_coeff_and_base_exact as impl

    return impl(node)


def simplify_ast(node: ASTNode) -> ASTNode:
    from .normalize import simplify_ast as impl

    return impl(node)


def ast_equiv(a: ASTNode, b: ASTNode) -> bool:
    from .normalize import ast_equiv as impl

    return impl(a, b)


def flatten_mul(node: ASTNode) -> List[ASTNode]:
    from .normalize import flatten_mul as impl

    return impl(node)


def build_mul(factors: Sequence[ASTNode]) -> ASTNode:
    from .normalize import build_mul as impl

    return impl(factors)

def derive_ast(node: ASTNode) -> Optional[ASTNode]:
    n = simplify_ast(node)
    if isinstance(n, NumberNode):
        return NumberNode("0")
    if isinstance(n, SymbolNode):
        return NumberNode("1") if n.name == "x" else NumberNode("0")
    if isinstance(n, UnaryNode):
        d = derive_ast(n.operand)
        if d is None:
            return None
        if n.op == "+":
            return simplify_ast(d)
        return simplify_ast(UnaryNode("-", d))
    if isinstance(n, BinOpNode):
        du = derive_ast(n.left)
        dv = derive_ast(n.right)
        if du is None or dv is None:
            return None
        if n.op == "+":
            return simplify_ast(BinOpNode("+", du, dv))
        if n.op == "-":
            return simplify_ast(BinOpNode("-", du, dv))
        if n.op == "*":
            return simplify_ast(BinOpNode("+", BinOpNode("*", du, n.right), BinOpNode("*", n.left, dv)))
        if n.op == "/":
            num = BinOpNode("-", BinOpNode("*", du, n.right), BinOpNode("*", n.left, dv))
            den = BinOpNode("^", n.right, NumberNode("2"))
            return simplify_ast(BinOpNode("/", num, den))
        if n.op == "^" and isinstance(n.right, NumberNode) and re.fullmatch(r"-?\d+", n.right.value):
            exp = int(n.right.value)
            if exp == 0:
                return NumberNode("0")
            factor = NumberNode(str(exp))
            power = BinOpNode("^", n.left, NumberNode(str(exp - 1)))
            return simplify_ast(BinOpNode("*", BinOpNode("*", factor, power), du))
        return None
    if isinstance(n, CallNode):
        du = derive_ast(n.arg)
        if du is None:
            return None
        if n.func == "exp":
            return simplify_ast(BinOpNode("*", du, CallNode("exp", n.arg)))
        if n.func == "sin":
            return simplify_ast(BinOpNode("*", du, CallNode("cos", n.arg)))
        if n.func == "cos":
            return simplify_ast(UnaryNode("-", BinOpNode("*", du, CallNode("sin", n.arg))))
        if n.func == "ln":
            return simplify_ast(BinOpNode("/", du, n.arg))
        if n.func == "tan":
            cos_sq = BinOpNode("^", CallNode("cos", n.arg), NumberNode("2"))
            return simplify_ast(BinOpNode("/", du, cos_sq))
        if n.func == "cot":
            sin_sq = BinOpNode("^", CallNode("sin", n.arg), NumberNode("2"))
            return simplify_ast(UnaryNode("-", BinOpNode("/", du, sin_sq)))
        if n.func == "atan":
            denom = BinOpNode("+", NumberNode("1"), BinOpNode("^", n.arg, NumberNode("2")))
            return simplify_ast(BinOpNode("/", du, denom))
        if n.func == "sqrt":
            denom = BinOpNode("*", NumberNode("2"), CallNode("sqrt", n.arg))
            return simplify_ast(BinOpNode("/", du, denom))
        if n.func == "asin":
            radicand = BinOpNode("-", NumberNode("1"), BinOpNode("^", n.arg, NumberNode("2")))
            return simplify_ast(BinOpNode("/", du, CallNode("sqrt", radicand)))
        if n.func == "asinh":
            radicand = BinOpNode("+", NumberNode("1"), BinOpNode("^", n.arg, NumberNode("2")))
            return simplify_ast(BinOpNode("/", du, CallNode("sqrt", radicand)))
        if n.func == "acosh":
            # ``(-u)^2`` equals ``u^2``.  Preserve that fact structurally so
            # branch reports such as ``-acosh(-x)`` do not depend on renderer
            # precedence for a unary-minus power.
            squared_arg = n.arg.operand if isinstance(n.arg, UnaryNode) and n.arg.op == "-" else n.arg
            radicand = BinOpNode("-", BinOpNode("^", squared_arg, NumberNode("2")), NumberNode("1"))
            denominator = CallNode("sqrt", radicand)
            # Keep a leading negative as a UnaryNode.  The normalizer can then
            # cancel it when differentiating the v5.3 branch ``-acosh(-u)``.
            if isinstance(du, NumberNode) and du.value.startswith("-"):
                return simplify_ast(UnaryNode("-", BinOpNode("/", NumberNode(du.value[1:]), denominator)))
            return simplify_ast(BinOpNode("/", du, denominator))
        return None
    return None


def _decompose_multiplicative(node: ASTNode) -> Optional[Tuple[float, dict[str, int]]]:
    n = simplify_ast(node)
    num = _as_number(n)
    if num is not None:
        return num, {}

    if isinstance(n, UnaryNode):
        inner = _decompose_multiplicative(n.operand)
        if inner is None:
            return None
        coeff, powers = inner
        if n.op == "+":
            return coeff, powers
        if n.op == "-":
            return -coeff, powers
        return None

    if isinstance(n, BinOpNode):
        if n.op in {"*", "/"}:
            left = _decompose_multiplicative(n.left)
            right = _decompose_multiplicative(n.right)
            if left is None or right is None:
                return None
            lc, lp = left
            rc, rp = right
            if n.op == "/" and abs(rc) < 1e-15:
                return None
            coeff = lc * rc if n.op == "*" else lc / rc
            powers = dict(lp)
            for key, exp in rp.items():
                powers[key] = powers.get(key, 0) + (exp if n.op == "*" else -exp)
                if powers[key] == 0:
                    powers.pop(key, None)
            return coeff, powers

        if n.op == "^" and _is_int_number(n.right):
            exp = int(n.right.value)
            base = simplify_ast(n.left)
            base_num = _as_number(base)
            if base_num is not None:
                try:
                    return base_num ** exp, {}
                except (OverflowError, ValueError):
                    return None
            return 1.0, {ast_to_string(base): exp}

    # Any non-multiplicative structure is treated as an atomic factor.
    return 1.0, {ast_to_string(n): 1}


def _decompose_multiplicative_exact(node: ASTNode) -> Optional[Tuple[Fraction, dict[str, int]]]:
    n = simplify_ast(node)
    num = _as_exact_fraction(n)
    if num is not None:
        return num, {}

    if isinstance(n, UnaryNode):
        inner = _decompose_multiplicative_exact(n.operand)
        if inner is None:
            return None
        coeff, powers = inner
        if n.op == "+":
            return coeff, powers
        if n.op == "-":
            return -coeff, powers
        return None

    if isinstance(n, BinOpNode):
        if n.op in {"*", "/"}:
            left = _decompose_multiplicative_exact(n.left)
            right = _decompose_multiplicative_exact(n.right)
            if left is None or right is None:
                return None
            lc, lp = left
            rc, rp = right
            if n.op == "/" and rc == 0:
                return None
            coeff = lc * rc if n.op == "*" else lc / rc
            powers = dict(lp)
            for key, exp in rp.items():
                powers[key] = powers.get(key, 0) + (exp if n.op == "*" else -exp)
                if powers[key] == 0:
                    powers.pop(key, None)
            return coeff, powers

        if n.op == "^" and _is_int_number(n.right):
            exp = int(n.right.value)
            base = simplify_ast(n.left)
            base_num = _as_exact_fraction(base)
            if base_num is not None:
                if exp < 0 and base_num == 0:
                    return None
                return base_num ** exp, {}
            return Fraction(1, 1), {ast_to_string(base): exp}

    return Fraction(1, 1), {ast_to_string(n): 1}


def coefficient_ratio(expr: ASTNode, target: ASTNode):
    """expr / target when expr is a constant multiple of target.

    Returns an exact Fraction when both sides decompose exactly, a float when
    only the numeric path matches, or None when expr is not a multiple.
    """
    expr_exact = _decompose_multiplicative_exact(expr)
    target_exact = _decompose_multiplicative_exact(target)
    if expr_exact is not None and target_exact is not None:
        expr_coeff, expr_powers = expr_exact
        target_coeff, target_powers = target_exact
        if expr_powers == target_powers and target_coeff != 0:
            return expr_coeff / target_coeff

    expr_decomp = _decompose_multiplicative(expr)
    target_decomp = _decompose_multiplicative(target)
    if expr_decomp is None or target_decomp is None:
        return None

    expr_coeff, expr_powers = expr_decomp
    target_coeff, target_powers = target_decomp
    if expr_powers != target_powers:
        return None
    if abs(target_coeff) < 1e-15:
        return None
    return expr_coeff / target_coeff


def coefficient_for_multiple(expr: ASTNode, target: ASTNode) -> Optional[str]:
    expr_exact = _decompose_multiplicative_exact(expr)
    target_exact = _decompose_multiplicative_exact(target)
    if expr_exact is not None and target_exact is not None:
        expr_coeff, expr_powers = expr_exact
        target_coeff, target_powers = target_exact
        if expr_powers == target_powers and target_coeff != 0:
            ratio = expr_coeff / target_coeff
            if ratio == 0:
                return "0"
            return _fraction_plain_string(ratio)

    expr_decomp = _decompose_multiplicative(expr)
    target_decomp = _decompose_multiplicative(target)
    if expr_decomp is None or target_decomp is None:
        return None

    expr_coeff, expr_powers = expr_decomp
    target_coeff, target_powers = target_decomp
    if expr_powers != target_powers:
        return None
    if abs(target_coeff) < 1e-15:
        return None

    ratio = expr_coeff / target_coeff
    if abs(ratio) < 1e-15:
        return "0"
    return format_number(f"{ratio:.15g}")


def _extract_linear_pair(node: ASTNode) -> Optional[Tuple[float, float]]:
    n = simplify_ast(node)
    num = _as_number(n)
    if num is not None:
        return 0.0, num

    if isinstance(n, SymbolNode):
        return (1.0, 0.0) if n.name == "x" else None

    if isinstance(n, UnaryNode):
        inner = _extract_linear_pair(n.operand)
        if inner is None:
            return None
        a, b = inner
        if n.op == "+":
            return a, b
        if n.op == "-":
            return -a, -b
        return None

    if isinstance(n, BinOpNode):
        if n.op in {"+", "-"}:
            left = _extract_linear_pair(n.left)
            right = _extract_linear_pair(n.right)
            if left is None or right is None:
                return None
            a1, b1 = left
            a2, b2 = right
            if n.op == "+":
                return a1 + a2, b1 + b2
            return a1 - a2, b1 - b2

        if n.op == "*":
            ln = _as_number(n.left)
            rn = _as_number(n.right)
            if ln is not None:
                right = _extract_linear_pair(n.right)
                if right is None:
                    return None
                a, b = right
                return ln * a, ln * b
            if rn is not None:
                left = _extract_linear_pair(n.left)
                if left is None:
                    return None
                a, b = left
                return rn * a, rn * b
            return None

        if n.op == "/":
            den = _as_number(n.right)
            if den is None or abs(den) < 1e-15:
                return None
            left = _extract_linear_pair(n.left)
            if left is None:
                return None
            a, b = left
            return a / den, b / den

        if n.op == "^" and _is_int_number(n.right):
            exp = int(n.right.value)
            if exp == 1:
                return _extract_linear_pair(n.left)
            if exp == 0:
                return 0.0, 1.0
            return None

    return None


def _extract_linear_pair_exact(node: ASTNode) -> Optional[Tuple[Fraction, Fraction]]:
    n = simplify_ast(node)
    num = _as_exact_fraction(n)
    if num is not None:
        return Fraction(0), num

    if isinstance(n, SymbolNode):
        return (Fraction(1), Fraction(0)) if n.name == "x" else None

    if isinstance(n, UnaryNode):
        inner = _extract_linear_pair_exact(n.operand)
        if inner is None:
            return None
        a, b = inner
        if n.op == "+":
            return a, b
        if n.op == "-":
            return -a, -b
        return None

    if isinstance(n, BinOpNode):
        if n.op in {"+", "-"}:
            left = _extract_linear_pair_exact(n.left)
            right = _extract_linear_pair_exact(n.right)
            if left is None or right is None:
                return None
            a1, b1 = left
            a2, b2 = right
            if n.op == "+":
                return a1 + a2, b1 + b2
            return a1 - a2, b1 - b2

        if n.op == "*":
            ln = _as_exact_fraction(n.left)
            rn = _as_exact_fraction(n.right)
            if ln is not None:
                right = _extract_linear_pair_exact(n.right)
                if right is None:
                    return None
                a, b = right
                return ln * a, ln * b
            if rn is not None:
                left = _extract_linear_pair_exact(n.left)
                if left is None:
                    return None
                a, b = left
                return rn * a, rn * b
            return None

        if n.op == "/":
            den = _as_exact_fraction(n.right)
            if den is None or den == 0:
                return None
            left = _extract_linear_pair_exact(n.left)
            if left is None:
                return None
            a, b = left
            return a / den, b / den

        if n.op == "^" and _is_int_number(n.right):
            exp = int(n.right.value)
            if exp == 1:
                return _extract_linear_pair_exact(n.left)
            if exp == 0:
                return Fraction(0), Fraction(1)
            return None

    return None


def _extract_affine_pair_with_base(node: ASTNode, base: ASTNode) -> Optional[Tuple[float, float]]:
    n = simplify_ast(node)
    b = simplify_ast(base)

    if ast_equiv(n, b):
        return 1.0, 0.0

    num = _as_number(n)
    if num is not None:
        return 0.0, num

    if isinstance(n, UnaryNode):
        inner = _extract_affine_pair_with_base(n.operand, b)
        if inner is None:
            return None
        a, c = inner
        if n.op == "+":
            return a, c
        if n.op == "-":
            return -a, -c
        return None

    if isinstance(n, BinOpNode):
        if n.op in {"+", "-"}:
            left = _extract_affine_pair_with_base(n.left, b)
            right = _extract_affine_pair_with_base(n.right, b)
            if left is None or right is None:
                return None
            a1, c1 = left
            a2, c2 = right
            if n.op == "+":
                return a1 + a2, c1 + c2
            return a1 - a2, c1 - c2

        if n.op == "*":
            ln = _as_number(n.left)
            rn = _as_number(n.right)
            if ln is not None:
                right = _extract_affine_pair_with_base(n.right, b)
                if right is None:
                    return None
                a, c = right
                return ln * a, ln * c
            if rn is not None:
                left = _extract_affine_pair_with_base(n.left, b)
                if left is None:
                    return None
                a, c = left
                return rn * a, rn * c
            return None

        if n.op == "/":
            den = _as_number(n.right)
            if den is None or abs(den) < 1e-15:
                return None
            left = _extract_affine_pair_with_base(n.left, b)
            if left is None:
                return None
            a, c = left
            return a / den, c / den

        if n.op == "^" and _is_int_number(n.right):
            exp = int(n.right.value)
            if exp == 1:
                return _extract_affine_pair_with_base(n.left, b)
            if exp == 0:
                return 0.0, 1.0
            return None

    return None


def _build_affine_expr(base: ASTNode, a: float, c: float) -> str:
    node: ASTNode = simplify_ast(base)
    if abs(a - 1.0) >= 1e-12:
        node = simplify_ast(BinOpNode("*", NumberNode(_number_string(a)), node))

    if abs(c) >= 1e-12:
        if c > 0:
            node = simplify_ast(BinOpNode("+", node, NumberNode(_number_string(c))))
        else:
            node = simplify_ast(BinOpNode("-", node, NumberNode(_number_string(-c))))

    return ast_to_string(simplify_ast(node))


def _build_affine_expr_exact(base: ASTNode, a: Fraction, c: Fraction) -> str:
    node: ASTNode = simplify_ast(base)
    if a != 1:
        node = simplify_ast(BinOpNode("*", _fraction_to_ast(a), node))

    if c != 0:
        if c > 0:
            node = simplify_ast(BinOpNode("+", node, _fraction_to_ast(c)))
        else:
            node = simplify_ast(BinOpNode("-", node, _fraction_to_ast(-c)))

    return ast_to_string(simplify_ast(node))


def _extract_single_affine_base_exact(node: ASTNode) -> Optional[Tuple[ASTNode, Fraction, Fraction, str]]:
    parts: List[Tuple[int, ASTNode]] = []
    _collect_add_terms(simplify_ast(node), parts, 1)

    constant = Fraction(0)
    bases: dict[str, Tuple[ASTNode, Fraction]] = {}
    for sign, term in parts:
        split = _split_coeff_and_base_exact(term)
        if split is None:
            return None
        coeff, base = split
        delta = coeff if sign > 0 else -coeff
        if ast_equiv(base, NumberNode("1")):
            constant += delta
            continue

        key = ast_to_string(simplify_ast(base))
        if key not in bases:
            bases[key] = (simplify_ast(base), delta)
        else:
            old_base, old_coeff = bases[key]
            bases[key] = (old_base, old_coeff + delta)

    non_zero = [(b, a) for b, a in bases.values() if a != 0]
    if len(non_zero) != 1:
        return None

    base, a = non_zero[0]
    arg = _build_affine_expr_exact(base, a, constant)
    return base, a, constant, arg


def _extract_single_affine_base(node: ASTNode) -> Optional[Tuple[ASTNode, float, float, str]]:
    parts: List[Tuple[int, ASTNode]] = []
    _collect_add_terms(simplify_ast(node), parts, 1)

    constant = 0.0
    bases: dict[str, Tuple[ASTNode, float]] = {}
    for sign, term in parts:
        coeff, base = _split_coeff_and_base(term)
        delta = sign * coeff
        if ast_equiv(base, NumberNode("1")):
            constant += delta
            continue

        key = ast_to_string(simplify_ast(base))
        if key not in bases:
            bases[key] = (simplify_ast(base), delta)
        else:
            old_base, old_coeff = bases[key]
            bases[key] = (old_base, old_coeff + delta)

    non_zero = [(b, a) for b, a in bases.values() if abs(a) >= 1e-12]
    if len(non_zero) != 1:
        return None

    base, a = non_zero[0]
    arg = _build_affine_expr(base, a, constant)
    return base, a, constant, arg


def _float_to_number(v: float) -> str:
    v = _snap_float(v)
    return format_number(f"{v:.15g}")


def _is_one(node: ASTNode) -> bool:
    v = _as_number(simplify_ast(node))
    return v is not None and abs(v - 1.0) < 1e-12


def _number_string(v: float) -> str:
    v = _snap_float(v)
    return format_number(f"{v:.15g}")


def _is_zero_number(v: Optional[float]) -> bool:
    return v is not None and abs(v) < 1e-15


def _is_nonzero_number(v: Optional[float]) -> bool:
    return v is not None and abs(v) >= 1e-15


def _as_int(node: ASTNode) -> Optional[int]:
    if not _is_int_number(node):
        return None
    return int(node.value) if isinstance(node, NumberNode) else None


def _canonical(expr: ASTNode) -> ASTNode:
    return simplify_ast(expr)


def _string(expr: ASTNode) -> str:
    return ast_to_string(_canonical(expr))


def _x_power_from_node(node: ASTNode) -> Optional[int]:
    n = simplify_ast(node)
    if isinstance(n, SymbolNode) and n.name == "x":
        return 1
    if (
        isinstance(n, BinOpNode)
        and n.op == "^"
        and isinstance(n.left, SymbolNode)
        and n.left.name == "x"
        and isinstance(n.right, NumberNode)
        and re.fullmatch(r"\d+", n.right.value)
    ):
        power = int(n.right.value)
        return power if power >= 1 else None
    return None


def _strip_integral_notation(expr: str) -> str:
    """Accept inputs like '∫f(x)dx', 'f(x) dx', 'f(x)*dx' and return f(x)."""
    s = expr.strip()
    if not s:
        return s

    s = s.replace(" ", "")
    if s.startswith("\u222b"):
        s = s[1:]

    if s.endswith("*dx"):
        s = s[:-3]
    elif s.endswith("dx"):
        s = s[:-2]

    return s


def _prepare_input(s: str) -> str:
    return _strip_integral_notation(s).replace("**", "^")


def N(s: str) -> str:
    raw = _prepare_input(s)
    tree = parse_ast(raw)
    return ast_to_string(tree) if tree is not None else raw


def strip_outer_parens(expr: str) -> str:
    out = expr
    while out.startswith("(") and out.endswith(")"):
        depth = 0
        valid = True
        for i, ch in enumerate(out):
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                if depth == 0 and i < len(out) - 1:
                    valid = False
                    break
        if not valid or depth != 0:
            break
        out = out[1:-1]
    return out


def needs_parens(expr: str) -> bool:
    depth = 0
    for i, ch in enumerate(expr):
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        elif depth == 0 and ch in "+-" and i > 0:
            return True
    return False


def format_signed_terms(terms: Sequence[Tuple[int, str]]) -> str:
    pieces: List[str] = []
    for idx, (sign, expr) in enumerate(terms):
        if idx == 0:
            if sign == 1:
                pieces.append(expr)
            else:
                pieces.append(f"-({expr})" if needs_parens(expr) else f"-{expr}")
            continue

        if sign == 1:
            if expr.startswith("-"):
                pieces.append(" - " + expr[1:])
            else:
                pieces.append(" + " + expr)
        else:
            if expr.startswith("-"):
                pieces.append(" + " + expr[1:])
            else:
                pieces.append(" - " + (f"({expr})" if needs_parens(expr) else expr))
    return "".join(pieces)

# ---- atomic rules --------------------------------------------------------


def r_const_ast(node: ASTNode) -> Optional[ASTNode]:
    from .rules_atomic import r_const_ast as impl

    return impl(node)


def r_pow_ast(node: ASTNode) -> Optional[ASTNode]:
    from .rules_atomic import r_pow_ast as impl

    return impl(node)


def r_one_over_x_ast(node: ASTNode) -> Optional[ASTNode]:
    from .rules_atomic import r_one_over_x_ast as impl

    return impl(node)


def r_one_over_linear_ast(node: ASTNode) -> Optional[ASTNode]:
    from .rules_atomic import r_one_over_linear_ast as impl

    return impl(node)


def r_linear_pow_ast(node: ASTNode) -> Optional[ASTNode]:
    from .rules_atomic import r_linear_pow_ast as impl

    return impl(node)


def r_c_times_f_ast(node: ASTNode) -> Optional[ASTNode]:
    from .rules_atomic import r_c_times_f_ast as impl

    return impl(node)


def r_rational_partial_fraction_ast(node: ASTNode) -> Optional[ASTNode]:
    from .rules_atomic import r_rational_partial_fraction_ast as impl

    return impl(node)


def r_derivative_factor_ast(node: ASTNode) -> Optional[ASTNode]:
    from .rules_atomic import r_derivative_factor_ast as impl

    return impl(node)


def r_exp_linear_ast(node: ASTNode) -> Optional[ASTNode]:
    from .rules_atomic import r_exp_linear_ast as impl

    return impl(node)


def r_sin_linear_ast(node: ASTNode) -> Optional[ASTNode]:
    from .rules_atomic import r_sin_linear_ast as impl

    return impl(node)


def r_cos_linear_ast(node: ASTNode) -> Optional[ASTNode]:
    from .rules_atomic import r_cos_linear_ast as impl

    return impl(node)


AST_RULES_PRIMARY: Sequence[RuleAstNode] = (
    r_derivative_factor_ast,
    r_rational_partial_fraction_ast,
    r_exp_linear_ast,
    r_sin_linear_ast,
    r_cos_linear_ast,
    r_one_over_x_ast,
    r_one_over_linear_ast,
    r_linear_pow_ast,
    r_pow_ast,
    r_const_ast,
    r_c_times_f_ast,
)


def apply_ast_rules_once(node: ASTNode, rules: Sequence[RuleAstNode]) -> Optional[ASTNode]:
    from .engine import apply_ast_rules_once as impl

    return impl(node, rules)


def split_add_terms_ast(node: ASTNode) -> List[Tuple[int, ASTNode]]:
    from .engine import split_add_terms_ast as impl

    return impl(node)


def integrate_term_ast(node: ASTNode) -> Optional[ASTNode]:
    from .engine import integrate_term_ast as impl

    return impl(node)


def integrate_expr_ast(node: ASTNode, mode: OutputMode = "compat") -> str:
    from .engine import integrate_expr_ast as impl

    return impl(node, mode)


def integrate_term(expr: str, mode: OutputMode = "compat") -> str:
    from .engine import integrate_term as impl

    return impl(expr, mode)


def integrate_expr(expr: str, mode: OutputMode = "compat") -> str:
    from .engine import integrate_expr as impl

    return impl(expr, mode)


def _integrate_with_mode(expr: str, mode: OutputMode) -> str:
    from .engine import _integrate_with_mode as impl

    return impl(expr, mode)


def I(expr: str) -> str:
    from .engine import I as impl

    return impl(expr)


def I_norm(expr: str) -> str:
    from .engine import I_norm as impl

    return impl(expr)


if __name__ == "__main__":
    expressions = [
        "3",
        "x^3",
        "1/x",
        "2*x^2",
        "sin(3*x)",
        "exp(2*x+1)",
        "2*x^2 + sin(3*x) - 1",
        "1/(x^8-x^6)",
        "(2*x+1)*exp(x^2+x)",
        "x*sin(3*x)",
    ]

    for expr in expressions:
        integral = I(expr)
        print(f"\u222b({expr}) dx = {integral}")
