# Adding an Integration Rule

This is the most common way to extend the project. The contract is small but
strict; the test suite enforces most of it.

## The rule contract

A rule is a function `(ASTNode) -> Optional[ASTNode]` in `macsyma/rules_atomic.py`:

- return `None` when the node does not match — never raise for a non-match;
- return a **constructed AST node** when it does — never build strings;
- use exact `Fraction` coefficients; only fall back to floats when the input
  itself is decimal;
- be conservative: if you cannot produce a provably correct result, return
  `None` and let the term pass through visibly.

## Worked example

The tangent rule, end to end:

```python
def r_tan_linear_ast(node: ASTNode) -> Optional[ASTNode]:
    matched = _linear_call_match(node, "tan")     # 1. match
    if matched is None:
        return None
    a, arg = matched                              # a: Fraction or decimal fallback; canonical AST
    return build.mul_coeff(                       # 2. construct
        Fraction(-1) / a,
        build.ln_abs(CallNode("cos", arg)),
    )
```

**Matching helpers** (use the named owning module; only the documented public
subset is re-exported via `macsyma/analysis.py`):

| Helper | Use |
| --- | --- |
| `core.simplify_ast(node)` | always simplify before inspecting shape |
| `core.match(node, pattern)` | AC-lite structural matching with `pattern_var` |
| `core._extract_linear_pair_exact(arg)` | `a*x+b` as exact `(Fraction, Fraction)` |
| `_linear_parts(arg)` (rules_atomic) | linear slope + canonical arg node, float-tolerant |
| `core.derive_ast(u)` | symbolic derivative (extend it when adding functions) |
| `core.coefficient_ratio(expr, target)` | is `expr` a constant multiple of `target`? |

**Construction helpers** (`macsyma/build.py`):

| Helper | Produces |
| --- | --- |
| `mul_coeff(frac, node)` | `c*node` with `0/1/-1` handled |
| `scale_merged(frac, node)` | like `mul_coeff` but merges `node`'s own leading coefficient |
| `ln_abs(node)` | `ln\|node\|` |
| `linear_ast(a, b)` / `affine_ast(base, a, b)` | canonical `a*x+b` / `a*base+b` |
| `sum_terms([t1, t2, ...])` | a `+`/`-` chain with sign normalization |

## Wiring it up

1. **Dispatch** — add the rule to the matching shape branch in
   `engine._candidate_ast_rules` (`/`, `^`, `*`, call name, …) and to
   `AST_RULES_PRIMARY` in `rules_atomic.py`.
2. **Derivatives** — if the rule introduces a new function name, teach
   `core.derive_ast` its derivative and add a case to the characterization test.
3. **Evaluation** — add the function to `_EVAL_FUNCS` in `test_macsyma.py` so
   the numeric harness can check it.

## Adding a strategy

Use `macsyma/strategy.py` only when a direct rule cannot express a small,
mechanically checked search. A strategy receives a simplified AST term, a
shared `StrategyBudget`, and an `integrate_candidate` callback after every
direct rule has declined.

1. Enumerate candidates from a finite structural source, such as call
   arguments or power bases; call `budget.claim_candidate()` before inspecting
   each one.
2. Accept a rewrite only after an exact structural or derivative check. For
   example, v5 substitution requires `coefficient_ratio(remaining, derive_ast(u))`.
3. Cap any expansion with `budget.claim_expansion(term_count)`. Never use elapsed
   time as mathematical control flow.
4. For a finite rewrite, send each generated AST basis term through
   `integrate_candidate(candidate, budget)` rather than calling an alternate
   engine. This preserves direct-rule priority and the shared recursive limit.
5. Return an `IntegrationAttempt` with a constructed AST, or `None` for a clean
   non-match. Return `budget_exhausted` only when the shared guard actually
   stops work.

Add one test for a solved case, one for an ordinary no-rule result, and one for
the budget limit. Direct rules must continue to solve first and leave
`last_strategy_trace()` empty.

## Adding a real-domain fact

Put condition analysis in `macsyma/domain.py`, separate from rendering and the
compatibility API. A domain fact must be a structural proof, not a collection of
sampled points:

1. Represent it with `RealConstraint` and `RealDomain`, using finite
   alternatives of conjunctions.
2. For branch-specific primitives, return `ConditionalAntiderivative` values
   whose own symbolic derivatives equal the integrand under the stated branch.
3. Preserve the `I()` compatibility string; surface conditions through
   `explain_integration()` instead.
4. Test the rendered domain, every branch derivative, an unrestricted case,
   a multi-term intersection (including an empty or tightened interval when
   relevant), and an unparsed/unknown-domain case.

## Verifying and freezing

Order matters: verify the math first, freeze the string second.

1. Add representative inputs to `SUPPORTED_CORPUS` in `test_macsyma.py`. This
   automatically subjects them to:
   - the numeric gate — `d/dx(I(f)) ≡ f` at sampled points;
   - the structural gate — the result AST contains no `RawTextNode`.
2. Run `python -m unittest -q`. Only after both gates pass, freeze the exact
   output strings in a dedicated `test_*` method.
3. Add the inputs to the corpus in `scripts/measure_rawtext.py` and confirm the
   metric stays at 100% AST-native.
4. Finish with the round pipeline (runs tests, `py_compile`, and appends a
   dated note):

   ```powershell
   powershell -File scripts/iterate_round.ps1 -Goal "..." -Changes "..."
   ```

If your sample points hit domain edges (radicals, `tan` poles), pick inputs so
that at least one default sample point is valid — the harness skips points that
raise, but requires at least one evaluable point per expression.

## What not to do

- Don't construct output via f-strings or `RawTextNode` — the structural test
  will fail, and that path was deliberately removed in v4.2–v4.4.
- Don't freeze an output string you haven't numerically verified. A frozen
  wrong answer is the worst failure mode this project has had (see the
  `1/(x^8-x^6)` template bug fixed in v4.3).
- Don't widen a rule beyond what you can verify: prefer an exact-only rule that
  returns `None` elsewhere over an approximate rule that always answers.
