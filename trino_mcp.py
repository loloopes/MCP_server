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


def _request_timeout() -> float:
    raw = (os.getenv("TRINO_REQUEST_TIMEOUT") or "600").strip()
    try:
        return max(30.0, float(raw))
    except ValueError:
        return 600.0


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
        request_timeout=_request_timeout(),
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
def list_tables(schema_name: str) -> dict[str, Any]:
    """List tables in a Trino schema (catalog.schema or schema with TRINO_CATALOG set)."""
    selected_schema = schema_name.strip()
    selected_catalog = (os.getenv("TRINO_CATALOG") or "").strip()

    if not selected_schema:
        raise ValueError(
            "schema_name is required. Pass a name like 'iceberg.forecast'."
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
    import argparse

    parser = argparse.ArgumentParser(description="Trino MCP server")
    parser.add_argument(
        "--transport",
        choices=("stdio", "sse"),
        default=os.getenv("MCP_TRANSPORT", "stdio"),
        help="stdio for Cursor; sse for Jupyter on Windows (default: MCP_TRANSPORT or stdio)",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=int(os.getenv("MCP_PORT", "8765")),
        help="HTTP port when using sse (default: MCP_PORT or 8765)",
    )
    parser.add_argument(
        "--host",
        default=os.getenv("MCP_HOST", "127.0.0.1"),
        help="Bind host when using sse",
    )
    args = parser.parse_args()

    mcp.settings.host = args.host
    mcp.settings.port = args.port

    print(f"Starting Trino MCP ({args.transport})...", file=sys.stderr)
    if args.transport == "sse":
        print(f"SSE endpoint: http://{args.host}:{args.port}/sse", file=sys.stderr)
    mcp.run(transport=args.transport)