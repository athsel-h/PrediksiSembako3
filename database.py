
from pathlib import Path
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

BASE_DIR = Path(__file__).resolve().parent
INSTANCE_DIR = BASE_DIR / "instance"
DB_PATH = INSTANCE_DIR / "prediksi_sembako.sqlite3"


@contextmanager
def get_connection():
    INSTANCE_DIR.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")

    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db():
    with get_connection() as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS commodities (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                unit TEXT NOT NULL,
                source_filename TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS observations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                commodity_id TEXT NOT NULL,
                tanggal TEXT NOT NULL,
                harga REAL NOT NULL CHECK (harga > 0),
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,

                FOREIGN KEY (commodity_id)
                REFERENCES commodities(id)
                ON DELETE CASCADE,

                UNIQUE (commodity_id, tanggal)
            );

            CREATE INDEX IF NOT EXISTS idx_observations_commodity_date
            ON observations(commodity_id, tanggal);
        """)


def commodity_exists(commodity_id):
    with get_connection() as conn:
        row = conn.execute(
            "SELECT 1 FROM commodities WHERE id=?",
            (commodity_id,)
        ).fetchone()

    return row is not None


def list_commodities():
    with get_connection() as conn:
        rows = conn.execute("""
            SELECT
                c.id,
                c.name,
                c.unit,
                c.source_filename,
                COUNT(o.id) AS count,
                MIN(o.tanggal) AS start,
                MAX(o.tanggal) AS end,

                (
                    SELECT o2.harga
                    FROM observations o2
                    WHERE o2.commodity_id = c.id
                    ORDER BY o2.tanggal DESC
                    LIMIT 1
                ) AS latest

            FROM commodities c

            LEFT JOIN observations o
            ON o.commodity_id = c.id

            GROUP BY c.id
            ORDER BY c.name COLLATE NOCASE
        """).fetchall()

    return [dict(row) for row in rows]


def get_commodity(commodity_id):
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM commodities WHERE id=?",
            (commodity_id,)
        ).fetchone()

    return dict(row) if row else None


def get_observations(commodity_id):
    import pandas as pd

    with get_connection() as conn:
        rows = conn.execute("""
            SELECT id, tanggal, harga
            FROM observations
            WHERE commodity_id=?
            ORDER BY tanggal
        """, (commodity_id,)).fetchall()

    return pd.DataFrame(
        [
            {
                "id": r["id"],
                "Tanggal": pd.Timestamp(r["tanggal"]),
                "Harga": float(r["harga"])
            }
            for r in rows
        ],
        columns=["id", "Tanggal", "Harga"]
    )


def save_uploaded_data(meta, filename, data, mode="replace"):
    """
    replace = mengganti seluruh data lama.
    append = menggabungkan data lama dan data baru.

    Jika tanggal sama, harga dari file baru digunakan.
    """

    now = datetime.now(timezone.utc).isoformat(timespec="seconds")

    records = [
        (
            tanggal.strftime("%Y-%m-%d"),
            float(harga)
        )
        for tanggal, harga in zip(
            data["Tanggal"],
            data["Harga"]
        )
    ]

    with get_connection() as conn:

        exists = conn.execute(
            "SELECT 1 FROM commodities WHERE id=?",
            (meta["id"],)
        ).fetchone() is not None

        if not exists:
            conn.execute("""
                INSERT INTO commodities
                (id, name, unit, source_filename, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (
                meta["id"],
                meta["nama"],
                meta["satuan"],
                filename,
                now,
                now
            ))

            mode = "replace"

        else:
            conn.execute("""
                UPDATE commodities
                SET name=?, unit=?, source_filename=?, updated_at=?
                WHERE id=?
            """, (
                meta["nama"],
                meta["satuan"],
                filename,
                now,
                meta["id"]
            ))

        if mode == "replace":
            conn.execute(
                "DELETE FROM observations WHERE commodity_id=?",
                (meta["id"],)
            )

        if mode == "append":
            conn.executemany("""
                INSERT INTO observations
                (commodity_id, tanggal, harga, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?)

                ON CONFLICT(commodity_id, tanggal)
                DO UPDATE SET
                    harga=excluded.harga,
                    updated_at=excluded.updated_at

            """, [
                (
                    meta["id"],
                    tanggal,
                    harga,
                    now,
                    now
                )
                for tanggal, harga in records
            ])

        else:
            conn.executemany("""
                INSERT INTO observations
                (commodity_id, tanggal, harga, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?)
            """, [
                (
                    meta["id"],
                    tanggal,
                    harga,
                    now,
                    now
                )
                for tanggal, harga in records
            ])

        after = conn.execute(
            "SELECT COUNT(*) FROM observations WHERE commodity_id=?",
            (meta["id"],)
        ).fetchone()[0]

        return {
            "count": len(records),
            "after": after,
            "mode": mode
        }


def update_observation(observation_id, tanggal, harga):
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")

    with get_connection() as conn:
        cur = conn.execute("""
            UPDATE observations
            SET tanggal=?, harga=?, updated_at=?
            WHERE id=?
        """, (
            tanggal,
            float(harga),
            now,
            int(observation_id)
        ))

        return cur.rowcount > 0


def delete_observation(observation_id):
    with get_connection() as conn:

        row = conn.execute(
            "SELECT commodity_id FROM observations WHERE id=?",
            (int(observation_id),)
        ).fetchone()

        if row is None:
            return "missing"

        count = conn.execute(
            "SELECT COUNT(*) FROM observations WHERE commodity_id=?",
            (row["commodity_id"],)
        ).fetchone()[0]

        if count <= 2:
            return "minimum"

        conn.execute(
            "DELETE FROM observations WHERE id=?",
            (int(observation_id),)
        )

        return "deleted"


def delete_commodity(commodity_id):
    with get_connection() as conn:
        cur = conn.execute(
            "DELETE FROM commodities WHERE id=?",
            (commodity_id,)
        )

        return cur.rowcount > 0
