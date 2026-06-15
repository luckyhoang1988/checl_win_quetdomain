"""SQLite lưu lịch sử health check, lịch sử dọn rác và settings.

File DB: %LOCALAPPDATA%\\PFVN_CheckWin\\checkwin.db (mỗi máy 1 file, không cần server).
"""
import json
import os
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any

_SCHEMA = """
CREATE TABLE IF NOT EXISTS health_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    status TEXT NOT NULL,          -- good | warning | critical
    payload_json TEXT NOT NULL     -- toàn bộ kết quả quét
);
CREATE TABLE IF NOT EXISTS clean_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    freed_bytes INTEGER NOT NULL,
    skipped_files INTEGER NOT NULL,
    detail_json TEXT NOT NULL      -- từng mục: tên, bytes, số file
);
CREATE TABLE IF NOT EXISTS license_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    verdict TEXT NOT NULL,         -- genuine | pirated | suspect | unactivated
    payload_json TEXT NOT NULL     -- kết quả kiểm tra (không chứa key đầy đủ)
);
CREATE TABLE IF NOT EXISTS office_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    verdict TEXT NOT NULL,         -- genuine | pirated | suspect | unactivated | not_installed
    payload_json TEXT NOT NULL     -- kết quả kiểm tra Office (không chứa key đầy đủ)
);
CREATE TABLE IF NOT EXISTS diag_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    status TEXT NOT NULL,          -- good | warning | critical | info
    payload_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS security_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    status TEXT NOT NULL,
    payload_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS startup_actions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    action TEXT NOT NULL,          -- disable | enable
    location TEXT NOT NULL,        -- vd "HKCU\\...\\Run" | "StartupFolder(user)"
    name TEXT NOT NULL,
    detail_json TEXT NOT NULL      -- command line… phục vụ audit
);
CREATE TABLE IF NOT EXISTS domain_scan_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    domain TEXT NOT NULL,
    summary_json TEXT NOT NULL,    -- đếm theo verdict Windows + Office + offline/lỗi WinRM
    payload_json TEXT NOT NULL     -- {"computers": [...]} — KHÔNG BAO GIỜ chứa user/password
);
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


def data_dir() -> Path:
    d = Path(os.environ.get("LOCALAPPDATA", ".")) / "PFVN_CheckWin"
    d.mkdir(parents=True, exist_ok=True)
    return d


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(data_dir() / "checkwin.db")
    conn.executescript(_SCHEMA)
    return conn


def save_health(status: str, payload: dict) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT INTO health_history (ts, status, payload_json) VALUES (?, ?, ?)",
            (datetime.now().isoformat(timespec="seconds"), status, json.dumps(payload)),
        )


def last_health() -> dict | None:
    with connect() as conn:
        row = conn.execute(
            "SELECT ts, status, payload_json FROM health_history ORDER BY id DESC LIMIT 1"
        ).fetchone()
    if not row:
        return None
    return {"ts": row[0], "status": row[1], "payload": json.loads(row[2])}


def save_license(verdict: str, payload: dict) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT INTO license_history (ts, verdict, payload_json) VALUES (?, ?, ?)",
            (datetime.now().isoformat(timespec="seconds"), verdict, json.dumps(payload)),
        )


def last_license() -> dict | None:
    with connect() as conn:
        row = conn.execute(
            "SELECT ts, verdict, payload_json FROM license_history ORDER BY id DESC LIMIT 1"
        ).fetchone()
    if not row:
        return None
    return {"ts": row[0], "verdict": row[1], "payload": json.loads(row[2])}


def save_office(verdict: str, payload: dict) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT INTO office_history (ts, verdict, payload_json) VALUES (?, ?, ?)",
            (datetime.now().isoformat(timespec="seconds"), verdict, json.dumps(payload)),
        )


def last_office() -> dict | None:
    with connect() as conn:
        row = conn.execute(
            "SELECT ts, verdict, payload_json FROM office_history ORDER BY id DESC LIMIT 1"
        ).fetchone()
    if not row:
        return None
    return {"ts": row[0], "verdict": row[1], "payload": json.loads(row[2])}


def save_domain_scan(domain: str, summary: dict, payload: dict) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT INTO domain_scan_history (ts, domain, summary_json, payload_json)"
            " VALUES (?, ?, ?, ?)",
            (datetime.now().isoformat(timespec="seconds"), domain,
             json.dumps(summary), json.dumps(payload)),
        )


def last_domain_scan() -> dict | None:
    with connect() as conn:
        row = conn.execute(
            "SELECT ts, domain, summary_json, payload_json FROM domain_scan_history"
            " ORDER BY id DESC LIMIT 1"
        ).fetchone()
    if not row:
        return None
    return {"ts": row[0], "domain": row[1],
            "summary": json.loads(row[2]), "payload": json.loads(row[3])}


def save_clean(freed_bytes: int, skipped_files: int, detail: dict) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT INTO clean_history (ts, freed_bytes, skipped_files, detail_json)"
            " VALUES (?, ?, ?, ?)",
            (
                datetime.now().isoformat(timespec="seconds"),
                freed_bytes,
                skipped_files,
                json.dumps(detail),
            ),
        )


def _save_history(table: str, status: str, payload: dict) -> None:
    with connect() as conn:
        conn.execute(
            f"INSERT INTO {table} (ts, status, payload_json) VALUES (?, ?, ?)",
            (datetime.now().isoformat(timespec="seconds"), status, json.dumps(payload)),
        )


def _last_history(table: str) -> dict | None:
    with connect() as conn:
        row = conn.execute(
            f"SELECT ts, status, payload_json FROM {table} ORDER BY id DESC LIMIT 1"
        ).fetchone()
    if not row:
        return None
    return {"ts": row[0], "status": row[1], "payload": json.loads(row[2])}


def save_diag(status: str, payload: dict) -> None:
    _save_history("diag_history", status, payload)


def last_diag() -> dict | None:
    return _last_history("diag_history")


def save_security(status: str, payload: dict) -> None:
    _save_history("security_history", status, payload)


def last_security() -> dict | None:
    return _last_history("security_history")


def log_startup_action(action: str, location: str, name: str, detail: dict) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT INTO startup_actions (ts, action, location, name, detail_json)"
            " VALUES (?, ?, ?, ?, ?)",
            (datetime.now().isoformat(timespec="seconds"), action, location, name,
             json.dumps(detail)),
        )


def get_setting(key: str, default: Any = None) -> Any:
    with connect() as conn:
        row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return json.loads(row[0]) if row else default


def set_setting(key: str, value: Any) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?)"
            " ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, json.dumps(value)),
        )
