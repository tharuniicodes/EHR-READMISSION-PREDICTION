from pathlib import Path
import sqlite3
from datetime import datetime
import json

BASE_DIR = Path(__file__).resolve().parent.parent
DB_PATH = BASE_DIR / "users.db"


def now_iso() -> str:
    return datetime.utcnow().isoformat()


def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def ensure_column(conn, table: str, column: str, col_type: str, default: str | None = None):
    cursor = conn.cursor()
    cursor.execute(f"PRAGMA table_info({table})")
    cols = [row[1] for row in cursor.fetchall()]
    if column not in cols:
        if default is None:
            cursor.execute(f"ALTER TABLE {table} ADD COLUMN {column} {col_type}")
        else:
            cursor.execute(f"ALTER TABLE {table} ADD COLUMN {column} {col_type} DEFAULT {default}")
        conn.commit()


def init_app_schema():
    with get_conn() as conn:
        conn.execute('''CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            full_name TEXT,
            email TEXT UNIQUE,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL,
            created_at TEXT
        )''')
        conn.execute('''CREATE TABLE IF NOT EXISTS patients (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER UNIQUE,
            age INTEGER,
            gender TEXT,
            race TEXT,
            created_at TEXT,
            FOREIGN KEY(user_id) REFERENCES users(id)
        )''')
        conn.execute('''CREATE TABLE IF NOT EXISTS encounters (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            patient_id INTEGER NOT NULL,
            time_in_hospital INTEGER,
            num_procedures INTEGER,
            num_medications INTEGER,
            emergency_visits INTEGER,
            inpatient_visits INTEGER,
            outpatient_visits INTEGER,
            created_at TEXT,
            FOREIGN KEY(patient_id) REFERENCES patients(id)
        )''')
        conn.execute('''CREATE TABLE IF NOT EXISTS predictions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            patient_id INTEGER NOT NULL,
            encounter_id INTEGER NOT NULL,
            probability REAL NOT NULL,
            risk_level TEXT NOT NULL,
            model_used TEXT NOT NULL,
            created_at TEXT,
            FOREIGN KEY(patient_id) REFERENCES patients(id),
            FOREIGN KEY(encounter_id) REFERENCES encounters(id)
        )''')
        conn.execute('''CREATE TABLE IF NOT EXISTS patient_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            patient_id INTEGER NOT NULL,
            admission_date TEXT,
            discharge_date TEXT,
            diagnosis TEXT,
            prediction_risk REAL NOT NULL,
            created_at TEXT,
            FOREIGN KEY(patient_id) REFERENCES patients(id)
        )''')
        conn.execute('''CREATE TABLE IF NOT EXISTS alerts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            patient_id INTEGER NOT NULL,
            type TEXT NOT NULL,
            message TEXT NOT NULL,
            severity TEXT NOT NULL,
            is_read INTEGER NOT NULL DEFAULT 0,
            created_at TEXT,
            FOREIGN KEY(patient_id) REFERENCES patients(id)
        )''')
        conn.execute('''CREATE TABLE IF NOT EXISTS appointments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            patient_id INTEGER NOT NULL,
            scheduled_at TEXT NOT NULL,
            reason TEXT,
            created_at TEXT,
            FOREIGN KEY(patient_id) REFERENCES patients(id)
        )''')
        conn.execute('''CREATE TABLE IF NOT EXISTS notifications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            patient_id INTEGER NOT NULL,
            channel TEXT NOT NULL,
            message TEXT NOT NULL,
            created_at TEXT,
            FOREIGN KEY(patient_id) REFERENCES patients(id)
        )''')
        conn.execute('''CREATE TABLE IF NOT EXISTS doctor_patients (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            doctor_user_id INTEGER NOT NULL,
            patient_id INTEGER NOT NULL,
            UNIQUE(doctor_user_id, patient_id),
            FOREIGN KEY(doctor_user_id) REFERENCES users(id),
            FOREIGN KEY(patient_id) REFERENCES patients(id)
        )''')
        conn.execute('''CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL,
            updated_at TEXT
        )''')
        conn.execute('''CREATE TABLE IF NOT EXISTS audit_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            actor_user_id INTEGER,
            action TEXT NOT NULL,
            target_type TEXT,
            target_id TEXT,
            details_json TEXT,
            ip_address TEXT,
            status TEXT NOT NULL DEFAULT 'success',
            created_at TEXT
        )''')
        conn.execute(
            """INSERT OR IGNORE INTO settings (key, value, updated_at) VALUES
               ('active_model', 'xgb_model.joblib', ?),
               ('model_enabled', '1', ?),
               ('high_risk_threshold', '75', ?),
               ('session_timeout_minutes', '1440', ?),
               ('maintenance_mode', '0', ?)""",
            (now_iso(), now_iso(), now_iso(), now_iso(), now_iso()),
        )
        ensure_column(conn, "users", "full_name", "TEXT")
        ensure_column(conn, "users", "username", "TEXT")
        ensure_column(conn, "users", "email", "TEXT")
        ensure_column(conn, "users", "role", "TEXT", "'patient'")
        ensure_column(conn, "users", "created_at", "TEXT")
        ensure_column(conn, "users", "last_login", "TEXT")
        ensure_column(conn, "users", "is_active", "INTEGER", "1")
        ensure_column(conn, "users", "is_approved", "INTEGER", "1")
        conn.commit()


def get_setting(key: str, default: str | None = None) -> str | None:
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute("SELECT value FROM settings WHERE key = ?", (key,))
        row = cur.fetchone()
    return row[0] if row else default


def set_setting(key: str, value: str):
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO settings (key, value, updated_at)
               VALUES (?, ?, ?)
               ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at""",
            (key, value, now_iso()),
        )
        conn.commit()


def log_audit(
    action: str,
    actor_user_id: int | None = None,
    target_type: str | None = None,
    target_id: str | int | None = None,
    details: dict | None = None,
    ip_address: str | None = None,
    status: str = "success",
):
    details_json = json.dumps(details) if details is not None else None
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO audit_logs
               (actor_user_id, action, target_type, target_id, details_json, ip_address, status, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                actor_user_id,
                action,
                target_type,
                str(target_id) if target_id is not None else None,
                details_json,
                ip_address,
                status,
                now_iso(),
            ),
        )
        conn.commit()
