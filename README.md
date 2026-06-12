# Macsyma AST

AST-first symbolic integration engine in Python, evolving from rule-based
calculus toward strategy-guided integration.

Current version: `4.5.0`

## Quick Start

```powershell
python Macsyma.py
python -m macsyma
python -m unittest -q
```

## API

```python
from Macsyma import I, I_norm, I_or_none

print(I("1/(x^2+1)"))        # atan(x)
print(I("1/sqrt(1-x^2)"))    # asin(x)
```

## Current Capabilities

- AST-first integration with legacy string rules removed.
- Exact rational coefficient handling through the normalization path.
- Polynomial, trigonometric, exponential, substitution, and parts templates.
- Rational-function integration with linear/quadratic partial fractions.
- Radical and inverse-trig templates such as `1/sqrt(1-x^2)`.
- Numeric derivative regression tests for the supported corpus.

More detailed implementation notes live in [macsyma/README.md](macsyma/README.md).
