"""Module entrypoint for `python -m pyanaplan`."""

from __future__ import annotations

import sys

from .cli import main as configure_main


def main(argv: list[str] | None = None) -> int:
    """Dispatch `python -m pyanaplan [configure ...]` to the configuration CLI."""
    args = list(sys.argv[1:] if argv is None else argv)
    if args and args[0] == "configure":
        args = args[1:]
    return configure_main(args)


if __name__ == "__main__":
    raise SystemExit(main())
