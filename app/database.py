"""
SQLite plumbing (infrastructure for the Model layer).

Uses only the standard-library sqlite3 module so the project has no ORM dependency.
The DB path is read at call time from HOTEL_DB_PATH so tests can point at a temp file.
"""
from __future__ import annotations

import os
import sqlite3

SCHEMA = """
CREATE TABLE IF NOT EXISTS guests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    phone TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS guest_accounts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    phone TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS rooms (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    number TEXT NOT NULL UNIQUE,
    room_type TEXT NOT NULL,
    price_per_night REAL NOT NULL,
    status TEXT NOT NULL DEFAULT 'AVAILABLE',
    amenities TEXT NOT NULL DEFAULT '[]',
    assigned_staff_id INTEGER
);
CREATE TABLE IF NOT EXISTS bookings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guest_id INTEGER NOT NULL REFERENCES guests(id),
    room_id INTEGER NOT NULL REFERENCES rooms(id),
    check_in TEXT NOT NULL,
    check_out TEXT NOT NULL,
    adults INTEGER NOT NULL,
    special_requests TEXT,
    add_ons TEXT NOT NULL DEFAULT '[]',
    total_amount REAL NOT NULL,
    state TEXT NOT NULL,
    room_ready INTEGER NOT NULL DEFAULT 0,
    payment_method TEXT,
    payment_status TEXT NOT NULL DEFAULT 'UNPAID',
    payment_reference TEXT,
    surcharge_amount REAL NOT NULL DEFAULT 0,
    tax_amount REAL NOT NULL DEFAULT 0,
    pricing_rule TEXT NOT NULL DEFAULT 'standard',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS notifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    booking_id INTEGER NOT NULL REFERENCES bookings(id),
    event TEXT NOT NULL,
    channel TEXT NOT NULL,
    recipient TEXT NOT NULL,
    message TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS staff (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    role TEXT NOT NULL,
    active INTEGER NOT NULL DEFAULT 1,
    password_hash TEXT
);
CREATE TABLE IF NOT EXISTS pricing_rules (
    rule TEXT PRIMARY KEY,
    surcharge_rate REAL NOT NULL,
    tax_rate REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS guest_requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    booking_id INTEGER NOT NULL UNIQUE REFERENCES bookings(id),
    request TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'OPEN',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
"""

SEED_ROOMS = [
    ("101", "single"), ("102", "single"), ("103", "single"),
    ("201", "double"), ("202", "double"), ("203", "double"),
    ("301", "suite"), ("302", "suite"),
]

# Demo staff logins shown on each role's login page. Hashes are precomputed at 120k PBKDF2 rounds
# so seeding a fresh database does not pay the hashing cost on every startup.
SEED_STAFF = [
    ("Demo Housekeeping", "housekeeping@example.com", "housekeeping",
     "pbkdf2_sha256$120000$4d6ae3a8a1e3d153563e361def2761df$1ed73f203fb6ee5139a6daabb303a47803d59ca41b4b685ad99675b6fdf0b610"),
    ("Front Desk Demo", "reception@example.com", "receptionist",
     "pbkdf2_sha256$120000$c69506b18be147cff0d9f93a858f17ad$d58ee8832f9ad854524b8f3a098f8cc6329c9eba8819d92bd804571db6297e6a"),
    ("System Admin", "admin@example.com", "admin",
     "pbkdf2_sha256$120000$bb95dde4c8c4b0801ea5d3dfdb17f195$50fb58605573c07cc2d4b37f63cc510dfc4bb8fdefd6adc3a40886cc8ab45818"),
]


# Demo guest account shown on the guest login page (same precomputed-hash approach as staff).
SEED_GUEST_ACCOUNTS = [
    ("Demo Guest", "guest@example.com", "+923001234567",
     "pbkdf2_sha256$120000$7f84488d6e095a5610714327330d91eb$33d3b2bd561ed5a2c2065b2f072126343426c9087547bcff557ccd0b68678530"),
]


def connect() -> sqlite3.Connection:
    """Open a new connection (one per request; see controllers/deps.py)."""
    default_path = "/tmp/hotel.db" if os.environ.get("VERCEL") else "hotel.db"
    path = os.environ.get("HOTEL_DB_PATH") or default_path
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db() -> None:
    """Create tables and seed the room inventory on first run."""
    from app.models.catalog import ROOM_RATES  # local import avoids cycles

    conn = connect()
    try:
        with conn:
            conn.executescript(SCHEMA)
            room_columns = {row["name"] for row in conn.execute("PRAGMA table_info(rooms)")}
            if "status" not in room_columns:
                conn.execute(
                    "ALTER TABLE rooms ADD COLUMN status TEXT NOT NULL DEFAULT 'AVAILABLE'"
                )
            if "amenities" not in room_columns:
                conn.execute(
                    "ALTER TABLE rooms ADD COLUMN amenities TEXT NOT NULL DEFAULT '[]'"
                )
            if "assigned_staff_id" not in room_columns:
                conn.execute(
                    "ALTER TABLE rooms ADD COLUMN assigned_staff_id INTEGER"
                )
            booking_columns = {
                row["name"] for row in conn.execute("PRAGMA table_info(bookings)")
            }
            for column, definition in {
                "surcharge_amount": "REAL NOT NULL DEFAULT 0",
                "tax_amount": "REAL NOT NULL DEFAULT 0",
                "pricing_rule": "TEXT NOT NULL DEFAULT 'standard'",
            }.items():
                if column not in booking_columns:
                    conn.execute(f"ALTER TABLE bookings ADD COLUMN {column} {definition}")
            staff_columns = {row["name"] for row in conn.execute("PRAGMA table_info(staff)")}
            if "password_hash" not in staff_columns:
                conn.execute("ALTER TABLE staff ADD COLUMN password_hash TEXT")
            if conn.execute("SELECT COUNT(*) FROM rooms").fetchone()[0] == 0:
                conn.executemany(
                    "INSERT INTO rooms (number, room_type, price_per_night, amenities) VALUES (?, ?, ?, ?)",
                    [
                        (n, t, ROOM_RATES[t], '["Wi-Fi","Air conditioning"]')
                        for n, t in SEED_ROOMS
                    ],
                )
            for name, email, role, password_hash in SEED_STAFF:
                existing = conn.execute(
                    "SELECT id, password_hash FROM staff WHERE email=?", (email,)
                ).fetchone()
                if existing is None:
                    conn.execute(
                        "INSERT INTO staff (name, email, role, active, password_hash) "
                        "VALUES (?, ?, ?, 1, ?)",
                        (name, email, role, password_hash),
                    )
                elif existing["password_hash"] is None:
                    conn.execute(
                        "UPDATE staff SET password_hash=? WHERE id=?",
                        (password_hash, existing["id"]),
                    )
            for name, email, phone, password_hash in SEED_GUEST_ACCOUNTS:
                if conn.execute(
                    "SELECT 1 FROM guest_accounts WHERE email=?", (email,)
                ).fetchone() is None:
                    conn.execute(
                        "INSERT INTO guest_accounts (name, email, phone, password_hash, created_at) "
                        "VALUES (?, ?, ?, ?, '2026-01-01T00:00:00+00:00')",
                        (name, email, phone, password_hash),
                    )
            if conn.execute("SELECT COUNT(*) FROM pricing_rules").fetchone()[0] == 0:
                conn.executemany(
                    "INSERT INTO pricing_rules (rule, surcharge_rate, tax_rate) "
                    "VALUES (?, ?, ?)",
                    [
                        ("standard", 0.0, 0.10),
                        ("weekend", 0.15, 0.10),
                        ("peak_occupancy", 0.25, 0.10),
                    ],
                )
    finally:
        conn.close()
