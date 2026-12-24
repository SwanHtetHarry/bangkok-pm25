"""SQLite storage. Published forecasts are insert-only, so the record cannot be rewritten."""
import sqlite3
from pathlib import Path
from .config import DB_PATH, WEATHER_VARS

SCHEMA = f"""
CREATE TABLE IF NOT EXISTS stations(
  station_id TEXT PRIMARY KEY, name TEXT, latitude REAL, longitude REAL);
CREATE TABLE IF NOT EXISTS observations(
  station_id TEXT, ts TEXT, pm25 REAL NOT NULL, PRIMARY KEY(station_id, ts));
CREATE TABLE IF NOT EXISTS weather(
  ts TEXT, lead INTEGER, {', '.join(v + ' REAL' for v in WEATHER_VARS)}, PRIMARY KEY(ts, lead));
CREATE TABLE IF NOT EXISTS forecasts(
  issue_date TEXT, target_date TEXT, lead INTEGER, station_id TEXT, model TEXT,
  pm25 REAL NOT NULL, persistence REAL NOT NULL, created_at TEXT NOT NULL,
  PRIMARY KEY(issue_date, lead, station_id, model));
"""


def connect(path=DB_PATH):
    Path(path).parent.mkdir(parents=True, exist_ok=True)   # absent in a fresh clone
    con = sqlite3.connect(path)
    con.executescript(SCHEMA)
    return con


def upsert(con, table, columns, rows):
    marks = ",".join("?" * len(columns))
    con.executemany(f"INSERT OR REPLACE INTO {table}({','.join(columns)}) VALUES({marks})", rows)
    con.commit()


def publish(con, rows):
    """Save forecasts; a forecast that already exists is kept unchanged. Returns rows added."""
    before = con.total_changes
    con.executemany("INSERT OR IGNORE INTO forecasts VALUES(?,?,?,?,?,?,?,?)", rows)
    con.commit()
    return con.total_changes - before
