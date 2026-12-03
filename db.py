"""SQLite. Telegram-имена не храним: только tg_id для уведомлений."""
import sqlite3

SCHEMA = """
CREATE TABLE IF NOT EXISTS rooms (
  id INTEGER PRIMARY KEY,
  stake INTEGER NOT NULL,
  status TEXT NOT NULL DEFAULT 'open',      -- open | drawing | done | refunded
  first_bet_ts REAL,
  full_height INTEGER,
  block_id TEXT,
  winner_bet INTEGER
);
CREATE TABLE IF NOT EXISTS codes (           -- код для сообщения к переводу
  code TEXT PRIMARY KEY,
  tg_id INTEGER NOT NULL,
  stake INTEGER NOT NULL,
  created REAL NOT NULL,
  used INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS bets (
  id INTEGER PRIMARY KEY,
  room_id INTEGER NOT NULL,
  tg_id INTEGER NOT NULL,
  sender TEXT NOT NULL,
  tx TEXT NOT NULL UNIQUE,
  height INTEGER NOT NULL,
  ts REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS seen (tx TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS payouts (         -- выплаты и возвраты
  id INTEGER PRIMARY KEY,
  key TEXT NOT NULL UNIQUE,                 -- защита от двойной выплаты
  kind TEXT NOT NULL,                       -- win | refund
  recipient TEXT NOT NULL,
  amount_nqt INTEGER NOT NULL,
  tg_id INTEGER,
  room_id INTEGER,
  status TEXT NOT NULL DEFAULT 'new',       -- new | sending | sent | dry | stuck
  out_tx TEXT,
  reason TEXT,
  ts REAL
);
CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS subs (tg_id INTEGER, stake INTEGER, ts REAL, PRIMARY KEY (tg_id, stake));  -- 🔔 3 из 4
CREATE TABLE IF NOT EXISTS users (            -- с 01.12: кто нажимал /start (только ID, для рассылок)
  tg_id INTEGER PRIMARY KEY,
  first_ts REAL,
  ref TEXT                                  -- метка ссылки ?start=...
);
"""


MIGRATIONS = [
    # 30.11: код игрока — сотые в сумме перевода (кошелёк шифрует комментарий)
    "ALTER TABLE codes ADD COLUMN amount_nqt INTEGER",
    "ALTER TABLE bets ADD COLUMN amount_nqt INTEGER",
    # 03.12: напоминание через 30 минут после выдачи суммы
    "ALTER TABLE codes ADD COLUMN reminded INTEGER DEFAULT 0",
    # 03.12: язык игрока ru/en
    "ALTER TABLE users ADD COLUMN lang TEXT",
    # 03.12, волна 2: напоминание за 2 ч до таймаута
    "ALTER TABLE rooms ADD COLUMN warned INTEGER DEFAULT 0",
]


def connect(path: str) -> sqlite3.Connection:
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    for sql in MIGRATIONS:
        try:
            con.execute(sql)
        except sqlite3.OperationalError:
            pass  # колонка уже есть
    con.commit()
    return con


def kv_get(con, k, default=None):
    r = con.execute("SELECT v FROM kv WHERE k=?", (k,)).fetchone()
    return r["v"] if r else default


def kv_set(con, k, v):
    con.execute("INSERT INTO kv(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (k, str(v)))
    con.commit()
