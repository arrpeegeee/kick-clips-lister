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
    synced_at  REAL NOT NULL       -- unix time of the last finished sync
);
"""


class ClipCache:
    def __init__(self, path: str):
        self.db = sqlite3.connect(path)
        self.db.executescript(SCHEMA)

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

    def mark_synced(self, channel_id: int) -> None:
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO sync_state VALUES (?,1,?)", (channel_id, time.time()))
