import argparse
import json
import sqlite3
from contextlib import closing
from pathlib import Path
from agents import RunContextWrapper, function_tool


MAX_ROWS = 50
MAX_CHARS = 8000


def _connect(db_path: str | Path) -> sqlite3.Connection:
    path = Path(db_path).expanduser().resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=10)
    conn.row_factory = sqlite3.Row
    return conn


def sqlite_query_impl(
    sql: str,
    db_path: str | Path,
    params: list | None = None,
    max_rows: int = MAX_ROWS,
) -> str:
    """Run a read or write SQL statement on a SQLite database and return JSON."""
    sql_clean = sql.strip()
    if not sql_clean:
        return json.dumps({"ok": False, "error": "Empty SQL statement"})

    first_word = sql_clean.split()[0].upper()
    is_read = first_word in {"SELECT", "PRAGMA", "EXPLAIN"}
    args = tuple(params or [])

    try:
        with closing(_connect(db_path)) as conn, conn:
            cur = conn.execute(sql_clean, args)
            if is_read or cur.description is not None:
                rows = [dict(r) for r in cur.fetchmany(max_rows)]
                payload = {
                    "ok": True,
                    "row_count": len(rows),
                    "truncated": len(rows) == max_rows,
                    "rows": rows,
                }
            else:
                conn.commit()
                payload = {
                    "ok": True,
                    "rowcount": cur.rowcount,
                    "lastrowid": cur.lastrowid,
                }

    except sqlite3.Error as exc:
        payload = {"ok": False, "error": str(exc)}

    out = json.dumps(payload, default=str, ensure_ascii=False)
    return out[:MAX_CHARS] + "...[truncated]" if len(out) > MAX_CHARS else out


@function_tool
def sqlite_query(
    ctx: RunContextWrapper[Path],
    sql: str,
    db_path: str,
    params: list[str | int | float | bool | None] | None = None
) -> str:
    """Execute a SQLite SQL query or statement (SELECT, INSERT, UPDATE, DELETE, CREATE TABLE) with optional bound parameters."""
    database = Path(ctx.context or Path.cwd()) / Path(db_path).expanduser()
    return sqlite_query_impl(sql=sql, params=params, db_path=database)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run a SQLite read/write SQL statement.")
    parser.add_argument("sql", help="SQL statement to execute")
    parser.add_argument("--db", help="Path to SQLite file")
    parser.add_argument("--params", default="[]", help="JSON list of bind parameters")
    parser.add_argument("--max-rows", type=int, default=MAX_ROWS, help="Max rows returned for reads")
    args = parser.parse_args()

    print(
        sqlite_query_impl(
            sql=args.sql,
            params=json.loads(args.params),
            db_path=args.db,
            max_rows=args.max_rows,
        )
    )


if __name__ == "__main__":
    main()