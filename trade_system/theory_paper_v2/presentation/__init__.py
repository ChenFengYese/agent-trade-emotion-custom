"""Non-authoritative report and command-line adapters for Theory Agent V2."""

from .report import (
    MaterializedRound1Report,
    build_round1_markdown_zh,
    materialize_round1_report,
)
from .formal_report import build_formal_experiment_markdown_zh

__all__ = [
    "MaterializedRound1Report",
    "build_round1_markdown_zh",
    "build_formal_experiment_markdown_zh",
    "materialize_round1_report",
]
