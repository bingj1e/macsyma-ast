# Macsyma Mini Integrator

A rule-based symbolic integrator with an AST-first core and a packaged project layout.

Current version: `5.4.0`

## Quick Start

- Run demo (compat entry): `python Macsyma.py`
- Run demo (package entry): `python -m macsyma`
- Run tests: `python -m unittest -q`

## Public API

- Compatibility import: `from Macsyma import I`
- Compatibility import (normalized output): `from Macsyma import I_norm`
- Package import: `from macsyma import I, I_norm, I_or_none, last_integration_complete`
- Version: `from macsyma import __version__`

`I(expr: str) -> str` integrates the expression string and returns a symbolic result.
Unsupported terms are passed through unchanged; `I_or_none(expr)` returns `None` instead
when any term could not be integrated, and `last_integration_complete()` reports the
status of the most recent call.

## Mathematical Upgrade Highlights (v3.0.0)

- Added substitution family for:
  - `c*u'(x)*ln(u(x))`
  - `c*u'(x)/(a*u(x)+b)`
  - `c*u'(x)*(a*u(x)+b)^n`
- Added recursive integration-by-parts family for:
  - `x^n*exp(a*x+b)` (`n >= 2`)
  - `x^n*sin(a*x+b)` (`n >= 2`)
  - `x^n*cos(a*x+b)` (`n >= 2`)

## Round 2 Engine Upgrade

- `I()` now dispatches with AST-first flow. Round 10 removed the legacy string-rule fallback.
- Primary AST rules migrated in this round:
  - derivative-factor family (`u'`-driven substitutions)
  - linear `exp(a*x+b)`, `sin(a*x+b)`, `cos(a*x+b)`
- Unparseable inputs are passed through unchanged and recorded as unresolved.

## Round 3 Algebra Upgrade

- Added dual output modes:
  - `I(expr)` keeps compatibility output style.
  - `I_norm(expr)` returns normalized stable output.
- Added AST output rendering path (`compat` / `norm`) and AST node fallback wrapper for legacy text outputs.
- Added AC-lite pattern matching for commutative `+`/`*` matching in bounded cases.
- Added polynomial algebra foundation in `macsyma/polynomial.py`:
  - `poly_add`, `poly_sub`, `poly_mul`, `poly_divmod`, `poly_gcd`, `poly_monic`
- Added first partial-fraction integration path for already-factored linear factors with multiplicities.
- Expanded the partial-fraction entry path to accept expanded polynomial denominators when they fully split into rational linear factors.
- Tightened rational-coefficient rendering so linear substitutions / parts recurrences prefer exact fractional coefficients over decimal approximations when the input is rational.

## Round 4 Structure Upgrade

- Moved the public integration flow into `macsyma/engine.py`; it now owns AST-first dispatch, legacy fallback, `I()`, and `I_norm()`.
- Split concrete AST nodes into `macsyma/ast_nodes.py`, parsing into `macsyma/parser.py`, formatting helpers into `macsyma/formatting.py`, and shared type aliases into `macsyma/types.py`.
- Moved rational-function factorization, partial-fraction solving, and irreducible-quadratic rational integration into `macsyma/rational.py`.
- Moved special template rules into `macsyma/rules_special.py`; `macsyma/rules_atomic.py` now owns the rule tables used by the engine.
- Replaced the single global AST-rule scan in the engine with shape-based candidate selection for divisions, powers, products, calls, and constants.

## Round 5 Normalize Extraction

- Moved AST normalization, exact rational coefficient merging, multiplicative flattening, and AST equivalence helpers into `macsyma/normalize.py`.
- Kept `core.py` compatibility wrappers for existing internal callers while shifting implementation ownership out of the monolith.
- Added direct normalization regression coverage for exact rational add/multiply simplification and flattened product equivalence.

## Round 6 Atomic Rules Extraction (v4.0.0)

- Moved atomic/general rule implementations into `macsyma/rules_atomic.py`.
- Kept `core.py` compatibility wrappers so legacy internal imports continue to work while ownership shifts to the rule module.
- Added direct rule characterization tests for linear reciprocal, linear powers, derivative-factor substitutions, linear trig/exp rules, and integration-by-parts rules.

## Round 7 AST-Native Rules and Capability Wave (v4.1.0)

- Added `macsyma/build.py`: shared AST result constructors (`mul_coeff`, `ln_abs`,
  `linear_ast`, `sum_terms`, `scale_merged`, ...). New rules construct real AST nodes
  instead of legacy raw-text outputs; `rational.py` now uses the shared constructors.
- New integration capabilities (all AST-native):
  - `tan(a*x+b)` and `cot(a*x+b)`
  - power reduction for `sin(a*x+b)^2` and `cos(a*x+b)^2`
  - partial fractions over already-factored products of distinct irreducible
    quadratic factors (e.g. `1/((x^2+1)*(x^2+2*x+2))`), mixed with linear factors
- `r_c_times_f_ast` now falls back to the AST engine (with exact `Fraction`
  coefficient merging) when the legacy string engine has no rule, so scaled forms
  like `2*tan(x)` integrate.
- Added explicit failure signaling: `I_or_none()` returns `None` when any term stays
  unintegrated; `last_integration_complete()` / `last_unresolved_terms()` expose the
  status of the last call.

## Round 8 De-Stringified Rule Outputs (v4.2.0)

- All atomic AST rules now construct real AST nodes via `macsyma/build.py`
  (`r_const_ast`, `r_pow_ast`, `r_one_over_linear_ast`, `r_linear_pow_ast`,
  `r_exp/sin/cos_linear_ast`, `r_derivative_factor_ast`).
- Added `r_parts_x_pow_call_ast`: AST-native recursive integration by parts for
  `x^n * exp/sin/cos(a*x+b)`, replacing the legacy string recursion on the AST path.
- `r_c_times_f_ast` is AST-first: exact `Fraction` coefficient merging through the
  AST engine; Round 10 removed the legacy string fallback.
- Metric: on the 74-expression supported corpus, integration results containing
  `RawTextNode` went from 47 to 0 (`scripts/measure_rawtext.py`); a regression test
  (`test_supported_corpus_is_ast_native`) locks this in.
- Compat output is re-frozen to the canonical AST renderer format (e.g. `1/4*x^4`
  instead of `x^4/(4)`, `1/2*ln|x^2+1|` instead of `1/2*(ln|x^2+1|)`). All re-frozen
  outputs were verified by numeric differentiation.
- `RawTextNode` was removed from supported integration results; Round 10 narrows
  unresolved handling to parse failures and AST terms without a rule.

## Round 9 Math Expansion on Verified Foundations (v4.3.0)

- Institutionalized the math safety net: `test_supported_corpus_numeric_derivative`
  numerically differentiates every result over an 80-expression supported corpus and
  compares against the integrand. Output strings are only frozen after passing it.
- Retired `macsyma/rules_special.py`. The `1/(x^8-x^6)` template output was
  mathematically wrong (leading `ln|x|` where `x^-1` belongs — caught by the new
  numeric harness); these forms now route through verified partial fractions.
- New integration capabilities (all AST-native):
  - `exp(a*x+b) * sin/cos(c*x+d)` cyclic-parts closed form
  - product-to-sum for `sin/cos(a1*x+b1) * sin/cos(a2*x+b2)` (incl. `sin(x)*cos(x)`)
  - power reduction for `sin^n/cos^n` (recursive) and `tan^n/cot^n` (closed under
    `tan/cot`), generalizing the previous `n == 2` rules
  - repeated irreducible-quadratic factors via Hermite-style reduction
    (`1/(x^2+1)^2`, `(3*x+2)/(x^2+2*x+2)^2`, mixed denominators like
    `1/((x^2+1)^2*(x+1))`); partial fractions now accept quadratic multiplicities
- Added `core.coefficient_ratio` (exact `Fraction`/float) and migrated
  `r_derivative_factor_ast` off the string-returning `coefficient_for_multiple`.

## Round 10 Legacy Terminal Removal (v4.4.0)

- Removed the legacy string integration engine path: no `_integrate_*_legacy`,
  no `ATOMIC_RULES`, and no string rule wrappers such as `r_pow` /
  `r_one_over_linear`.
- Simplified engine fallback semantics:
  - parseable unsupported terms are returned unchanged and recorded in
    `last_unresolved_terms()`;
  - unparseable inputs are returned unchanged and recorded as unresolved;
  - `I_or_none()` returns `None` for both cases, including mixed unparseable
    expressions such as `ln|x| + x`.
- `r_c_times_f_ast` now scales through the AST engine for exact and float numeric
  coefficients; the former legacy string fallback is gone.
- `core.py` shed the dead legacy helpers (`split_top_safe`, `_scale_integral`,
  `_node_from_legacy_output`, `recip_fmt` wrappers, and string rule matchers).

## Round 11 Radical and Inverse-Trig Expansion (v4.5.0)

- Extended `derive_ast` with `tan`, `cot`, `atan`, `sqrt`, and `asin`.
- Added AST-native radical templates:
  - `1/sqrt(1-x^2) -> asin(x)`
  - `1/sqrt(a^2-(linear)^2) -> asin(...)` with exact square normalization
  - `q'(x)/sqrt(q(x)) -> 2*sqrt(q(x))`
- Expanded rational factorization to recognize monic quartics that are exact
  squares of irreducible quadratics, so expanded inputs like
  `1/(x^4+2*x^2+1)` integrate the same way as `1/(x^2+1)^2`.
- Numeric derivative coverage now includes radical/inverse-trig forms; RawText
  coverage is 100 supported expressions, all AST-native.

## Round 12 Bounded Strategy Layer (v5.0.0)

- Added `macsyma/strategy.py` and the internal `IntegrationAttempt` result
  model. Direct AST rules still run first; only then may a strategy return an
  AST result, `no_rule`, or `budget_exhausted`.
- Added deterministic `StrategyBudget` limits: four nested strategy dispatches,
  24 candidate inspections, and 16 generated expansion terms per public
  expression. This is a reproducible performance guard, not a wall-clock
  timeout.
- Added verified general `u`-substitution for selected primitive families,
  including `ln`, `atan`, `sqrt`, inverse trig, and `asinh`, when the remaining
  factor is provably a constant multiple of `u'`.
- Added exact-affine odd-power trig splitting. For example,
  `sin(x)^4*cos(x)^3 -> 1/5*sin(x)^5-1/7*sin(x)^7`.
- Added exact `asinh` reciprocal-root templates:
  `1/sqrt(x^2+1) -> asinh(x)` and
  `1/sqrt((2*x+1)^2+1) -> 1/2*asinh(2*x+1)`.
  The `acosh` family remains unsupported until domain/branch behavior is
  explicit.
- Added public outcome observability through `last_integration_status()` and
  `last_strategy_trace()`, which distinguish no-rule from budget exhaustion.
- Validation now covers 109 supported expressions, all AST-native, with 49
  unit tests and numeric derivative checks.

## Round 13 Real Log Radicals and Rewrite Recursion (v5.2.0)

- Added an exact reciprocal-root template for real `sqrt(u^2-1)` quadratics.
  It emits `ln|u+sqrt(u^2-1)|`, which differentiates to the integrand on every
  connected real interval where `|u| > 1`; no ambiguous symbolic `acosh`
  branch is claimed.
- Added `trig_even_power_rewrite`, a bounded rewrite-and-recurse strategy for
  exact-affine `sin(u)^(2m)*cos(u)^(2n)`. It expands only into the finite
  polynomial `(1-cos(2u))^m*(1+cos(2u))^n / 2^(m+n)` and returns each basis term
  to the shared strategy engine.
- The shared candidate, expansion, and depth budgets now guard both direct
  strategy matching and recursive rewrite integration. For example,
  `sin(x)^32*cos(x)^2` visibly reports budget exhaustion rather than attempting
  an unbounded expansion.
- Validation now covers 113 supported expressions, all AST-native, with 51
  unit tests and numeric derivative checks.

## Round 14 Structured Real-Domain Analysis (v5.3.0)

- Added `macsyma/domain.py` with immutable `RealConstraint`, `RealDomain`,
  `ConditionalAntiderivative`, and `IntegrationExplanation` models.
- Added `explain_integration(expr)`, `last_real_domain()`, and
  `last_conditional_branches()`. These expose metadata without changing the
  compatibility strings returned by `I()` / `I_norm()` / `I_or_none()`.
- Exact reciprocal-square-root quadratic templates now prove their real domain
  after normalization: bounded `asin` forms, unrestricted `asinh` forms, and
  two-interval `sqrt(u^2-1)` forms.
- For the two-interval family, explanation reports
  `-acosh(-u)` when `u < -1` and `acosh(u)` when `u > 1`. Their symbolic
  derivatives are checked against the original integrand.
- Validation has 52 unit tests; the 113-expression AST-native corpus remains
  unchanged because this release adds explanation evidence rather than a new
  integration family.

## Round 15 Quadratic Logarithms and Real Domains (v5.4.0)

- Integrate `ln(a*x^2+b*x+c)` by completing the square. The correction uses
  an arctangent, an absolute logarithm, or vanishes for a repeated root.
- Track positivity and periodic pole exclusions on the original expression.
  Cancellation preserves the domain of every supported input term.
- Keep parentheses around negative bases when rendering powers.
- All 59 tests pass. The structural coverage script reports 127 AST-native
  expressions and no raw text.

## Local Iteration Automation

- Add note entry only:
  - `powershell -ExecutionPolicy Bypass -File scripts/new_note_entry.ps1 -Goal "..." -Changes "..."`
- Run one-click round pipeline:
  - `powershell -ExecutionPolicy Bypass -File scripts/iterate_round.ps1 -Goal "..." -Changes "..."`

Pipeline steps:
- run `python -m unittest -q` (fail-fast)
- run `python -m py_compile` over `Macsyma.py`, every `macsyma/*.py`, and `test_macsyma.py` (fail-fast)
- append UTF-8 iteration note to `notes/YYYY-MM-DD.md`
- print summary and current version (`5.4.0`)
- measure AST-native coverage: `python scripts/measure_rawtext.py` (run from repo root)

## Project Structure

- `Macsyma.py`: compatibility entrypoint
- `macsyma/core.py`: remaining derivative, matching, polynomial conversion, rendering, and compatibility wrappers
- `macsyma/api.py`: stable API export
- `macsyma/engine.py`: integration dispatch, shape-based AST rule selection, unresolved tracking, and public `I`/`I_norm`
- `macsyma/parser.py`: tokenization and recursive-descent parser
- `macsyma/ast_nodes.py`: AST node and pattern variable definitions
- `macsyma/normalize.py`: AST normalization, exact coefficient merging, flattening, and equivalence helpers
- `macsyma/build.py`: shared AST result constructors for rule outputs
- `macsyma/analysis.py`: derivative/matching helper exports
- `macsyma/rules_atomic.py`: atomic/general rule implementations and rule table ownership
- `macsyma/rational.py`: rational-function factorization, partial fractions, and integration
- `macsyma/strategy.py`: bounded strategy dispatch, result status, and budgets
- `macsyma/domain.py`: structured real-domain and conditional-branch analysis
- `macsyma/formatting.py`: formatting helpers
- `macsyma/polynomial.py`: univariate polynomial algebra over `Fraction`
- `macsyma/types.py`: shared types
- `macsyma/cli.py`: demo runner
- `notes/`: per-iteration important notes (by date)

## Iteration Notes

- Daily notes file: `notes/YYYY-MM-DD.md`
- Each implementation iteration appends an entry with:
  - `Iteration ID`
  - `Goal`
  - `Changes`
  - `Why`
  - `Risks`
  - `Verification`
  - `Next`

## Rollback

Single-file backups created before packaging:

- `Macsyma.singlefile.backup.py`
- `Macsyma.singlefile.backup.20260207-130625.py`
