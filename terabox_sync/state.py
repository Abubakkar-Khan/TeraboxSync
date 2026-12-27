"""Local sync state (what has been mirrored to Terabox)."""

from __future__ import annotations

import sqlite3
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Optional


@dataclass
class FileRecord:
    rel_path: str
    remote_path: str
    local_size: int
    local_mtime_ns: int
    content_hash: Optional[str]
    remote_size: int
    synced_at: float


@dataclass
class DirRecord:
    rel_path: str
    remote_path: str


class SyncState:
    """SQLite-backed bookkeeping. Safe to share between threads."""

    def __init__(self, path: Path | str):
        self._lock = threading.RLock()
        self._db = sqlite3.connect(str(path), check_same_thread=False)
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute("PRAGMA synchronous=NORMAL")
        with self._lock:
            self._db.executescript(
                """
                CREATE TABLE IF NOT EXISTS meta (
                    key TEXT PRIMARY KEY,
                    value TEXT
                );
                CREATE TABLE IF NOT EXISTS files (
                    rel_path TEXT PRIMARY KEY,
                    remote_path TEXT NOT NULL,
                    local_size INTEGER NOT NULL,
                    local_mtime_ns INTEGER NOT NULL,
                    content_hash TEXT,
                    remote_size INTEGER NOT NULL,
                    synced_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS dirs (
                    rel_path TEXT PRIMARY KEY,
                    remote_path TEXT NOT NULL
                );
                """
            )
            self._db.commit()

    # ------------------------------------------------------------------ meta
    def get_meta(self, key: str, default: str = "") -> str:
        with self._lock:
            row = self._db.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return row[0] if row and row[0] is not None else default

    def set_meta(self, key: str, value: str) -> None:
        with self._lock:
            self._db.execute(
                "INSERT INTO meta(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, str(value)),
            )
            self._db.commit()

    # ------------------------------------------------------------------ roots
    def bind_roots(self, local_root: str, remote_root: str) -> bool:
        """Associate state with a (local root, remote root) pair.

        Returns True when previous bookkeeping had to be reset because the pair
        changed (callers use it to decide whether a full pass is required).
        """
        with self._lock:
            old_local = self.get_meta("local_root")
            old_remote = self.get_meta("remote_root")
            changed = bool((old_local and old_local != local_root) or (old_remote and old_remote != remote_root))
            if changed:
                self._db.execute("DELETE FROM files")
                self._db.execute("DELETE FROM dirs")
            self.set_meta("local_root", local_root)
            self.set_meta("remote_root", remote_root)
            self._db.commit()
            return changed

    # ------------------------------------------------------------------ files
    def _row_to_file(self, row) -> FileRecord:
        return FileRecord(*row)

    def get_files(self) -> dict[str, FileRecord]:
        with self._lock:
            rows = self._db.execute(
                "SELECT rel_path, remote_path, local_size, local_mtime_ns, content_hash, remote_size, synced_at FROM files"
            ).fetchall()
        return {row[0]: self._row_to_file(row) for row in rows}

    def get_file(self, rel_path: str) -> Optional[FileRecord]:
        with self._lock:
            row = self._db.execute(
                "SELECT rel_path, remote_path, local_size, local_mtime_ns, content_hash, remote_size, synced_at FROM files WHERE rel_path=?",
                (rel_path,),
            ).fetchone()
        return self._row_to_file(row) if row else None

    def upsert_file(
        self,
        rel_path: str,
        remote_path: str,
        local_size: int,
        local_mtime_ns: int,
        content_hash: Optional[str],
        remote_size: int,
    ) -> None:
        with self._lock:
            self._db.execute(
                """
                INSERT INTO files(rel_path, remote_path, local_size, local_mtime_ns, content_hash, remote_size, synced_at)
                VALUES(?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(rel_path) DO UPDATE SET
                    remote_path=excluded.remote_path,
                    local_size=excluded.local_size,
                    local_mtime_ns=excluded.local_mtime_ns,
                    content_hash=excluded.content_hash,
                    remote_size=excluded.remote_size,
                    synced_at=excluded.synced_at
                """,
                (rel_path, remote_path, int(local_size), int(local_mtime_ns), content_hash, int(remote_size), time.time()),
            )
            self._db.commit()

    def touch_file(self, rel_path: str, local_mtime_ns: int, content_hash: Optional[str]) -> None:
        with self._lock:
            self._db.execute(
                "UPDATE files SET local_mtime_ns=?, content_hash=COALESCE(?, content_hash) WHERE rel_path=?",
                (int(local_mtime_ns), content_hash, rel_path),
            )
            self._db.commit()

    def remove_file(self, rel_path: str) -> None:
        with self._lock:
            self._db.execute("DELETE FROM files WHERE rel_path=?", (rel_path,))
            self._db.commit()

    # ------------------------------------------------------------------ dirs
    def get_dirs(self) -> dict[str, DirRecord]:
        with self._lock:
            rows = self._db.execute("SELECT rel_path, remote_path FROM dirs").fetchall()
        return {row[0]: DirRecord(row[0], row[1]) for row in rows}

    def upsert_dir(self, rel_path: str, remote_path: str) -> None:
        with self._lock:
            self._db.execute(
                "INSERT INTO dirs(rel_path, remote_path) VALUES(?, ?) ON CONFLICT(rel_path) DO UPDATE SET remote_path=excluded.remote_path",
                (rel_path, remote_path),
            )
            self._db.commit()

    def remove_dir(self, rel_path: str) -> None:
        with self._lock:
            self._db.execute("DELETE FROM dirs WHERE rel_path=?", (rel_path,))
            self._db.commit()

    # ------------------------------------------------------------------ stats
    def counts(self) -> dict[str, int]:
        with self._lock:
            row = self._db.execute("SELECT COUNT(*), COALESCE(SUM(local_size), 0) FROM files").fetchone()
            dirs = self._db.execute("SELECT COUNT(*) FROM dirs").fetchone()[0]
        return {"files": int(row[0] or 0), "bytes": int(row[1] or 0), "dirs": int(dirs or 0)}

    def clear_files(self) -> None:
        with self._lock:
            self._db.execute("DELETE FROM files")
            self._db.execute("DELETE FROM dirs")
            self._db.commit()

    def close(self) -> None:
        with self._lock:
            try:
                self._db.commit()
                self._db.close()
            except Exception:
                pass
