"""Count RawTextNode occurrences in successfully integrated result ASTs."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from macsyma import core, engine
from macsyma.ast_nodes import BinOpNode, CallNode, RawTextNode, UnaryNode

CORPUS = [
    ".5", "+2", "3e2", "1e-3", "-2.5E+4", "3", "-1", "+2.0",
    "exp(-3x+1)", "sin(-2x)", "cos(-2*x)",
    "2*x^2 + sin(3*x) - 1", "1e-3+x", "x+1e-3",
    "2x^2+sin(3x)-1",
    "(2*x+1)*exp(x^2+x)", "(2*x+1)*sin(x^2+x)", "(2*x+1)*cos(x^2+x)",
    "(2*x+1)/(x^2+x+1)", "3*x^2*(x^3+1)^4",
    "x*exp(2*x+1)", "x*sin(3*x)", "x*cos(3*x)",
    "sin(1e-1-2*x)", "exp(1e-1-2*x)", "1/(1e-1-2*x)",
    "x/(x^2+1)", "6*x^2*(x^3+1)^4",
    "x*ln(x^2+1)", "(2*x+1)*ln(x^2+x+1)", "x/(2*(x^2+1)+3)", "x*(2*(x^2+1)+3)^2",
    "x^2*exp(2*x+1)", "x^3*sin(2*x+1)", "x^2*cos(3*x-1)",
    "x^3", "sin(3*x)",
    "sin(x)", "exp(x)", "sin(1/3*x)", "sin(2*x/3+1/5)", "exp(1/3*x)",
    "x*cos(1/3*x)", "1/(1/3*x+1)", "1/(2/3*x+1/5)", "1/(x/3+1/5)",
    "x/(2/3*(x^2+1)+1/5)",
    "(x^2+1)/((x+1)*(x+2))", "1/(x*(x-1)^2)", "(3*x+5)/(x+1)^2",
    "1/(x^2-1)", "1/(x^2+2*x+1)", "(x^2+1)/(x^3+3*x^2+2*x)", "1/(2*x^2+4*x+2)",
    "1/(x^2+1)", "1/(x^2+2*x+2)", "1/(2*x^2+2)", "1/(2*x^2+x+3)",
    "(4*x+1)/(2*x^2+x+3)", "(x^2+1)/(x^2+1)",
    "1/((x^2+1)*(x+1))", "1/(x^4-1)", "1/(x^3+x)", "1/(x*(x^2+1))", "(x^2+1)/(x^4-1)",
    "tan(x)", "tan(2*x+1)", "cot(x)", "2*tan(x)",
    "sin(x)^2", "cos(2*x)^2", "3*sin(x)^2",
    "1/((x^2+1)*(x^2+2*x+2))", "x/((x^2+1)*(x^2+4))",
    # round 9 additions
    "sin(x)^3", "cos(x)^4", "tan(x)^2", "tan(x)^3", "cot(x)^2",
    "exp(x)*sin(x)", "exp(2*x)*cos(3*x)", "3*exp(x)*sin(x)",
    "sin(3*x)*sin(x)", "cos(3*x)*cos(x)", "sin(3*x)*cos(x)", "sin(x)*cos(x)",
    "1/(x^2+1)^2", "x/(x^2+1)^2", "(3*x+2)/(x^2+2*x+2)^2", "1/((x^2+1)^2*(x+1))",
    "1/(x^8-x^6)", "1/(x^6*(x^2-1))",
    # round 11 additions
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
    # v5.4 logarithms and real-domain intersections
    "ln(x^2+1)", "ln(x^2-1)", "ln(4-x^2)", "ln((x-1)^2)",
    "ln(2*x^2+x+3)", "ln(x^2-2)", "ln((x+1/2)^2+1/4)",
    "3*ln(x^2+1)", "ln(3-2*x)", "ln(x)+1/sqrt(x^2-1)", "tan(x)+cot(2*x)",
    "ln((-x)^2+1)", "ln(x^2-3*x+2)", "ln(2-x^2)",
]


def contains_raw(node) -> bool:
    if isinstance(node, RawTextNode):
        return True
    if isinstance(node, BinOpNode):
        return contains_raw(node.left) or contains_raw(node.right)
    if isinstance(node, UnaryNode):
        return contains_raw(node.operand)
    if isinstance(node, CallNode):
        return contains_raw(node.arg)
    return False


raw, clean, unresolved = [], [], []
for expr in CORPUS:
    tree = core.parse_ast(core.N(expr))
    assert tree is not None, expr
    has_raw = False
    ok = True
    for _, term in engine.split_add_terms_ast(tree):
        out = engine.integrate_term_ast(term)
        if out is None:
            ok = False
            continue
        if contains_raw(out):
            has_raw = True
    if not ok:
        unresolved.append(expr)
    elif has_raw:
        raw.append(expr)
    else:
        clean.append(expr)

total = len(raw) + len(clean)
print(f"supported corpus: {total}  |  RawTextNode-containing: {len(raw)}  |  AST-native: {len(clean)}")
if unresolved:
    print("unresolved:", unresolved)
print("\nstill raw:")
for e in raw:
    print("  ", e)
