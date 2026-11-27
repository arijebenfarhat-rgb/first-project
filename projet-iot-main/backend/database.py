"""
Couche persistance — SQLite asynchrone via aiosqlite.
Deux tables : mesures (toutes les lectures) et alertes (événements d'alerte).
"""

import os
from pathlib import Path

import aiosqlite

from config import DB_PATH

# ── Création des tables ───────────────────────────────────────────────────────
_SQL_INIT = """
CREATE TABLE IF NOT EXISTS mesures (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at  TEXT    NOT NULL,
    date        TEXT    NOT NULL,
    temp        REAL    NOT NULL,
    hum         REAL    NOT NULL,
    gaz         INTEGER NOT NULL,
    gaz_pct     REAL    NOT NULL,
    presence    INTEGER NOT NULL,
    rssi        INTEGER,
    alerte_gaz  INTEGER NOT NULL DEFAULT 0,
    alerte_temp INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS alertes (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    date       TEXT NOT NULL,
    type       TEXT NOT NULL,
    valeur     REAL NOT NULL,
    unite      TEXT NOT NULL,
    message    TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_mesures_created ON mesures(created_at);
CREATE INDEX IF NOT EXISTS idx_alertes_created ON alertes(created_at);
"""


async def init_db() -> None:
    os.makedirs(Path(DB_PATH).parent, exist_ok=True)
    async with aiosqlite.connect(DB_PATH) as db:
        await db.executescript(_SQL_INIT)
        await db.commit()


async def insert_mesure(lecture: dict) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            """
            INSERT INTO mesures
                (created_at, date, temp, hum, gaz, gaz_pct, presence, rssi, alerte_gaz, alerte_temp)
            VALUES
                (:timestamp, :date, :temp, :hum, :gaz, :gaz_pct, :presence, :rssi,
                 :alerte_gaz, :alerte_temp)
            """,
            {
                **lecture,
                "alerte_gaz":  int(lecture["alerte_gaz"]),
                "alerte_temp": int(lecture["alerte_temp"]),
            },
        )
        await db.commit()


async def insert_alerte(alerte: dict) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            """
            INSERT INTO alertes (created_at, date, type, valeur, unite, message)
            VALUES (:timestamp, :date, :type, :valeur, :unite, :message)
            """,
            alerte,
        )
        await db.commit()


async def get_historique_db(limit: int = 120) -> list[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            "SELECT * FROM mesures ORDER BY id DESC LIMIT ?", (limit,)
        ) as cur:
            rows = await cur.fetchall()
    return [dict(r) for r in reversed(rows)]


async def get_alertes_db(limit: int = 50) -> list[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            "SELECT * FROM alertes ORDER BY id DESC LIMIT ?", (limit,)
        ) as cur:
            rows = await cur.fetchall()
    return [dict(r) for r in rows]


async def get_stats_db() -> dict:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            """
            SELECT
                COUNT(*)        AS count,
                ROUND(MIN(temp), 1)  AS temp_min,
                ROUND(MAX(temp), 1)  AS temp_max,
                ROUND(AVG(temp), 1)  AS temp_avg,
                ROUND(MIN(hum),  1)  AS hum_min,
                ROUND(MAX(hum),  1)  AS hum_max,
                ROUND(AVG(hum),  1)  AS hum_avg,
                ROUND(MAX(gaz_pct), 1) AS gaz_max,
                SUM(alerte_gaz + alerte_temp) AS alertes
            FROM mesures
            """
        ) as cur:
            row = await cur.fetchone()
    return dict(row) if row else {}
