"""Read only the active session's inventory from a private child directory."""

import json
import sqlite3
from contextlib import closing


def main():
    with closing(sqlite3.connect("file:../metadata.sqlite3?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        rows = db.execute(
            "SELECT name, size AS bytes, chunks, chunking FROM documents ORDER BY name COLLATE NOCASE"
        )
        documents = [dict(row) for row in rows]
    print(json.dumps({"count": len(documents), "documents": documents}))


if __name__ == "__main__":
    main()
