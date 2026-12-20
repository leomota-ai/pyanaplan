# Contributing

Thank you for contributing to `pyanaplan`.

## Guidelines

- Write all code, docstrings, comments, tests, and documentation in English (ADR 0007).
- Preserve layer boundaries: `Client / Domain Objects -> Domain Services -> Shared Infrastructure / HttpTransport`.
- Verify Anaplan endpoints against official Anaplan API documentation before implementation.
- Add deterministic unit/contract tests for every change; never put real credentials or customer data in fixtures.
- Validate locally before opening a pull request:

```bash
python -m pytest -q
python -m compileall -q src tests
python -m pip check
```
