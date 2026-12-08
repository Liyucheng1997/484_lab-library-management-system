import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from library import core, create_app  # noqa: E402
from library.db import connect  # noqa: E402

# 仅用于测试和本机开发库的账号，不是任何真实系统的密码
TEST_ADMIN = {"username": "admin", "name": "测试管理员", "password": "test-admin-2468"}
TEST_LIBRARIAN = {"username": "desk", "name": "测试馆员", "password": "test-desk-1357", "role": "librarian"}
HEADERS = {"X-Requested-With": "fetch"}


class Clock:
    """可以拨动的时钟，用来模拟「过了 N 天」。"""

    def __init__(self):
        self.value = datetime(2026, 3, 2, 10, 0, 0)

    def __call__(self):
        return self.value

    def forward(self, days):
        self.value += timedelta(days=days)


@pytest.fixture
def clock(monkeypatch):
    c = Clock()
    monkeypatch.setattr(core, "now", c)
    return c


@pytest.fixture
def app(tmp_path, clock):
    return create_app(tmp_path / "test.db", testing=True)


@pytest.fixture
def conn(app):
    c = connect(app.config["DB_PATH"])
    yield c
    c.close()


class Api:
    """带上必需请求头的测试客户端。"""

    def __init__(self, client):
        self.client = client

    def get(self, url, **kw):
        return self.client.get("/api" + url, **kw)

    def post(self, url, json=None):
        return self.client.post("/api" + url, json=json or {}, headers=HEADERS)

    def put(self, url, json=None):
        return self.client.put("/api" + url, json=json or {}, headers=HEADERS)

    def delete(self, url):
        return self.client.delete("/api" + url, headers=HEADERS)


@pytest.fixture
def api(app):
    """已用管理员身份登录的客户端。"""
    a = Api(app.test_client())
    assert a.post("/auth/setup", TEST_ADMIN).status_code == 200
    return a


@pytest.fixture
def lib(conn):
    """一个小图书馆：两本书、三位读者，直接操作业务层。"""

    class Lib:
        pass

    lib = Lib()
    lib.conn = conn
    student = conn.execute("SELECT id FROM reader_types WHERE name = '学生'").fetchone()["id"]  # 5 册 / 30 天 / 续 1 次

    def add_book(title, price_cents, copies):
        book_id = conn.execute(
            "INSERT INTO books (title, price_cents, created_at) VALUES (?, ?, ?)", (title, price_cents, core.ts())
        ).lastrowid
        return book_id, core.add_copies(conn, book_id, copies)

    def add_reader(name):
        card_no = core.next_card_no(conn)
        conn.execute(
            "INSERT INTO readers (card_no, name, type_id, registered_at, expire_date) VALUES (?, ?, ?, ?, ?)",
            (card_no, name, student, core.today().isoformat(), "2030-12-31"),
        )
        return card_no

    lib.add_book = add_book
    lib.add_reader = add_reader
    lib.book, lib.barcodes = add_book("测试之书", 4500, 2)
    lib.solo, (lib.solo_barcode,) = add_book("孤本", 8800, 1)
    lib.amy, lib.bob, lib.cat = add_reader("甲"), add_reader("乙"), add_reader("丙")
    lib.copy_status = lambda barcode: conn.execute(
        "SELECT status FROM copies WHERE barcode = ?", (barcode,)
    ).fetchone()["status"]
    return lib
