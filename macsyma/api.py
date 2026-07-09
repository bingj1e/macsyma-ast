"""Stable API layer."""

from .engine import (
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
]
