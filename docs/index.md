# pyanaplan Documentation

`pyanaplan` is a typed, Pythonic SDK for the Anaplan Authentication Service API and Integration API v2.0.

## Guides & Reference

- **[Getting Started](getting-started.md):** Installation, authentication (`CA v2`, `OAuth 2.0`, interactive `Basic Auth`), configuration CLI, and common workflows.
- **[API Reference](api-reference.md):** Public classes, methods, parameters, and exceptions exported by `pyanaplan`.
- **[Examples](../examples/authentication.py):** Standalone Python authentication example.
- **[Notebooks](../notebooks/):** Interactive Jupyter notebooks covering every SDK area:
  - [`01_authentication.ipynb`](../notebooks/01_authentication.ipynb) — All authentication methods & session lifecycle
  - [`02_metadata_and_discovery.ipynb`](../notebooks/02_metadata_and_discovery.ipynb) — Listing workspaces, models, modules, views, lists, dimensions, versions, calendar & files
  - [`03_actions_and_tasks.ipynb`](../notebooks/03_actions_and_tasks.ipynb) — Running processes, imports, exports, actions & polling tasks
  - [`04_files_and_streaming.ipynb`](../notebooks/04_files_and_streaming.ipynb) — Chunked uploads, atomic streaming downloads & chunk inspection
  - [`05_reading_data.ipynb`](../notebooks/05_reading_data.ipynb) — List items, view data & async `readRequests`
  - [`06_writing_data.ipynb`](../notebooks/06_writing_data.ipynb) — Module writes, list CRUD, current period, switchover & fiscal year
  - [`07_pandas_workflows.ipynb`](../notebooks/07_pandas_workflows.ipynb) — Optional `pyanaplan[pandas]` DataFrame helpers
- **[README](../README.md):** Quick overview and test/build commands.
