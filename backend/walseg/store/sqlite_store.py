"""连接管理与迁移。"""

from __future__ import annotations

import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from walseg.store.schema import SCHEMA_SQL

# 旧库补列：CREATE TABLE IF NOT EXISTS 不会改动已存在的表。
_COLUMN_MIGRATIONS: list[tuple[str, str, str]] = [
    ("segment_volumes", "baseline_pages", "INTEGER NOT NULL DEFAULT 0"),
    ("ingest_jobs", "write_state", "TEXT NOT NULL DEFAULT 'none'"),
    ("ingest_jobs", "conflict_pages", "INTEGER NOT NULL DEFAULT 0"),
]


class SqliteStore:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._local = threading.local()
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, check_same_thread=False, timeout=30.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout=30000")
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(SCHEMA_SQL)
            for table, column, decl in _COLUMN_MIGRATIONS:
                existing = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})")}
                if column not in existing:
                    try:
                        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {decl}")
                    except sqlite3.OperationalError as exc:
                        # 多 worker 同时冷启动时另一方可能已补列，重复补列视为成功。
                        if "duplicate column" not in str(exc).lower():
                            raise
            # 一次性回填：老库没有序号独占台账，把既有用量视作基线以保持账实自洽。
            # 用 user_version 做标记，多 worker 与多次重启都只跑一次。
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            if version < 1:
                conn.execute("UPDATE segment_volumes SET baseline_pages = used_pages")
                conn.execute("PRAGMA user_version = 1")
            conn.commit()

    @contextmanager
    def connection(self) -> Iterator[sqlite3.Connection]:
        scoped = getattr(self._local, "conn", None)
        if scoped is not None:
            yield scoped
            return
        conn = self._connect()
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    @contextmanager
    def immediate(self) -> Iterator[sqlite3.Connection]:
        """串行化写事务：BEGIN IMMEDIATE 抢占写锁后再做读-裁定-写。

        同一逻辑序号的双路并发投喂只有在同一写锁下才能做到「先到先占」；
        表上的 UNIQUE(volume_id, lsn) 只是最后一道保险。
        事务内仓储调用复用同一连接（线程局部），避免解锁前再次开连接。
        """
        conn = self._connect()
        conn.isolation_level = None
        previous = getattr(self._local, "conn", None)
        try:
            conn.execute("BEGIN IMMEDIATE")
            self._local.conn = conn
            try:
                yield conn
            except BaseException:
                self._local.conn = previous
                conn.execute("ROLLBACK")
                raise
            self._local.conn = previous
            conn.execute("COMMIT")
        finally:
            self._local.conn = previous
            conn.close()

    def execute(self, sql: str, params: tuple = ()) -> None:
        with self.connection() as conn:
            conn.execute(sql, params)

    def fetchone(self, sql: str, params: tuple = ()) -> sqlite3.Row | None:
        with self.connection() as conn:
            cur = conn.execute(sql, params)
            return cur.fetchone()

    def fetchall(self, sql: str, params: tuple = ()) -> list[sqlite3.Row]:
        with self.connection() as conn:
            cur = conn.execute(sql, params)
            return list(cur.fetchall())
