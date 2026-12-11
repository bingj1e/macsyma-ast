# Architecture

Macsyma AST is an AST-first rule-based integrator. After input normalization and
parsing, rules and v5 strategies match AST nodes and construct AST results;
strings exist only at the input and output boundaries.

## Pipeline

```
input string
  │  _prepare_input()         strip integral notation and normalize '**'
  ▼
parse_raw_ast()               tokenizer + recursive-descent parser   [parser.py]
  │  real_domain_for()        prove constraints on the source tree   [domain.py]
  │  simplify_ast()           normalization, exact coefficient merge [normalize.py]
  ▼
split_add_terms_ast()         split into signed top-level terms      [engine.py]
  │  conditional_branches_for()  branch primitives for each term     [domain.py]
  ▼
_candidate_ast_rules()        shape-based rule candidate selection   [engine.py]
  │  first rule that returns a node wins
  ▼
rule(node) -> ASTNode | None  match + construct result               [rules_atomic.py, rational.py]
  │                            via shared constructors               [build.py]
  ▼
strategy(node, budget)        bounded fallback after direct rules     [strategy.py]
  │  solved / no_rule / budget_exhausted
  ▼
format_signed_terms_mode()    render compat or norm output           [core.py]
```

A term whose candidates all return `None` is passed through unchanged and
recorded in the unresolved-terms state (`last_unresolved_terms()`).

## Module map

| Module | Owns |
| --- | --- |
| `macsyma/engine.py` | public API, term splitting, direct dispatch, attempt/status tracking |
| `macsyma/strategy.py` | `IntegrationAttempt`, deterministic budgets, and post-rule strategies |
| `macsyma/domain.py` | `RealDomain`, positivity, trigonometric poles and conditional antiderivatives |
| `macsyma/parser.py` | tokenizer, recursive-descent parser, surface normalization entry |
| `macsyma/ast_nodes.py` | immutable AST dataclasses (`NumberNode`, `BinOpNode`, `CallNode`, …), pattern variables |
| `macsyma/normalize.py` | `simplify_ast`, exact `Fraction` coefficient merging, multiplicative flattening, `ast_equiv` |
| `macsyma/build.py` | result constructors (`mul_coeff`, `ln_abs`, `linear_ast`, `sum_terms`, `scale_merged`, …) |
| `macsyma/rules_atomic.py` | the integration rules and rule tables |
| `macsyma/rational.py` | polynomial factorization, partial fractions (linear and quadratic multiplicities), Hermite reduction |
| `macsyma/polynomial.py` | univariate polynomial arithmetic over `Fraction`, linear-system solver |
| `macsyma/analysis.py` | re-exports of `derive_ast`, `match`, `coefficient_ratio` for rule authors |
| `macsyma/core.py` | shared calculus (`derive_ast`), AC-lite pattern matching, exact extractors, rendering |
| `macsyma/formatting.py` | numeric token formatting |

## Rule dispatch

`_candidate_ast_rules` inspects the simplified node shape and returns a short
ordered candidate tuple instead of scanning every rule:

- `a / b` → derivative-factor, radical templates, rational partial fractions, …
- `a ^ b` → trig powers, linear powers, plain powers
- `a * b` → derivative-factor, exp×trig, trig product-to-sum, integration by
  parts, coefficient extraction (`c*f`)
- `f(arg)` → the per-function linear rule (`exp`, `sin`, `cos`, `tan`, `cot`)
- `ln(q)` → integration by parts for quadratic `q`
- numbers → constant rule
- anything else → the full `AST_RULES_PRIMARY` table

`r_c_times_f_ast` strips exact numeric factors and recurses only through
`engine.integrate_term_direct_ast`, which is how scaled forms
(`3*exp(x)*sin(x)`) reach specialized direct rules without resetting strategy
budget. Recursive direct rules (integration by parts, trig power reduction,
Hermite reduction) recurse on **mathematically smaller** problems, so
termination is structural.

## Bounded strategy layer (v5)

`attempt_integrate_term_ast` tries direct rules first. If they decline, it
passes the unchanged AST term and one shared `StrategyBudget` to the ordered
strategy list. `IntegrationAttempt` is the partial-progress representation: it
carries an AST result when one exists, plus `direct`, `strategy`, `no_rule`, or
`budget_exhausted` state.

The first strategies are deliberately narrow:

- `general_u_substitution` enumerates function arguments and power bases, then
  accepts only candidates where `coefficient_ratio(remaining, derive_ast(u))`
  proves the remaining factor is a constant multiple of `du`.
- `trig_odd_power_substitution` handles same-argument
  `sin(u)^m*cos(u)^n` only when an exponent is odd and `u` is exact affine. It
  uses a capped binomial expansion, rather than open-ended identities.
- `trig_even_power_rewrite` handles both-even exact-affine products by rewriting
  them into a finite polynomial in `cos(2u)`. Every generated basis term calls
  back into `attempt_integrate_term_ast` with the same budget, so the rewrite
  cannot bypass direct-rule priority or recursive-depth limits.

The default budget permits at most four nested strategy dispatches, 24
candidates, and 16 generated expansion terms per public expression. It is
deterministic—never a wall-clock timeout—so tests can prove both normal failure
and budget exhaustion.

## Quadratic logarithms

Write `q = a*(t^2+h)` with `t = x+b/(2*a)` and `h = c/a-(b/(2*a))^2`.
On `q > 0`, the derivative of `t*ln(q)-2*x` is `ln(q)-2*h/(t^2+h)`.
The remaining integral has three cases. Set `s = sqrt(abs(h))`.

| Condition | Correction |
| --- | --- |
| `h > 0` | `2*s*atan(t/s)` |
| `h = 0` | `0` |
| `h < 0` | `s*ln(abs((t+s)/(t-s)))` |

The rule declines quadratics that are never positive. It builds an exact
`sqrt` node when `s` is irrational. The degree check runs before polynomial
expansion so a large power cannot trigger an unbounded expansion here.

## Structured real-domain analysis

The public integration functions parse the input once. Domain analysis reads
the source tree before simplification so that a cancellation such as
`ln(x)-ln(x)` retains the restriction `x > 0`. The normalized terms drive
integration and branch construction.
`RealDomain` stores a finite OR-of-AND constraint form; `IntegrationExplanation`
returns that domain together with status, trace, unresolved terms, and optional
`ConditionalAntiderivative` branches.

The positivity check for `ln(q)` and denominators `sqrt(q)` solves constant,
affine and quadratic inequalities over rational coefficients. If roots are
irrational, it preserves `q > 0` as an AST constraint. Tangent and cotangent
contribute `cos(q) != 0` and `sin(q) != 0`. These periodic constraints are
deduplicated independently of lower and upper bounds.

Supported reciprocal-square-root
quadratics normalize to a variable `u` and classify as `-1 < u < 1`, all real
`u`, or `u < -1 OR u > 1`. For the last case, the compatibility result remains
`ln|u+sqrt(u^2-1)|`, while the explanation provides `-acosh(-u)` and `acosh(u)`
on their respective real intervals. Conditions that cannot be proved are not
invented; they are returned as explicit unknown-domain metadata rather than an
implicit all-real result.

When several terms provide facts, `RealDomain.intersect()` forms the DNF
cross-product, keeps only the tightest exact lower/upper bound for each subject,
and discards contradictory open intervals. If any term is outside the proved
scope, the combined result remains explicitly unknown and retains the reason;
the engine never promotes a partial proof to a global domain claim.

## The rational subsystem

`rational.py` is the deepest pipeline:

1. `poly_from_ast` converts numerator/denominator to `dict[int, Fraction]`.
2. Factorization tries, in order: expanded-polynomial factorization (rational
   roots, irreducible quadratics, monic quartic perfect squares) and AST-form
   factor extraction (already-factored products keep their factors without
   expansion).
3. `partial_fraction_decompose_linear_quadratic` solves an exact linear system
   for residues, supporting linear factors with multiplicity and irreducible
   quadratic factors with multiplicity.
4. Each piece integrates to `ln|·|`, negative powers, `atan`, or recursively
   reduced quadratic powers (Hermite-style reduction).

## Invariants

These are enforced by tests and should survive any change:

1. **AST-native results.** Rules return `ASTNode` or `None`, never strings.
   `RawTextNode` may not appear in any supported result
   (`test_supported_corpus_is_ast_native`, `scripts/measure_rawtext.py`).
2. **Exact arithmetic first.** Coefficient algebra uses `Fraction`; floats only
   appear when the input itself is decimal, and are snapped conservatively.
3. **Math is verified numerically.** Every supported corpus expression passes
   `d/dx(I(f)) ≡ f` at sampled points
   (`test_supported_corpus_numeric_derivative`). Output strings are frozen in
   tests only after passing this gate.
4. **Failure is visible.** Unsupported terms pass through unchanged and are
   reported via `I_or_none` / `last_unresolved_terms`; a wrong answer is worse
   than no answer.
5. **Strategies are bounded and observable.** A strategy must consume a shared
   deterministic budget, retain AST-native outputs, and report no-rule versus
   budget-exhausted through `last_integration_status()`.
6. **Conditions are proof-scoped.** Domain metadata is structured and exact for
   supported families; unknown domain facts remain unknown rather than being
   inferred from numerical samples.

## Verification stack

```powershell
python -m unittest -q                 # freeze tests + structural + numeric gates
python scripts/measure_rawtext.py     # AST-native coverage metric
powershell scripts/iterate_round.ps1  # full round pipeline + dated iteration note
```

## History

The project grew from a single-file string-rewriting script. The round-by-round
migration record lives in [`macsyma/README.md`](../macsyma/README.md) and the
dated notes under [`notes/`](../notes/). v5 adds the first bounded strategy
layer on top of deterministic rules; see the [README roadmap](../README.md#roadmap)
for the next, deliberately constrained extensions.
