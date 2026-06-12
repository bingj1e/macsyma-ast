"""Shared public type aliases."""

from __future__ import annotations

from typing import Callable, Literal, Optional

from .ast_nodes import ASTNode
from .polynomial import Poly


Rule = Callable[[str], str]
RuleAstNode = Callable[[ASTNode], Optional[ASTNode]]
OutputMode = Literal["compat", "norm"]


__all__ = ["Rule", "RuleAstNode", "OutputMode", "Poly"]
