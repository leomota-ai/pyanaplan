# Changelog

All notable changes to this project will be documented in this file.

## [0.1.0] - 2026-12-20

### Added

- **Client & HTTP Transport:** `Client` (`from_environment()`, `from_env_file()`, interactive-only `from_basic_auth()`, `user()`), `ClientConfig`, and `RequestsHttpTransport` with TLS verification enabled by default, safe-method retries, and token redaction.
- **Authentication:** `AuthenticationService` supporting CA Certificate v2, OAuth 2.0 (`refresh_token` exchange at `POST /oauth/token` with `application/x-www-form-urlencoded`, `Authorization: Bearer` headers, and `GET /2/0/users/me` validation), and Jupyter-safe interactive Basic Auth (`Client.from_basic_auth()`).
- **Local Configuration CLI:** Packaged `pyanaplan-configure` (`python -m pyanaplan configure`) wizard with `.env` generation, `--output`/`--force`/`--verify` flags, and Jupyter/IPython-compatible prompt handling.
- **Metadata & Navigation:** Shared offset-based automatic pagination (`meta.paging`) and deterministic ID/name resolution across `User`, `Workspace`, `Model` (`line_items`, `line_item`, `versions`, `version`, `current_period`, `calendar`), `Module`, `LineItem`, `View`, `List`, `Dimension`, `Version`, `CurrentPeriod`, and `ModelCalendar`.
- **Asynchronous Execution & File Transfers:** `Process`, `Import`, `Export`, and `Action` execution returning `Task` (`TaskStatus`) handles with `refresh()` and `wait()`, plus chunked `File` uploads, atomic streaming downloads, and import failure-dump downloads.
- **Transactional & Large-Volume Reads:** `List.items()` / `List.items_csv()` / `List.to_dataframe()`, `View.data()` / `View.data_csv()` / `View.to_dataframe()`, and context-managed async `ViewReadRequest` (`with view.read() as req:`) supporting `wait()`, 0-indexed page downloads, atomic `download_to()`, `to_dataframe()`, and `delete()`.
- **Transactional Writes:** `Module.write_data()`, `List.add_items()` / `List.update_items()` / `List.delete_items()` (100,000-item batch limit enforcement), `Version.set_switchover()` / `Model.set_version_switchover()`, `Model.set_current_period()`, and `Model.set_fiscal_year()` / `ModelCalendar.set_fiscal_year()`.
- **Optional pandas Integration:** Lazy `pyanaplan[pandas]` DataFrame helpers (`to_dataframe()` and `upload_dataframe()`) preserving string values and leading zeros without requiring `pandas` in core dependencies.
- **Testing & Release Readiness:** Comprehensive mocked unit/contract suite (`218` tests, `>90%` statement coverage), opt-in read-only `@pytest.mark.integration` smoke harness, and validated sdist/wheel packaging.
