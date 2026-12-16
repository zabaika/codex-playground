from __future__ import annotations

from pathlib import Path
import sqlite3

from common.sqlite import SqliteConfig, close_quietly, connect_sqlite, load_sqlite_config, write_tx


def load_connection(db_path: Path, sqlite_config_path: Path) -> sqlite3.Connection:
    config: SqliteConfig = load_sqlite_config(sqlite_config_path)
    return connect_sqlite(db_path, config=config)


def backup_database(conn: sqlite3.Connection, backup_path: Path) -> None:
    backup_path.touch(mode=0o600, exist_ok=False)
    destination = sqlite3.connect(backup_path)
    try:
        conn.backup(destination)
    finally:
        destination.close()


__all__ = ["backup_database", "close_quietly", "load_connection", "write_tx"]
