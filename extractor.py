"""
Backward-compatible entry point. Implementation: ``pk_automation.extraction`` and ``pk_automation.cli``.
"""

from __future__ import annotations

from pk_automation.cli import main, run_gui
from pk_automation.extraction import extract_pk_data, load_config, parse_sample_name, parse_winnonlin_params

__all__ = [
    "extract_pk_data",
    "load_config",
    "main",
    "parse_sample_name",
    "parse_winnonlin_params",
    "run_gui",
]

if __name__ == "__main__":
    main()
