"""业务规则：借书、还书、续借、预约、罚款。

所有函数第一个参数都是数据库连接，不依赖 Flask，方便单独测试。
事务由调用方负责（API 层每个写请求包在一个事务里）。
"""
from datetime import date, datetime, timedelta


class LibraryError(Exception):
    """业务规则不允许的操作；message 直接展示给馆员。"""

    def __init__(self, message, status=400):
        super().__init__(message)
        self.message = message
        self.status = status


def now():
    """当前本地时间。测试里会替换它来模拟日期流逝。"""
    return datetime.now().replace(microsecond=0)


def today():
    return now().date()


def ts():
    return now().isoformat(sep=" ")


COPY_STATUS = {
    "available": "在馆",
    "loaned": "借出",
    "reserved": "预约保留",
    "lost": "遗失",
    "damaged": "损坏",
    "withdrawn": "下架",
}
READER_STATUS = {"active": "正常", "suspended": "停用", "lost": "挂失", "closed": "已注销"}


# ---------- 设置与日志 ----------

def get_settings(conn):
    return {r["key"]: r["value"] for r in conn.execute("SELECT key, value FROM settings")}


def setting_int(conn, key):
    row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    try:
        return int(row["value"])
    except (TypeError, ValueError):
        return 0


def log(conn, operator, action, detail=""):
    conn.execute(
        "INSERT INTO logs (created_at, operator, action, detail) VALUES (?, ?, ?, ?)",
        (ts(), operator or "", action, detail),
    )


# ---------- 查询辅助 ----------

def _reader_by_card(conn, card_no):
    row = conn.execute(
        """SELECT r.*, t.name AS type_name, t.max_books, t.loan_days, t.max_renewals
           FROM readers r JOIN reader_types t ON t.id = r.type_id
           WHERE r.card_no = ?""",
        ((card_no or "").strip(),),
    ).fetchone()
    if not row:
        raise LibraryError("没有找到这个读者证号", 404)
    return row


def _copy_by_barcode(conn, barcode):
    row = conn.execute(
        """SELECT c.*, b.title, b.price_cents
           FROM copies c JOIN books b ON b.id = c.book_id
           WHERE c.barcode = ?""",
        ((barcode or "").strip(),),
    ).fetchone()
    if not row:
        raise LibraryError("没有找到这个图书条码", 404)
    return row


def _loan_detail(conn, loan_id):
    row = conn.execute(
        """SELECT l.*, c.barcode, c.book_id, b.title, b.author, b.price_cents,
                  r.card_no, r.name AS reader_name, r.status AS reader_status,
                  t.loan_days, t.max_renewals
           FROM loans l
           JOIN copies c ON c.id = l.copy_id
           JOIN books b ON b.id = c.book_id
           JOIN readers r ON r.id = l.reader_id
           JOIN reader_types t ON t.id = r.type_id
           WHERE l.id = ?""",
        (loan_id,),
    ).fetchone()
    if not row:
        raise LibraryError("借阅记录不存在", 404)
    return row


def unpaid_total(conn, reader_id):
    return conn.execute(
        "SELECT COALESCE(SUM(amount_cents), 0) FROM fines WHERE reader_id = ? AND status = 'unpaid'",
        (reader_id,),
    ).fetchone()[0]


def _check_reader_can_circulate(conn, reader, action):
    """借书、续借、预约共用的读者资格检查。"""
    if reader["status"] != "active":
        raise LibraryError(f"读者证状态为「{READER_STATUS[reader['status']]}」，不能{action}")
    if reader["expire_date"] < today().isoformat():
        raise LibraryError(f"读者证已于 {reader['expire_date']} 过期，不能{action}")
    unpaid = unpaid_total(conn, reader["id"])
    if unpaid > setting_int(conn, "max_unpaid_cents"):
        raise LibraryError(f"读者有未缴罚款 {unpaid / 100:.2f} 元，请先缴清再{action}")


def overdue_fine_cents(conn, due_date, on_date):
    """按逾期天数计算罚款，受单册上限约束。"""
    days = (on_date - date.fromisoformat(due_date)).days
    if days <= 0:
        return 0, 0
    amount = days * setting_int(conn, "fine_per_day_cents")
    cap = setting_int(conn, "fine_cap_cents")
    if cap > 0:
        amount = min(amount, cap)
    return days, amount


def _add_fine(conn, reader_id, loan_id, fine_type, amount_cents, note):
    if amount_cents <= 0:
        return None
    cur = conn.execute(
        """INSERT INTO fines (reader_id, loan_id, type, amount_cents, note, created_at)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (reader_id, loan_id, fine_type, amount_cents, note, ts()),
    )
    return cur.lastrowid


# ---------- 预约 ----------

def allocate_holds(conn, book_id):
    """把在馆复本按排队顺序留给等待中的预约。每当有复本变为「在馆」时调用。

    返回新进入「到书待取」状态的预约列表。
    """
    hold_days = max(1, setting_int(conn, "hold_days"))
    assigned = []
    while True:
        res = conn.execute(
            """SELECT v.id, v.reader_id, r.name AS reader_name, r.card_no
               FROM reservations v JOIN readers r ON r.id = v.reader_id
               WHERE v.book_id = ? AND v.status = 'waiting'
               ORDER BY v.created_at, v.id LIMIT 1""",
            (book_id,),
        ).fetchone()
        if not res:
            break
        copy = conn.execute(
            "SELECT id, barcode FROM copies WHERE book_id = ? AND status = 'available' ORDER BY id LIMIT 1",
            (book_id,),
        ).fetchone()
        if not copy:
            break
        expires = (today() + timedelta(days=hold_days)).isoformat()
        conn.execute("UPDATE copies SET status = 'reserved' WHERE id = ?", (copy["id"],))
        conn.execute(
            "UPDATE reservations SET status = 'ready', copy_id = ?, ready_at = ?, expires_at = ? WHERE id = ?",
            (copy["id"], ts(), expires, res["id"]),
        )
        assigned.append(
            {
                "reservation_id": res["id"],
                "reader_name": res["reader_name"],
                "card_no": res["card_no"],
                "barcode": copy["barcode"],
                "expires_at": expires,
            }
        )
    return assigned


def _release_hold(conn, res, new_status):
    """结束一条预约；如果它占着一册书，把书放回并留给下一位。"""
    conn.execute(
        "UPDATE reservations SET status = ?, closed_at = ? WHERE id = ?",
        (new_status, ts(), res["id"]),
    )
    if res["status"] == "ready" and res["copy_id"]:
        conn.execute(
            "UPDATE copies SET status = 'available' WHERE id = ? AND status = 'reserved'",
            (res["copy_id"],),
        )
        allocate_holds(conn, res["book_id"])


def expire_holds(conn):
    """到书后超过保留期没来取的预约自动失效。返回失效条数。"""
    rows = conn.execute(
        "SELECT * FROM reservations WHERE status = 'ready' AND expires_at < ?",
        (today().isoformat(),),
    ).fetchall()
    for res in rows:
        _release_hold(conn, res, "expired")
    return len(rows)


def reserve(conn, card_no, book_id, operator=""):
    reader = _reader_by_card(conn, card_no)
    _check_reader_can_circulate(conn, reader, "预约")
    book = conn.execute("SELECT id, title FROM books WHERE id = ?", (book_id,)).fetchone()
    if not book:
        raise LibraryError("图书不存在", 404)

    counts = conn.execute(
        """SELECT SUM(status = 'available') AS available,
                  SUM(status IN ('available', 'loaned', 'reserved')) AS circulating
           FROM copies WHERE book_id = ?""",
        (book_id,),
    ).fetchone()
    if not counts["circulating"]:
        raise LibraryError("这本书没有可流通的复本，无法预约")
    if counts["available"]:
        raise LibraryError("这本书有在馆复本，可以直接借阅，无需预约")

    if conn.execute(
        "SELECT 1 FROM reservations WHERE book_id = ? AND reader_id = ? AND status IN ('waiting', 'ready')",
        (book_id, reader["id"]),
    ).fetchone():
        raise LibraryError("该读者已经预约了这本书")
    if conn.execute(
        """SELECT 1 FROM loans l JOIN copies c ON c.id = l.copy_id
           WHERE l.reader_id = ? AND l.status = 'active' AND c.book_id = ?""",
        (reader["id"], book_id),
    ).fetchone():
        raise LibraryError("该读者正在借阅这本书，不能预约")

    cur = conn.execute(
        "INSERT INTO reservations (book_id, reader_id, created_at) VALUES (?, ?, ?)",
        (book_id, reader["id"], ts()),
    )
    position = conn.execute(
        "SELECT COUNT(*) FROM reservations WHERE book_id = ? AND status = 'waiting'", (book_id,)
    ).fetchone()[0]
    log(conn, operator, "预约", f"{reader['name']}（{reader['card_no']}）预约《{book['title']}》")
    return {"id": cur.lastrowid, "position": position, "title": book["title"], "reader_name": reader["name"]}


def cancel_reservation(conn, reservation_id, operator=""):
    res = conn.execute(
        """SELECT v.*, b.title, r.name AS reader_name
           FROM reservations v JOIN books b ON b.id = v.book_id JOIN readers r ON r.id = v.reader_id
           WHERE v.id = ?""",
        (reservation_id,),
    ).fetchone()
    if not res:
        raise LibraryError("预约记录不存在", 404)
    if res["status"] not in ("waiting", "ready"):
        raise LibraryError("这条预约已经结束，不能取消")
    _release_hold(conn, res, "cancelled")
    log(conn, operator, "取消预约", f"{res['reader_name']} 取消预约《{res['title']}》")


# ---------- 借书 / 还书 / 续借 / 遗失 ----------

def borrow(conn, card_no, barcode, operator=""):
    reader = _reader_by_card(conn, card_no)
    _check_reader_can_circulate(conn, reader, "借书")

    stats = conn.execute(
        """SELECT COUNT(*) AS active, COALESCE(SUM(due_date < ?), 0) AS overdue
           FROM loans WHERE reader_id = ? AND status = 'active'""",
        (today().isoformat(), reader["id"]),
    ).fetchone()
    if stats["overdue"]:
        raise LibraryError(f"读者有 {stats['overdue']} 册图书逾期未还，请先归还")
    if stats["active"] >= reader["max_books"]:
        raise LibraryError(f"已借 {stats['active']} 册，达到「{reader['type_name']}」的借阅上限 {reader['max_books']} 册")

    copy = _copy_by_barcode(conn, barcode)
    if copy["status"] == "reserved":
        hold = conn.execute(
            "SELECT id, reader_id FROM reservations WHERE copy_id = ? AND status = 'ready'",
            (copy["id"],),
        ).fetchone()
        if hold and hold["reader_id"] != reader["id"]:
            raise LibraryError("这册书已为其他预约读者保留，不能外借")
    elif copy["status"] != "available":
        raise LibraryError(f"这册书当前状态为「{COPY_STATUS[copy['status']]}」，不能外借")

    # 读者自己对这本书的预约（到书待取或排队中）随这次借阅完成。
    # 如果为他保留的是另一册，那一册要放回去留给下一位。
    freed_other_copy = False
    for res in conn.execute(
        "SELECT * FROM reservations WHERE book_id = ? AND reader_id = ? AND status IN ('waiting', 'ready')",
        (copy["book_id"], reader["id"]),
    ).fetchall():
        conn.execute(
            "UPDATE reservations SET status = 'fulfilled', closed_at = ? WHERE id = ?", (ts(), res["id"])
        )
        if res["status"] == "ready" and res["copy_id"] and res["copy_id"] != copy["id"]:
            conn.execute(
                "UPDATE copies SET status = 'available' WHERE id = ? AND status = 'reserved'",
                (res["copy_id"],),
            )
            freed_other_copy = True

    due = (today() + timedelta(days=reader["loan_days"])).isoformat()
    cur = conn.execute(
        "INSERT INTO loans (copy_id, reader_id, borrowed_at, due_date, operator) VALUES (?, ?, ?, ?, ?)",
        (copy["id"], reader["id"], ts(), due, operator or ""),
    )
    conn.execute("UPDATE copies SET status = 'loaned' WHERE id = ?", (copy["id"],))
    if freed_other_copy:
        allocate_holds(conn, copy["book_id"])
    log(conn, operator, "借书", f"{reader['name']}（{reader['card_no']}）借《{copy['title']}》{copy['barcode']}")
    return {
        "loan_id": cur.lastrowid,
        "title": copy["title"],
        "barcode": copy["barcode"],
        "reader_name": reader["name"],
        "due_date": due,
    }


def return_copy(conn, barcode, operator="", condition="normal", damage_fee_cents=0):
    copy = _copy_by_barcode(conn, barcode)
    loan = conn.execute(
        "SELECT id FROM loans WHERE copy_id = ? AND status = 'active'", (copy["id"],)
    ).fetchone()
    if not loan:
        raise LibraryError(f"《{copy['title']}》{copy['barcode']} 当前没有借出记录")
    loan = _loan_detail(conn, loan["id"])

    conn.execute("UPDATE loans SET status = 'returned', returned_at = ? WHERE id = ?", (ts(), loan["id"]))

    fine_total = 0
    days, amount = overdue_fine_cents(conn, loan["due_date"], today())
    if amount:
        _add_fine(conn, loan["reader_id"], loan["id"], "overdue", amount, f"《{loan['title']}》逾期 {days} 天")
        fine_total += amount

    holds = []
    if condition == "damaged":
        conn.execute("UPDATE copies SET status = 'damaged' WHERE id = ?", (copy["id"],))
        if damage_fee_cents > 0:
            _add_fine(conn, loan["reader_id"], loan["id"], "damaged", damage_fee_cents, f"《{loan['title']}》损坏赔偿")
            fine_total += damage_fee_cents
    else:
        conn.execute("UPDATE copies SET status = 'available' WHERE id = ?", (copy["id"],))
        holds = allocate_holds(conn, copy["book_id"])

    note = f"，逾期 {days} 天" if days else ""
    if condition == "damaged":
        note += "，图书损坏"
    log(conn, operator, "还书", f"{loan['reader_name']}（{loan['card_no']}）还《{loan['title']}》{copy['barcode']}{note}")
    return {
        "loan_id": loan["id"],
        "title": loan["title"],
        "barcode": copy["barcode"],
        "reader_name": loan["reader_name"],
        "card_no": loan["card_no"],
        "overdue_days": days,
        "fine_cents": fine_total,
        "hold": holds[0] if holds else None,
    }


def renew(conn, loan_id, operator=""):
    loan = _loan_detail(conn, loan_id)
    if loan["status"] != "active":
        raise LibraryError("这册书已经归还，不能续借")
    if loan["due_date"] < today().isoformat():
        raise LibraryError("图书已逾期，不能续借，请先归还")
    if loan["renew_count"] >= loan["max_renewals"]:
        raise LibraryError(f"已续借 {loan['renew_count']} 次，达到上限")
    reader = _reader_by_card(conn, loan["card_no"])
    _check_reader_can_circulate(conn, reader, "续借")
    if conn.execute(
        "SELECT 1 FROM reservations WHERE book_id = ? AND status = 'waiting'", (loan["book_id"],)
    ).fetchone():
        raise LibraryError("这本书有其他读者在排队预约，不能续借")

    due = (date.fromisoformat(loan["due_date"]) + timedelta(days=loan["loan_days"])).isoformat()
    conn.execute(
        "UPDATE loans SET due_date = ?, renew_count = renew_count + 1 WHERE id = ?", (due, loan_id)
    )
    log(conn, operator, "续借", f"{loan['reader_name']}（{loan['card_no']}）续借《{loan['title']}》至 {due}")
    return {"loan_id": loan_id, "title": loan["title"], "due_date": due, "renew_count": loan["renew_count"] + 1}


def mark_lost(conn, loan_id, operator=""):
    """读者报失在借图书：按定价赔偿，逾期部分照常计罚。"""
    loan = _loan_detail(conn, loan_id)
    if loan["status"] != "active":
        raise LibraryError("只有在借的图书才能登记遗失")
    conn.execute("UPDATE loans SET status = 'lost', returned_at = ? WHERE id = ?", (ts(), loan_id))
    conn.execute("UPDATE copies SET status = 'lost' WHERE id = ?", (loan["copy_id"],))

    fine_total = 0
    days, amount = overdue_fine_cents(conn, loan["due_date"], today())
    if amount:
        _add_fine(conn, loan["reader_id"], loan_id, "overdue", amount, f"《{loan['title']}》逾期 {days} 天")
        fine_total += amount
    if loan["price_cents"] > 0:
        _add_fine(conn, loan["reader_id"], loan_id, "lost", loan["price_cents"], f"《{loan['title']}》遗失赔偿")
        fine_total += loan["price_cents"]
    log(conn, operator, "登记遗失", f"{loan['reader_name']}（{loan['card_no']}）遗失《{loan['title']}》{loan['barcode']}")
    return {"loan_id": loan_id, "title": loan["title"], "fine_cents": fine_total}


# ---------- 罚款 ----------

def settle_fine(conn, fine_id, new_status, operator=""):
    fine = conn.execute(
        "SELECT f.*, r.name AS reader_name FROM fines f JOIN readers r ON r.id = f.reader_id WHERE f.id = ?",
        (fine_id,),
    ).fetchone()
    if not fine:
        raise LibraryError("罚款记录不存在", 404)
    if fine["status"] != "unpaid":
        raise LibraryError("这笔罚款已经处理过了")
    conn.execute(
        "UPDATE fines SET status = ?, settled_at = ?, operator = ? WHERE id = ?",
        (new_status, ts(), operator or "", fine_id),
    )
    action = "收缴罚款" if new_status == "paid" else "减免罚款"
    log(conn, operator, action, f"{fine['reader_name']} {fine['amount_cents'] / 100:.2f} 元（{fine['note']}）")


# ---------- 复本条码 / 读者证号生成 ----------

def next_barcode(conn):
    n = conn.execute("SELECT COALESCE(MAX(id), 0) FROM copies").fetchone()[0] + 1
    while True:
        code = f"B{n:06d}"
        if not conn.execute("SELECT 1 FROM copies WHERE barcode = ?", (code,)).fetchone():
            return code
        n += 1


def next_card_no(conn):
    n = conn.execute("SELECT COALESCE(MAX(id), 0) FROM readers").fetchone()[0] + 1
    while True:
        code = f"R{n:06d}"
        if not conn.execute("SELECT 1 FROM readers WHERE card_no = ?", (code,)).fetchone():
            return code
        n += 1


def add_copies(conn, book_id, count=1, location="", barcode=""):
    """给一本书加复本。指定 barcode 时只加一册；否则自动编号加 count 册。"""
    created = []
    barcode = (barcode or "").strip()
    if barcode:
        if conn.execute("SELECT 1 FROM copies WHERE barcode = ?", (barcode,)).fetchone():
            raise LibraryError(f"条码 {barcode} 已存在", 409)
        codes = [barcode]
    else:
        codes = None
    for i in range(1 if codes else count):
        code = codes[i] if codes else next_barcode(conn)
        conn.execute(
            "INSERT INTO copies (book_id, barcode, location, created_at) VALUES (?, ?, ?, ?)",
            (book_id, code, location or "", ts()),
        )
        created.append(code)
    allocate_holds(conn, book_id)
    return created
