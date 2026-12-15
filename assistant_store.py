import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator, Sequence

from maintenance_assistant import DocumentChunk


@contextmanager
def _connect(database_path: Path) -> Iterator[sqlite3.Connection]:
    database_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(database_path, timeout=30)
    connection.execute("PRAGMA busy_timeout = 30000")
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def initialize_store(database_path: Path) -> None:
    with _connect(database_path) as connection:
        connection.execute("PRAGMA journal_mode = WAL")
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS passages (
                id INTEGER PRIMARY KEY,
                source TEXT NOT NULL,
                page INTEGER,
                text TEXT NOT NULL,
                vector TEXT NOT NULL
            )
            """
        )


def has_index(database_path: Path) -> bool:
    with _connect(database_path) as connection:
        row = connection.execute("SELECT EXISTS(SELECT 1 FROM passages)").fetchone()
    return bool(row and row[0])


def replace_index(
    database_path: Path,
    chunks: Sequence[DocumentChunk],
    vectors: Sequence[Sequence[float]],
) -> None:
    if len(chunks) != len(vectors):
        raise ValueError("Each document passage must have one embedding.")
    with _connect(database_path) as connection:
        connection.execute("DELETE FROM passages")
        connection.executemany(
            """
            INSERT INTO passages (source, page, text, vector)
            VALUES (?, ?, ?, ?)
            """,
            [
                (
                    chunk.source,
                    chunk.page,
                    chunk.text,
                    json.dumps(vector, separators=(",", ":")),
                )
                for chunk, vector in zip(chunks, vectors)
            ],
        )


def get_index(
    database_path: Path,
) -> tuple[list[DocumentChunk], list[list[float]]]:
    with _connect(database_path) as connection:
        rows = connection.execute(
            "SELECT source, page, text, vector FROM passages ORDER BY id"
        ).fetchall()
    chunks = [
        DocumentChunk(source=source, page=page, text=text)
        for source, page, text, _vector in rows
    ]
    vectors = [json.loads(vector) for _source, _page, _text, vector in rows]
    return chunks, vectors
