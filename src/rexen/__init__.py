"""rexen: a regex engine with backtracking and linear-time matching."""

from .backtrack import Match, Pattern, compile
from .parser import RegexError, parse

__version__ = "0.0.1"
__all__ = ["Match", "Pattern", "RegexError", "compile", "parse"]
