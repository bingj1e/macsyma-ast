import math
import re
import unittest
from fractions import Fraction

from Macsyma import (
    I,
    I_norm,
    I_or_none,
    __version__,
    explain_integration,
    last_conditional_branches,
    last_integration_status,
    last_real_domain,
    last_strategy_trace,
)
from macsyma import core, engine
from macsyma.analysis import match, parse_ast, pattern_var
from macsyma.ast_nodes import RawTextNode, UnaryNode
from macsyma.engine import last_engine_path, last_integration_complete, last_unresolved_terms
from macsyma.strategy import BUDGET_EXHAUSTED, StrategyBudget


# Every expression here must integrate fully through the AST path; both the
# AST-native structural test and the numeric-derivative test iterate this list.
SUPPORTED_CORPUS = [
    "3", "-1", ".5", "+2", "3e2", "1e-3",
    "x^3", "(2*x+3)^4", "1/(2*x+3)", "1/x",
    "exp(-3x+1)", "sin(-2x)", "cos(2*x)", "tan(2*x+1)", "cot(x)",
    "sin(1e-1-2*x)", "1/(1e-1-2*x)",
    "sin(1/3*x)", "sin(2*x/3+1/5)", "exp(1/3*x)",
    "(2*x+1)*exp(x^2+x)", "(2*x+1)*sin(x^2+x)", "(2*x+1)*cos(x^2+x)",
    "(2*x+1)/(x^2+x+1)", "3*x^2*(x^3+1)^4", "x/(x^2+1)", "6*x^2*(x^3+1)^4",
    "x*ln(x^2+1)", "(2*x+1)*ln(x^2+x+1)", "x/(2*(x^2+1)+3)", "x*(2*(x^2+1)+3)^2",
    "x*exp(2*x+1)", "x*sin(3*x)", "x*cos(3*x)", "x*cos(1/3*x)",
    "x^2*exp(2*x+1)", "x^3*sin(2*x+1)", "x^2*cos(3*x-1)",
    "2*x^2 + sin(3*x) - 1", "2*tan(x)", "3*sin(x)^2",
    "sin(x)^2", "cos(2*x)^2", "sin(x)^3", "cos(x)^4", "sin(2*x)^3", "cos(2*x+1)^5",
    "tan(x)^2", "tan(x)^3", "tan(2*x)^4", "cot(x)^2", "cot(x)^3",
    "exp(x)*sin(x)", "exp(2*x)*cos(3*x)", "exp(-x)*sin(2*x+1)", "3*exp(x)*sin(x)",
    "sin(3*x)*sin(x)", "cos(3*x)*cos(x)", "sin(3*x)*cos(x)", "sin(x)*cos(x)",
    "sin(2*x+1)*cos(3*x)",
    "(x^2+1)/((x+1)*(x+2))", "1/(x*(x-1)^2)", "(3*x+5)/(x+1)^2",
    "1/(x^2-1)", "(x^2+1)/(x^3+3*x^2+2*x)",
    "1/(x^2+1)", "1/(x^2+2*x+2)", "1/(2*x^2+x+3)", "(4*x+1)/(2*x^2+x+3)",
    "1/((x^2+1)*(x+1))", "1/(x^4-1)", "1/(x^3+x)",
    "1/((x^2+1)*(x^2+2*x+2))", "x/((x^2+1)*(x^2+4))", "1/((x+1)*(x^2+1)*(x^2+4))",
    "1/(x^2+1)^2", "x/(x^2+1)^2", "(3*x+2)/(x^2+2*x+2)^2",
    "1/((x^2+1)^2*(x+1))", "x^5/(x^2+1)^2",
    "1/(x^8-x^6)", "1/(x^6*(x^2-1))",
    "1/sqrt(1-x^2)", "1/sqrt(4-x^2)", "1/sqrt(1-(2*x+1)^2)",
    "x/sqrt(x^2+1)", "x/sqrt(x^2-1)", "x/sqrt(1-x^2)",
    "1/(x^4+2*x^2+1)", "x/(x^4+2*x^2+1)",
    # v5 bounded strategy and asinh-radical additions
    "ln(x)", "atan(x)", "asinh(x)", "(2*x+1)*atan(x^2+x)",
    "cos(x)*tan(sin(x))", "cos(x)*sqrt(sin(x))", "sin(x)^4*cos(x)^3",
    "1/sqrt(x^2+1)", "1/sqrt((2*x+1)^2+1)",
    # v5.2 log-radical and bounded rewrite-and-recurse additions
    "1/sqrt(x^2-1)", "1/sqrt((2*x+1)^2-1)",
    "sin(x)^2*cos(x)^2", "sin(2*x+1)^2*cos(2*x+1)^2",
    # v5.4 logarithms, including split roots, a double root and irrational roots
    "ln(x^2+1)", "ln(x^2-1)", "ln(4-x^2)", "ln((x-1)^2)",
    "ln(2*x^2+x+3)", "ln(x^2-2)", "ln((x+1/2)^2+1/4)",
    "3*ln(x^2+1)", "ln(3-2*x)", "ln(x)+1/sqrt(x^2-1)", "tan(x)+cot(2*x)",
    "ln((-x)^2+1)", "ln(x^2-3*x+2)", "ln(2-x^2)",
]

_EVAL_FUNCS = {
    "sin": math.sin, "cos": math.cos, "tan": math.tan,
    "cot": lambda v: math.cos(v) / math.sin(v),
    "exp": math.exp, "ln": math.log, "atan": math.atan, "asin": math.asin,
    "asinh": math.asinh, "acosh": math.acosh,
    "abs": abs, "sqrt": math.sqrt,
}


def _evaluate(expr: str, x: float) -> float:
    py = re.sub(r"ln\|([^|]+)\|", r"ln(abs(\1))", expr)
    py = py.replace("^", "**")
    py = re.sub(r"(\d)(x|\()", r"\1*\2", py)  # implicit multiplication in inputs
    return eval(py, {"__builtins__": {}}, {**_EVAL_FUNCS, "x": x})
from macsyma.normalize import ast_equiv, flatten_mul, simplify_ast
from macsyma.polynomial import poly_divmod, poly_gcd
from macsyma.parser import ast_to_string
from macsyma.rules_atomic import (
    r_derivative_factor_ast,
    r_exp_linear_ast,
    r_linear_pow_ast,
    r_one_over_linear_ast,
    r_parts_x_pow_call_ast,
    r_sin_linear_ast,
)
from macsyma.ast_nodes import BinOpNode, CallNode, NumberNode, SymbolNode


class MacsymaRegressionTest(unittest.TestCase):
    def _ast(self, expr: str):
        node = parse_ast(expr)
        self.assertIsNotNone(node, msg=f"failed to parse: {expr}")
        return node

    def test_numeric_compatibility(self) -> None:
        self.assertEqual(I(".5"), "0.5*x")
        self.assertEqual(I("+2"), "2*x")
        self.assertEqual(I("3e2"), "3e2*x")
        self.assertEqual(I("1e-3"), "1e-3*x")
        self.assertEqual(I("-2.5E+4"), "-2.5e4*x")

    def test_constant_correctness(self) -> None:
        self.assertEqual(I("3"), "3*x")
        self.assertEqual(I("-1"), "-x")
        self.assertEqual(I("+2.0"), "2*x")

    def test_linear_trig_exp(self) -> None:
        self.assertEqual(I("exp(-3x+1)"), "-(1/3)*exp(-3*x+1)")
        self.assertEqual(I("sin(-2x)"), "1/2*cos(-2*x)")
        self.assertEqual(I("cos(-2*x)"), "-(1/2)*sin(-2*x)")

    def test_linear_combination(self) -> None:
        self.assertEqual(I("2*x^2 + sin(3*x) - 1"), "2/3*x^3 - (1/3)*cos(3*x) - x")

    def test_scientific_notation_split_safety(self) -> None:
        self.assertEqual(I("1e-3+x"), "1e-3*x + 1/2*x^2")

    def test_high_multiplicity_rational_denominators(self) -> None:
        # Previously answered by string templates whose output was mathematically
        # wrong (leading ln|x| instead of x^-1); now served by verified partial fractions.
        self.assertEqual(
            I("1/(x^8-x^6)"),
            "1/2*ln|x-1|+x^-1+1/3*x^-3+1/5*x^-5-1/2*ln|x+1|",
        )
        self.assertEqual(I("1/(x^6*(x^2-1))"), I("1/(x^8-x^6)"))

    def test_unsupported_forms_keep_original(self) -> None:
        self.assertEqual(I("1/x^6/(x^2-1)"), "1/x^6/(x^2-1)")
        self.assertEqual(I("1/(x^2-2)"), "1/(x^2-2)")

    def test_ast_normalization_with_implicit_multiplication(self) -> None:
        self.assertEqual(I("2x^2+sin(3x)-1"), "2/3*x^3 - (1/3)*cos(3*x) - x")

    def test_derivative_factor_recognition(self) -> None:
        self.assertEqual(I("(2*x+1)*exp(x^2+x)"), "exp(x^2+x)")
        self.assertEqual(I("(2*x+1)*sin(x^2+x)"), "-cos(x^2+x)")
        self.assertEqual(I("(2*x+1)*cos(x^2+x)"), "sin(x^2+x)")
        self.assertEqual(I("(2*x+1)/(x^2+x+1)"), "ln|x^2+x+1|")
        self.assertEqual(I("3*x^2*(x^3+1)^4"), "1/5*(x^3+1)^5")

    def test_integration_by_parts_family(self) -> None:
        self.assertEqual(I("x*exp(2*x+1)"), "1/2*x*exp(2*x+1)-1/4*exp(2*x+1)")
        self.assertEqual(I("x*sin(3*x)"), "-(1/3)*x*cos(3*x)+1/9*sin(3*x)")
        self.assertEqual(I("x*cos(3*x)"), "1/3*x*sin(3*x)+1/9*cos(3*x)")

    def test_ast_linear_recognition_order_variants(self) -> None:
        self.assertEqual(I("sin(1e-1-2*x)"), "1/2*cos(-2*x+0.1)")
        self.assertEqual(I("exp(1e-1-2*x)"), "-(1/2)*exp(-2*x+0.1)")
        self.assertEqual(I("1/(1e-1-2*x)"), "-(1/2)*ln|0.1-2*x|")

    def test_derivative_factor_ratio_and_algebraic_normalization(self) -> None:
        self.assertEqual(I("x/(x^2+1)"), "1/2*ln|x^2+1|")
        self.assertEqual(I("6*x^2*(x^3+1)^4"), "2/5*(x^3+1)^5")

    def test_accept_integral_notation_suffix_dx(self) -> None:
        self.assertEqual(I("(2*x+1)*exp(x^2+x) dx"), "exp(x^2+x)")
        self.assertEqual(I("(2*x+1)*exp(x^2+x)*dx"), "exp(x^2+x)")

    def test_uprime_log_and_affine_substitution_family(self) -> None:
        self.assertEqual(I("x*ln(x^2+1)"), "1/2*((x^2+1)*ln(x^2+1)-(x^2+1))")
        self.assertEqual(I("(2*x+1)*ln(x^2+x+1)"), "(x^2+x+1)*ln(x^2+x+1)-(x^2+x+1)")
        self.assertEqual(I("x/(2*(x^2+1)+3)"), "1/4*ln|2*(x^2+1)+3|")
        self.assertEqual(I("x*(2*(x^2+1)+3)^2"), "1/12*(2*(x^2+1)+3)^3")

    def test_parts_poly_linear_recursive_family(self) -> None:
        self.assertEqual(
            I("x^2*exp(2*x+1)"),
            "1/2*x^2*exp(2*x+1)-(1/2*x*exp(2*x+1)-1/4*exp(2*x+1))",
        )
        self.assertEqual(
            I("x^3*sin(2*x+1)"),
            "-(1/2)*x^3*cos(2*x+1)+3/2*(1/2*x^2*sin(2*x+1)+1/2*x*cos(2*x+1)-1/4*sin(2*x+1))",
        )
        self.assertEqual(
            I("x^2*cos(3*x-1)"),
            "1/3*x^2*sin(3*x-1)-2/3*(-(1/3*x*cos(3*x-1))+1/9*sin(3*x-1))",
        )

    def test_round1_baseline_supported_freeze(self) -> None:
        expected = {
            "3": "3*x",
            "x^3": "1/4*x^4",
            "sin(3*x)": "-(1/3)*cos(3*x)",
            "exp(-3x+1)": "-(1/3)*exp(-3*x+1)",
            "(2*x+1)*exp(x^2+x)": "exp(x^2+x)",
            "1/(x^8-x^6)": "1/2*ln|x-1|+x^-1+1/3*x^-3+1/5*x^-5-1/2*ln|x+1|",
        }
        for expr, out in expected.items():
            self.assertEqual(I(expr), out, msg=f"regression on supported baseline: {expr}")

    def test_round1_baseline_unsupported_freeze(self) -> None:
        unsupported = [
            "1/x^6/(x^2-1)",
            "sin(x^2)",
            "exp(x^2)",
        ]
        for expr in unsupported:
            self.assertEqual(I(expr), expr, msg=f"unsupported form changed unexpectedly: {expr}")

    def test_ast_match_core_bindings(self) -> None:
        node = self._ast("(2*x+1)*sin(x^2+x)")
        pattern = BinOpNode("*", pattern_var("DU"), CallNode("sin", pattern_var("U")))
        bindings = match(node, pattern)
        self.assertIsNotNone(bindings)
        assert bindings is not None
        self.assertEqual(ast_to_string(bindings["DU"]), "2*x+1")
        self.assertEqual(ast_to_string(bindings["U"]), "x^2+x")

    def test_ast_match_constraints(self) -> None:
        sin_node = self._ast("sin(x)")
        self.assertIsNotNone(match(sin_node, pattern_var("F", kind="call", func="sin")))
        self.assertIsNone(match(sin_node, pattern_var("F", kind="call", func="cos")))

        int_node = self._ast("3")
        self.assertIsNotNone(match(int_node, pattern_var("N", kind="number")))
        self.assertIsNotNone(match(int_node, pattern_var("N", kind="int")))

        float_node = self._ast("-2.5")
        self.assertIsNotNone(match(float_node, pattern_var("N", kind="number")))
        self.assertIsNone(match(float_node, pattern_var("N", kind="int")))

    def test_ast_match_binding_consistency(self) -> None:
        same = self._ast("x^x")
        pattern = BinOpNode("^", pattern_var("U"), pattern_var("U"))
        self.assertIsNotNone(match(same, pattern))

        diff = self._ast("x^y")
        self.assertIsNone(match(diff, pattern))

    def test_ast_first_dispatch_path(self) -> None:
        self.assertEqual(I("x+1e-3"), "1/2*x^2 + 1e-3*x")
        self.assertEqual(last_engine_path(), "ast")
        self.assertEqual(I("1e-3+x"), "1e-3*x + 1/2*x^2")
        self.assertEqual(last_engine_path(), "ast")
        self.assertEqual(I("2*x^2 + sin(3*x) - 1"), "2/3*x^3 - (1/3)*cos(3*x) - x")
        self.assertEqual(last_engine_path(), "ast")
        self.assertEqual(I("exp(-3x+1)"), "-(1/3)*exp(-3*x+1)")
        self.assertEqual(last_engine_path(), "ast")

    def test_legacy_fallback_on_parse_failure(self) -> None:
        self.assertEqual(I("ln|x|"), "ln|x|")
        self.assertEqual(last_engine_path(), "unparsed")

    def test_i_norm_canonical_equivalence(self) -> None:
        self.assertEqual(I_norm("x+1e-3"), I_norm("1e-3+x"))
        self.assertEqual(I_norm("x/(x^2+1)"), I_norm("x*(x^2+1)^-1"))

    def test_ac_lite_matching_rule_hits(self) -> None:
        self.assertEqual(I("sin(0.1-2*x)"), "1/2*cos(-2*x+0.1)")
        self.assertEqual(I("sin((-2)*x+1e-1)"), "1/2*cos(-2*x+0.1)")
        self.assertEqual(I("(2*x+1)*exp(x^2+x)"), I("exp(x^2+x)*(2*x+1)"))
        self.assertEqual(I("x*(x^2+1)^-1"), I("x/(x^2+1)"))

    def test_exact_rational_coefficient_outputs(self) -> None:
        self.assertEqual(I("sin(x)"), "-cos(x)")
        self.assertEqual(I("exp(x)"), "exp(x)")
        self.assertEqual(I("sin(1/3*x)"), "-3*cos(1/3*x)")
        self.assertEqual(I("sin(2*x/3+1/5)"), "-(3/2)*cos(2/3*x+1/5)")
        self.assertEqual(I("exp(1/3*x)"), "3*exp(1/3*x)")
        self.assertEqual(I("x*cos(1/3*x)"), "3*x*sin(1/3*x)+9*cos(1/3*x)")
        self.assertEqual(I("1/(1/3*x+1)"), "3*ln|1/3*x+1|")
        self.assertEqual(I("1/(2/3*x+1/5)"), "3/2*ln|2/3*x+1/5|")
        self.assertEqual(I("1/(x/3+1/5)"), "3*ln|1/3*x+1/5|")
        self.assertEqual(I("x/(2/3*(x^2+1)+1/5)"), "3/4*ln|2/3*(x^2+1)+1/5|")

    def test_normalize_module_exact_rational_arithmetic(self) -> None:
        x = SymbolNode("x")
        expr = BinOpNode(
            "+",
            BinOpNode("*", NumberNode("1/3"), x),
            BinOpNode("*", NumberNode("2/3"), x),
        )
        self.assertEqual(ast_to_string(simplify_ast(expr)), "x")

        product = BinOpNode(
            "*",
            BinOpNode("/", NumberNode("2"), NumberNode("3")),
            BinOpNode("*", NumberNode("3/5"), x),
        )
        self.assertEqual(ast_to_string(simplify_ast(product)), "2/5*x")

        factors = flatten_mul(BinOpNode("*", x, BinOpNode("*", SymbolNode("y"), x)))
        self.assertEqual([ast_to_string(factor) for factor in factors], ["x^2", "y"])
        self.assertTrue(ast_equiv(BinOpNode("*", NumberNode("1"), x), x))

    def test_atomic_rules_module_characterization(self) -> None:
        def rendered(rule, expr: str) -> str:
            out = rule(parse_ast(expr))
            self.assertIsNotNone(out, msg=expr)
            return core.ast_to_string_mode(out, "compat")

        self.assertEqual(rendered(r_one_over_linear_ast, "1/(2*x+3)"), "1/2*ln|2*x+3|")
        self.assertEqual(rendered(r_linear_pow_ast, "(2*x+3)^4"), "1/10*(2*x+3)^5")
        self.assertEqual(rendered(r_derivative_factor_ast, "(2*x+1)*exp(x^2+x)"), "exp(x^2+x)")
        self.assertEqual(rendered(r_exp_linear_ast, "exp(2*x+1)"), "1/2*exp(2*x+1)")
        self.assertEqual(rendered(r_sin_linear_ast, "sin(2*x+1)"), "-(1/2)*cos(2*x+1)")
        self.assertEqual(rendered(r_parts_x_pow_call_ast, "x*sin(3*x)"), "-(1/3)*x*cos(3*x)+1/9*sin(3*x)")
        self.assertEqual(
            rendered(r_parts_x_pow_call_ast, "x^2*exp(2*x+1)"),
            "1/2*x^2*exp(2*x+1)-(1/2*x*exp(2*x+1)-1/4*exp(2*x+1))",
        )

    def test_poly_divmod_and_gcd(self) -> None:
        x3_minus_1 = {3: Fraction(1), 0: Fraction(-1)}
        x_minus_1 = {1: Fraction(1), 0: Fraction(-1)}
        q, r = poly_divmod(x3_minus_1, x_minus_1)
        self.assertEqual(q, {2: Fraction(1), 1: Fraction(1), 0: Fraction(1)})
        self.assertEqual(r, {})

        g1 = poly_gcd({3: Fraction(1), 1: Fraction(-1)}, {2: Fraction(1), 0: Fraction(-1)})
        self.assertEqual(g1, {2: Fraction(1), 0: Fraction(-1)})

        g2 = poly_gcd({2: Fraction(1), 0: Fraction(1)}, {1: Fraction(1), 0: Fraction(1)})
        self.assertEqual(g2, {0: Fraction(1)})

    def test_partial_fraction_integrals(self) -> None:
        self.assertEqual(I("(x^2+1)/((x+1)*(x+2))"), "x+2*ln|x+1|-5*ln|x+2|")
        self.assertEqual(I("1/(x*(x-1)^2)"), "-ln|x-1|-(x-1)^-1+ln|x|")
        self.assertEqual(I("(3*x+5)/(x+1)^2"), "3*ln|x+1|-2*(x+1)^-1")

    def test_partial_fraction_expanded_linear_factor_denominators(self) -> None:
        self.assertEqual(I("1/(x^2-1)"), "1/2*ln|x-1|-1/2*ln|x+1|")
        self.assertEqual(I("1/(x^2+2*x+1)"), "-((x+1)^-1)")
        self.assertEqual(I("(x^2+1)/(x^3+3*x^2+2*x)"), "1/2*ln|x|-2*ln|x+1|+5/2*ln|x+2|")
        self.assertEqual(I("1/(2*x^2+4*x+2)"), "-(1/2)*(x+1)^-1")

    def test_rational_irreducible_quadratic_denominators(self) -> None:
        self.assertEqual(I("1/(x^2+1)"), "atan(x)")
        self.assertEqual(I("1/(x^2+2*x+2)"), "atan(x+1)")
        self.assertEqual(I("1/(2*x^2+2)"), "1/2*atan(x)")
        self.assertEqual(I("1/(2*x^2+x+3)"), "2/sqrt(23)*atan((4*x+1)/sqrt(23))")
        self.assertEqual(I("(4*x+1)/(2*x^2+x+3)"), "ln|2*x^2+x+3|")
        self.assertEqual(I("(x^2+1)/(x^2+1)"), "x")

    def test_rational_mixed_linear_quadratic_denominators(self) -> None:
        self.assertEqual(I("1/((x^2+1)*(x+1))"), "1/2*ln|x+1|-1/4*ln|x^2+1|+1/2*atan(x)")
        self.assertEqual(I("1/(x^4-1)"), "1/4*ln|x-1|-1/4*ln|x+1|-1/2*atan(x)")
        self.assertEqual(I("1/(x^3+x)"), "ln|x|-1/2*ln|x^2+1|")
        self.assertEqual(I("1/(x*(x^2+1))"), "ln|x|-1/2*ln|x^2+1|")
        self.assertEqual(I("(x^2+1)/(x^4-1)"), "1/2*ln|x-1|-1/2*ln|x+1|")

    def test_partial_fraction_unsupported_stays_original(self) -> None:
        # irrational roots and non-polynomial numerators stay out of scope
        self.assertEqual(I("1/(x^2-2)"), "1/(x^2-2)")
        self.assertEqual(I("sin(x)/x"), "sin(x)/x")

    def test_exp_trig_cyclic_products(self) -> None:
        self.assertEqual(I("exp(x)*sin(x)"), "1/2*exp(x)*(sin(x)-cos(x))")
        self.assertEqual(I("exp(2*x)*cos(3*x)"), "1/13*exp(2*x)*(2*cos(3*x)+3*sin(3*x))")
        self.assertEqual(I("exp(-x)*sin(2*x+1)"), "1/5*exp(-x)*(-sin(2*x+1)-2*cos(2*x+1))")
        self.assertEqual(I("3*exp(x)*sin(x)"), "3/2*exp(x)*(sin(x)-cos(x))")

    def test_trig_product_to_sum(self) -> None:
        self.assertEqual(I("sin(3*x)*sin(x)"), "1/4*sin(2*x)-1/8*sin(4*x)")
        self.assertEqual(I("cos(3*x)*cos(x)"), "1/4*sin(2*x)+1/8*sin(4*x)")
        self.assertEqual(I("sin(3*x)*cos(x)"), "-(1/8)*cos(4*x)-1/4*cos(2*x)")
        self.assertEqual(I("sin(x)*cos(x)"), "-(1/4)*cos(2*x)")
        self.assertEqual(I("cos(x)*sin(3*x)"), I("sin(3*x)*cos(x)"))

    def test_trig_power_reduction(self) -> None:
        self.assertEqual(I("sin(x)^3"), "-(1/3)*sin(x)^2*cos(x)-2/3*cos(x)")
        self.assertEqual(I("cos(x)^4"), "1/4*cos(x)^3*sin(x)+3/4*(1/2*x+1/4*sin(2*x))")
        self.assertEqual(I("sin(2*x)^3"), "-(1/6)*sin(2*x)^2*cos(2*x)-1/3*cos(2*x)")
        self.assertEqual(I("tan(x)^2"), "tan(x)-x")
        self.assertEqual(I("tan(x)^3"), "1/2*tan(x)^2+ln|cos(x)|")
        self.assertEqual(I("cot(x)^2"), "-cot(x)-x")

    def test_repeated_quadratic_factor_reduction(self) -> None:
        self.assertEqual(I("1/(x^2+1)^2"), "1/2*x*(x^2+1)^-1+1/2*atan(x)")
        self.assertEqual(I("x/(x^2+1)^2"), "-(1/2)*(x^2+1)^-1")
        self.assertEqual(I("1/(x^4+2*x^2+1)"), I("1/(x^2+1)^2"))
        self.assertEqual(I("x/(x^4+2*x^2+1)"), I("x/(x^2+1)^2"))
        self.assertEqual(I("x^5/(x^2+1)^2"), "1/2*x^2-ln|x^2+1|-1/2*(x^2+1)^-1")
        self.assertEqual(
            I("1/((x^2+1)^2*(x+1))"),
            "1/4*ln|x+1|-1/8*ln|x^2+1|+1/4*atan(x)+1/4*(x^2+1)^-1+1/2*(1/2*x*(x^2+1)^-1+1/2*atan(x))",
        )

    def test_round11_derivative_table(self) -> None:
        expected = {
            "tan(x)": "1/cos(x)^2",
            "cot(x)": "-(1/sin(x)^2)",
            "atan(x)": "1/(1+x^2)",
            "sqrt(x^2+1)": "2*x/(2*sqrt(x^2+1))",
            "asin(x)": "1/sqrt(1-x^2)",
        }
        for expr, derivative in expected.items():
            out = core.derive_ast(parse_ast(expr))
            self.assertIsNotNone(out, msg=expr)
            self.assertEqual(core.ast_to_string_mode(out, "compat"), derivative)

    def test_v5_derivative_table(self) -> None:
        out = core.derive_ast(parse_ast("asinh(x)"))
        self.assertIsNotNone(out)
        self.assertEqual(core.ast_to_string_mode(out, "compat"), "1/sqrt(1+x^2)")

        out = core.derive_ast(parse_ast("acosh(x)"))
        self.assertIsNotNone(out)
        self.assertEqual(core.ast_to_string_mode(out, "compat"), "1/sqrt(x^2-1)")

    def test_round11_radical_inverse_trig_family(self) -> None:
        self.assertEqual(I("1/sqrt(1-x^2)"), "asin(x)")
        self.assertEqual(I("1/sqrt(4-x^2)"), "asin(1/2*x)")
        self.assertEqual(I("1/sqrt(1-(2*x+1)^2)"), "1/2*asin(2*x+1)")
        self.assertEqual(I("x/sqrt(x^2+1)"), "sqrt(x^2+1)")
        self.assertEqual(I("x/sqrt(x^2-1)"), "sqrt(x^2-1)")
        self.assertEqual(I("x/sqrt(1-x^2)"), "-sqrt(1-x^2)")

    def test_v5_asinh_radical_family(self) -> None:
        self.assertEqual(I("1/sqrt(x^2+1)"), "asinh(x)")
        self.assertEqual(I("1/sqrt((2*x+1)^2+1)"), "1/2*asinh(2*x+1)")

    def test_v52_real_log_radical_family(self) -> None:
        # These are valid on every connected real interval where |u| > 1.
        self.assertEqual(I("1/sqrt(x^2-1)"), "ln|x+sqrt(x^2-1)|")
        self.assertEqual(
            I("1/sqrt((2*x+1)^2-1)"),
            "1/2*ln|2*x+1+sqrt((2*x+1)^2-1)|",
        )
        self.assertEqual(last_integration_status(), "complete_direct")
        self.assertEqual(last_strategy_trace(), ())

    def test_v53_structured_real_domain_and_branches(self) -> None:
        report = explain_integration("1/sqrt(x^2-1)")
        self.assertEqual(report.output_expression, "ln|x+sqrt(x^2-1)|")
        self.assertTrue(report.complete)
        self.assertEqual(report.status, "complete_direct")
        self.assertEqual(report.real_domain.render(), "x < -1 OR x > 1")
        self.assertEqual(last_real_domain().render(), "x < -1 OR x > 1")
        self.assertEqual(len(report.conditional_branches), 2)
        self.assertEqual(len(last_conditional_branches()), 2)

        negative, positive = report.conditional_branches
        self.assertEqual(negative.condition_text(), "x < -1")
        self.assertEqual(negative.antiderivative_text(), "-acosh(-x)")
        self.assertEqual(positive.condition_text(), "x > 1")
        self.assertEqual(positive.antiderivative_text(), "acosh(x)")
        for branch in report.conditional_branches:
            derivative = core.derive_ast(branch.antiderivative)
            self.assertIsNotNone(derivative)
            self.assertEqual(core.ast_to_string_mode(derivative, "compat"), "1/sqrt(x^2-1)")

        bounded = explain_integration("1/sqrt(1-x^2)")
        self.assertEqual(bounded.real_domain.render(), "x > -1 AND x < 1")
        self.assertEqual(bounded.conditional_branches, ())

        scaled_bounded = explain_integration("1/sqrt(4-x^2)")
        self.assertEqual(scaled_bounded.real_domain.render(), "x > -2 AND x < 2")

        unrestricted = explain_integration("1/sqrt(x^2+1)")
        self.assertEqual(unrestricted.real_domain.render(), "all real x")

        affine = explain_integration("1/sqrt((2*x+1)^2-1)")
        self.assertEqual(affine.real_domain.render(), "x < -1 OR x > 0")
        for branch in affine.conditional_branches:
            derivative = core.derive_ast(branch.antiderivative)
            self.assertIsNotNone(derivative)
            self.assertEqual(
                core.ast_to_string_mode(derivative, "compat"),
                "1/sqrt((2*x+1)^2-1)",
            )

        intersected = explain_integration("1/sqrt(x^2-1)+1/sqrt(4-x^2)")
        self.assertEqual(
            intersected.real_domain.render(),
            "x < -1 AND x > -2 OR x > 1 AND x < 2",
        )

        negated = explain_integration("-1/sqrt(x^2-1)")
        self.assertEqual(
            tuple(branch.antiderivative_text() for branch in negated.conditional_branches),
            ("acosh(-x)", "-acosh(x)"),
        )
        for branch in negated.conditional_branches:
            derivative = core.derive_ast(branch.antiderivative)
            self.assertIsNotNone(derivative)
            self.assertEqual(
                core.ast_to_string_mode(derivative, "compat"),
                "-(1/sqrt(x^2-1))",
            )

        # A term outside the proof scope keeps the combined domain unknown.
        mixed = explain_integration("1/sqrt(x^2-1)+sqrt(x)")
        self.assertEqual(mixed.real_domain.render(), "real-domain analysis not implemented for this term")

        unparsed = explain_integration("ln|x|")
        self.assertEqual(unparsed.real_domain.render(), "input could not be parsed")

    def test_quadratic_log_primitives(self) -> None:
        self.assertEqual(__version__, "5.4.0")
        cases = {
            "ln(x^2+1)": "x*ln(x^2+1)-2*x+2*atan(x)",
            "ln((x-1)^2)": "(x-1)*ln((x-1)^2)-2*x",
            "ln(x^2-1)": "x*ln(x^2-1)-2*x+ln|(x+1)/(x-1)|",
            "ln(4-x^2)": "x*ln(4-x^2)-2*x+2*ln|(x+2)/(x-2)|",
            "ln(x^2-3*x+2)": "(x-3/2)*ln(x^2-3*x+2)-2*x+1/2*ln|(x-1)/(x-2)|",
            "ln((x+1/2)^2+1/4)": "(x+1/2)*ln((x+1/2)^2+1/4)-2*x+atan(2*x+1)",
        }
        for expr, expected in cases.items():
            with self.subTest(expr=expr):
                report = explain_integration(expr)
                self.assertEqual(report.output_expression, expected)
                self.assertEqual(report.status, "complete_direct")
                self.assertEqual(report.strategy_trace, ())
                self.assertEqual(report.unresolved_terms, ())
        self.assertEqual(I_norm("ln(x^2-1)"), "x*ln(x^2-1)-2*x+ln(abs((x+1)/(x-1)))")

    def test_log_positivity(self) -> None:
        cases = {
            "ln(x)": "x > 0",
            "ln(3-2*x)": "x < 3/2",
            "ln(x/3-1/5)": "x > 3/5",
            "ln(0)": "no real domain",
            "ln(2)": "all real x",
            "ln(2*x^2+x+3)": "all real x",
            "ln((x-1)^2)": "x < 1 OR x > 1",
            "ln(4-x^2)": "x > -2 AND x < 2",
            "x*ln(x^2-1)": "x < -1 OR x > 1",
            "ln(x^2-2)": "x^2-2 > 0",
            "ln(-(x-1)^2)": "no real domain",
        }
        for expr, expected in cases.items():
            with self.subTest(expr=expr):
                domain = explain_integration(expr).real_domain
                self.assertTrue(domain.complete)
                self.assertEqual(domain.render(), expected)
        I_norm("ln(x/3-1/5)")
        self.assertEqual(last_real_domain().alternatives[0][0].bound, Fraction(3, 5))
        self.assertIsNone(I_or_none("ln(-x^2-1)"))
        self.assertEqual(last_real_domain().render(), "no real domain")

    def test_periodic_pole_conditions(self) -> None:
        cases = {
            "tan(x)": "cos(x) != 0",
            "3*cot(2*x-1)": "sin(2*x-1) != 0",
            "tan(x/3+1/4)^2": "cos(1/3*x+1/4) != 0",
            "tan(x)+tan(x)^3": "cos(x) != 0",
            "tan(x)+cot(2*x)": "cos(x) != 0 AND sin(2*x) != 0",
            "tan(0)": "all real x",
            "cot(0)": "no real domain",
        }
        for expr, expected in cases.items():
            with self.subTest(expr=expr):
                self.assertEqual(explain_integration(expr).real_domain.render(), expected)
        pole = explain_integration("cot(x)").real_domain.alternatives[0][0]
        self.assertEqual(pole.subject, CallNode("sin", SymbolNode("x")))
        self.assertEqual((pole.relation, pole.bound), ("!=", Fraction(0)))

    def test_intersect_log_radical_and_pole_conditions(self) -> None:
        cases = {
            "ln(x)+1/sqrt(x^2-1)": "x > 1",
            "ln(x)+ln(-x)": "no real domain",
            "ln(x-1)+ln(3-x)+x^2": "x > 1 AND x < 3",
            "ln(x)+tan(x)": "x > 0 AND cos(x) != 0",
            "ln(x^2-1)+cot(x)": "x < -1 AND sin(x) != 0 OR x > 1 AND sin(x) != 0",
            "x/sqrt(1-x^2)": "x > -1 AND x < 1",
        }
        for expr, expected in cases.items():
            with self.subTest(expr=expr):
                self.assertEqual(explain_integration(expr).real_domain.render(), expected)

    def test_domain_precedes_cancellation(self) -> None:
        for integrate in (I, I_norm, I_or_none):
            self.assertEqual(integrate("ln(x)-ln(x)"), "0")
            self.assertEqual(last_real_domain().render(), "x > 0")
            self.assertEqual(integrate("0*tan(x)"), "0")
            self.assertEqual(last_real_domain().render(), "cos(x) != 0")
        self.assertEqual(I("∫ln(x**2+1) dx"), I("ln(x^2+1)"))
        self.assertEqual(last_real_domain().render(), "all real x")

    def test_negative_power_base_round_trip(self) -> None:
        expr = "ln((-x)^2+1)"
        self.assertEqual(core.N(expr), expr)
        self.assertEqual(I(expr), "x*ln((-x)^2+1)-2*x+2*atan(x)")
        self.assertEqual(last_real_domain().render(), "all real x")

    def test_unsupported_domain_stays_unknown(self) -> None:
        for expr in ("ln(1/x)", "ln(1+0/x)", "ln(x^3+1)", "tan(1/x)", "ln(x)+sqrt(x)"):
            with self.subTest(expr=expr):
                self.assertFalse(explain_integration(expr).real_domain.complete)
        self.assertIsNone(I_or_none("ln(x^3+1)"))
        self.assertEqual(last_unresolved_terms(), ("ln(x^3+1)",))
        self.assertIsNone(core.quadratic_or_lower(self._ast("(x+1)^1000000")))

    def test_trig_tan_cot_family(self) -> None:
        self.assertEqual(I("tan(x)"), "-ln|cos(x)|")
        self.assertEqual(I("tan(2*x+1)"), "-(1/2)*ln|cos(2*x+1)|")
        self.assertEqual(I("tan(x/3)"), "-3*ln|cos(1/3*x)|")
        self.assertEqual(I("cot(x)"), "ln|sin(x)|")
        self.assertEqual(I("2*tan(x)"), "-2*ln|cos(x)|")
        self.assertEqual(I("-3*cot(2*x)"), "-(3/2)*ln|sin(2*x)|")

    def test_trig_square_power_reduction(self) -> None:
        self.assertEqual(I("sin(x)^2"), "1/2*x-1/4*sin(2*x)")
        self.assertEqual(I("cos(x)^2"), "1/2*x+1/4*sin(2*x)")
        self.assertEqual(I("sin(2*x+1)^2"), "1/2*x-1/8*sin(4*x+2)")
        self.assertEqual(I("cos(2*x)^2"), "1/2*x+1/8*sin(4*x)")
        self.assertEqual(I("3*sin(x)^2"), "3*(1/2*x-1/4*sin(2*x))")

    def test_v5_bounded_strategies(self) -> None:
        self.assertEqual(I("ln(x)"), "x*ln(x)-x")
        self.assertEqual(last_integration_status(), "complete_strategy")
        self.assertEqual(last_strategy_trace(), ("general_u_substitution",))

        self.assertEqual(I("atan(x)"), "x*atan(x)-1/2*ln|1+x^2|")
        self.assertEqual(I("(2*x+1)*atan(x^2+x)"), "(x^2+x)*atan(x^2+x)-1/2*ln|1+(x^2+x)^2|")
        self.assertEqual(I("cos(x)*tan(sin(x))"), "-ln|cos(sin(x))|")
        self.assertEqual(I("cos(x)*sqrt(sin(x))"), "2/3*sin(x)*sqrt(sin(x))")

        self.assertEqual(I("sin(x)^4*cos(x)^3"), "1/5*sin(x)^5-1/7*sin(x)^7")
        self.assertEqual(last_integration_status(), "complete_strategy")
        self.assertEqual(last_strategy_trace(), ("trig_odd_power_substitution",))

        # Direct rules keep priority and do not spend strategy budget.
        self.assertEqual(I("sin(x)"), "-cos(x)")
        self.assertEqual(last_integration_status(), "complete_direct")
        self.assertEqual(last_strategy_trace(), ())

    def test_v52_even_trig_rewrite_and_recurse(self) -> None:
        self.assertEqual(I("sin(x)^2*cos(x)^2"), "1/8*x-1/32*sin(4*x)")
        self.assertEqual(last_integration_status(), "complete_strategy")
        self.assertEqual(last_strategy_trace(), ("trig_even_power_rewrite",))

        self.assertEqual(
            I("sin(2*x+1)^2*cos(2*x+1)^2"),
            "1/8*x-1/64*sin(8*x+4)",
        )
        self.assertEqual(last_integration_status(), "complete_strategy")
        self.assertEqual(last_strategy_trace(), ("trig_even_power_rewrite",))

    def test_v5_budget_and_failure_status(self) -> None:
        limited = engine.attempt_integrate_term_ast(
            self._ast("sin(x)^4*cos(x)^3"), StrategyBudget(max_candidates=0)
        )
        self.assertIsNone(limited.result)
        self.assertEqual(limited.status, BUDGET_EXHAUSTED)

        depth_limited = engine.attempt_integrate_term_ast(
            self._ast("sin(x)^4*cos(x)^3"), StrategyBudget(max_depth=0)
        )
        self.assertIsNone(depth_limited.result)
        self.assertEqual(depth_limited.status, BUDGET_EXHAUSTED)

        # The expansion cap is deterministic: it protects against binomial
        # growth rather than relying on wall-clock timing.
        self.assertEqual(I("sin(x)^2*cos(x)^35"), "sin(x)^2*cos(x)^35")
        self.assertEqual(last_integration_status(), "incomplete_budget_exhausted")
        self.assertTrue(last_strategy_trace()[-1].endswith("budget_exhausted"))

        self.assertEqual(I("sin(x)^32*cos(x)^2"), "sin(x)^32*cos(x)^2")
        self.assertEqual(last_integration_status(), "incomplete_budget_exhausted")
        self.assertEqual(last_strategy_trace(), ("trig_even_power_rewrite:budget_exhausted",))

        self.assertIsNone(I_or_none("sin(x^2)"))
        self.assertEqual(last_integration_status(), "incomplete_no_rule")

    def test_factored_irreducible_quadratic_products(self) -> None:
        self.assertEqual(
            I("1/((x^2+1)*(x^2+2*x+2))"),
            "-(1/5*ln|x^2+1|)+1/5*atan(x)+1/5*ln|x^2+2*x+2|+1/5*atan(x+1)",
        )
        self.assertEqual(I("x/((x^2+1)*(x^2+4))"), "1/6*ln|x^2+1|-1/6*ln|x^2+4|")
        self.assertEqual(
            I("1/((x+1)*(x^2+1)*(x^2+4))"),
            "1/10*ln|x+1|-1/12*ln|x^2+1|+1/6*atan(x)+1/30*ln|x^2+4|-1/30*atan(1/2*x)",
        )

    def test_supported_corpus_is_ast_native(self) -> None:
        """Successful integration paths must produce real AST nodes, not RawTextNode."""

        def contains_raw(node) -> bool:
            if isinstance(node, RawTextNode):
                return True
            if isinstance(node, core.BinOpNode):
                return contains_raw(node.left) or contains_raw(node.right)
            if isinstance(node, UnaryNode):
                return contains_raw(node.operand)
            if isinstance(node, core.CallNode):
                return contains_raw(node.arg)
            return False

        for expr in SUPPORTED_CORPUS:
            tree = parse_ast(core.N(expr))
            self.assertIsNotNone(tree, msg=expr)
            for _, term in engine.split_add_terms_ast(tree):
                out = engine.integrate_term_ast(term)
                self.assertIsNotNone(out, msg=f"AST rules missed: {expr}")
                self.assertFalse(contains_raw(out), msg=f"RawTextNode in result of: {expr}")

    def test_supported_corpus_numeric_derivative(self) -> None:
        """Math safety net: d/dx of every integration result must equal the integrand."""
        sample_points = (0.31, 0.77, 1.23, -0.41, 2.17, -1.62)
        h = 1e-6
        for expr in SUPPORTED_CORPUS:
            out = I(expr)
            checked = 0
            for x in sample_points:
                try:
                    lhs = (_evaluate(out, x + h) - _evaluate(out, x - h)) / (2 * h)
                    rhs = _evaluate(expr, x)
                except (ValueError, ZeroDivisionError, OverflowError):
                    continue
                checked += 1
                self.assertTrue(
                    math.isclose(lhs, rhs, rel_tol=1e-4, abs_tol=1e-6),
                    msg=f"I({expr}) = {out}: derivative {lhs} != integrand {rhs} at x={x}",
                )
            self.assertGreater(checked, 0, msg=f"no evaluable sample points for: {expr}")

    def test_i_or_none_failure_signaling(self) -> None:
        self.assertEqual(I_or_none("sin(x)"), "-cos(x)")
        self.assertTrue(last_integration_complete())

        self.assertIsNone(I_or_none("sin(x^2)"))
        self.assertFalse(last_integration_complete())

        self.assertIsNone(I_or_none("x + sin(x^2)"))
        self.assertEqual(I("x + sin(x^2)"), "1/2*x^2 + sin(x^2)")
        self.assertFalse(last_integration_complete())

        self.assertIsNone(I_or_none("ln|x|"))
        self.assertFalse(last_integration_complete())
        self.assertEqual(last_unresolved_terms(), ("ln|x|",))

        self.assertIsNone(I_or_none("ln|x| + x"))
        self.assertFalse(last_integration_complete())
        self.assertEqual(last_unresolved_terms(), ("ln|x|+x",))
        self.assertEqual(I("ln|x| + x"), "ln|x|+x")


if __name__ == "__main__":
    unittest.main()
