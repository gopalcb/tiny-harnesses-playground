"""Read-only, in-memory variant of the wrapper's SQLite tool."""

import json
import sqlite3
from contextlib import closing

from agents import function_tool


@function_tool
def sqlite_query(sql: str) -> str:
    """Calculate chart numbers using a short SQLite SELECT expression, no files or tables."""
    if len(sql) > 2000 or not sql.strip().lower().startswith("select "):
        return "Use one short SELECT."
    with closing(sqlite3.connect(":memory:")) as db:
        db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 8192)
        db.setlimit(sqlite3.SQLITE_LIMIT_COLUMN, 32)
        db.set_progress_handler(lambda: 1, 10000)
        functions = {
            "abs",
            "sum",
            "min",
            "max",
            "avg",
            "count",
            "round",
            "sqrt",
            "pow",
            "total",
        }

        def authorize(op, arg, fn, *_):
            if op == sqlite3.SQLITE_SELECT or (
                op == sqlite3.SQLITE_FUNCTION and fn in functions
            ):
                return sqlite3.SQLITE_OK
            return sqlite3.SQLITE_DENY

        db.set_authorizer(authorize)
        try:
            return json.dumps(db.execute(sql).fetchmany(50), default=str)[:4000]
        except sqlite3.Error:
            return "Invalid calculation. Use a SELECT on numeric literals."
