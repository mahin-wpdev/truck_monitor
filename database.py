"""
database.py — SQLite ডেটাবেজ মডিউল
Driver profiles, sessions, logs সংরক্ষণ
"""
import sqlite3
import os
import json
import sys
import logging
from datetime import datetime

# Ensure UTF-8 output on Windows
if sys.stdout.encoding != 'utf-8':
    sys.stdout.reconfigure(encoding='utf-8')

DB_PATH = os.path.join(os.path.dirname(__file__), "data", "drivers.db")


def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    # Enable foreign key constraints for this connection
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    """ডেটাবেজ টেবিল তৈরি করুন (প্রথমবার)"""
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = None
    try:
        conn = get_conn()
        c = conn.cursor()

        # Enable foreign keys
        conn.execute("PRAGMA foreign_keys = ON")

        c.executescript("""
            CREATE TABLE IF NOT EXISTS drivers (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                license     TEXT UNIQUE NOT NULL,
                name        TEXT NOT NULL,
                pin_hash    TEXT NOT NULL,
                vehicle     TEXT NOT NULL,
                face_file   TEXT,
                active      INTEGER DEFAULT 1,
                created_at  TEXT DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS sessions (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                driver_id       INTEGER NOT NULL,
                date            TEXT NOT NULL,
                started_at      TEXT,
                ended_at        TEXT,
                total_drive_sec INTEGER DEFAULT 0,
                total_rest_sec  INTEGER DEFAULT 0,
                weekly_sec      INTEGER DEFAULT 0,
                status          TEXT DEFAULT 'active',
                FOREIGN KEY (driver_id) REFERENCES drivers(id)
            );

            CREATE TABLE IF NOT EXISTS logs (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id  INTEGER,
                driver_id   INTEGER,
                timestamp   TEXT DEFAULT CURRENT_TIMESTAMP,
                type        TEXT NOT NULL,
                message     TEXT NOT NULL,
                FOREIGN KEY (session_id) REFERENCES sessions(id)
            );

            CREATE TABLE IF NOT EXISTS login_attempts (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                license     TEXT,
                timestamp   TEXT DEFAULT CURRENT_TIMESTAMP,
                success     INTEGER DEFAULT 0,
                fail_reason TEXT
            );

            CREATE TABLE IF NOT EXISTS config (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );

            -- Insert default configuration (Bangladesh Motor Vehicle Act 1983)
            INSERT OR IGNORE INTO config (key, value) VALUES
                ('daily_limit_sec', '28800'),      -- 8 hours in seconds
                ('cont_limit_sec', '14400'),       -- 4 hours in seconds
                ('weekly_limit_sec', '172800'),    -- 48 hours in seconds
                ('rest_required_sec', '1800'),     -- 30 minutes in seconds
                ('warn_before_sec', '1800'),       -- 30 minutes warning
                ('warn_weekly_hours', '1');        -- 1 hour warning
        """)

        # Performance indexes for frequently queried columns
        c.executescript("""
            -- Drivers: lookup by license (covers active filter too)
            CREATE INDEX IF NOT EXISTS idx_drivers_license_active ON drivers(license, active);
            CREATE INDEX IF NOT EXISTS idx_drivers_active ON drivers(active);

            -- Sessions: optimize filtering by date, status, and driver_id
            CREATE INDEX IF NOT EXISTS idx_sessions_driver_id ON sessions(driver_id);
            CREATE INDEX IF NOT EXISTS idx_sessions_date ON sessions(date);
            CREATE INDEX IF NOT EXISTS idx_sessions_status ON sessions(status);
            CREATE INDEX IF NOT EXISTS idx_sessions_date_status ON sessions(date, status);
            CREATE INDEX IF NOT EXISTS idx_sessions_started_at ON sessions(started_at);

            -- Logs: optimize lookup by session and driver
            CREATE INDEX IF NOT EXISTS idx_logs_session_id ON logs(session_id);
            CREATE INDEX IF NOT EXISTS idx_logs_driver_id ON logs(driver_id);
            CREATE INDEX IF NOT EXISTS idx_logs_timestamp ON logs(timestamp);

            -- Login attempts: optimize lookup by license
            CREATE INDEX IF NOT EXISTS idx_login_attempts_license ON login_attempts(license);
        """)
        conn.commit()
        logger = logging.getLogger(__name__)
        logger.info(f"[DB] ডেটাবেজ প্রস্তুত: {DB_PATH}")
    except Exception as e:
        logger = logging.getLogger(__name__)
        logger.error(f"[DB] Initialization failed: {e}")
        raise
    finally:
        if conn:
            conn.close()


# ── Driver Operations ──────────────────────────────────────────────

def get_driver_by_license(license_no):
    conn = None
    try:
        conn = get_conn()
        row = conn.execute(
            "SELECT * FROM drivers WHERE license = ? AND active = 1",
            (license_no.upper(),)
        ).fetchone()
        return dict(row) if row else None
    except Exception as e:
        logger = logging.getLogger(__name__)
        logger.error(f"[DB] get_driver_by_license failed: {e}")
        return None
    finally:
        if conn:
            conn.close()


def add_driver(license_no, name, pin_hash, vehicle, face_file=None):
    conn = None
    try:
        conn = get_conn()
        conn.execute(
            "INSERT INTO drivers (license, name, pin_hash, vehicle, face_file) VALUES (?,?,?,?,?)",
            (license_no.upper(), name, pin_hash, vehicle, face_file)
        )
        conn.commit()
        return True
    except sqlite3.IntegrityError:
        return False
    finally:
        if conn:
            conn.close()


def update_driver_face(license_no, face_file):
    conn = None
    try:
        conn = get_conn()
        conn.execute(
            "UPDATE drivers SET face_file = ? WHERE license = ?",
            (face_file, license_no.upper())
        )
        conn.commit()
    except Exception as e:
        logger = logging.getLogger(__name__)
        logger.error(f"[DB] update_driver_face failed: {e}")
        raise
    finally:
        if conn:
            conn.close()


def get_all_drivers():
    conn = None
    try:
        conn = get_conn()
        rows = conn.execute(
            "SELECT id, license, name, vehicle, face_file, created_at FROM drivers WHERE active = 1"
        ).fetchall()
        return [dict(r) for r in rows]
    except Exception as e:
        logger = logging.getLogger(__name__)
        logger.error(f"[DB] get_all_drivers failed: {e}")
        return []
    finally:
        if conn:
            conn.close()


# ── Session Operations ─────────────────────────────────────────────

def create_session(driver_id, weekly_sec=0):
    conn = get_conn()
    today = datetime.now().strftime("%Y-%m-%d")
    now = datetime.now().isoformat()
    c = conn.execute(
        "INSERT INTO sessions (driver_id, date, started_at, weekly_sec) VALUES (?,?,?,?)",
        (driver_id, today, now, weekly_sec)
    )
    sid = c.lastrowid
    conn.commit()
    conn.close()
    return sid


def update_session(session_id, total_drive_sec, total_rest_sec, status="active"):
    conn = None
    try:
        conn = get_conn()
        conn.execute(
            """UPDATE sessions
               SET total_drive_sec=?, total_rest_sec=?, status=?,
                   ended_at=CASE WHEN ? != 'active' THEN CURRENT_TIMESTAMP ELSE ended_at END
               WHERE id=?""",
            (total_drive_sec, total_rest_sec, status, status, session_id)
        )
        conn.commit()
    except Exception as e:
        logger = logging.getLogger(__name__)
        logger.error(f"[DB] update_session failed: {e}")
        raise
    finally:
        if conn:
            conn.close()


def get_today_drive_sec(driver_id):
    """আজকের মোট ড্রাইভিং সেকেন্ড"""
    conn = None
    try:
        conn = get_conn()
        today = datetime.now().strftime("%Y-%m-%d")
        row = conn.execute(
            "SELECT SUM(total_drive_sec) as total FROM sessions WHERE driver_id=? AND date=?",
            (driver_id, today)
        ).fetchone()
        return row["total"] or 0
    except Exception as e:
        logger = logging.getLogger(__name__)
        logger.error(f"[DB] get_today_drive_sec failed: {e}")
        return 0
    finally:
        if conn:
            conn.close()


def get_weekly_drive_sec(driver_id):
    """এই সপ্তাহের মোট ড্রাইভিং সেকেন্ড (শেষ ৭ দিন)"""
    conn = None
    try:
        conn = get_conn()
        # Use local time for consistency with daily calculation
        from datetime import datetime, timedelta
        today = datetime.now().date()
        week_ago = today - timedelta(days=6)
        row = conn.execute(
            """SELECT SUM(total_drive_sec) as total FROM sessions
               WHERE driver_id=? AND date >= ?""",
            (driver_id, week_ago.strftime("%Y-%m-%d"))
        ).fetchone()
        return row["total"] or 0
    except Exception as e:
        logger = logging.getLogger(__name__)
        logger.error(f"[DB] get_weekly_drive_sec failed: {e}")
        return 0
    finally:
        if conn:
            conn.close()


def get_sessions_history(driver_id, limit=10):
    conn = None
    try:
        conn = get_conn()
        rows = conn.execute(
            """SELECT s.*, d.name, d.license FROM sessions s
               JOIN drivers d ON s.driver_id = d.id
               WHERE s.driver_id = ? ORDER BY s.started_at DESC LIMIT ?""",
            (driver_id, limit)
        ).fetchall()
        return [dict(r) for r in rows]
    except Exception as e:
        logger = logging.getLogger(__name__)
        logger.error(f"[DB] get_sessions_history failed: {e}")
        return []
    finally:
        if conn:
            conn.close()


# ── Log Operations ─────────────────────────────────────────────────

def add_log(session_id, driver_id, log_type, message):
    conn = None
    try:
        conn = get_conn()
        conn.execute(
            "INSERT INTO logs (session_id, driver_id, type, message) VALUES (?,?,?,?)",
            (session_id, driver_id, log_type, message)
        )
        conn.commit()
    except Exception as e:
        logger = logging.getLogger(__name__)
        logger.error(f"[DB] add_log failed: {e}")
    finally:
        if conn:
            conn.close()


def get_session_logs(session_id, limit=50):
    conn = None
    try:
        conn = get_conn()
        rows = conn.execute(
            "SELECT * FROM logs WHERE session_id=? ORDER BY timestamp DESC LIMIT ?",
            (session_id, limit)
        ).fetchall()
        return [dict(r) for r in rows]
    except Exception as e:
        logger = logging.getLogger(__name__)
        logger.error(f"[DB] get_session_logs failed: {e}")
        return []
    finally:
        if conn:
            conn.close()


def add_login_attempt(license_no, success, fail_reason=None):
    conn = None
    try:
        conn = get_conn()
        conn.execute(
            "INSERT INTO login_attempts (license, success, fail_reason) VALUES (?,?,?)",
            (license_no, 1 if success else 0, fail_reason)
        )
        conn.commit()
    except Exception as e:
        logger = logging.getLogger(__name__)
        logger.error(f"[DB] add_login_attempt failed: {e}")
    finally:
        if conn:
            conn.close()


def count_recent_fails(license_no, minutes=5):
    """শেষ N মিনিটে কতবার ব্যর্থ হয়েছে"""
    conn = None
    try:
        conn = get_conn()
        row = conn.execute(
            """SELECT COUNT(*) as cnt FROM login_attempts
               WHERE license=? AND success=0
               AND timestamp >= datetime('now', ? || ' minutes')""",
            (license_no, f"-{minutes}")
        ).fetchone()
        return row["cnt"] or 0
    except Exception as e:
        logger = logging.getLogger(__name__)
        logger.error(f"[DB] count_recent_fails failed: {e}")
        return 0
    finally:
        if conn:
            conn.close()


# ── Configuration Management ─────────────────────────────────────────

def get_config(key, default=None):
    """Get a configuration value (returns as string, convert as needed)"""
    conn = None
    try:
        conn = get_conn()
        row = conn.execute("SELECT value FROM config WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else default
    except Exception as e:
        logger = logging.getLogger(__name__)
        logger.error(f"[DB] get_config failed: {e}")
        return default
    finally:
        if conn:
            conn.close()


def set_config(key, value):
    """Set a configuration value"""
    conn = None
    try:
        conn = get_conn()
        conn.execute(
            "INSERT OR REPLACE INTO config (key, value) VALUES (?, ?)",
            (key, str(value))
        )
        conn.commit()
    except Exception as e:
        logger = logging.getLogger(__name__)
        logger.error(f"[DB] set_config failed: {e}")
        raise
    finally:
        if conn:
            conn.close()


def get_all_config():
    """Get all configuration as dict"""
    conn = None
    try:
        conn = get_conn()
        rows = conn.execute("SELECT key, value FROM config").fetchall()
        return {row["key"]: row["value"] for row in rows}
    except Exception as e:
        logger = logging.getLogger(__name__)
        logger.error(f"[DB] get_all_config failed: {e}")
        return {}
    finally:
        if conn:
            conn.close()
