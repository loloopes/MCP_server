import os
import sys
from typing import Any

from dotenv import load_dotenv
from mcp.server.fastmcp import FastMCP
import trino
from trino.auth import BasicAuthentication

mcp = FastMCP("trino-mcp")


load_dotenv()


def _env_bool(name: str, default: bool = True) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _get_connection() -> trino.dbapi.Connection:
    host = os.getenv("TRINO_HOST")
    user = os.getenv("TRINO_USER")

    if not host:
        raise ValueError("TRINO_HOST is required")
    if not user:
        raise ValueError("TRINO_USER is required")

    password = os.getenv("TRINO_PASSWORD", "")
    auth = BasicAuthentication(user, password) if password else None

    return trino.dbapi.connect(
        host=host,
        port=int(os.getenv("TRINO_PORT", "8080")),
        user=user,
        http_scheme=os.getenv("TRINO_HTTP_SCHEME", "https" if password else "http"),
        auth=auth,
        verify=_env_bool("TRINO_VERIFY_SSL", True),
    )


def _fetch_query(sql: str, max_rows: int = 100) -> dict[str, Any]:
    if max_rows < 1:
        raise ValueError("max_rows must be at least 1")
    if max_rows > 1000:
        raise ValueError("max_rows cannot exceed 1000")

    conn = _get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(sql)

        columns = [column[0] for column in cursor.description or []]
        rows = cursor.fetchmany(max_rows)
    finally:
        conn.close()

    return {
        "columns": columns,
        "rows": rows,
        "row_count": len(rows),
        "max_rows": max_rows,
    }


def _quote_identifier_path(identifier: str) -> str:
    parts = []
    for part in identifier.split("."):
        part = part.strip()
        if part.startswith('"') and part.endswith('"') and len(part) >= 2:
            part = part[1:-1].replace('""', '"')
        parts.append(part)

    if not all(parts):
        raise ValueError(f"Invalid Trino identifier: {identifier!r}")
    return ".".join(f'"{part.replace(chr(34), chr(34) * 2)}"' for part in parts)


def _string_arg(value: Any, key: str) -> str | None:
    if value is None:
        return None
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        nested_value = value.get(key)
        if nested_value is None:
            return None
        return _string_arg(nested_value, key)
    raise ValueError(f"{key} must be a string")


@mcp.tool()
def query(sql: str, max_rows: int = 100) -> dict[str, Any]:
    """Run a Trino SQL query and return up to max_rows rows."""
    return _fetch_query(sql, max_rows)


@mcp.tool()
def list_catalogs() -> dict[str, Any]:
    """List available Trino catalogs."""
    return _fetch_query("SHOW CATALOGS", 1000)


@mcp.tool()
def list_schemas(catalog: str) -> dict[str, Any]:
    """List schemas in the selected or configured Trino catalog."""
    selected_catalog = catalog.strip()
    if not selected_catalog:
        raise ValueError("catalog is required. Pass a catalog name like 'iceberg'.")

    sql = f"SHOW SCHEMAS FROM {_quote_identifier_path(selected_catalog)}"
    return _fetch_query(sql, 1000)


@mcp.tool()
def list_tables(schema: str) -> dict[str, Any]:
    """List tables in the selected or configured Trino schema."""
    selected_schema = schema.strip()
    selected_catalog = (os.getenv("TRINO_CATALOG") or "").strip()

    if not selected_schema:
        raise ValueError(
            "schema is required. Pass a schema name like 'iceberg.forecast'."
        )
    if "." not in selected_schema and selected_catalog:
        selected_schema = f"{selected_catalog}.{selected_schema}"

    sql = f"SHOW TABLES FROM {_quote_identifier_path(selected_schema)}"
    return _fetch_query(sql, 1000)


@mcp.tool()
def describe_table(table: str) -> dict[str, Any]:
    """Describe columns for a fully qualified Trino table."""
    selected_table = table.strip()
    if not selected_table:
        raise ValueError("table is required. Pass a table name like 'iceberg.forecast.prediction_events'.")

    sql = f"DESCRIBE {_quote_identifier_path(selected_table)}"
    return _fetch_query(sql, 1000)


if __name__ == "__main__":
    print("Starting Trino MCP...", file=sys.stderr)
    mcp.run()