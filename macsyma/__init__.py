"""Public package interface for the mini symbolic integrator."""

from .api import I, I_norm, I_or_none, last_integration_complete, last_unresolved_terms

__version__ = "4.5.0"

__all__ = ["I", "I_norm", "I_or_none", "last_integration_complete", "last_unresolved_terms", "__version__"]
