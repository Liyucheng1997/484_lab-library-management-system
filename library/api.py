"""HTTP 接口。所有路径都在 /api 下，返回 JSON。"""
import csv
import io
import time
from datetime import date, timedelta
from functools import wraps

from flask import Blueprint, Response, current_app, g, jsonify, request, session
from werkzeug.security import check_password_hash, generate_password_hash

from . import core, demo
from .core import LibraryError
from .db import connect

api = Blueprint("api", __name__)

PUBLIC_ENDPOINTS = {"api.auth_status", "api.auth_login", "api.auth_setup"}
MIN_PASSWORD = 8

# 登录失败次数限制：同一用户名连续错 5 次，锁 5 分钟（进程内存里记，重启即清）
_login_failures = {}
MAX_LOGIN_FAILURES = 5
LOCK_SECONDS = 300

_last_hold_sweep = {"t": 0.0}


# ---------- 请求生命周期 ----------

@api.before_request
def _open_request():
    g.db = connect(current_app.config["DB_PATH"])
    g.tx = False
    g.user = None

    # 预约保留到期的清理，最多每分钟做一次
    if time.monotonic() - _last_hold_sweep["t"] > 60 or current_app.testing:
        _last_hold_sweep["t"] = time.monotonic()
        g.db.execute("BEGIN IMMEDIATE")
        try:
            core.expire_holds(g.db)
            g.db.execute("COMMIT")
        except Exception:
            g.db.execute("ROLLBACK")
            raise

    writing = request.method not in ("GET", "HEAD", "OPTIONS")
    if writing and request.headers.get("X-Requested-With") != "fetch":
        # 浏览器的跨站表单提交带不了自定义请求头，以此挡掉跨站请求伪造
        return jsonify(error="请求来源不被允许"), 403

    if request.endpoint not in PUBLIC_ENDPOINTS:
        uid = session.get("uid")
        user = g.db.execute("SELECT * FROM users WHERE id = ? AND active = 1", (uid,)).fetchone() if uid else None
        if not user:
            session.clear()
            return jsonify(error="请先登录"), 401
        g.user = user

    if writing:
        g.db.execute("BEGIN IMMEDIATE")
        g.tx = True


@api.after_request
def _finish_request(response):
    if g.get("tx"):
        g.db.execute("COMMIT" if response.status_code < 400 else "ROLLBACK")
        g.tx = False
    response.headers["Cache-Control"] = "no-store"
    return response


@api.teardown_request
def _close_request(exc):
    db = g.pop("db", None)
    if db is not None:
        if g.get("tx"):
            db.execute("ROLLBACK")
        db.close()


@api.errorhandler(LibraryError)
def _library_error(err):
    return jsonify(error=err.message), err.status


def admin_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if g.user["role"] != "admin":
            raise LibraryError("只有管理员可以执行这个操作", 403)
        return fn(*args, **kwargs)

    return wrapper


def operator():
    return g.user["name"] if g.user else ""


# ---------- 参数处理 ----------

def body():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise LibraryError("请求格式不正确")
    return data


def text(data, key, label, required=False, max_len=200):
    value = data.get(key)
    value = "" if value is None else str(value).strip()
    if required and not value:
        raise LibraryError(f"请填写{label}")
    if len(value) > max_len:
        raise LibraryError(f"{label}不能超过 {max_len} 个字")
    return value


def integer(data, key, label, required=False, min_value=None, max_value=None, default=None):
    value = data.get(key)
    if value is None or value == "":
        if required:
            raise LibraryError(f"请填写{label}")
        return default
    try:
        if isinstance(value, bool) or (isinstance(value, float) and not value.is_integer()):
            raise ValueError
        value = int(value)
    except (TypeError, ValueError):
        raise LibraryError(f"{label}必须是整数")
    if min_value is not None and value < min_value:
        raise LibraryError(f"{label}不能小于 {min_value}")
    if max_value is not None and value > max_value:
        raise LibraryError(f"{label}不能大于 {max_value}")
    return value


def choice(data, key, label, options, default=None):
    value = data.get(key, default)
    if value not in options:
        raise LibraryError(f"{label}取值不正确")
    return value


def iso_date(data, key, label, required=False):
    value = text(data, key, label, required=required, max_len=10)
    if not value:
        return ""
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError:
        raise LibraryError(f"{label}格式应为 YYYY-MM-DD")


def paging():
    try:
        page = max(1, int(request.args.get("page", 1)))
        size = min(200, max(1, int(request.args.get("size", 20))))
    except ValueError:
        page, size = 1, 20
    return page, size


def like(q):
    q = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{q}%"


def rows(cursor):
    return [dict(r) for r in cursor]


def paged(select, count_from, where, params, order, page, size):
    """通用分页查询：返回 {items, total, page, size}。"""
    where_sql = (" WHERE " + " AND ".join(where)) if where else ""
    total = g.db.execute(f"SELECT COUNT(*) {count_from}{where_sql}", params).fetchone()[0]
    items = rows(
        g.db.execute(
            f"{select} {count_from}{where_sql} ORDER BY {order} LIMIT ? OFFSET ?",
            (*params, size, (page - 1) * size),
        )
    )
    return {"items": items, "total": total, "page": page, "size": size}


def public_user(user):
    return {"id": user["id"], "username": user["username"], "name": user["name"], "role": user["role"]}


def check_password_strength(password):
    if len(password) < MIN_PASSWORD:
        raise LibraryError(f"密码至少 {MIN_PASSWORD} 位")
    if len(password) > 128:
        raise LibraryError("密码太长了")


# ---------- 登录 ----------

@api.get("/auth/status")
def auth_status():
    initialized = g.db.execute("SELECT COUNT(*) FROM users").fetchone()[0] > 0
    user = None
    uid = session.get("uid")
    if uid:
        row = g.db.execute("SELECT * FROM users WHERE id = ? AND active = 1", (uid,)).fetchone()
        user = public_user(row) if row else None
    return jsonify(
        initialized=initialized,
        user=user,
        library_name=core.get_settings(g.db).get("library_name", "图书馆"),
    )


@api.post("/auth/setup")
def auth_setup():
    """首次运行：创建管理员账号。已经有账号后这个接口不再可用。"""
    if g.db.execute("SELECT COUNT(*) FROM users").fetchone()[0] > 0:
        raise LibraryError("系统已经初始化过了", 403)
    data = body()
    username = text(data, "username", "用户名", required=True, max_len=32)
    name = text(data, "name", "姓名", required=True, max_len=32)
    password = str(data.get("password") or "")
    check_password_strength(password)
    library_name = text(data, "library_name", "图书馆名称", max_len=40)
    cur = g.db.execute(
        "INSERT INTO users (username, password_hash, name, role, created_at) VALUES (?, ?, ?, 'admin', ?)",
        (username, generate_password_hash(password), name, core.ts()),
    )
    if library_name:
        g.db.execute("UPDATE settings SET value = ? WHERE key = 'library_name'", (library_name,))
    if data.get("demo"):
        demo.load_demo(g.db)
    core.log(g.db, name, "系统初始化", f"创建管理员 {username}")
    session.clear()
    session["uid"] = cur.lastrowid
    session.permanent = True
    return jsonify(user={"id": cur.lastrowid, "username": username, "name": name, "role": "admin"})


@api.post("/auth/login")
def auth_login():
    data = body()
    username = text(data, "username", "用户名", required=True, max_len=32)
    password = str(data.get("password") or "")

    fails, locked_until = _login_failures.get(username, (0, 0))
    if time.time() < locked_until:
        raise LibraryError("登录失败次数过多，请 5 分钟后再试", 429)

    user = g.db.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
    if not user or not check_password_hash(user["password_hash"], password):
        fails += 1
        if len(_login_failures) > 2000:  # 防止有人用海量随机用户名把内存撑大
            _login_failures.clear()
        _login_failures[username] = (
            (0, time.time() + LOCK_SECONDS) if fails >= MAX_LOGIN_FAILURES else (fails, 0)
        )
        raise LibraryError("用户名或密码不正确", 401)
    if not user["active"]:
        raise LibraryError("这个账号已被停用", 403)

    _login_failures.pop(username, None)
    session.clear()
    session["uid"] = user["id"]
    session.permanent = True
    return jsonify(user=public_user(user))


@api.post("/auth/logout")
def auth_logout():
    session.clear()
    return jsonify(ok=True)


@api.post("/auth/password")
def auth_password():
    data = body()
    if not check_password_hash(g.user["password_hash"], str(data.get("old_password") or "")):
        raise LibraryError("原密码不正确")
    new_password = str(data.get("new_password") or "")
    check_password_strength(new_password)
    g.db.execute(
        "UPDATE users SET password_hash = ? WHERE id = ?", (generate_password_hash(new_password), g.user["id"])
    )
    core.log(g.db, operator(), "修改密码", g.user["username"])
    return jsonify(ok=True)


# ---------- 概览 ----------

@api.get("/badges")
def badges():
    """侧栏上的待处理数量。"""
    one = lambda sql, *p: g.db.execute(sql, p).fetchone()[0]
    return jsonify(
        overdue=one("SELECT COUNT(*) FROM loans WHERE status = 'active' AND due_date < ?", core.today().isoformat()),
        holds_ready=one("SELECT COUNT(*) FROM reservations WHERE status = 'ready'"),
        unpaid=one("SELECT COUNT(*) FROM fines WHERE status = 'unpaid'"),
    )


@api.get("/dashboard")
def dashboard():
    db = g.db
    t = core.today()
    ts = t.isoformat()
    one = lambda sql, *p: db.execute(sql, p).fetchone()[0]

    counts = {
        "titles": one("SELECT COUNT(*) FROM books"),
        "copies": one("SELECT COUNT(*) FROM copies WHERE status IN ('available', 'loaned', 'reserved')"),
        "available": one("SELECT COUNT(*) FROM copies WHERE status = 'available'"),
        "loaned": one("SELECT COUNT(*) FROM loans WHERE status = 'active'"),
        "overdue": one("SELECT COUNT(*) FROM loans WHERE status = 'active' AND due_date < ?", ts),
        "readers": one("SELECT COUNT(*) FROM readers WHERE status = 'active'"),
        "today_borrowed": one("SELECT COUNT(*) FROM loans WHERE substr(borrowed_at, 1, 10) = ?", ts),
        "today_returned": one(
            "SELECT COUNT(*) FROM loans WHERE status = 'returned' AND substr(returned_at, 1, 10) = ?", ts
        ),
        "unpaid_cents": one("SELECT COALESCE(SUM(amount_cents), 0) FROM fines WHERE status = 'unpaid'"),
        "holds_waiting": one("SELECT COUNT(*) FROM reservations WHERE status = 'waiting'"),
        "holds_ready": one("SELECT COUNT(*) FROM reservations WHERE status = 'ready'"),
    }

    try:
        days = min(180, max(7, int(request.args.get("days", 30))))
    except ValueError:
        days = 30
    start = (t - timedelta(days=days - 1)).isoformat()
    borrowed = dict(
        db.execute(
            "SELECT substr(borrowed_at, 1, 10) d, COUNT(*) FROM loans WHERE borrowed_at >= ? GROUP BY d", (start,)
        ).fetchall()
    )
    returned = dict(
        db.execute(
            """SELECT substr(returned_at, 1, 10) d, COUNT(*) FROM loans
               WHERE status = 'returned' AND returned_at >= ? GROUP BY d""",
            (start,),
        ).fetchall()
    )
    trend = []
    for i in range(days):
        d = (t - timedelta(days=days - 1 - i)).isoformat()
        trend.append({"date": d, "borrowed": borrowed.get(d, 0), "returned": returned.get(d, 0)})

    since = (t - timedelta(days=90)).isoformat()
    popular = rows(
        db.execute(
            """SELECT b.id, b.title, b.author, COUNT(*) AS loans
               FROM loans l JOIN copies c ON c.id = l.copy_id JOIN books b ON b.id = c.book_id
               WHERE l.borrowed_at >= ?
               GROUP BY b.id ORDER BY loans DESC, b.id LIMIT 8""",
            (since,),
        )
    )
    categories = rows(
        db.execute(
            """SELECT COALESCE(g.code, '') AS code, COALESCE(g.name, '未分类') AS name, COUNT(*) AS copies
               FROM copies c JOIN books b ON b.id = c.book_id LEFT JOIN categories g ON g.id = b.category_id
               WHERE c.status IN ('available', 'loaned', 'reserved')
               GROUP BY g.id ORDER BY copies DESC"""
        )
    )
    loan_cols = """SELECT l.id, l.due_date, b.title, c.barcode, r.name AS reader_name, r.card_no
                   FROM loans l JOIN copies c ON c.id = l.copy_id JOIN books b ON b.id = c.book_id
                   JOIN readers r ON r.id = l.reader_id"""
    overdue = rows(
        db.execute(f"{loan_cols} WHERE l.status = 'active' AND l.due_date < ? ORDER BY l.due_date LIMIT 6", (ts,))
    )
    due_soon = rows(
        db.execute(
            f"{loan_cols} WHERE l.status = 'active' AND l.due_date BETWEEN ? AND ? ORDER BY l.due_date LIMIT 6",
            (ts, (t + timedelta(days=3)).isoformat()),
        )
    )
    return jsonify(
        counts=counts,
        trend=trend,
        popular=popular,
        categories=categories,
        overdue=overdue,
        due_soon=due_soon,
        today=ts,
    )


# ---------- 分类 ----------

@api.get("/categories")
def categories_list():
    return jsonify(
        items=rows(
            g.db.execute(
                """SELECT g.*, (SELECT COUNT(*) FROM books WHERE category_id = g.id) AS book_count
                   FROM categories g ORDER BY g.code"""
            )
        )
    )


def _category_fields(data):
    return (
        text(data, "code", "分类号", required=True, max_len=20),
        text(data, "name", "分类名称", required=True, max_len=60),
    )


@api.post("/categories")
@admin_required
def categories_create():
    code, name = _category_fields(body())
    if g.db.execute("SELECT 1 FROM categories WHERE code = ?", (code,)).fetchone():
        raise LibraryError(f"分类号 {code} 已存在", 409)
    cur = g.db.execute("INSERT INTO categories (code, name) VALUES (?, ?)", (code, name))
    core.log(g.db, operator(), "新增分类", f"{code} {name}")
    return jsonify(id=cur.lastrowid)


@api.put("/categories/<int:cid>")
@admin_required
def categories_update(cid):
    code, name = _category_fields(body())
    if g.db.execute("SELECT 1 FROM categories WHERE code = ? AND id != ?", (code, cid)).fetchone():
        raise LibraryError(f"分类号 {code} 已存在", 409)
    g.db.execute("UPDATE categories SET code = ?, name = ? WHERE id = ?", (code, name, cid))
    return jsonify(ok=True)


@api.delete("/categories/<int:cid>")
@admin_required
def categories_delete(cid):
    n = g.db.execute("SELECT COUNT(*) FROM books WHERE category_id = ?", (cid,)).fetchone()[0]
    if n:
        raise LibraryError(f"这个分类下还有 {n} 种图书，不能删除", 409)
    g.db.execute("DELETE FROM categories WHERE id = ?", (cid,))
    return jsonify(ok=True)


# ---------- 图书 ----------

BOOK_SELECT = """SELECT b.*, g.code AS category_code, g.name AS category_name,
    (SELECT COUNT(*) FROM copies WHERE book_id = b.id AND status IN ('available', 'loaned', 'reserved')) AS total_copies,
    (SELECT COUNT(*) FROM copies WHERE book_id = b.id AND status = 'available') AS available_copies,
    (SELECT COUNT(*) FROM reservations WHERE book_id = b.id AND status = 'waiting') AS waiting"""
BOOK_FROM = "FROM books b LEFT JOIN categories g ON g.id = b.category_id"


@api.get("/books")
def books_list():
    where, params = [], []
    q = request.args.get("q", "").strip()
    if q:
        p = like(q)
        where.append(
            """(b.title LIKE ? ESCAPE '\\' OR b.author LIKE ? ESCAPE '\\' OR b.isbn LIKE ? ESCAPE '\\'
                OR b.publisher LIKE ? ESCAPE '\\' OR b.call_number LIKE ? ESCAPE '\\'
                OR EXISTS (SELECT 1 FROM copies WHERE book_id = b.id AND barcode = ?))"""
        )
        params += [p, p, p, p, p, q]
    if request.args.get("category_id"):
        where.append("b.category_id = ?")
        params.append(request.args["category_id"])
    if request.args.get("available") == "1":
        where.append("EXISTS (SELECT 1 FROM copies WHERE book_id = b.id AND status = 'available')")
    page, size = paging()
    return jsonify(paged(BOOK_SELECT, BOOK_FROM, where, params, "b.id DESC", page, size))


def _book_or_404(book_id):
    book = g.db.execute(f"{BOOK_SELECT} {BOOK_FROM} WHERE b.id = ?", (book_id,)).fetchone()
    if not book:
        raise LibraryError("图书不存在", 404)
    return book


@api.get("/books/<int:book_id>")
def books_detail(book_id):
    book = dict(_book_or_404(book_id))
    book["copies"] = rows(
        g.db.execute(
            """SELECT c.*, l.due_date, r.name AS reader_name, r.card_no
               FROM copies c
               LEFT JOIN loans l ON l.copy_id = c.id AND l.status = 'active'
               LEFT JOIN readers r ON r.id = l.reader_id
               WHERE c.book_id = ? ORDER BY c.id""",
            (book_id,),
        )
    )
    book["reservations"] = rows(
        g.db.execute(
            """SELECT v.id, v.status, v.created_at, v.expires_at, r.name AS reader_name, r.card_no
               FROM reservations v JOIN readers r ON r.id = v.reader_id
               WHERE v.book_id = ? AND v.status IN ('waiting', 'ready') ORDER BY v.created_at, v.id""",
            (book_id,),
        )
    )
    book["loan_count"] = g.db.execute(
        "SELECT COUNT(*) FROM loans l JOIN copies c ON c.id = l.copy_id WHERE c.book_id = ?", (book_id,)
    ).fetchone()[0]
    return jsonify(book)


def _book_fields(data):
    category_id = integer(data, "category_id", "分类")
    if category_id and not g.db.execute("SELECT 1 FROM categories WHERE id = ?", (category_id,)).fetchone():
        raise LibraryError("所选分类不存在")
    return {
        "isbn": text(data, "isbn", "ISBN", max_len=20).replace("-", "").replace(" ", ""),
        "title": text(data, "title", "书名", required=True),
        "author": text(data, "author", "作者"),
        "publisher": text(data, "publisher", "出版社"),
        "publish_year": integer(data, "publish_year", "出版年", min_value=1000, max_value=core.today().year + 1),
        "category_id": category_id,
        "call_number": text(data, "call_number", "索书号", max_len=40),
        "price_cents": integer(data, "price_cents", "定价", min_value=0, max_value=10_000_000, default=0),
        "summary": text(data, "summary", "简介", max_len=2000),
    }


@api.post("/books")
def books_create():
    data = body()
    f = _book_fields(data)
    copies = integer(data, "copies", "复本数", min_value=0, max_value=200, default=1)
    location = text(data, "location", "馆藏位置", max_len=60)
    cur = g.db.execute(
        f"INSERT INTO books ({', '.join(f)}, created_at) VALUES ({', '.join('?' * len(f))}, ?)",
        (*f.values(), core.ts()),
    )
    barcodes = core.add_copies(g.db, cur.lastrowid, copies, location) if copies else []
    core.log(g.db, operator(), "新增图书", f"《{f['title']}》{len(barcodes)} 册")
    return jsonify(id=cur.lastrowid, barcodes=barcodes)


@api.put("/books/<int:book_id>")
def books_update(book_id):
    _book_or_404(book_id)
    f = _book_fields(body())
    g.db.execute(
        f"UPDATE books SET {', '.join(k + ' = ?' for k in f)} WHERE id = ?", (*f.values(), book_id)
    )
    core.log(g.db, operator(), "修改图书", f"《{f['title']}》")
    return jsonify(ok=True)


@api.delete("/books/<int:book_id>")
def books_delete(book_id):
    book = _book_or_404(book_id)
    if g.db.execute(
        "SELECT 1 FROM loans l JOIN copies c ON c.id = l.copy_id WHERE c.book_id = ? LIMIT 1", (book_id,)
    ).fetchone():
        raise LibraryError("这本书有借阅记录，不能删除。如不再流通，请把复本设为「下架」。", 409)
    g.db.execute("DELETE FROM books WHERE id = ?", (book_id,))
    core.log(g.db, operator(), "删除图书", f"《{book['title']}》")
    return jsonify(ok=True)


# ---------- 复本 ----------

@api.post("/books/<int:book_id>/copies")
def copies_create(book_id):
    book = _book_or_404(book_id)
    data = body()
    barcodes = core.add_copies(
        g.db,
        book_id,
        count=integer(data, "count", "册数", min_value=1, max_value=200, default=1),
        location=text(data, "location", "馆藏位置", max_len=60),
        barcode=text(data, "barcode", "条码号", max_len=40),
    )
    core.log(g.db, operator(), "新增复本", f"《{book['title']}》{'、'.join(barcodes)}")
    return jsonify(barcodes=barcodes)


def _copy_or_404(copy_id):
    copy = g.db.execute(
        "SELECT c.*, b.title FROM copies c JOIN books b ON b.id = c.book_id WHERE c.id = ?", (copy_id,)
    ).fetchone()
    if not copy:
        raise LibraryError("复本不存在", 404)
    return copy


@api.put("/copies/<int:copy_id>")
def copies_update(copy_id):
    copy = _copy_or_404(copy_id)
    data = body()
    location = text(data, "location", "馆藏位置", max_len=60)
    status = choice(data, "status", "状态", ("available", "lost", "damaged", "withdrawn", copy["status"]), copy["status"])
    if status != copy["status"]:
        if copy["status"] == "loaned":
            raise LibraryError("这册书正在借出，请通过还书或登记遗失来处理")
        if copy["status"] == "reserved":
            raise LibraryError("这册书正为预约读者保留，请先取消对应的预约")
    g.db.execute("UPDATE copies SET location = ?, status = ? WHERE id = ?", (location, status, copy_id))
    if status == "available":
        core.allocate_holds(g.db, copy["book_id"])
    if status != copy["status"]:
        core.log(
            g.db, operator(), "修改复本状态",
            f"《{copy['title']}》{copy['barcode']}：{core.COPY_STATUS[copy['status']]} → {core.COPY_STATUS[status]}",
        )
    return jsonify(ok=True)


@api.delete("/copies/<int:copy_id>")
def copies_delete(copy_id):
    copy = _copy_or_404(copy_id)
    if copy["status"] in ("loaned", "reserved"):
        raise LibraryError(f"这册书当前「{core.COPY_STATUS[copy['status']]}」，不能删除", 409)
    if g.db.execute("SELECT 1 FROM loans WHERE copy_id = ? LIMIT 1", (copy_id,)).fetchone():
        raise LibraryError("这册书有借阅记录，不能删除，可以改为「下架」", 409)
    g.db.execute("DELETE FROM copies WHERE id = ?", (copy_id,))
    core.log(g.db, operator(), "删除复本", f"《{copy['title']}》{copy['barcode']}")
    return jsonify(ok=True)


# ---------- 读者类型 ----------

@api.get("/reader-types")
def reader_types_list():
    return jsonify(
        items=rows(
            g.db.execute(
                """SELECT t.*, (SELECT COUNT(*) FROM readers WHERE type_id = t.id) AS reader_count
                   FROM reader_types t ORDER BY t.id"""
            )
        )
    )


def _reader_type_fields(data):
    return (
        text(data, "name", "类型名称", required=True, max_len=20),
        integer(data, "max_books", "可借册数", required=True, min_value=0, max_value=999),
        integer(data, "loan_days", "借期", required=True, min_value=1, max_value=3650),
        integer(data, "max_renewals", "可续借次数", required=True, min_value=0, max_value=99),
    )


@api.post("/reader-types")
@admin_required
def reader_types_create():
    f = _reader_type_fields(body())
    if g.db.execute("SELECT 1 FROM reader_types WHERE name = ?", (f[0],)).fetchone():
        raise LibraryError(f"读者类型「{f[0]}」已存在", 409)
    cur = g.db.execute(
        "INSERT INTO reader_types (name, max_books, loan_days, max_renewals) VALUES (?, ?, ?, ?)", f
    )
    core.log(g.db, operator(), "新增读者类型", f[0])
    return jsonify(id=cur.lastrowid)


@api.put("/reader-types/<int:tid>")
@admin_required
def reader_types_update(tid):
    f = _reader_type_fields(body())
    if g.db.execute("SELECT 1 FROM reader_types WHERE name = ? AND id != ?", (f[0], tid)).fetchone():
        raise LibraryError(f"读者类型「{f[0]}」已存在", 409)
    g.db.execute(
        "UPDATE reader_types SET name = ?, max_books = ?, loan_days = ?, max_renewals = ? WHERE id = ?", (*f, tid)
    )
    core.log(g.db, operator(), "修改借阅规则", f"{f[0]}：{f[1]} 册 / {f[2]} 天 / 续借 {f[3]} 次")
    return jsonify(ok=True)


@api.delete("/reader-types/<int:tid>")
@admin_required
def reader_types_delete(tid):
    n = g.db.execute("SELECT COUNT(*) FROM readers WHERE type_id = ?", (tid,)).fetchone()[0]
    if n:
        raise LibraryError(f"还有 {n} 位读者属于这个类型，不能删除", 409)
    g.db.execute("DELETE FROM reader_types WHERE id = ?", (tid,))
    return jsonify(ok=True)


# ---------- 读者 ----------

READER_SELECT = """SELECT r.*, t.name AS type_name, t.max_books, t.loan_days, t.max_renewals,
    (SELECT COUNT(*) FROM loans WHERE reader_id = r.id AND status = 'active') AS active_loans,
    (SELECT COUNT(*) FROM loans WHERE reader_id = r.id AND status = 'active' AND due_date < :today) AS overdue_loans,
    (SELECT COALESCE(SUM(amount_cents), 0) FROM fines WHERE reader_id = r.id AND status = 'unpaid') AS unpaid_cents"""
READER_FROM = "FROM readers r JOIN reader_types t ON t.id = r.type_id"


@api.get("/readers")
def readers_list():
    where, params = [], {"today": core.today().isoformat()}
    q = request.args.get("q", "").strip()
    if q:
        where.append(
            "(r.name LIKE :q ESCAPE '\\' OR r.card_no LIKE :q ESCAPE '\\' OR r.phone LIKE :q ESCAPE '\\')"
        )
        params["q"] = like(q)
    if request.args.get("status"):
        where.append("r.status = :status")
        params["status"] = request.args["status"]
    if request.args.get("type_id"):
        where.append("r.type_id = :type_id")
        params["type_id"] = request.args["type_id"]
    page, size = paging()
    where_sql = (" WHERE " + " AND ".join(where)) if where else ""
    total = g.db.execute(f"SELECT COUNT(*) {READER_FROM}{where_sql}", params).fetchone()[0]
    items = rows(
        g.db.execute(
            f"{READER_SELECT} {READER_FROM}{where_sql} ORDER BY r.id DESC LIMIT :limit OFFSET :offset",
            {**params, "limit": size, "offset": (page - 1) * size},
        )
    )
    return jsonify(items=items, total=total, page=page, size=size)


def _reader_full(reader_id):
    today = core.today().isoformat()
    reader = g.db.execute(f"{READER_SELECT} {READER_FROM} WHERE r.id = :id", {"today": today, "id": reader_id}).fetchone()
    if not reader:
        raise LibraryError("读者不存在", 404)
    reader = dict(reader)
    loan_sql = """SELECT l.*, c.barcode, b.title, b.author, b.id AS book_id
                  FROM loans l JOIN copies c ON c.id = l.copy_id JOIN books b ON b.id = c.book_id
                  WHERE l.reader_id = ?"""
    reader["loans"] = [_decorate_loan(r) for r in g.db.execute(f"{loan_sql} AND l.status = 'active' ORDER BY l.due_date", (reader_id,))]
    reader["history"] = rows(g.db.execute(f"{loan_sql} AND l.status != 'active' ORDER BY l.returned_at DESC LIMIT 30", (reader_id,)))
    reader["fines"] = rows(g.db.execute("SELECT * FROM fines WHERE reader_id = ? ORDER BY status = 'unpaid' DESC, id DESC LIMIT 30", (reader_id,)))
    reader["reservations"] = rows(
        g.db.execute(
            """SELECT v.id, v.status, v.created_at, v.expires_at, b.title, c.barcode
               FROM reservations v JOIN books b ON b.id = v.book_id LEFT JOIN copies c ON c.id = v.copy_id
               WHERE v.reader_id = ? AND v.status IN ('waiting', 'ready') ORDER BY v.id""",
            (reader_id,),
        )
    )
    reader["expired"] = reader["expire_date"] < today
    return reader


@api.get("/readers/<int:reader_id>")
def readers_detail(reader_id):
    return jsonify(_reader_full(reader_id))


@api.get("/readers/lookup")
def readers_lookup():
    """借还台用：证号精确匹配直接返回读者；否则按姓名 / 电话给出候选。"""
    q = request.args.get("q", "").strip()
    if not q:
        raise LibraryError("请输入读者证号或姓名")
    exact = g.db.execute("SELECT id FROM readers WHERE card_no = ?", (q,)).fetchone()
    if exact:
        return jsonify(reader=_reader_full(exact["id"]))
    p = like(q)
    candidates = rows(
        g.db.execute(
            """SELECT r.id, r.card_no, r.name, r.phone, t.name AS type_name
               FROM readers r JOIN reader_types t ON t.id = r.type_id
               WHERE r.name LIKE ? ESCAPE '\\' OR r.phone LIKE ? ESCAPE '\\' OR r.card_no LIKE ? ESCAPE '\\'
               ORDER BY r.id LIMIT 8""",
            (p, p, p),
        )
    )
    if len(candidates) == 1:
        return jsonify(reader=_reader_full(candidates[0]["id"]))
    if not candidates:
        raise LibraryError("没有找到这位读者", 404)
    return jsonify(candidates=candidates)


def _reader_fields(data):
    type_id = integer(data, "type_id", "读者类型", required=True)
    if not g.db.execute("SELECT 1 FROM reader_types WHERE id = ?", (type_id,)).fetchone():
        raise LibraryError("所选读者类型不存在")
    return {
        "name": text(data, "name", "姓名", required=True, max_len=40),
        "gender": choice(data, "gender", "性别", ("", "男", "女"), ""),
        "phone": text(data, "phone", "电话", max_len=30),
        "email": text(data, "email", "邮箱", max_len=80),
        "type_id": type_id,
        "expire_date": iso_date(data, "expire_date", "有效期", required=True),
        "note": text(data, "note", "备注", max_len=500),
    }


@api.post("/readers")
def readers_create():
    data = body()
    f = _reader_fields(data)
    card_no = text(data, "card_no", "读者证号", max_len=30) or core.next_card_no(g.db)
    if g.db.execute("SELECT 1 FROM readers WHERE card_no = ?", (card_no,)).fetchone():
        raise LibraryError(f"读者证号 {card_no} 已存在", 409)
    cur = g.db.execute(
        f"INSERT INTO readers (card_no, registered_at, {', '.join(f)}) VALUES (?, ?, {', '.join('?' * len(f))})",
        (card_no, core.today().isoformat(), *f.values()),
    )
    core.log(g.db, operator(), "办理读者证", f"{f['name']}（{card_no}）")
    return jsonify(id=cur.lastrowid, card_no=card_no)


@api.put("/readers/<int:reader_id>")
def readers_update(reader_id):
    old = g.db.execute("SELECT * FROM readers WHERE id = ?", (reader_id,)).fetchone()
    if not old:
        raise LibraryError("读者不存在", 404)
    data = body()
    f = _reader_fields(data)
    f["card_no"] = text(data, "card_no", "读者证号", required=True, max_len=30)
    f["status"] = choice(data, "status", "状态", tuple(core.READER_STATUS), old["status"])
    if g.db.execute("SELECT 1 FROM readers WHERE card_no = ? AND id != ?", (f["card_no"], reader_id)).fetchone():
        raise LibraryError(f"读者证号 {f['card_no']} 已存在", 409)
    if f["status"] == "closed" and old["status"] != "closed":
        # 注销要走同样的检查：不能带着没还的书和没缴的罚款注销
        if g.db.execute("SELECT 1 FROM loans WHERE reader_id = ? AND status = 'active'", (reader_id,)).fetchone():
            raise LibraryError("读者还有图书未还，不能注销", 409)
        if core.unpaid_total(g.db, reader_id):
            raise LibraryError("读者还有罚款未缴，不能注销", 409)
    g.db.execute(f"UPDATE readers SET {', '.join(k + ' = ?' for k in f)} WHERE id = ?", (*f.values(), reader_id))
    detail = f"{f['name']}（{f['card_no']}）"
    if f["status"] != old["status"]:
        detail += f"：{core.READER_STATUS[old['status']]} → {core.READER_STATUS[f['status']]}"
    core.log(g.db, operator(), "修改读者", detail)
    return jsonify(ok=True)


@api.delete("/readers/<int:reader_id>")
def readers_delete(reader_id):
    """注销读者证。从未借过书的直接删除，有记录的保留档案并标记为已注销。"""
    reader = _reader_full(reader_id)
    if reader["active_loans"]:
        raise LibraryError(f"读者还有 {reader['active_loans']} 册图书未还，不能注销", 409)
    if reader["unpaid_cents"]:
        raise LibraryError(f"读者还有 {reader['unpaid_cents'] / 100:.2f} 元罚款未缴，不能注销", 409)
    for res in g.db.execute(
        "SELECT id FROM reservations WHERE reader_id = ? AND status IN ('waiting', 'ready')", (reader_id,)
    ).fetchall():
        core.cancel_reservation(g.db, res["id"], operator())
    has_history = (
        g.db.execute("SELECT 1 FROM loans WHERE reader_id = ? LIMIT 1", (reader_id,)).fetchone()
        or g.db.execute("SELECT 1 FROM fines WHERE reader_id = ? LIMIT 1", (reader_id,)).fetchone()
    )
    if has_history:
        g.db.execute("UPDATE readers SET status = 'closed' WHERE id = ?", (reader_id,))
    else:
        g.db.execute("DELETE FROM reservations WHERE reader_id = ?", (reader_id,))
        g.db.execute("DELETE FROM readers WHERE id = ?", (reader_id,))
    core.log(g.db, operator(), "注销读者证", f"{reader['name']}（{reader['card_no']}）")
    return jsonify(ok=True, removed=not has_history)


# ---------- 借阅 ----------

def _decorate_loan(row):
    """给在借记录补上逾期天数和按当前规则估算的罚款。"""
    loan = dict(row)
    loan["overdue_days"] = 0
    loan["est_fine_cents"] = 0
    if loan["status"] == "active":
        loan["overdue_days"], loan["est_fine_cents"] = core.overdue_fine_cents(g.db, loan["due_date"], core.today())
    return loan


LOAN_SELECT = """SELECT l.*, c.barcode, b.id AS book_id, b.title, b.author,
                        r.name AS reader_name, r.card_no"""
LOAN_FROM = """FROM loans l JOIN copies c ON c.id = l.copy_id JOIN books b ON b.id = c.book_id
               JOIN readers r ON r.id = l.reader_id"""


def _loan_filters():
    where, params = [], []
    status = request.args.get("status", "all")
    today = core.today().isoformat()
    if status == "active":
        where.append("l.status = 'active'")
    elif status == "overdue":
        where.append("l.status = 'active' AND l.due_date < ?")
        params.append(today)
    elif status in ("returned", "lost"):
        where.append("l.status = ?")
        params.append(status)
    q = request.args.get("q", "").strip()
    if q:
        p = like(q)
        where.append(
            """(b.title LIKE ? ESCAPE '\\' OR r.name LIKE ? ESCAPE '\\' OR r.card_no LIKE ? ESCAPE '\\'
                OR c.barcode LIKE ? ESCAPE '\\')"""
        )
        params += [p, p, p, p]
    if request.args.get("book_id"):
        where.append("b.id = ?")
        params.append(request.args["book_id"])
    order = "l.due_date, l.id" if status in ("active", "overdue") else "l.id DESC"
    return where, params, order


@api.get("/loans")
def loans_list():
    where, params, order = _loan_filters()
    page, size = paging()
    result = paged(LOAN_SELECT, LOAN_FROM, where, params, order, page, size)
    result["items"] = [_decorate_loan(r) for r in result["items"]]
    return jsonify(result)


@api.post("/loans/borrow")
def loans_borrow():
    data = body()
    return jsonify(
        core.borrow(
            g.db,
            text(data, "card_no", "读者证号", required=True, max_len=30),
            text(data, "barcode", "图书条码", required=True, max_len=40),
            operator(),
        )
    )


@api.post("/loans/return")
def loans_return():
    data = body()
    return jsonify(
        core.return_copy(
            g.db,
            text(data, "barcode", "图书条码", required=True, max_len=40),
            operator(),
            condition=choice(data, "condition", "图书状况", ("normal", "damaged"), "normal"),
            damage_fee_cents=integer(data, "damage_fee_cents", "赔偿金额", min_value=0, max_value=10_000_000, default=0),
        )
    )


@api.post("/loans/<int:loan_id>/renew")
def loans_renew(loan_id):
    return jsonify(core.renew(g.db, loan_id, operator()))


@api.post("/loans/<int:loan_id>/lost")
def loans_lost(loan_id):
    return jsonify(core.mark_lost(g.db, loan_id, operator()))


# ---------- 预约 ----------

@api.get("/reservations")
def reservations_list():
    where, params = [], []
    status = request.args.get("status", "open")
    if status == "open":
        where.append("v.status IN ('waiting', 'ready')")
    elif status in ("waiting", "ready"):
        where.append("v.status = ?")
        params.append(status)
    elif status == "closed":
        where.append("v.status IN ('fulfilled', 'cancelled', 'expired')")
    q = request.args.get("q", "").strip()
    if q:
        p = like(q)
        where.append("(b.title LIKE ? ESCAPE '\\' OR r.name LIKE ? ESCAPE '\\' OR r.card_no LIKE ? ESCAPE '\\')")
        params += [p, p, p]
    page, size = paging()
    return jsonify(
        paged(
            """SELECT v.*, b.title, b.author, r.name AS reader_name, r.card_no, c.barcode,
                      (SELECT COUNT(*) FROM reservations w
                       WHERE w.book_id = v.book_id AND w.status = 'waiting'
                         AND (w.created_at < v.created_at OR (w.created_at = v.created_at AND w.id <= v.id))) AS position""",
            """FROM reservations v JOIN books b ON b.id = v.book_id JOIN readers r ON r.id = v.reader_id
               LEFT JOIN copies c ON c.id = v.copy_id""",
            where,
            params,
            "v.status = 'ready' DESC, v.id DESC" if status == "open" else "v.id DESC",
            page,
            size,
        )
    )


@api.post("/reservations")
def reservations_create():
    data = body()
    return jsonify(
        core.reserve(
            g.db,
            text(data, "card_no", "读者证号", required=True, max_len=30),
            integer(data, "book_id", "图书", required=True),
            operator(),
        )
    )


@api.post("/reservations/<int:res_id>/cancel")
def reservations_cancel(res_id):
    core.cancel_reservation(g.db, res_id, operator())
    return jsonify(ok=True)


# ---------- 罚款 ----------

@api.get("/fines")
def fines_list():
    where, params = [], []
    status = request.args.get("status", "unpaid")
    if status in ("unpaid", "paid", "waived"):
        where.append("f.status = ?")
        params.append(status)
    q = request.args.get("q", "").strip()
    if q:
        p = like(q)
        where.append("(r.name LIKE ? ESCAPE '\\' OR r.card_no LIKE ? ESCAPE '\\' OR f.note LIKE ? ESCAPE '\\')")
        params += [p, p, p]
    page, size = paging()
    from_sql = "FROM fines f JOIN readers r ON r.id = f.reader_id"
    result = paged("SELECT f.*, r.name AS reader_name, r.card_no", from_sql, where, params, "f.id DESC", page, size)
    where_sql = (" WHERE " + " AND ".join(where)) if where else ""
    result["sum_cents"] = g.db.execute(
        f"SELECT COALESCE(SUM(f.amount_cents), 0) {from_sql}{where_sql}", params
    ).fetchone()[0]
    return jsonify(result)


@api.post("/fines/<int:fine_id>/pay")
def fines_pay(fine_id):
    core.settle_fine(g.db, fine_id, "paid", operator())
    return jsonify(ok=True)


@api.post("/fines/<int:fine_id>/waive")
@admin_required
def fines_waive(fine_id):
    core.settle_fine(g.db, fine_id, "waived", operator())
    return jsonify(ok=True)


# ---------- 系统设置 ----------

@api.get("/settings")
def settings_get():
    s = core.get_settings(g.db)
    return jsonify(
        library_name=s["library_name"],
        fine_per_day_cents=int(s["fine_per_day_cents"]),
        fine_cap_cents=int(s["fine_cap_cents"]),
        hold_days=int(s["hold_days"]),
        max_unpaid_cents=int(s["max_unpaid_cents"]),
    )


@api.put("/settings")
@admin_required
def settings_put():
    data = body()
    values = {
        "library_name": text(data, "library_name", "图书馆名称", required=True, max_len=40),
        "fine_per_day_cents": integer(data, "fine_per_day_cents", "每日罚款", required=True, min_value=0, max_value=100_000),
        "fine_cap_cents": integer(data, "fine_cap_cents", "罚款上限", required=True, min_value=0, max_value=10_000_000),
        "hold_days": integer(data, "hold_days", "预约保留天数", required=True, min_value=1, max_value=60),
        "max_unpaid_cents": integer(data, "max_unpaid_cents", "欠款限额", required=True, min_value=0, max_value=10_000_000),
    }
    for key, value in values.items():
        g.db.execute("UPDATE settings SET value = ? WHERE key = ?", (str(value), key))
    core.log(g.db, operator(), "修改系统设置")
    return jsonify(ok=True)


# ---------- 馆员账号 ----------

@api.get("/users")
@admin_required
def users_list():
    return jsonify(items=rows(g.db.execute("SELECT id, username, name, role, active, created_at FROM users ORDER BY id")))


@api.post("/users")
@admin_required
def users_create():
    data = body()
    username = text(data, "username", "用户名", required=True, max_len=32)
    name = text(data, "name", "姓名", required=True, max_len=32)
    role = choice(data, "role", "角色", ("admin", "librarian"), "librarian")
    password = str(data.get("password") or "")
    check_password_strength(password)
    if g.db.execute("SELECT 1 FROM users WHERE username = ?", (username,)).fetchone():
        raise LibraryError(f"用户名 {username} 已存在", 409)
    cur = g.db.execute(
        "INSERT INTO users (username, password_hash, name, role, created_at) VALUES (?, ?, ?, ?, ?)",
        (username, generate_password_hash(password), name, role, core.ts()),
    )
    core.log(g.db, operator(), "新增账号", f"{username}（{name}）")
    return jsonify(id=cur.lastrowid)


@api.put("/users/<int:uid>")
@admin_required
def users_update(uid):
    user = g.db.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()
    if not user:
        raise LibraryError("账号不存在", 404)
    data = body()
    name = text(data, "name", "姓名", required=True, max_len=32)
    role = choice(data, "role", "角色", ("admin", "librarian"), user["role"])
    active = 1 if data.get("active", bool(user["active"])) else 0
    losing_admin = user["role"] == "admin" and user["active"] and (role != "admin" or not active)
    if losing_admin:
        if uid == g.user["id"]:
            raise LibraryError("不能停用自己的账号，也不能取消自己的管理员身份")
        if g.db.execute("SELECT COUNT(*) FROM users WHERE role = 'admin' AND active = 1").fetchone()[0] <= 1:
            raise LibraryError("至少要保留一个可用的管理员账号")
    g.db.execute("UPDATE users SET name = ?, role = ?, active = ? WHERE id = ?", (name, role, active, uid))
    password = str(data.get("password") or "")
    if password:
        check_password_strength(password)
        g.db.execute("UPDATE users SET password_hash = ? WHERE id = ?", (generate_password_hash(password), uid))
        core.log(g.db, operator(), "重置密码", user["username"])
    core.log(g.db, operator(), "修改账号", f"{user['username']}（{name}）")
    return jsonify(ok=True)


# ---------- 操作日志 ----------

@api.get("/logs")
@admin_required
def logs_list():
    where, params = [], []
    q = request.args.get("q", "").strip()
    if q:
        p = like(q)
        where.append("(action LIKE ? ESCAPE '\\' OR detail LIKE ? ESCAPE '\\' OR operator LIKE ? ESCAPE '\\')")
        params += [p, p, p]
    page, size = paging()
    return jsonify(paged("SELECT *", "FROM logs", where, params, "id DESC", page, size))


# ---------- 导出 / 导入 ----------

def _csv_response(filename, header, data_rows):
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(header)
    for r in data_rows:
        # 以 = + - @ 开头的单元格会被 Excel 当成公式执行，前面加单引号让它保持文本
        writer.writerow([("'" + v) if isinstance(v, str) and v[:1] in "=+-@" else v for v in r])
    return Response(
        "﻿" + buf.getvalue(),  # BOM：让 Excel 按 UTF-8 打开中文
        mimetype="text/csv; charset=utf-8",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


def _yuan(cents):
    return f"{(cents or 0) / 100:.2f}"


@api.get("/export/books.csv")
def export_books():
    data = g.db.execute(f"{BOOK_SELECT} {BOOK_FROM} ORDER BY b.id")
    return _csv_response(
        "books.csv",
        ["ISBN", "书名", "作者", "出版社", "出版年", "分类号", "索书号", "定价", "馆藏册数", "在馆册数"],
        (
            [r["isbn"], r["title"], r["author"], r["publisher"], r["publish_year"] or "", r["category_code"] or "",
             r["call_number"], _yuan(r["price_cents"]), r["total_copies"], r["available_copies"]]
            for r in data
        ),
    )


@api.get("/export/readers.csv")
def export_readers():
    data = g.db.execute(f"{READER_SELECT} {READER_FROM} ORDER BY r.id", {"today": core.today().isoformat()})
    return _csv_response(
        "readers.csv",
        ["读者证号", "姓名", "性别", "电话", "邮箱", "类型", "状态", "办证日期", "有效期", "在借册数", "未缴罚款"],
        (
            [r["card_no"], r["name"], r["gender"], r["phone"], r["email"], r["type_name"],
             core.READER_STATUS[r["status"]], r["registered_at"], r["expire_date"], r["active_loans"],
             _yuan(r["unpaid_cents"])]
            for r in data
        ),
    )


@api.get("/export/loans.csv")
def export_loans():
    where, params, order = _loan_filters()
    where_sql = (" WHERE " + " AND ".join(where)) if where else ""
    data = g.db.execute(f"{LOAN_SELECT} {LOAN_FROM}{where_sql} ORDER BY {order}", params)
    label = {"active": "在借", "returned": "已还", "lost": "遗失"}
    return _csv_response(
        "loans.csv",
        ["书名", "图书条码", "读者", "读者证号", "借出时间", "应还日期", "归还时间", "续借次数", "状态", "经办人"],
        (
            [r["title"], r["barcode"], r["reader_name"], r["card_no"], r["borrowed_at"], r["due_date"],
             r["returned_at"] or "", r["renew_count"], label[r["status"]], r["operator"]]
            for r in data
        ),
    )


IMPORT_COLUMNS = ["ISBN", "书名", "作者", "出版社", "出版年", "分类号", "索书号", "定价", "复本数", "馆藏位置"]


@api.post("/import/books")
@admin_required
def import_books():
    """从 CSV 文本批量导入图书。表头必须含「书名」，其余列可选。ISBN 相同的视为同一种书，只加复本。"""
    content = str(body().get("text") or "").lstrip("﻿")
    if len(content) > 5_000_000:
        raise LibraryError("文件太大了，请分批导入")
    reader = csv.DictReader(io.StringIO(content))
    if not reader.fieldnames or "书名" not in [h.strip() for h in reader.fieldnames]:
        raise LibraryError("CSV 第一行必须是表头，且至少包含「书名」这一列")
    categories = {r["code"]: r["id"] for r in g.db.execute("SELECT id, code FROM categories")}

    created = copies = 0
    errors = []
    for line_no, raw in enumerate(reader, start=2):
        row = {(k or "").strip(): (v or "").strip() for k, v in raw.items()}
        if not any(row.values()):
            continue
        try:
            title = row.get("书名", "")
            if not title:
                raise ValueError("缺少书名")
            if len(title) > 200:
                raise ValueError("书名过长")
            isbn = row.get("ISBN", "").replace("-", "").replace(" ", "")[:20]
            year = int(row["出版年"]) if row.get("出版年") else None
            price = round(float(row["定价"]) * 100) if row.get("定价") else 0
            n = int(row["复本数"]) if row.get("复本数") else 1
            if not 0 <= price <= 10_000_000 or not 0 <= n <= 200 or (year is not None and not 0 < year < 10000):
                raise ValueError("定价或复本数超出范围")
        except (ValueError, OverflowError) as e:
            msg = str(e) if str(e) in ("缺少书名", "书名过长", "定价或复本数超出范围") else "出版年、定价或复本数不是有效数字"
            errors.append(f"第 {line_no} 行：{msg}")
            continue
        existing = g.db.execute("SELECT id FROM books WHERE isbn = ? AND isbn != ''", (isbn,)).fetchone()
        if existing:
            book_id = existing["id"]
        else:
            book_id = g.db.execute(
                """INSERT INTO books (isbn, title, author, publisher, publish_year, category_id, call_number,
                                      price_cents, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (isbn, title, row.get("作者", "")[:200], row.get("出版社", "")[:200], year,
                 categories.get(row.get("分类号", "")), row.get("索书号", "")[:40], price, core.ts()),
            ).lastrowid
            created += 1
        if n:
            copies += len(core.add_copies(g.db, book_id, n, row.get("馆藏位置", "")[:60]))
    core.log(g.db, operator(), "批量导入图书", f"新增 {created} 种、{copies} 册")
    return jsonify(created=created, copies=copies, errors=errors[:50], error_count=len(errors))
