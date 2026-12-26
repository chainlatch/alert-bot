"""SQLite persistence for price alerts."""
from __future__ import annotations

import sqlite3
import time
from pathlib import Path
from typing import Any


class AlertDB:
    def __init__(self, path: str | Path = ":memory:"):
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self.path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        if self.path != ":memory:":
            self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS alerts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                chat_id INTEGER NOT NULL,
                coin_id TEXT NOT NULL,
                symbol TEXT NOT NULL,
                direction TEXT NOT NULL CHECK(direction IN ('above','below')),
                target REAL NOT NULL CHECK(target > 0),
                created_at INTEGER NOT NULL,
                last_triggered_at INTEGER,
                trigger_count INTEGER NOT NULL DEFAULT 0
            );
            CREATE INDEX IF NOT EXISTS idx_alerts_chat ON alerts(chat_id);
            """
        )
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()

    def count_for_chat(self, chat_id: int) -> int:
        return int(self._conn.execute("SELECT COUNT(*) AS n FROM alerts WHERE chat_id=?", (chat_id,)).fetchone()["n"])

    def add_alert(self, chat_id: int, coin_id: str, symbol: str, direction: str, target: float, *, now: int | None = None) -> int | None:
        """Add an alert. Returns the new id, or None if an identical alert already exists."""
        direction = direction.lower().strip()
        if direction not in {"above", "below"}:
            raise ValueError("direction must be 'above' or 'below'")
        if target <= 0:
            raise ValueError("target must be positive")
        now = int(time.time()) if now is None else int(now)
        existing = self._conn.execute(
            "SELECT id FROM alerts WHERE chat_id=? AND coin_id=? AND direction=? AND target=?", (chat_id, coin_id, direction, float(target))
        ).fetchone()
        if existing:
            return None
        cur = self._conn.execute(
            "INSERT INTO alerts(chat_id, coin_id, symbol, direction, target, created_at) VALUES (?,?,?,?,?,?)",
            (chat_id, coin_id, symbol.upper(), direction, float(target), now),
        )
        self._conn.commit()
        return int(cur.lastrowid)

    def list_alerts(self, chat_id: int) -> list[dict[str, Any]]:
        rows = self._conn.execute("SELECT * FROM alerts WHERE chat_id=? ORDER BY id", (chat_id,)).fetchall()
        return [dict(r) for r in rows]

    def get_alert(self, alert_id: int) -> dict[str, Any] | None:
        row = self._conn.execute("SELECT * FROM alerts WHERE id=?", (alert_id,)).fetchone()
        return dict(row) if row else None

    def remove_alert(self, chat_id: int, alert_id: int) -> bool:
        cur = self._conn.execute("DELETE FROM alerts WHERE id=? AND chat_id=?", (alert_id, chat_id))
        self._conn.commit()
        return cur.rowcount == 1

    def all_alerts(self) -> list[dict[str, Any]]:
        return [dict(r) for r in self._conn.execute("SELECT * FROM alerts ORDER BY id").fetchall()]

    def active_coin_ids(self) -> list[str]:
        return [r["coin_id"] for r in self._conn.execute("SELECT DISTINCT coin_id FROM alerts ORDER BY coin_id").fetchall()]

    def mark_triggered(self, alert_id: int, *, now: int | None = None) -> None:
        now = int(time.time()) if now is None else int(now)
        self._conn.execute("UPDATE alerts SET last_triggered_at=?, trigger_count=trigger_count+1 WHERE id=?", (now, alert_id))
        self._conn.commit()
