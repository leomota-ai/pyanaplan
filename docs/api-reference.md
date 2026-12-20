# API Reference

All public classes and exceptions are exported directly from `pyanaplan`.

```python
from pyanaplan import Client, TaskStatus, PyanaplanError
```

## Client

### `Client`
Entry point for authentication and resource navigation. Supports context-manager usage (`with Client.from_env_file(".env") as client:`).

- `Client.from_environment()` — create a client from environment variables.
- `Client.from_env_file(path, *, override_environ=False)` — create a client from a `.env` file.
- `Client.from_basic_auth(*, base_url, auth_base_url, timeout, max_retries, verify, input_fn, secret_fn, output_fn)` — interactive-only Basic Auth helper (never persists credentials).
- `login()` / `refresh_token()` / `is_authenticated()` / `validate_connection()` / `logout()` / `close()`
- `user(user_id=None)` → `User` (`None` resolves the current user via `/2/0/users/me`).
- `workspaces()` → `list[Workspace]`
- `workspace(name_or_id)` → `Workspace`
- `models(workspace_id)` → `list[Model]`
- `model(workspace_id, name_or_id)` → `Model`

## Domain Objects

### `User`
- `raw()` — raw API payload.

### `Workspace`
- `raw()`
- `models()` → `list[Model]`
- `model(name_or_id)` → `Model`

### `Model`
- `raw()`
- `modules()` / `module(name_or_id)` → `Module`
- `views(*, include_subsidiary_views)` / `view(name_or_id, *, include_subsidiary_views)` → `View`
- `lists()` / `list(name_or_id)` → `List`
- `dimension(dimension_id)` → `Dimension`
- `processes()` / `process(name_or_id)` → `Process`
- `imports()` / `import_(name_or_id)` → `Import`
- `exports()` / `export(name_or_id)` → `Export`
- `actions()` / `action(name_or_id)` → `Action`
- `files()` / `file(name_or_id)` → `File`
- `line_items(*, include_all)` / `line_item(name_or_id, *, include_all)` → `LineItem`
- `versions()` / `version(name_or_id)` → `Version`
- `current_period()` → `CurrentPeriod`
- `calendar()` → `ModelCalendar`
- `set_version_switchover(version_id, date)`
- `set_current_period(date)`
- `set_fiscal_year(year)`

### `Module`
- `raw()`
- `line_items(*, include_all)` / `line_item(name_or_id, *, include_all)` → `LineItem`
- `views(*, include_subsidiary_views)` / `view(name_or_id, *, include_subsidiary_views)` → `View`
- `write_data(cells)` — write cell data to the module.

### `LineItem`
- `raw()`
- `dimensions()` / `dimension(name_or_id)` → `Dimension`

### `View`
- `raw()`
- `dimension(dimension_id)` → `Dimension`
- `data(*, pages, format)` — retrieve JSON view data.
- `data_csv(*, pages)` — retrieve raw CSV bytes.
- `to_dataframe(*, pages)` — return a `pandas.DataFrame` (requires `pyanaplan[pandas]`).
- `read(*, export_type)` → `ViewReadRequest` (supports `with view.read() as req:`).

### `ViewReadRequest`
- Metadata: `id()`, `workspace_id()`, `model_id()`, `view_id()`, `export_type()`, `status()`, `raw_state()`, `available_pages()`, `successful()`, `url()`, `deleted()`, `raw()`, `is_finished()`.
- Lifecycle: `refresh()`, `wait(*, timeout, poll_interval)`, `delete()`.
- Reading: `download_page(page_no)`, `iter_pages(*, start, end)`, `pages(*, start, end)`, `download_to(destination, *, overwrite, read_chunk_size, deduplicate_headers)`, `to_dataframe(*, deduplicate_headers)`.

### `List`
- `raw()`
- `items(*, include_all)` — retrieve paginated list items.
- `items_csv(*, include_all)` — retrieve raw CSV bytes.
- `to_dataframe(*, include_all)` — return a `pandas.DataFrame` (requires `pyanaplan[pandas]`).
- `add_items(items)` / `update_items(items)` / `delete_items(items)` — mutate list items (enforces the 100,000-item batch limit).

### `Dimension`
- `raw()`
- `items(*, names, codes)` — list or look up dimension items.

### `Version`, `CurrentPeriod`, `ModelCalendar`
- `Version`: `raw()`, `set_switchover(date)`
- `CurrentPeriod`: `raw()`
- `ModelCalendar`: `totals_selection()`, `raw()`, `set_fiscal_year(year)`

### `Process`, `Import`, `Export`, `Action`
- `Process`: `raw()`, `run(*, locale_name, wait, timeout, poll_interval)`, `tasks()`
- `Import`: `raw()`, `run(*, locale_name, wait, timeout, poll_interval)`, `tasks()`
- `Export`: `raw()`, `run(*, locale_name, wait, timeout, poll_interval)`, `tasks()`, `to_dataframe(*, locale_name, timeout, poll_interval, encoding, dtype, keep_default_na)`
- `Action`: `raw()`, `run(*, locale_name, wait, timeout, poll_interval)`, `tasks()`

### `Task` & `TaskStatus`
- `Task`: `id()`, `workspace_id()`, `model_id()`, `owner_type()`, `owner_id()`, `status()`, `raw_state()`, `progress()`, `current_step()`, `result()`, `error()`, `raw()`, `is_finished()`, `refresh()`, `wait(*, timeout, poll_interval)`, `has_failure_dump()`, `download_failure_dump(destination, *, overwrite, read_chunk_size)`.
- `TaskStatus`: enum representing normalized asynchronous task states.

### `File`
- `raw()`
- `chunks()`
- `upload(source, *, chunk_size, content_type)`
- `download(destination, *, overwrite, read_chunk_size)`
- `download_bytes(*, read_chunk_size)`
- `delete()`
- `to_dataframe(*, encoding, dtype, keep_default_na)` (requires `pyanaplan[pandas]`)
- `upload_dataframe(df, *, encoding, index, chunk_size)` (requires `pyanaplan[pandas]`)

## Exceptions

All SDK exceptions inherit from `PyanaplanError`:

- **Authentication:** `PyanaplanAuthenticationError`, `PyanaplanAuthenticationFailedError`, `PyanaplanTokenRefreshError`
- **API / HTTP:** `PyanaplanAPIError`, `PyanaplanBadRequestError`, `PyanaplanAuthorizationError`, `PyanaplanNotFoundError`, `PyanaplanConflictError`, `PyanaplanRateLimitError`, `PyanaplanServerError`
- **Transport:** `PyanaplanTransportError`, `PyanaplanConnectionError`, `PyanaplanSSLError`, `PyanaplanTimeoutError`, `PyanaplanRequestTimeoutError`
- **Tasks:** `PyanaplanTaskError`, `PyanaplanTaskFailedError`, `PyanaplanTaskTimeoutError`, `PyanaplanTaskCancellationError`
- **Transfers & Validation:** `PyanaplanUploadError`, `PyanaplanDownloadError`, `PyanaplanValidationError`
