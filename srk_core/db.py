import os
import sqlite3
from pathlib import Path
from contextlib import contextmanager
from dotenv import load_dotenv

load_dotenv()
DB_PATH = os.getenv("DATABASE_PATH", "./data/srk.db")

SCHEMA = """
PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS retailers (
  retailer_id TEXT PRIMARY KEY,
  retailer_name TEXT NOT NULL,
  normalized_name TEXT NOT NULL,
  contact_person TEXT,
  mobile_number TEXT,
  address TEXT,
  village_town TEXT,
  district TEXT,
  active INTEGER NOT NULL DEFAULT 1
);
CREATE INDEX IF NOT EXISTS idx_retailer_name ON retailers(normalized_name);

CREATE TABLE IF NOT EXISTS products (
  product_id TEXT PRIMARY KEY,
  product_name TEXT NOT NULL,
  active_ingredient TEXT,
  strength TEXT,
  dosage_form TEXT,
  pack_size TEXT,
  manufacturer TEXT,
  stock_unit TEXT NOT NULL DEFAULT 'units',
  mrp REAL,
  wholesale_price REAL,
  active INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS product_aliases (
  alias_id INTEGER PRIMARY KEY AUTOINCREMENT,
  product_id TEXT NOT NULL REFERENCES products(product_id),
  alias TEXT NOT NULL,
  normalized_alias TEXT NOT NULL,
  language TEXT DEFAULT 'und'
);
CREATE INDEX IF NOT EXISTS idx_alias_name ON product_aliases(normalized_alias);

CREATE TABLE IF NOT EXISTS batches (
  batch_id INTEGER PRIMARY KEY AUTOINCREMENT,
  product_id TEXT NOT NULL REFERENCES products(product_id),
  batch_no TEXT NOT NULL,
  expiry_date TEXT,
  available_qty REAL NOT NULL DEFAULT 0 CHECK(available_qty >= 0),
  blocked_qty REAL NOT NULL DEFAULT 0 CHECK(blocked_qty >= 0),
  UNIQUE(product_id, batch_no)
);
CREATE INDEX IF NOT EXISTS idx_batches_product ON batches(product_id, expiry_date);

CREATE TABLE IF NOT EXISTS orders (
  order_id TEXT PRIMARY KEY,
  retailer_id TEXT NOT NULL REFERENCES retailers(retailer_id),
  created_at TEXT NOT NULL,
  status TEXT NOT NULL,
  idempotency_key TEXT NOT NULL UNIQUE,
  channel TEXT NOT NULL DEFAULT 'WEB_CHAT'
);
CREATE TABLE IF NOT EXISTS order_items (
  order_item_id INTEGER PRIMARY KEY AUTOINCREMENT,
  order_id TEXT NOT NULL REFERENCES orders(order_id),
  product_id TEXT NOT NULL REFERENCES products(product_id),
  requested_qty REAL NOT NULL,
  placed_qty REAL NOT NULL,
  stock_unit TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS order_item_batches (
  order_item_id INTEGER NOT NULL REFERENCES order_items(order_item_id),
  batch_id INTEGER NOT NULL REFERENCES batches(batch_id),
  deducted_qty REAL NOT NULL,
  PRIMARY KEY(order_item_id, batch_id)
);
CREATE TABLE IF NOT EXISTS stock_movements (
  movement_id INTEGER PRIMARY KEY AUTOINCREMENT,
  batch_id INTEGER NOT NULL REFERENCES batches(batch_id),
  order_id TEXT REFERENCES orders(order_id),
  quantity_delta REAL NOT NULL,
  before_qty REAL NOT NULL,
  after_qty REAL NOT NULL,
  reason TEXT NOT NULL,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS chat_sessions (
  session_id TEXT PRIMARY KEY,
  retailer_id TEXT REFERENCES retailers(retailer_id),
  state_json TEXT NOT NULL DEFAULT '{}',
  updated_at TEXT NOT NULL
);
"""

def connect():
    Path(DB_PATH).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=15, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA busy_timeout = 15000")
    return conn

def init_db():
    with connect() as conn:
        conn.executescript(SCHEMA)

@contextmanager
def transaction(immediate=True):
    conn = connect()
    try:
        conn.execute("BEGIN IMMEDIATE" if immediate else "BEGIN")
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
