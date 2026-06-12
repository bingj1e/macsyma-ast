"""Compatibility entrypoint for the packaged integrator."""

from macsyma.api import I, I_norm, I_or_none, last_integration_complete, last_unresolved_terms
from macsyma.cli import main

__all__ = ["I", "I_norm", "I_or_none", "last_integration_complete", "last_unresolved_terms"]


if __name__ == "__main__":
    main()
