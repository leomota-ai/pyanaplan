"""Optional pandas DataFrame conversion helpers."""

from __future__ import annotations

import io
from typing import Any

from .exceptions import PyanaplanValidationError


def _require_pandas() -> Any:
    try:
        import pandas
    except ImportError as exc:
        raise PyanaplanValidationError(
            'Optional dependency "pandas" is required; install with: pip install "pyanaplan[pandas]"'
        ) from exc
    return pandas


def csv_bytes_to_dataframe(
    data: bytes,
    *,
    encoding: str = "utf-8",
    dtype: Any = str,
    keep_default_na: bool = False,
    **read_csv_kwargs: Any,
) -> Any:
    """Parse CSV bytes into a pandas DataFrame while preserving string values by default."""
    if not isinstance(data, (bytes, bytearray)):
        raise PyanaplanValidationError("Expected bytes or bytearray CSV payload")
    pd = _require_pandas()
    buffer = io.BytesIO(bytes(data))
    return pd.read_csv(
        buffer,
        encoding=encoding,
        dtype=dtype,
        keep_default_na=keep_default_na,
        **read_csv_kwargs,
    )


def dataframe_to_csv_bytes(
    df: Any,
    *,
    encoding: str = "utf-8",
    index: bool = False,
    **to_csv_kwargs: Any,
) -> bytes:
    """Serialize a pandas DataFrame deterministically into UTF-8 CSV bytes."""
    pd = _require_pandas()
    if not isinstance(df, pd.DataFrame):
        raise PyanaplanValidationError("Expected a pandas DataFrame")
    kwargs = {"lineterminator": "\n", **to_csv_kwargs}
    csv_text = df.to_csv(index=index, **kwargs)
    return csv_text.encode(encoding)
