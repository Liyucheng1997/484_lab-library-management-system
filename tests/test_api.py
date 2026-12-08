"""接口层的测试：登录与权限、增删改查、导入导出、示例数据。"""
from conftest import HEADERS, TEST_ADMIN, TEST_LIBRARIAN, Api

from library import demo


def make_book(api, **extra):
    data = {"title": "测试之书", "author": "某人", "isbn": "978-7-0000-0001-1", "price_cents": 4500, "copies": 2}
    data.update(extra)
    r = api.post("/books", data)
    assert r.status_code == 200, r.json
    return r.json


def make_reader(api, name="读者甲"):
    type_id = api.get("/reader-types").json["items"][0]["id"]
    r = api.post("/readers", {"name": name, "type_id": type_id, "expire_date": "2030-12-31"})
    assert r.status_code == 200, r.json
    return r.json


# ---------- 登录与权限 ----------

def test_setup_only_works_once(app, api):
    assert api.post("/auth/setup", {**TEST_ADMIN, "username": "second"}).status_code == 403
    assert api.get("/auth/status").json["user"]["role"] == "admin"


def test_setup_rejects_short_password(app):
    a = Api(app.test_client())
    r = a.post("/auth/setup", {**TEST_ADMIN, "password": "short"})
    assert r.status_code == 400
    assert a.get("/auth/status").json["initialized"] is False


def test_login_required(app, api):
    anon = Api(app.test_client())
    assert anon.get("/books").status_code == 401
    assert anon.get("/export/readers.csv").status_code == 401
    assert anon.post("/loans/borrow", {"card_no": "x", "barcode": "y"}).status_code == 401


def test_login_logout(app, api):
    a = Api(app.test_client())
    assert a.post("/auth/login", {"username": "admin", "password": "wrong-password"}).status_code == 401
    assert a.post("/auth/login", {"username": "admin", "password": TEST_ADMIN["password"]}).status_code == 200
    assert a.get("/books").status_code == 200
    a.post("/auth/logout")
    assert a.get("/books").status_code == 401


def test_login_locks_after_repeated_failures(app, api):
    a = Api(app.test_client())
    for _ in range(5):
        assert a.post("/auth/login", {"username": "locked-user", "password": "x"}).status_code == 401
    assert a.post("/auth/login", {"username": "locked-user", "password": "x"}).status_code == 429


def test_writes_need_the_custom_header(app, api):
    r = api.client.post("/api/books", json={"title": "x"})  # 没带 X-Requested-With
    assert r.status_code == 403
    assert api.get("/books").json["total"] == 0


def test_librarian_cannot_use_admin_features(app, api):
    assert api.post("/users", TEST_LIBRARIAN).status_code == 200
    desk = Api(app.test_client())
    assert desk.post("/auth/login", TEST_LIBRARIAN).status_code == 200
    assert desk.get("/books").status_code == 200
    assert desk.get("/users").status_code == 403
    assert desk.get("/logs").status_code == 403
    assert desk.put("/settings", {}).status_code == 403
    assert desk.post("/categories", {"code": "ZZ", "name": "x"}).status_code == 403
    assert desk.post("/fines/1/waive").status_code == 403


def test_disabled_account_is_logged_out(app, api):
    uid = api.post("/users", TEST_LIBRARIAN).json["id"]
    desk = Api(app.test_client())
    desk.post("/auth/login", TEST_LIBRARIAN)
    api.put(f"/users/{uid}", {"name": "测试馆员", "role": "librarian", "active": False})
    assert desk.get("/books").status_code == 401
    assert desk.post("/auth/login", TEST_LIBRARIAN).status_code == 403


def test_cannot_remove_last_admin(app, api):
    me = api.get("/auth/status").json["user"]["id"]
    r = api.put(f"/users/{me}", {"name": "x", "role": "librarian"})
    assert r.status_code == 400


def test_change_password(app, api):
    assert api.post("/auth/password", {"old_password": "nope", "new_password": "another-pass-9"}).status_code == 400
    assert api.post(
        "/auth/password", {"old_password": TEST_ADMIN["password"], "new_password": "another-pass-9"}
    ).status_code == 200
    a = Api(app.test_client())
    assert a.post("/auth/login", {"username": "admin", "password": "another-pass-9"}).status_code == 200


# ---------- 图书与复本 ----------

def test_book_crud_and_search(api):
    book = make_book(api)
    assert len(book["barcodes"]) == 2
    make_book(api, title="另一本书", author="别人", isbn="", copies=0)

    assert api.get("/books").json["total"] == 2
    assert api.get("/books?q=测试").json["total"] == 1
    assert api.get("/books?q=别人").json["total"] == 1
    assert api.get(f"/books?q={book['barcodes'][0]}").json["items"][0]["title"] == "测试之书"
    assert api.get("/books?available=1").json["total"] == 1
    assert api.get("/books?q=100%25").json["total"] == 0  # % 按字面匹配，不当通配符

    detail = api.get(f"/books/{book['id']}").json
    assert detail["isbn"] == "9787000000011" and detail["total_copies"] == 2

    assert api.put(f"/books/{book['id']}", {"title": "改名了", "price_cents": 100}).status_code == 200
    assert api.get(f"/books/{book['id']}").json["title"] == "改名了"
    assert api.post("/books", {"title": ""}).status_code == 400
    assert api.post("/books", {"title": "x", "publish_year": "abc"}).status_code == 400


def test_duplicate_barcode_rejected(api):
    book = make_book(api)
    assert api.post(f"/books/{book['id']}/copies", {"barcode": book["barcodes"][0]}).status_code == 409
    assert api.post(f"/books/{book['id']}/copies", {"barcode": "CUSTOM-1"}).json["barcodes"] == ["CUSTOM-1"]


def test_delete_book_with_history_is_refused(api):
    book = make_book(api)
    reader = make_reader(api)
    barcode = book["barcodes"][0]
    assert api.post("/loans/borrow", {"card_no": reader["card_no"], "barcode": barcode}).status_code == 200

    copy = next(c for c in api.get(f"/books/{book['id']}").json["copies"] if c["barcode"] == barcode)
    assert api.put(f"/copies/{copy['id']}", {"status": "withdrawn"}).status_code == 400  # 借出中不能直接改状态
    assert api.delete(f"/copies/{copy['id']}").status_code == 409

    api.post("/loans/return", {"barcode": barcode})
    assert api.delete(f"/books/{book['id']}").status_code == 409
    assert api.delete(f"/copies/{copy['id']}").status_code == 409
    assert api.put(f"/copies/{copy['id']}", {"status": "withdrawn"}).status_code == 200
    assert api.get(f"/books/{book['id']}").json["total_copies"] == 1


def test_delete_unused_book(api):
    book = make_book(api)
    assert api.delete(f"/books/{book['id']}").status_code == 200
    assert api.get("/books").json["total"] == 0


# ---------- 读者 ----------

def test_reader_lifecycle(api):
    reader = make_reader(api)
    assert reader["card_no"].startswith("R")
    book = make_book(api)
    api.post("/loans/borrow", {"card_no": reader["card_no"], "barcode": book["barcodes"][0]})

    full = api.get(f"/readers/lookup?q={reader['card_no']}").json["reader"]
    assert full["active_loans"] == 1 and full["loans"][0]["title"] == "测试之书"

    assert api.delete(f"/readers/{reader['id']}").status_code == 409  # 有书未还
    edit = {"name": "读者甲", "card_no": reader["card_no"], "type_id": full["type_id"], "expire_date": "2030-12-31"}
    assert api.put(f"/readers/{reader['id']}", {**edit, "status": "closed"}).status_code == 409  # 改状态也绕不过去
    assert api.put(f"/readers/{reader['id']}", {**edit, "status": "suspended"}).status_code == 200
    r = api.post("/loans/borrow", {"card_no": reader["card_no"], "barcode": book["barcodes"][1]})
    assert r.status_code == 400 and "停用" in r.json["error"]
    assert api.put(f"/readers/{reader['id']}", {**edit, "status": "active"}).status_code == 200
    api.post("/loans/return", {"barcode": book["barcodes"][0]})
    assert api.delete(f"/readers/{reader['id']}").json["removed"] is False  # 有历史记录：保留档案
    assert api.get(f"/readers/{reader['id']}").json["status"] == "closed"
    r = api.post("/loans/borrow", {"card_no": reader["card_no"], "barcode": book["barcodes"][0]})
    assert r.status_code == 400 and "已注销" in r.json["error"]

    fresh = make_reader(api, "读者乙")
    assert api.delete(f"/readers/{fresh['id']}").json["removed"] is True


def test_reader_lookup_by_name(api):
    make_reader(api, "王小明")
    make_reader(api, "王小红")
    assert len(api.get("/readers/lookup?q=王小").json["candidates"]) == 2
    assert api.get("/readers/lookup?q=小红").json["reader"]["name"] == "王小红"
    assert api.get("/readers/lookup?q=不存在").status_code == 404


# ---------- 流通 ----------

def test_circulation_through_api(api, clock):
    book = make_book(api, copies=1)
    barcode = book["barcodes"][0]
    amy, bob = make_reader(api, "甲"), make_reader(api, "乙")

    loan = api.post("/loans/borrow", {"card_no": amy["card_no"], "barcode": barcode}).json
    r = api.post("/loans/borrow", {"card_no": bob["card_no"], "barcode": barcode})
    assert r.status_code == 400 and "借出" in r.json["error"]

    assert api.post("/reservations", {"card_no": bob["card_no"], "book_id": book["id"]}).json["position"] == 1
    assert api.post(f"/loans/{loan['loan_id']}/renew").status_code == 400

    clock.forward(40)
    overdue = api.get("/loans?status=overdue").json
    assert overdue["total"] == 1 and overdue["items"][0]["overdue_days"] == 10
    assert api.get("/dashboard").json["counts"]["overdue"] == 1

    back = api.post("/loans/return", {"barcode": barcode}).json
    assert back["fine_cents"] == 200 and back["hold"]["card_no"] == bob["card_no"]

    fines = api.get("/fines").json
    assert fines["total"] == 1 and fines["sum_cents"] == 200
    assert api.post(f"/fines/{fines['items'][0]['id']}/pay").status_code == 200
    assert api.get("/fines").json["total"] == 0

    ready = api.get("/reservations?status=ready").json["items"]
    assert ready[0]["barcode"] == barcode

    # 保留期过后没来取，接口会自动让预约失效、图书回到在馆
    clock.forward(5)
    assert api.get("/reservations?status=open").json["total"] == 0
    assert api.get(f"/books/{book['id']}").json["available_copies"] == 1


def test_failed_write_is_rolled_back(api):
    """借书在最后一步失败时，前面的改动不能留下。"""
    book = make_book(api, copies=1)
    reader = make_reader(api)
    r = api.post("/loans/borrow", {"card_no": reader["card_no"], "barcode": "不存在"})
    assert r.status_code == 404
    assert api.get("/loans").json["total"] == 0
    assert api.get(f"/books/{book['id']}").json["available_copies"] == 1


# ---------- 设置、导入导出 ----------

def test_settings_roundtrip(api):
    s = api.get("/settings").json
    s["fine_per_day_cents"] = 50
    s["library_name"] = "城南图书馆"
    assert api.put("/settings", s).status_code == 200
    assert api.get("/settings").json["fine_per_day_cents"] == 50
    assert api.get("/auth/status").json["library_name"] == "城南图书馆"
    assert api.put("/settings", {**s, "hold_days": 0}).status_code == 400


def test_import_and_export_books(api):
    csv_text = (
        "ISBN,书名,作者,出版社,出版年,分类号,索书号,定价,复本数,馆藏位置\n"
        "9787000000998,导入的书,作者甲,某出版社,2020,I,I1/1,39.80,2,一楼\n"
        "9787000000998,导入的书,作者甲,某出版社,2020,I,I1/1,39.80,1,一楼\n"
        ",没有ISBN的书,,,,,,,,\n"
        ",,只有作者,,,,,,,\n"
        ",年份写错,,,二零二零,,,,,\n"
    )
    r = api.post("/import/books", {"text": csv_text}).json
    assert (r["created"], r["copies"], r["error_count"]) == (2, 4, 2)

    books = api.get("/books?q=导入的书").json["items"]
    assert books[0]["price_cents"] == 3980 and books[0]["total_copies"] == 3 and books[0]["category_code"] == "I"

    out = api.get("/export/books.csv")
    assert out.status_code == 200 and out.mimetype == "text/csv"
    body = out.data.decode("utf-8-sig")
    assert body.splitlines()[0].startswith("ISBN,书名") and "导入的书" in body
    assert api.post("/import/books", {"text": "标题,作者\nx,y\n"}).status_code == 400


def test_export_neutralises_spreadsheet_formulas(api):
    make_book(api, title="=HYPERLINK(\"http://x\")")
    body = api.get("/export/books.csv").data.decode("utf-8-sig")
    assert "'=HYPERLINK" in body


def test_unknown_api_path_returns_json(api):
    r = api.get("/nope")
    assert r.status_code == 404 and "error" in r.json


def test_static_index_is_served(app):
    r = app.test_client().get("/")
    assert r.status_code == 200 and b"<!DOCTYPE html>" in r.data


# ---------- 示例数据 ----------

def test_demo_data_is_consistent(app, api, conn):
    demo.load_demo(conn)
    one = lambda sql: conn.execute(sql).fetchone()[0]

    assert one("SELECT COUNT(*) FROM books") == len(demo.BOOKS)
    assert one("SELECT COUNT(*) FROM loans") > 100
    # 「借出」的复本与在借记录一一对应
    assert one("SELECT COUNT(*) FROM copies WHERE status = 'loaned'") == one(
        "SELECT COUNT(*) FROM loans WHERE status = 'active'"
    )
    # 「预约保留」的复本与到书待取的预约一一对应
    assert one("SELECT COUNT(*) FROM copies WHERE status = 'reserved'") == one(
        "SELECT COUNT(*) FROM reservations WHERE status = 'ready'"
    )
    # 有人排队的书不应该还有在馆复本
    assert one(
        """SELECT COUNT(*) FROM reservations v WHERE v.status = 'waiting'
           AND EXISTS (SELECT 1 FROM copies WHERE book_id = v.book_id AND status = 'available')"""
    ) == 0
    # 没有人超出借阅上限
    assert one(
        """SELECT COUNT(*) FROM readers r JOIN reader_types t ON t.id = r.type_id
           WHERE (SELECT COUNT(*) FROM loans WHERE reader_id = r.id AND status = 'active') > t.max_books"""
    ) == 0
    # 时间不会跑到「现在」之后
    assert one("SELECT MAX(borrowed_at) FROM loans") <= "2026-03-02 10:00:00"

    d = api.get("/dashboard").json
    assert len(d["trend"]) == 30 and d["popular"] and d["counts"]["overdue"] > 0
    assert api.post("/auth/setup", {**TEST_ADMIN, "demo": True}, ).status_code == 403


def test_demo_refuses_when_data_exists(api, conn):
    make_book(api)
    import pytest
    from library.core import LibraryError

    with pytest.raises(LibraryError):
        demo.load_demo(conn)
    assert HEADERS  # 保持导入被使用
