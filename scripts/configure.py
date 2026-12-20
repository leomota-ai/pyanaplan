"""Backward-compatible wrapper for local pyanaplan configuration."""

from __future__ import annotations

import sys
from pathlib import Path

try:
    from pyanaplan.cli import (
        format_env_value,
        main,
        prompt_configuration,
        render_env_file,
        write_env_file,
    )
except ImportError:  # Allow running directly from a source checkout without editable install.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
    from pyanaplan.cli import (
        format_env_value,
        main,
        prompt_configuration,
        render_env_file,
        write_env_file,
    )

__all__ = [
    "format_env_value",
    "main",
    "prompt_configuration",
    "render_env_file",
    "write_env_file",
]


if __name__ == "__main__":
    raise SystemExit(main())
