"""SQLite storage for USCBC Member Watch."""
import json
import os
import re
import sqlite3
import time
from datetime import date

# Dates ("today", "added", archive cutoffs) all follow one time zone so the morning update never double-runs.
os.environ["TZ"] = os.environ.get("SWEEP_TZ", "America/New_York")
try:
    time.tzset()
except AttributeError:
    pass

DB_PATH = os.environ.get("DB_PATH", os.path.join(os.path.dirname(__file__), "data", "watch.db"))

CATEGORIES = ["big_moves", "news", "china", "challenges", "budget", "people"]
STATUSES = ["Active", "Renewal due", "At risk", "Pending cancellation", "On hold", "Cancelled"]
RISK_LEVELS = ["High", "Elevated", "Watch", "Stable", "Not assessed"]
IMPACTS = ["Retention risk", "Opportunity", "FYI"]

SCHEMA = """
CREATE TABLE IF NOT EXISTS members (
  id TEXT PRIMARY KEY,
  company TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'Active',
  owner TEXT NOT NULL DEFAULT '',
  renewal_date TEXT NOT NULL DEFAULT '',
  board_rep TEXT NOT NULL DEFAULT '',
  sector TEXT NOT NULL DEFAULT '',
  notes TEXT NOT NULL DEFAULT '',
  status_changed TEXT NOT NULL DEFAULT '',
  status_history TEXT NOT NULL DEFAULT '[]',
  updated_at TEXT NOT NULL DEFAULT '',
  updated_by TEXT NOT NULL DEFAULT '',
  headline TEXT NOT NULL DEFAULT '',
  activity_summary TEXT NOT NULL DEFAULT '',
  risk_level TEXT NOT NULL DEFAULT 'Not assessed',
  risk_score INTEGER NOT NULL DEFAULT 0,
  risk_summary TEXT NOT NULL DEFAULT '',
  next_step TEXT NOT NULL DEFAULT '',
  last_checked TEXT NOT NULL DEFAULT '',
  last_signal TEXT NOT NULL DEFAULT '',
  risk_history TEXT NOT NULL DEFAULT '[]'
);
CREATE TABLE IF NOT EXISTS items (
  id TEXT PRIMARY KEY,
  member_id TEXT NOT NULL REFERENCES members(id) ON DELETE CASCADE,
  category TEXT NOT NULL,
  added TEXT NOT NULL,
  date TEXT NOT NULL DEFAULT '',
  title TEXT NOT NULL,
  summary TEXT NOT NULL DEFAULT '',
  why TEXT NOT NULL DEFAULT '',
  impact TEXT NOT NULL DEFAULT 'FYI',
  source TEXT NOT NULL DEFAULT '',
  url TEXT NOT NULL DEFAULT '',
  archived_on TEXT,
  verified TEXT NOT NULL DEFAULT '',
  verified_at TEXT NOT NULL DEFAULT '',
  verify_note TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS items_member ON items(member_id, archived_on);
CREATE INDEX IF NOT EXISTS items_date ON items(date);
CREATE TABLE IF NOT EXISTS user_seen (
  user_id TEXT NOT NULL,
  member_id TEXT NOT NULL,
  seen_date TEXT NOT NULL,
  PRIMARY KEY (user_id, member_id)
);
CREATE TABLE IF NOT EXISTS sweep_runs (
  run_date TEXT PRIMARY KEY,
  trigger TEXT NOT NULL DEFAULT 'schedule',
  started_at TEXT NOT NULL,
  finished_at TEXT,
  status TEXT NOT NULL DEFAULT 'running',
  members_checked INTEGER NOT NULL DEFAULT 0,
  items_added INTEGER NOT NULL DEFAULT 0,
  items_archived INTEGER NOT NULL DEFAULT 0,
  rejected INTEGER NOT NULL DEFAULT 0,
  broken_links INTEGER NOT NULL DEFAULT 0,
  searches INTEGER NOT NULL DEFAULT 0,
  input_tokens INTEGER NOT NULL DEFAULT 0,
  output_tokens INTEGER NOT NULL DEFAULT 0,
  errors TEXT NOT NULL DEFAULT ''
);
"""


def conn():
    os.makedirs(os.path.dirname(DB_PATH) or ".", exist_ok=True)
    c = sqlite3.connect(DB_PATH, timeout=30)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA journal_mode=WAL")
    c.execute("PRAGMA foreign_keys=ON")
    return c


def slug(name):
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:80] or "member"


def today():
    return date.today().isoformat()


def init(seed_path=None):
    c = conn()
    c.executescript(SCHEMA)
    c.commit()
    n = c.execute("SELECT COUNT(*) FROM members").fetchone()[0]
    if n == 0:
        seed_path = seed_path or os.path.join(os.path.dirname(__file__), "seed.json")
        if os.path.exists(seed_path):
            load_seed(c, seed_path)
    c.close()


def load_seed(c, path):
    data = json.load(open(path, encoding="utf-8"))
    for m in data["members"]:
        c.execute(
            """INSERT OR IGNORE INTO members
               (id, company, status, owner, renewal_date, board_rep, sector, notes,
                headline, activity_summary, risk_level, risk_score, risk_summary, next_step,
                last_checked, last_signal, risk_history)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                m["id"], m["company"], m.get("status", "Active"), m.get("owner", ""),
                m.get("renewal_date", ""), m.get("board_rep", ""), m.get("sector", ""),
                m.get("notes", ""), m.get("headline", ""), m.get("activity_summary", ""),
                m.get("risk_level", "Not assessed"), int(m.get("risk_score", 0) or 0),
                m.get("risk_summary", ""), m.get("next_step", ""), m.get("last_checked", ""),
                m.get("last_signal", ""), json.dumps(m.get("risk_history", [])),
            ),
        )
        for cat in CATEGORIES:
            for it in (m.get("intel") or {}).get(cat, []) or []:
                c.execute(
                    """INSERT OR IGNORE INTO items
                       (id, member_id, category, added, date, title, summary, why, impact, source, url,
                        verified, verified_at, verify_note)
                       VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (
                        it.get("id") or f'{m["id"]}-{cat}-{it.get("date","")}',
                        m["id"], cat, it.get("added") or it.get("date") or today(),
                        it.get("date", ""), it.get("title", ""), it.get("summary", ""),
                        it.get("why", ""), it.get("impact", "FYI"), it.get("source", ""),
                        it.get("url", ""), it.get("verified", ""), it.get("verified_at", ""),
                        it.get("verify_note", ""),
                    ),
                )
    c.commit()
