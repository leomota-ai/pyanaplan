"""Minimal authentication example using a local .env file or environment variables."""

from __future__ import annotations

from pathlib import Path

from pyanaplan import Client


def main() -> None:
    env_file = Path(".env")
    # Run `python scripts/configure.py` to create .env, or set ANAPLAN_* in your shell.
    client_cm = (
        Client.from_env_file(env_file)
        if env_file.is_file()
        else Client.from_environment()
    )
    with client_cm as client:
        if client.validate_connection():
            workspaces = client.workspaces()
            print(f"Authenticated. Accessible workspaces: {len(workspaces)}")


if __name__ == "__main__":
    main()
