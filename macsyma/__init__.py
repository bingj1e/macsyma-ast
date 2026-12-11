"""Public package interface for the mini symbolic integrator."""

from .api import (
    I,
    I_norm,
    I_or_none,
    explain_integration,
    last_conditional_branches,
    last_integration_complete,
    last_integration_status,
    last_real_domain,
    last_strategy_trace,
    last_unresolved_terms,
)

__version__ = "5.4.0"

__all__ = [
    "I",
    "I_norm",
    "I_or_none",
    "explain_integration",
    "last_conditional_branches",
    "last_integration_complete",
    "last_integration_status",
    "last_real_domain",
    "last_strategy_trace",
    "last_unresolved_terms",
    "__version__",
]
