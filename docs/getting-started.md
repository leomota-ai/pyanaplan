# Getting Started

## Installation

Install the core package (without `pandas`):

```bash
pip install pyanaplan
```

Install with optional `pandas` DataFrame helpers:

```bash
pip install "pyanaplan[pandas]"
```

## Configuration

Use the packaged CLI wizard to generate a local `.env` file:

```bash
pyanaplan-configure
# or
python -m pyanaplan configure
```

Common flags:

- `--output PATH` — target `.env` path (default: `.env`)
- `--force` — overwrite an existing file
- `--verify` — test authentication immediately after writing

Never commit `.env` files, certificates, private keys, or OAuth secrets to version control.

## Authentication

### From Environment Variables

```python
from pyanaplan import Client

with Client.from_environment() as client:
    me = client.user()
    print(me.id, me.email)
```

### From a `.env` File

```python
from pyanaplan import Client

with Client.from_env_file(".env") as client:
    workspaces = client.workspaces()
```

### Interactive Basic Auth (Manual Testing Only)

For quick interactive exploration in a terminal or Jupyter notebook without persisting credentials:

```python
from pyanaplan import Client

with Client.from_basic_auth() as client:
    for ws in client.workspaces():
        print(ws.id, ws.name)
```

## Common Workflows

### Explore Workspaces, Models, Modules, Views, and Lists

```python
from pyanaplan import Client

with Client.from_env_file(".env") as client:
    model = client.model("Finance", "FP&A")

    for module in model.modules():
        print(module.id, module.name)

    views = model.views()
    lists = model.lists()
    line_items = model.line_items(include_all=True)
    versions = model.versions()
    current_period = model.current_period()
    calendar = model.calendar()
```

### Run Processes, Imports, Exports, and Actions

```python
with Client.from_env_file(".env") as client:
    model = client.model("Finance", "FP&A")

    task = model.process("Nightly Refresh").run(wait=True, timeout=600.0)
    print(task.status(), task.result())

    # Optional pandas export
    df = model.export("Sales Export").to_dataframe()
```

### Upload and Download Files

```python
with Client.from_env_file(".env") as client:
    model = client.model("Finance", "FP&A")
    file_obj = model.file("data.csv")

    file_obj.upload("local_data.csv")
    file_obj.download("downloaded_data.csv", overwrite=True)
```

### Read List Items and View Data

```python
with Client.from_env_file(".env") as client:
    model = client.model("Finance", "FP&A")

    lst = model.list("Regions")
    items = lst.items(include_all=True)
    df_items = lst.to_dataframe(include_all=True)

    view = model.view("Sales Summary")
    data = view.data()
    df_view = view.to_dataframe()
```

### Large-Volume Async View Reads (`readRequests`)

Use `with view.read() as req:` so the remote read request is automatically deleted on exit:

```python
with Client.from_env_file(".env") as client:
    view = client.model("Finance", "FP&A").view("Large Sales View")

    with view.read(export_type="TABULAR_MULTI_COLUMN") as req:
        req.wait(timeout=300.0)
        req.download_to("sales_export.csv", overwrite=True)
        # Or load into pandas (requires pyanaplan[pandas])
        df = req.to_dataframe()
```

### Transactional Writes

```python
with Client.from_env_file(".env") as client:
    model = client.model("Finance", "FP&A")

    model.module("Revenue").write_data([
        {"lineItemName": "Units", "dimensions": [], "value": 42}
    ])

    regions = model.list("Regions")
    regions.add_items([{"name": "West", "code": "W01"}])
    regions.update_items([{"code": "W01", "name": "West Region"}])
    regions.delete_items([{"code": "W01"}])

    model.set_current_period("2026-01-01")
    model.version("Forecast").set_switchover("2026-06-01")
    model.calendar().set_fiscal_year("FY26")
```
