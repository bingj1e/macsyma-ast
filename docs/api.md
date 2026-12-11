# Public API Reference

All public functions are exported from the `macsyma` package (and re-exported by
the compatibility entrypoint `Macsyma.py`):

```python
from macsyma import (
    I, I_norm, I_or_none, last_integration_complete, last_integration_status,
    last_strategy_trace, last_unresolved_terms, last_real_domain,
    last_conditional_branches, explain_integration, __version__,
)
```

## Functions

### `I(expr: str) -> str`

Integrates `expr` with respect to `x` and returns a symbolic result string in
compatibility format.

```python
>>> I("x^3")
'1/4*x^4'
>>> I("1/(x^2+1)")
'atan(x)'
>>> I("2*x^2 + sin(3*x) - 1")
'2/3*x^3 - (1/3)*cos(3*x) - x'
```

Unsupported terms are **passed through unchanged** rather than raising an
exception, so a partially supported sum still produces a readable result:

```python
>>> I("x + sin(x^2)")
'1/2*x^2 + sin(x^2)'        # sin(x^2) was not integrated
```

Use `I_or_none` or the status functions below when you need to detect this.

### `I_norm(expr: str) -> str`

Same integration pipeline, but renders a normalized stable output: terms are
sorted, display spaces removed, and `ln|u|` is rendered as `ln(abs(u))`. Two
inputs that normalize to the same expression produce identical `I_norm` output:

```python
>>> I_norm("x + 1e-3") == I_norm("1e-3 + x")
True
```

### `I_or_none(expr: str) -> str | None`

Like `I()`, but returns `None` when **any** term could not be integrated
(including unparseable input):

```python
>>> I_or_none("sin(x)")
'-cos(x)'
>>> I_or_none("x + sin(x^2)")    # one unresolved term poisons the result
None
```

### `last_integration_complete() -> bool`

Whether the most recent `I` / `I_norm` / `I_or_none` call integrated every term.

### `last_integration_status() -> str`

The detailed outcome of the most recent public call. The possible values are:

| Status | Meaning |
| --- | --- |
| `complete_direct` | Direct AST rules solved every term. |
| `complete_strategy` | At least one bounded v5 strategy solved a term. |
| `incomplete_no_rule` | No direct rule or permitted strategy matched a term. |
| `incomplete_budget_exhausted` | A strategy limit stopped further candidate or expansion work. |
| `unparsed` | The normalized input could not be parsed. |

### `last_strategy_trace() -> tuple[str, ...]`

The names of strategies used by the most recent call, or the strategy whose
budget was exhausted. The v5.2 strategies are `general_u_substitution`,
`trig_odd_power_substitution`, and `trig_even_power_rewrite`.

```python
>>> I("sin(x)^4*cos(x)^3")
'1/5*sin(x)^5-1/7*sin(x)^7'
>>> last_integration_status(), last_strategy_trace()
('complete_strategy', ('trig_odd_power_substitution',))
```

### `last_real_domain() -> RealDomain`

The exact real-domain requirements proved for the most recent public call.
`RealDomain` stores alternatives in disjunctive normal form and renders them
with `.render()`. For constant, affine and quadratic polynomials `q`, both
`ln(q)` and a denominator `sqrt(q)` require `q > 0`. Rational endpoints appear
as open intervals. Irrational endpoints retain the polynomial inequality.
For `tan(q)` and `cot(q)`, a `!=` constraint excludes all poles in one expression.

```python
>>> explain_integration("ln(3-2*x)").real_domain.render()
'x < 3/2'
>>> explain_integration("ln(x^2-2)").real_domain.render()
'x^2-2 > 0'
>>> explain_integration("ln(x)+1/sqrt(x^2-1)").real_domain.render()
'x > 1'
>>> explain_integration("tan(x)+cot(2*x)").real_domain.render()
'cos(x) != 0 AND sin(2*x) != 0'
```

Check `report.real_domain.complete` separately from `report.complete`. The
first indicates whether the domain is known. The second records whether
integration succeeded. For example, `ln(-x^2-1)` has a proven empty domain
and no real primitive. An unproved domain has `complete=False` and a note.
The domain describes the input even if simplification cancels a term.

### `last_conditional_branches() -> tuple[ConditionalAntiderivative, ...]`

Branch-specific real antiderivatives proved for individual terms of the most
recent call. Each branch has a `condition_text()` and `antiderivative_text()`
method. Use the report's `real_domain` for restrictions on the whole sum.

### `explain_integration(expr: str) -> IntegrationExplanation`

Runs compatibility-mode integration and returns the result, completeness and
strategy status, real domain, conditional branches, trace, and unresolved
terms as one immutable report.

```python
>>> report = explain_integration("1/sqrt(x^2-1)")
>>> report.output_expression
'ln|x+sqrt(x^2-1)|'
>>> report.real_domain.render()
'x < -1 OR x > 1'
>>> [(b.condition_text(), b.antiderivative_text()) for b in report.conditional_branches]
[('x < -1', '-acosh(-x)'), ('x > 1', 'acosh(x)')]
```

### `last_unresolved_terms() -> tuple[str, ...]`

The terms the most recent call could not integrate, as canonical strings.

```python
>>> I("x + sin(x^2) + exp(x^2)")
'1/2*x^2 + sin(x^2) + exp(x^2)'
>>> last_unresolved_terms()
('sin(x^2)', 'exp(x^2)')
```

> Note: the status functions reflect module-level state from the most recent
> call in the current process. They are not thread-safe.

### `__version__`

The package version string (e.g. `"5.4.0"`).

## Input syntax

The integration variable is always `x`.

| Feature | Example |
| --- | --- |
| operators | `+  -  *  /  ^` with standard precedence; parentheses |
| implicit multiplication | `2x^2`, `3sin(2x)` are accepted |
| function calls | `sin cos tan cot exp ln sqrt atan asin asinh acosh` |
| numbers | integers, decimals (`.5`), scientific (`3e2`, `1e-3`, `-2.5E+4`) |
| exact fractions | `1/3*x`, `x/3`, `2*x/3+1/5` keep exact `Fraction` coefficients |
| integral notation | a trailing `dx` / `*dx` is stripped: `(2*x+1)*exp(x^2+x) dx` |

Input that cannot be tokenized (for example a `\|` character) is returned
unchanged and reported through the unresolved-tracking API.

## Output conventions

- Compatibility mode (`I`) joins top-level terms with spaced `+` / `-` and
  renders absolute-value logarithms as `ln|u|`.
- Coefficients are exact rationals whenever the input is rational
  (`3/2*ln|2/3*x+1/5|`); decimal inputs stay decimal (`1/2*cos(-2*x+0.1)`).
- Antiderivatives omit the integration constant `+ C`.
- Results are verified in CI by numeric differentiation against the integrand
  (see `test_supported_corpus_numeric_derivative` in `test_macsyma.py`).
- `asinh` is emitted for exact upward reciprocal-square-root quadratics such as
  `1/sqrt(x^2+1)`.
- For exact real `sqrt(u^2-1)` quadratics, the engine emits the branch-safe
  interval form `ln|u+sqrt(u^2-1)|`; for example,
  `I("1/sqrt(x^2-1)")` is `ln|x+sqrt(x^2-1)|`. This identity applies on each
  real interval satisfying `|u| > 1`; the engine does not claim a principal
  complex `acosh` convention.
- `explain_integration()` exposes real `acosh` branches only with their proven
  interval constraints; it does not imply a global complex branch convention.

## Capability surface

See the [README](../README.md#current-capability-surface) for the supported
integral families and worked examples, and `test_macsyma.py::SUPPORTED_CORPUS`
for the exact regression corpus.
