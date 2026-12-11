# Macsyma AST

Macsyma AST is a small symbolic integration engine written in Python. The project
started as a rule-based calculus script and has been migrated into an AST-first
integrator with explicit parsing, normalization, rule dispatch, rational-function
support, and numeric regression checks.

Current version: `5.4.0`

The integrator works in two layers.

1. deterministic AST rules for known mathematical templates;
2. a bounded strategy layer that can try rewrites, substitutions, and recursive
   decomposition when no direct rule matches.

## Why This Project Exists

This repository is intentionally educational and engineering-oriented. It is not
trying to compete with SymPy. Instead, it is a compact codebase for learning how a
symbolic integrator grows:

- from string matching to parsed ASTs;
- from ad hoc formatting to structured result nodes;
- from isolated rules to shared algebra utilities;
- from manually inspected examples to numeric derivative regression tests;
- from a monolithic file to modules with clearer ownership.

That makes the project useful as a study case for parser design, symbolic
normalization, rule dispatch, partial fractions, regression testing, and iterative
software architecture.

## Quick Start

```powershell
python Macsyma.py
python -m macsyma
python -m unittest -q
```

Basic API usage:

```python
from Macsyma import I, I_norm, I_or_none, explain_integration, last_integration_status, last_strategy_trace, last_unresolved_terms

print(I("1/(x^2+1)"))        # atan(x)
print(I("ln(x^2+1)"))        # x*ln(x^2+1)-2*x+2*atan(x)
print(I("1/sqrt(1-x^2)"))    # asin(x)
print(I("1/sqrt(x^2+1)"))    # asinh(x)
print(I("sin(x)^4*cos(x)^3")) # 1/5*sin(x)^5-1/7*sin(x)^7
print(I("sin(x)^2*cos(x)^2")) # 1/8*x-1/32*sin(4*x)
print(I_or_none("ln|x| + x")) # None for unsupported/unparseable input
print(last_integration_status())
print(last_strategy_trace())
print(last_unresolved_terms())

report = explain_integration("1/sqrt(x^2-1)")
print(report.real_domain.render())       # x < -1 OR x > 1
for branch in report.conditional_branches:
    print(branch.condition_text(), branch.antiderivative_text())
# x < -1 -acosh(-x)
# x > 1 acosh(x)

print(explain_integration("ln(x)+1/sqrt(x^2-1)").real_domain.render())  # x > 1
print(explain_integration("tan(2*x+1)").real_domain.render())  # cos(2*x+1) != 0
```

The compatibility entrypoint is `Macsyma.py`. The package entrypoint is
`python -m macsyma`.

## Documentation

- [docs/api.md](docs/api.md) — public API reference, input syntax, output conventions.
- [docs/architecture.md](docs/architecture.md) — pipeline, module map, and the invariants the test suite enforces.
- [docs/adding-a-rule.md](docs/adding-a-rule.md) — how to add a new integration rule, from matcher to frozen test.
- [CONTRIBUTING.md](CONTRIBUTING.md) — workflow and ground rules.

## Example Integrals

The integrator currently handles a useful subset of first-year calculus and
introductory symbolic-integration exercises.

| Input | Output |
| --- | --- |
| `3*x^2 + 2*x + 1` | `x^3 + x^2 + x` |
| `x^-2` | `-(x^-1)` |
| `1/x` | `ln|x|` |
| `sin(x)` | `-cos(x)` |
| `cos(2*x+1)` | `1/2*sin(2*x+1)` |
| `exp(3*x)` | `1/3*exp(3*x)` |
| `x*exp(x^2)` | `1/2*exp(x^2)` |
| `2*x*cos(x^2)` | `sin(x^2)` |
| `x/(x^2+1)` | `1/2*ln|x^2+1|` |
| `1/(x^2+1)` | `atan(x)` |
| `1/(x^2-1)` | `1/2*ln|x-1|-1/2*ln|x+1|` |
| `1/(x*(x+1)*(x+2))` | `1/2*ln|x|-ln|x+1|+1/2*ln|x+2|` |
| `1/(x^2+2*x+1)` | `-((x+1)^-1)` |
| `1/(x^4+2*x^2+1)` | `1/2*x*(x^2+1)^-1+1/2*atan(x)` |
| `1/sqrt(1-x^2)` | `asin(x)` |
| `1/sqrt(4-x^2)` | `asin(1/2*x)` |
| `1/sqrt(x^2+1)` | `asinh(x)` |
| `1/sqrt(x^2-1)` | `ln|x+sqrt(x^2-1)|` |
| `x/sqrt(x^2+1)` | `sqrt(x^2+1)` |
| `x/sqrt(1-x^2)` | `-sqrt(1-x^2)` |
| `ln(x)` | `x*ln(x)-x` |
| `ln(x^2+1)` | `x*ln(x^2+1)-2*x+2*atan(x)` |
| `ln(x^2-1)` | `x*ln(x^2-1)-2*x+ln\|(x+1)/(x-1)\|` |
| `(2*x+1)*atan(x^2+x)` | `(x^2+x)*atan(x^2+x)-1/2*ln|1+(x^2+x)^2|` |
| `sin(x)^4*cos(x)^3` | `1/5*sin(x)^5-1/7*sin(x)^7` |
| `sin(x)^2*cos(x)^2` | `1/8*x-1/32*sin(4*x)` |

## Current Capability Surface

The supported feature set is intentionally conservative. A result should be
produced because a rule or algebraic path is understood, not because a fragile
string rewrite happened to fire.

Implemented families include:

- constants, powers, and polynomial sums;
- exact rational coefficient normalization with `Fraction`;
- linear trigonometric and exponential forms such as `sin(a*x+b)`,
  `cos(a*x+b)`, and `exp(a*x+b)`;
- direct derivative-factor substitutions such as `u'(x)*f(u(x))`;
- a bounded strategy layer after direct rules: verified general `u`-substitution
  for selected primitive families, plus odd-power `sin(u)^m*cos(u)^n`
  splitting and finite even-power rewrites for exact affine `u`;
- selected recursive integration-by-parts templates for
  `x^n*exp(a*x+b)`, `x^n*sin(a*x+b)`, and `x^n*cos(a*x+b)`;
- trigonometric products and powers through product-to-sum and power-reduction
  rules;
- rational functions with linear factors, irreducible quadratic factors, and
  repeated quadratic factors;
- expanded rational denominators when they can be recognized and factored over
  the supported domain;
- radical and inverse-trig templates such as `1/sqrt(1-x^2)`,
  `1/sqrt(x^2+1)`, `1/sqrt(x^2-1)`, and `q'(x)/sqrt(q(x))`.
- logarithms of quadratic polynomials on intervals where the argument is positive.
- structured real domains for logarithms, reciprocal square roots and
  tangent or cotangent poles, with conditional branches for selected radicals.

## What Actually Improved Since The Legacy String Stage

The migration was not only a refactor. The old string-rule stage already handled
basic powers, linear `sin`/`cos`/`exp`, some derivative-factor substitutions, and
the simplest integration-by-parts cases. The v4 line kept those families and
added larger mathematical surface area on top of a safer AST foundation.

Representative additions that were not handled by the legacy string-rule path:

| Family | Example | Current output |
| --- | --- | --- |
| `u' * ln(u)` substitution | `x*ln(x^2+1)` | `1/2*((x^2+1)*ln(x^2+1)-(x^2+1))` |
| recursive parts beyond `x*f(ax+b)` | `x^2*exp(2*x+1)` | `1/2*x^2*exp(2*x+1)-(1/2*x*exp(2*x+1)-1/4*exp(2*x+1))` |
| expanded split rational denominator | `1/(x^2-1)` | `1/2*ln|x-1|-1/2*ln|x+1|` |
| repeated linear factor after expansion | `1/(x^2+2*x+1)` | `-((x+1)^-1)` |
| irreducible quadratic denominator | `1/(x^2+1)` | `atan(x)` |
| shifted irreducible quadratic | `1/(x^2+2*x+2)` | `atan(x+1)` |
| general quadratic denominator | `1/(2*x^2+x+3)` | `2/sqrt(23)*atan((4*x+1)/sqrt(23))` |
| mixed linear and quadratic factors | `1/((x^2+1)*(x+1))` | `1/2*ln|x+1|-1/4*ln|x^2+1|+1/2*atan(x)` |
| quartic rational factorization | `1/(x^4-1)` | `1/4*ln|x-1|-1/4*ln|x+1|-1/2*atan(x)` |
| repeated quadratic factor | `1/(x^2+1)^2` | `1/2*x*(x^2+1)^-1+1/2*atan(x)` |
| expanded repeated quadratic | `1/(x^4+2*x^2+1)` | `1/2*x*(x^2+1)^-1+1/2*atan(x)` |
| tangent family | `tan(2*x+1)` | `-(1/2)*ln|cos(2*x+1)|` |
| trig power reduction | `sin(x)^2` | `1/2*x-1/4*sin(2*x)` |
| higher trig powers | `cos(x)^4` | `1/4*cos(x)^3*sin(x)+3/4*(1/2*x+1/4*sin(2*x))` |
| trig product-to-sum | `sin(3*x)*sin(x)` | `1/4*sin(2*x)-1/8*sin(4*x)` |
| exponential-trig cyclic parts | `exp(2*x)*cos(3*x)` | `1/13*exp(2*x)*(2*cos(3*x)+3*sin(3*x))` |
| inverse-trig radical | `1/sqrt(1-x^2)` | `asin(x)` |
| scaled inverse-trig radical | `1/sqrt(4-x^2)` | `asin(1/2*x)` |
| derivative over radical | `x/sqrt(x^2+1)` | `sqrt(x^2+1)` |
| upward reciprocal radical | `1/sqrt(x^2+1)` | `asinh(x)` |
| bounded general substitution | `(2*x+1)*atan(x^2+x)` | `(x^2+x)*atan(x^2+x)-1/2*ln|1+(x^2+x)^2|` |
| bounded odd trig power | `sin(x)^4*cos(x)^3` | `1/5*sin(x)^5-1/7*sin(x)^7` |
| real log radical | `1/sqrt(x^2-1)` | `ln|x+sqrt(x^2-1)|` |
| bounded rewrite-and-recurse | `sin(x)^2*cos(x)^2` | `1/8*x-1/32*sin(4*x)` |
| real branch analysis | `1/sqrt(x^2-1)` | domain: `x < -1 OR x > 1`; branches: `-acosh(-x)` / `acosh(x)` |

There were also quality improvements where the mathematical family already
existed but the old path used float-flavored string construction:

| Input | Earlier style | Current style |
| --- | --- | --- |
| `sin(1/3*x)` | `-(1/0.333333333333333)*cos(0.333333333333333*x)` | `-3*cos(1/3*x)` |
| `1/(2/3*x+1/5)` | `1.5*(ln|0.666666666666667*x+0.2|)` | `3/2*ln|2/3*x+1/5|` |
| `x/(2/3*(x^2+1)+1/5)` | `0.750000000000002*(ln|0.666666666666667*(x^2+1)+0.2|)` | `3/4*ln|2/3*(x^2+1)+1/5|` |

One important correction was not just "more coverage": an old special-case
string template for forms equivalent to `1/(x^8-x^6)` produced a wrong leading
`ln|x|` term. The current path routes those inputs through verified partial
fractions and returns the rational-power terms correctly.

## Architecture

The important architectural shift is that integration is now AST-first. Earlier
legacy string rules have been removed from the active engine.

The main modules are:

- `Macsyma.py`: compatibility entrypoint for older imports.
- `macsyma/api.py`: stable public API exports.
- `macsyma/engine.py`: integration dispatch, shape-based rule selection, and
  unresolved-term tracking.
- `macsyma/parser.py`: tokenizer and recursive-descent parser.
- `macsyma/ast_nodes.py`: AST node definitions and pattern variables.
- `macsyma/normalize.py`: AST simplification, exact coefficient merging,
  flattening, and structural equivalence helpers.
- `macsyma/build.py`: shared AST constructors used by rule outputs.
- `macsyma/rules_atomic.py`: primary integration rules.
- `macsyma/rational.py`: polynomial conversion, factorization,
  partial-fraction solving, and rational integration.
- `macsyma/strategy.py`: bounded post-rule strategies, attempt results, and
  deterministic search/expansion budgets.
- `macsyma/domain.py`: exact real-domain constraints and conditional
  antiderivatives for supported expressions.
- `macsyma/polynomial.py`: univariate polynomial algebra over exact rational
  coefficients.
- `macsyma/core.py`: remaining shared calculus, matching, rendering, and
  compatibility helpers.
- `scripts/measure_rawtext.py`: checks whether supported examples still produce
  AST-native results.
- `scripts/iterate_round.ps1`: local iteration pipeline for tests, compile
  checks, notes, and metrics.
- `notes/`: dated iteration notes that record major implementation rounds.

## Engine Behavior

The public integration function is:

```python
I(expr: str) -> str
```

`I()` returns a symbolic result string. Unsupported terms are passed through
unchanged so the caller gets a visible expression rather than an exception for
ordinary unsupported math.

For stricter callers:

```python
I_or_none(expr: str) -> str | None
last_integration_complete() -> bool
last_integration_status() -> str
last_strategy_trace() -> tuple[str, ...]
last_unresolved_terms() -> tuple[str, ...]
last_real_domain() -> RealDomain
last_conditional_branches() -> tuple[ConditionalAntiderivative, ...]
explain_integration(expr: str) -> IntegrationExplanation
```

`I_or_none()` returns `None` if any term could not be integrated. The unresolved
tracking APIs make that failure mode explicit. `last_integration_status()`
distinguishes a normal no-rule result from a bounded search that exhausted its
candidate or expansion budget; `last_strategy_trace()` reports the strategy
names involved in the latest call. `explain_integration()` adds separately
structured real-domain facts and branch antiderivatives when the engine can
prove them exactly.

## Validation

The current baseline checks are:

```powershell
python -m unittest -q
python -m py_compile Macsyma.py macsyma/*.py test_macsyma.py
python scripts/measure_rawtext.py
```

Current checked state:

- All 59 unit tests pass, including numeric derivative checks on 118 inputs.
- The structural coverage script checks 127 expressions. All 127 yield
  AST-native results and none contain a `RawTextNode`.

The test suite also includes a numeric derivative harness: supported integrals
are differentiated numerically at sampled points and compared against the
original integrand. This has already caught incorrect symbolic outputs during
earlier rounds, so new rules should be added with numeric validation whenever
possible.

## Development Record

The detailed implementation history lives in:

- `macsyma/README.md` for architecture and capability notes by round;
- `notes/YYYY-MM-DD.md` for dated iteration logs;
- `scripts/iterate_round.ps1` for the repeatable local validation flow.

Important recent milestones:

- v4.0: atomic rule extraction from the old monolithic structure.
- v4.1: AST-native rule expansion and explicit unresolved signaling.
- v4.2: de-stringified rule outputs and RawText elimination for supported cases.
- v4.3: numeric derivative harness and larger rational/trigonometric coverage.
- v4.4: legacy string integration engine removal.
- v4.5: radical and inverse-trig expansion, including `asin` templates and
  expanded quartic-square rational recognition.
- v5.0: bounded, observable AST strategies; verified general substitution,
  odd-power trig splitting, and exact `asinh` reciprocal-radical templates.
- v5.2: real-domain logarithmic reciprocal-radical templates and bounded,
  rewrite-and-recurse support for even trig products.
- v5.3: structured real-domain constraints and branch-specific `acosh`
  antiderivatives for exact reciprocal-root quadratics.
- v5.4 integrates quadratic logarithms and tracks logarithm domains and
  trigonometric poles before algebraic cancellation.

## Known Limits

This is still a focused integrator, not a general CAS.

Known gaps include:

- no unbounded or general-purpose search strategy;
- no full Risch-style integration;
- no general trigonometric identity search;
- domain analysis covers selected real expressions and excludes complex branch cuts.
- limited special-function family coverage;
- no symbolic `acosh` output or principal-complex branch convention; the exact
  real `sqrt(u^2-1)` family instead renders an interval-valid log-absolute form;
- output simplification is practical, not canonical in a formal CAS sense;
- the primary variable is currently `x`.

An unsupported expression should stay visible and be reported through
`I_or_none()`/`last_unresolved_terms()` rather than being hidden behind an
incorrect result.

## Roadmap

Direct rules run first. A structured internal `IntegrationAttempt` records direct success,
strategy success, no-rule, or budget exhaustion without encoding that state in
strings. Strategies only accept mechanically checked substitutions or rewrites
and cap candidate enumeration, recursive depth, and expansion size.

The v5.2 additions are:

- exact upward `sqrt(u^2-1)` quadratics rendered as
  `ln|u+sqrt(u^2-1)|`, valid on every real domain component where `|u| > 1`;
- even-power `sin(u)^(2m)*cos(u)^(2n)` rewritten into a bounded polynomial in
  `cos(2u)`, then recursively integrated through the same budget.

The v5.3 additions are deliberately scoped to facts the engine can certify:

- `explain_integration()` returns an immutable `IntegrationExplanation`, with
  DNF-style `RealDomain` constraints and zero or more
  `ConditionalAntiderivative` values;
- exact reciprocal-root quadratics classify to `-1 < u < 1`, all real `u`, or
  `u < -1 OR u > 1` after their existing normalization, then solve exact
  affine inequalities back to constraints on `x`;
- the final case exposes `-acosh(-u)` and `acosh(u)` as per-interval branches,
  while compatibility mode retains `ln|u+sqrt(u^2-1)|`.

In v5.4, the engine integrates `ln(q)` by completing the square for quadratic
`q`. It solves `q > 0` with rational endpoints when possible and keeps the
exact inequality otherwise. A tangent or cotangent contributes a nonzero
denominator condition. Domain checks run on the original input, so
`ln(x)-ln(x)` still requires `x > 0` after integration returns `0`.

The next targets are deliberately narrower than a general CAS:

- extend exact conditions to radical numerators and rational denominators.
- optional user-selected branch conventions for symbolic `acosh` output;
- limited half-angle rewrites, each with a strict complexity decrease;
- additional recursive rewrite strategies that spend the same deterministic
  budget;
- stronger canonical simplification, while preserving exact `Fraction`
  arithmetic and frozen compatibility output.

## Repository Status

This repository currently represents the v5.4 AST-first baseline. The active
engineering goal is to keep the foundation small enough to study while still
being rigorous enough that direct rules and bounded strategies can grow without
regressing earlier behavior.
