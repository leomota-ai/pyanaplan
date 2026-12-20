# pyanaplan

A typed, Pythonic SDK for the Anaplan Authentication Service API and Integration API v2.0.

## Features

- **Authentication:** Certificate Authority (CA v2), OAuth 2.0 (`refresh_token`), and interactive Basic Authentication (`Client.from_basic_auth()` for manual testing only), with automatic token refresh, remote validation, and logout.
- **Resource Discovery:** Contextual navigation across `User`, `Workspace`, `Model`, `Module`, `LineItem`, `View`, `List`, `Dimension`, `Version`, `CurrentPeriod`, `ModelCalendar`, and `File`, with deterministic ID/name resolution and automatic offset pagination.
- **Asynchronous Execution:** `Process`, `Import`, `Export`, and `Action` execution returning `Task` handles with explicit `refresh()` and encapsulated `wait()` polling.
- **Streaming File Transfers:** Chunked uploads, failure-safe atomic streaming downloads (temporary file + promotion, no overwrite by default), and import failure-dump downloads.
- **Transactional & Large-Volume Reads:** `lst.items()` / `lst.to_dataframe()`, `view.data()` / `view.to_dataframe()`, and context-managed async `with view.read() as req:` (`wait()`, `download_to()`, `to_dataframe()`, `delete()`).
- **Transactional Writes:** `module.write_data()`, `lst.add_items()` / `lst.update_items()` / `lst.delete_items()`, `version.set_switchover()`, `model.set_current_period()`, and `model.set_fiscal_year()` / `calendar.set_fiscal_year()`.
- **Optional pandas Integration:** `file.to_dataframe()`, `file.upload_dataframe()`, `export.to_dataframe()`, `lst.to_dataframe()`, `view.to_dataframe()`, and `req.to_dataframe()` preserving string values and leading zeros without requiring `pandas` in the core package.

## Installation

```bash
pip install pyanaplan
```

With optional `pandas` support:

```bash
pip install "pyanaplan[pandas]"
```

## Quickstart

### Option 1: Interactive local setup (`.env` file — works in any project after `pip install`)

After installing `pyanaplan` into your project's virtual environment, run the packaged setup CLI from your project root (credentials are masked and saved to `.env`, which should stay out of Git):

```bash
pyanaplan-configure
```

Or via Python module execution:

```bash
python -m pyanaplan configure
```

Useful CLI flags:

- `--output path/to/.env`: write to a custom file path (default: `.env`).
- `--force`: overwrite an existing `.env` file.
- `--verify`: authenticate and validate the token immediately after saving.

*(If you are working directly from a source checkout of this repository without installing the package, `python scripts/configure.py` runs the same wizard.)*

#### Obtaining your initial OAuth 2.0 `refresh_token`

1. In Anaplan **Administration > Security > OAuth Clients**, create an OAuth 2.0 client (use **Authorization Code Grant** if your organization enforces SSO; choose **Non-rotatable** refresh tokens for local `.env` testing) and note your **Client ID** and **Client Secret**.
2. Set `ANAPLAN_OAUTH_BASE_URL` to your tenant pod URL (for example `https://us1a.app.anaplan.com` or `https://eu1a.app.anaplan.com`).
3. Authorize once in your browser at `https://<pod>.app.anaplan.com/auth/authorize?response_type=code&client_id=<CLIENT_ID>&redirect_uri=<CALLBACK_URL>&scope=openid%20profile%20email%20offline_access`, exchange the returned `code` at `https://<pod>.app.anaplan.com/oauth/token` (`Content-Type: application/x-www-form-urlencoded`), and paste the `refresh_token` into `pyanaplan-configure`.

> **OAuth 2.0 wire behavior:** `pyanaplan` refreshes access tokens via `POST /oauth/token` (`application/x-www-form-urlencoded`), sends `Authorization: Bearer <access_token>` on Integration API v2.0 calls, and verifies sessions in `client.validate_connection()` via `GET /2/0/users/me` (whereas CA and Basic auth use `GET /token/validate` with `AnaplanAuthToken`).

Then load `.env` from Python:

```python
from pyanaplan import Client

with Client.from_env_file(".env") as client:
    workspace = client.workspace("Finance")
    model = workspace.model("FP&A")

    for module in model.modules():
        print(module.id, module.name)
```

### Option 2: Environment variables (CI/CD, servers, or shell session)

In **Windows PowerShell** (run in your terminal before starting Python):

```powershell
$env:ANAPLAN_AUTH_METHOD = "oauth"
$env:ANAPLAN_OAUTH_BASE_URL = "https://us1a.app.anaplan.com"
$env:ANAPLAN_OAUTH_CLIENT_ID = "..."
$env:ANAPLAN_OAUTH_CLIENT_SECRET = "..."
$env:ANAPLAN_OAUTH_REFRESH_TOKEN = "..."

python examples/authentication.py
```

In **Linux/macOS bash/zsh**:

```bash
export ANAPLAN_AUTH_METHOD="oauth"
export ANAPLAN_OAUTH_BASE_URL="https://us1a.app.anaplan.com"
export ANAPLAN_OAUTH_CLIENT_ID="..."
export ANAPLAN_OAUTH_CLIENT_SECRET="..."
export ANAPLAN_OAUTH_REFRESH_TOKEN="..."

python examples/authentication.py
```

Then authenticate in Python with `Client.from_environment()`:

```python
from pyanaplan import Client

with Client.from_environment() as client:
    workspace = client.workspace("Finance")
    model = workspace.model("FP&A")

    # Chunked file upload & process execution
    model.file("Actuals.csv").upload("actuals.csv")
    task = model.process("Load Actuals").run(wait=True, timeout=300)
    print(task.status, task.result)
```

### Option 3: Explicit `ClientConfig` in Python

```python
from pyanaplan import Client
from pyanaplan.common import ClientConfig

config = ClientConfig(
    auth_method="ca",
    ca_certificate="C:/secure/certificate.pem",
    ca_private_key="C:/secure/private_key.pem",
)
with Client(config) as client:
    client.login()
    print(client.workspaces())
```

### Option 4: Interactive Basic Authentication (quick manual testing only)

For ad-hoc manual testing, `Client.from_basic_auth()` prints a security notice confirming that **no credentials are saved** and that **Basic authentication is not recommended for automation or production** (use OAuth 2.0 or CA instead), then prompts for your Anaplan username and masked password (in terminals or Jupyter/IPython notebooks via dynamic `input`/`getpass`/`flush=True`) and returns an authenticated `Client`:

```python
from pyanaplan import Client

with Client.from_basic_auth() as client:
    for workspace in client.workspaces():
        print(workspace.id, workspace.name)
```

Basic authentication is interactive-only and cannot be configured via `ANAPLAN_AUTH_METHOD=basic` in environment variables or `.env` files. On non-interactive `stdin` (EOF), `Client.from_basic_auth()` and `pyanaplan-configure` raise `PyanaplanValidationError`.

### Transactional Writes (Cells, List Items, Versions & Calendar)

```python
# Write module cell data by coordinate or name
module = model.module("Revenue")
module.write_data([
    {
        "lineItemName": "Forecast Sales",
        "dimensions": [{"dimensionName": "Time", "itemName": "Jan 26"}],
        "value": 150.5,
    }
])

# Mutate list items (add, update, delete)
products = model.list("Products")
products.add_items([{"name": "Widget Pro", "code": "WP-01"}])
products.update_items([{"code": "WP-01", "name": "Widget Pro v2"}])
products.delete_items([{"code": "WP-01"}])

# Update version switchover, current period, and fiscal year
model.version("Forecast").set_switchover("2026-06-01")
model.set_current_period("2026-06-01")
model.set_fiscal_year("FY27")
```

## Development & Testing

Run the isolated unit/contract test suite, compile check, and dependency check:

```bash
python -m pytest -q
python -m compileall -q src tests scripts examples
python -m pip check
```

Run the CI coverage gate (`>= 90%`) and build sdist/wheel distributions:

```bash
python -m pytest --cov=pyanaplan --cov-report=term-missing --cov-fail-under=90
python -m build
```

### Opt-In Integration Smoke Tests

Read-only integration tests under `tests/integration/` are marked with `@pytest.mark.integration` and skipped by default. To run them against a live Anaplan tenant:

```powershell
$env:ANAPLAN_RUN_INTEGRATION = "1"
$env:ANAPLAN_AUTH_METHOD = "oauth" # or "ca" (or set ANAPLAN_INTEGRATION_ENV_FILE=".env")
# Optional: target a specific workspace/model for read-only metadata discovery
$env:ANAPLAN_TEST_WORKSPACE = "Finance"
$env:ANAPLAN_TEST_MODEL = "FP&A"

python -m pytest -m integration -q
```

## License

Licensed under the [Apache License, Version 2.0](https://github.com/leomota-ai/pyanaplan/blob/main/LICENSE).
