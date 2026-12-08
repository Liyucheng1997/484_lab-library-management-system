"""数据库：连接、建表、首次运行的基础数据。"""
import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY,
    username      TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    name          TEXT NOT NULL,
    role          TEXT NOT NULL CHECK (role IN ('admin', 'librarian')),
    active        INTEGER NOT NULL DEFAULT 1,
    created_at    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS categories (
    id   INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS books (
    id           INTEGER PRIMARY KEY,
    isbn         TEXT NOT NULL DEFAULT '',
    title        TEXT NOT NULL,
    author       TEXT NOT NULL DEFAULT '',
    publisher    TEXT NOT NULL DEFAULT '',
    publish_year INTEGER,
    category_id  INTEGER REFERENCES categories(id) ON DELETE SET NULL,
    call_number  TEXT NOT NULL DEFAULT '',
    price_cents  INTEGER NOT NULL DEFAULT 0,
    summary      TEXT NOT NULL DEFAULT '',
    created_at   TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_books_isbn ON books(isbn);
CREATE INDEX IF NOT EXISTS idx_books_category ON books(category_id);

-- 复本：每一册实体书一条，凭条码号流通
CREATE TABLE IF NOT EXISTS copies (
    id         INTEGER PRIMARY KEY,
    book_id    INTEGER NOT NULL REFERENCES books(id) ON DELETE CASCADE,
    barcode    TEXT NOT NULL UNIQUE,
    location   TEXT NOT NULL DEFAULT '',
    status     TEXT NOT NULL DEFAULT 'available'
               CHECK (status IN ('available', 'loaned', 'reserved', 'lost', 'damaged', 'withdrawn')),
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_copies_book ON copies(book_id);

CREATE TABLE IF NOT EXISTS reader_types (
    id           INTEGER PRIMARY KEY,
    name         TEXT NOT NULL UNIQUE,
    max_books    INTEGER NOT NULL,
    loan_days    INTEGER NOT NULL,
    max_renewals INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS readers (
    id            INTEGER PRIMARY KEY,
    card_no       TEXT NOT NULL UNIQUE,
    name          TEXT NOT NULL,
    gender        TEXT NOT NULL DEFAULT '',
    phone         TEXT NOT NULL DEFAULT '',
    email         TEXT NOT NULL DEFAULT '',
    type_id       INTEGER NOT NULL REFERENCES reader_types(id),
    status        TEXT NOT NULL DEFAULT 'active'
                  CHECK (status IN ('active', 'suspended', 'lost', 'closed')),
    registered_at TEXT NOT NULL,
    expire_date   TEXT NOT NULL,
    note          TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS loans (
    id          INTEGER PRIMARY KEY,
    copy_id     INTEGER NOT NULL REFERENCES copies(id),
    reader_id   INTEGER NOT NULL REFERENCES readers(id),
    borrowed_at TEXT NOT NULL,
    due_date    TEXT NOT NULL,
    returned_at TEXT,
    renew_count INTEGER NOT NULL DEFAULT 0,
    status      TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'returned', 'lost')),
    operator    TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_loans_reader ON loans(reader_id);
CREATE INDEX IF NOT EXISTS idx_loans_status ON loans(status, due_date);
-- 数据库层面保证一册书同一时间只能有一条在借记录
CREATE UNIQUE INDEX IF NOT EXISTS idx_loans_one_active ON loans(copy_id) WHERE status = 'active';

CREATE TABLE IF NOT EXISTS reservations (
    id         INTEGER PRIMARY KEY,
    book_id    INTEGER NOT NULL REFERENCES books(id) ON DELETE CASCADE,
    reader_id  INTEGER NOT NULL REFERENCES readers(id),
    copy_id    INTEGER REFERENCES copies(id) ON DELETE SET NULL,
    status     TEXT NOT NULL DEFAULT 'waiting'
               CHECK (status IN ('waiting', 'ready', 'fulfilled', 'cancelled', 'expired')),
    created_at TEXT NOT NULL,
    ready_at   TEXT,
    expires_at TEXT,
    closed_at  TEXT
);
CREATE INDEX IF NOT EXISTS idx_reservations_book ON reservations(book_id, status);

CREATE TABLE IF NOT EXISTS fines (
    id           INTEGER PRIMARY KEY,
    reader_id    INTEGER NOT NULL REFERENCES readers(id),
    loan_id      INTEGER REFERENCES loans(id),
    type         TEXT NOT NULL CHECK (type IN ('overdue', 'lost', 'damaged')),
    amount_cents INTEGER NOT NULL,
    status       TEXT NOT NULL DEFAULT 'unpaid' CHECK (status IN ('unpaid', 'paid', 'waived')),
    note         TEXT NOT NULL DEFAULT '',
    created_at   TEXT NOT NULL,
    settled_at   TEXT,
    operator     TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_fines_reader ON fines(reader_id, status);

CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS logs (
    id         INTEGER PRIMARY KEY,
    created_at TEXT NOT NULL,
    operator   TEXT NOT NULL,
    action     TEXT NOT NULL,
    detail     TEXT NOT NULL DEFAULT ''
);
"""

# 金额一律用「分」存整数，避免浮点误差
DEFAULT_SETTINGS = {
    "library_name": "图书馆",
    "fine_per_day_cents": "20",   # 逾期每天每册罚款
    "fine_cap_cents": "5000",     # 单册逾期罚款上限，0 = 不封顶
    "hold_days": "3",             # 预约到书后保留天数
    "max_unpaid_cents": "0",      # 未缴罚款超过该金额时禁止借书、续借
}

# 中国图书馆分类法 22 个基本大类
DEFAULT_CATEGORIES = [
    ("A", "马克思主义、列宁主义、毛泽东思想、邓小平理论"),
    ("B", "哲学、宗教"),
    ("C", "社会科学总论"),
    ("D", "政治、法律"),
    ("E", "军事"),
    ("F", "经济"),
    ("G", "文化、科学、教育、体育"),
    ("H", "语言、文字"),
    ("I", "文学"),
    ("J", "艺术"),
    ("K", "历史、地理"),
    ("N", "自然科学总论"),
    ("O", "数理科学和化学"),
    ("P", "天文学、地球科学"),
    ("Q", "生物科学"),
    ("R", "医药、卫生"),
    ("S", "农业科学"),
    ("T", "工业技术"),
    ("U", "交通运输"),
    ("V", "航空、航天"),
    ("X", "环境科学、安全科学"),
    ("Z", "综合性图书"),
]

DEFAULT_READER_TYPES = [
    # 名称, 最多可借册数, 借期（天）, 可续借次数
    ("学生", 5, 30, 1),
    ("教师", 10, 60, 2),
    ("普通读者", 3, 30, 1),
]


def connect(path):
    """打开一个连接。autocommit 模式，事务由调用方显式 BEGIN / COMMIT。"""
    conn = sqlite3.connect(str(path), isolation_level=None, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(path):
    """建表并写入基础数据（已存在则跳过）。"""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = connect(path)
    try:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.executescript(SCHEMA)
        conn.execute("BEGIN IMMEDIATE")
        for key, value in DEFAULT_SETTINGS.items():
            conn.execute("INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)", (key, value))
        if conn.execute("SELECT COUNT(*) FROM categories").fetchone()[0] == 0:
            conn.executemany("INSERT INTO categories (code, name) VALUES (?, ?)", DEFAULT_CATEGORIES)
        if conn.execute("SELECT COUNT(*) FROM reader_types").fetchone()[0] == 0:
            conn.executemany(
                "INSERT INTO reader_types (name, max_books, loan_days, max_renewals) VALUES (?, ?, ?, ?)",
                DEFAULT_READER_TYPES,
            )
        conn.execute("COMMIT")
    finally:
        conn.close()
