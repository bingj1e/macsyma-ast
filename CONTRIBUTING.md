# Contributing

Thanks for considering a contribution! This project is a compact, educational
symbolic integrator — clarity and verifiable correctness beat feature count.

## Getting started

Python 3.9+ with no third-party dependencies.

```powershell
python -m unittest -q                 # full suite: freeze + structural + numeric gates
python scripts/measure_rawtext.py     # AST-native coverage metric (must stay 100%)
python Macsyma.py                     # demo
```

## What to contribute

- **New integration rules** — the main extension path. Read
  [docs/adding-a-rule.md](docs/adding-a-rule.md) first; it covers the rule
  contract, helpers, and the verify-then-freeze workflow.
- **Engine/algebra improvements** — see [docs/architecture.md](docs/architecture.md)
  for module ownership and the invariants any change must preserve.
- **Bug reports** — an integral with a wrong output is a high-value report;
  please include the input, actual output, and expected antiderivative.

## Ground rules

1. Rules construct AST nodes, never strings (`RawTextNode` is banned from
   supported results — a test enforces this).
2. Coefficient arithmetic uses exact `Fraction`s wherever the input is rational.
3. Every new supported input goes into `SUPPORTED_CORPUS` so the numeric
   derivative harness checks it; output strings are frozen only after that
   gate passes.
4. Unsupported input must stay visible (pass through + `last_unresolved_terms`)
   rather than producing a guess.
5. A strategy is not a free-form simplifier: it must use the shared,
   deterministic candidate/expansion budget and preserve the distinction
   between `no_rule` and `budget_exhausted`.
6. A real-domain condition must be exact and structural. Put it in
   `macsyma/domain.py`; do not infer symbolic domains from floating-point
   samples or change `I()` compatibility output to carry metadata.

## Workflow

- Open an issue first for significant changes.
- Feature branches: `feat/…`, `fix/…`, `chore/…`; conventional commits preferred.
- Keep PRs small and focused; include test output in the description.
- Finish a substantial change with the round pipeline, which runs the suite and
  appends a dated iteration note:

  ```powershell
  powershell -File scripts/iterate_round.ps1 -Goal "..." -Changes "..."
  ```

## Security

- No secrets in code or fixtures.
- Report vulnerabilities per `SECURITY.md` (no public issues for sensitive reports).
