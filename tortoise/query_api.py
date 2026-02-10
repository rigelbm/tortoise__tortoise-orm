"""
Public API for executing custom PyPika queries through Tortoise ORM's connection management.

This module provides a clean interface for users who need to write custom queries
that go beyond the Model abstraction, while still leveraging Tortoise's connection
management and result handling.

Example usage::

    from pypika_tortoise import Query
    from tortoise.query_api import execute_pypika, QueryResult
    from myapp.models import MyModel

    # Get the PyPika table reference
    table = MyModel.get_table()

    # Build a custom query
    query = Query.from_(table).select(table.id, table.name).where(table.active == True)

    # Execute and get structured results
    result = await execute_pypika(query)
    print(result.rows)  # List of dicts
    print(result.rows_affected)  # Number of rows affected
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, TypeVar, overload

from pypika_tortoise import Query as QueryBuilder

from tortoise.connection import connections
from tortoise.exceptions import ConfigurationError, OperationalError

T = TypeVar("T")


@dataclass
class QueryResult:
    """
    Result of executing a custom PyPika query.

    Attributes:
        rows: List of dictionaries representing the result rows.
            Each dictionary maps column names to their values.
            Empty list for non-SELECT queries.
        rows_affected: Number of rows affected by the query.
            For SELECT queries, this is the number of rows returned.
            For INSERT/UPDATE/DELETE queries, this is the number of rows modified.

            .. note::
                The exact semantics of ``rows_affected`` may vary between database backends.
                For example, SQLite may return 0 for SELECT queries while PostgreSQL
                returns the actual row count.
    """

    rows: list[dict[str, Any]] = field(default_factory=list)
    rows_affected: int = 0


async def execute_pypika(
    query: QueryBuilder,
    values: list[Any] | None = None,
    connection_name: str | None = None,
) -> QueryResult:
    """
    Execute a PyPika query through Tortoise ORM's connection management.

    This function provides a public API for executing custom PyPika QueryBuilder
    objects, returning results as structured dictionaries with metadata.

    :param query: A PyPika QueryBuilder object representing the query to execute.
    :param values: Optional list of parameter values for parameterized queries.
    :param connection_name: The name of the database connection to use.
        If ``None`` and only one connection is configured, that connection is used
        automatically. If ``None`` and multiple connections are configured,
        a :exc:`ConfigurationError` is raised.

    :returns: A :class:`QueryResult` containing the query results and metadata.

    :raises ConfigurationError: If ``connection_name`` is ``None`` and multiple
        database connections are configured.
    :raises OperationalError: If there is an error executing the query.

    Example::

        from pypika_tortoise import Query
        from tortoise.query_api import execute_pypika
        from myapp.models import MyModel

        table = MyModel.get_table()
        query = Query.from_(table).select(table.star)
        result = await execute_pypika(query)

        for row in result.rows:
            print(row)
    """
    db = _resolve_connection(connection_name)

    sql = query.get_sql()

    rows_affected, rows = await db.execute_query(sql, values)

    # Convert rows to list of dicts if they aren't already
    result_rows: list[dict[str, Any]] = []
    if rows:
        for row in rows:
            if isinstance(row, dict):
                result_rows.append(row)
            elif hasattr(row, "_asdict"):
                # Named tuple support
                result_rows.append(row._asdict())
            elif hasattr(row, "keys"):
                # Row-like objects with keys() method
                result_rows.append(dict(row))
            else:
                # Fallback: can't convert to dict without column info
                result_rows.append(dict(row) if hasattr(row, "__iter__") else {"_row": row})

    return QueryResult(
        rows=result_rows,
        rows_affected=rows_affected,
    )


def _resolve_connection(connection_name: str | None = None):
    """
    Resolve the database connection to use.

    If connection_name is provided, use that specific connection.
    If not provided and only one connection exists, use it automatically.
    If not provided and multiple connections exist, raise an error.
    """
    from tortoise.backends.base.client import BaseDBAsyncClient

    if connection_name is not None:
        return connections.get(connection_name)

    db_config = connections.db_config
    if len(db_config) == 1:
        return connections.get(next(iter(db_config)))

    raise ConfigurationError(
        "Multiple database connections are configured. "
        "Please specify the 'connection_name' parameter to select which "
        "connection to use. Available connections: "
        f"{', '.join(db_config.keys())}"
    )
