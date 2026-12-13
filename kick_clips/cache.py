"""SQLite cache for channel ids and clips."""
from __future__ import annotations

import json
import sqlite3
import time
from typing import Iterator, Optional

SCHEMA = """
CREATE TABLE IF NOT EXISTS channels (
    slug       TEXT PRIMARY KEY,
    channel_id INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS clips (
    id          TEXT PRIMARY KEY,
    channel_id  INTEGER NOT NULL,
    created_at  TEXT NOT NULL,
    views_count INTEGER NOT NULL,
    raw         TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS clips_by_date  ON clips (channel_id, created_at DESC);
CREATE INDEX IF NOT EXISTS clips_by_views ON clips (channel_id, views_count DESC);
CREATE TABLE IF NOT EXISTS sync_state (
    channel_id INTEGER PRIMARY KEY,
    complete   INTEGER NOT NULL,   -- 1 once a full crawl has finished
    synced_at  REAL NOT NULL,      -- unix time of the last finished sync
    covered_from TEXT              -- NULL when complete=1; otherwise every clip created at or
                                   -- after this ISO time is cached (a "recent window" sync)
);
"""


class ClipCache:
    def __init__(self, path: str):
        self.db = sqlite3.connect(path)
        self.db.executescript(SCHEMA)
        if "covered_from" not in {r[1] for r in self.db.execute("PRAGMA table_info(sync_state)")}:
            with self.db:  # cache created by an older version
                self.db.execute("ALTER TABLE sync_state ADD COLUMN covered_from TEXT")

    def close(self) -> None:
        self.db.close()

    # channels
    def get_channel_id(self, slug: str) -> Optional[int]:
        row = self.db.execute("SELECT channel_id FROM channels WHERE slug=?", (slug.lower(),)).fetchone()
        return row[0] if row else None

    def set_channel_id(self, slug: str, channel_id: int) -> None:
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO channels VALUES (?,?)", (slug.lower(), channel_id))

    # clips
    def known_ids(self, channel_id: int) -> set[str]:
        return {r[0] for r in self.db.execute("SELECT id FROM clips WHERE channel_id=?", (channel_id,))}

    def upsert(self, channel_id: int, raws: list[dict]) -> None:
        with self.db:
            self.db.executemany(
                "INSERT OR REPLACE INTO clips VALUES (?,?,?,?,?)",
                [(d["id"], channel_id, d.get("created_at", ""), d.get("views_count", 0),
                  json.dumps(d, ensure_ascii=False)) for d in raws],
            )

    def read(self, channel_id: int, sort: str) -> Iterator[dict]:
        order = "views_count DESC, created_at DESC" if sort == "views" else "created_at DESC"
        for (raw,) in self.db.execute(
            f"SELECT raw FROM clips WHERE channel_id=? ORDER BY {order}", (channel_id,)
        ):
            yield json.loads(raw)

    # sync state
    def sync_state(self, channel_id: int) -> tuple[bool, float]:
        row = self.db.execute(
            "SELECT complete, synced_at FROM sync_state WHERE channel_id=?", (channel_id,)
        ).fetchone()
        return (bool(row[0]), row[1]) if row else (False, 0.0)

    def covered_from(self, channel_id: int) -> Optional[str]:
        """ISO time from which a window sync has cached everything, or None."""
        row = self.db.execute("SELECT covered_from FROM sync_state WHERE channel_id=?", (channel_id,)).fetchone()
        return row[0] if row else None

    def mark_synced(self, channel_id: int) -> None:
        """A full crawl finished: the whole channel is cached."""
        with self.db:
            self.db.execute(
                "INSERT OR REPLACE INTO sync_state (channel_id, complete, synced_at, covered_from) VALUES (?,1,?,NULL)",
                (channel_id, time.time()))

    def mark_window(self, channel_id: int, covered_from: str) -> None:
        """A crawl back to `covered_from` finished (never downgrades a complete channel)."""
        with self.db:
            self.db.execute(
                "INSERT OR REPLACE INTO sync_state (channel_id, complete, synced_at, covered_from) VALUES (?,0,?,?)",
                (channel_id, time.time(), covered_from))

    def touch_synced(self, channel_id: int) -> None:
        """Record that an up-to-date check just finished, keeping the coverage as it is."""
        with self.db:
            self.db.execute("UPDATE sync_state SET synced_at=? WHERE channel_id=?", (time.time(), channel_id))
