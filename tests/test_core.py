"""借还规则的测试。"""
import pytest

from library import core
from library.core import LibraryError


def fines(conn, card_no):
    return [
        dict(r)
        for r in conn.execute(
            "SELECT f.type, f.amount_cents, f.status FROM fines f JOIN readers r ON r.id = f.reader_id "
            "WHERE r.card_no = ? ORDER BY f.id",
            (card_no,),
        )
    ]


def test_borrow_and_return(lib):
    result = core.borrow(lib.conn, lib.amy, lib.barcodes[0])
    assert result["due_date"] == "2026-04-01"  # 3 月 2 日借，学生借期 30 天
    assert lib.copy_status(lib.barcodes[0]) == "loaned"

    back = core.return_copy(lib.conn, lib.barcodes[0])
    assert back["overdue_days"] == 0 and back["fine_cents"] == 0
    assert lib.copy_status(lib.barcodes[0]) == "available"
    assert fines(lib.conn, lib.amy) == []


def test_cannot_borrow_a_loaned_copy(lib):
    core.borrow(lib.conn, lib.amy, lib.solo_barcode)
    with pytest.raises(LibraryError, match="借出"):
        core.borrow(lib.conn, lib.bob, lib.solo_barcode)


def test_unknown_card_or_barcode(lib):
    with pytest.raises(LibraryError) as e:
        core.borrow(lib.conn, "NOPE", lib.solo_barcode)
    assert e.value.status == 404
    with pytest.raises(LibraryError) as e:
        core.borrow(lib.conn, lib.amy, "NOPE")
    assert e.value.status == 404


def test_quota_limit(lib):
    _, codes = lib.add_book("很多册", 1000, 6)
    for code in codes[:5]:
        core.borrow(lib.conn, lib.amy, code)
    with pytest.raises(LibraryError, match="借阅上限"):
        core.borrow(lib.conn, lib.amy, codes[5])


def test_inactive_or_expired_reader_cannot_borrow(lib):
    lib.conn.execute("UPDATE readers SET status = 'lost' WHERE card_no = ?", (lib.amy,))
    with pytest.raises(LibraryError, match="挂失"):
        core.borrow(lib.conn, lib.amy, lib.solo_barcode)
    lib.conn.execute("UPDATE readers SET expire_date = '2026-03-01' WHERE card_no = ?", (lib.bob,))
    with pytest.raises(LibraryError, match="过期"):
        core.borrow(lib.conn, lib.bob, lib.solo_barcode)


def test_overdue_return_creates_fine_and_blocks_borrowing(lib, clock):
    core.borrow(lib.conn, lib.amy, lib.barcodes[0])
    clock.forward(35)  # 借期 30 天，逾期 5 天

    with pytest.raises(LibraryError, match="逾期未还"):
        core.borrow(lib.conn, lib.amy, lib.solo_barcode)

    back = core.return_copy(lib.conn, lib.barcodes[0])
    assert back["overdue_days"] == 5
    assert back["fine_cents"] == 100  # 5 天 × 0.20 元
    assert fines(lib.conn, lib.amy) == [{"type": "overdue", "amount_cents": 100, "status": "unpaid"}]

    # 有未缴罚款时不能再借；缴清后恢复
    with pytest.raises(LibraryError, match="未缴罚款"):
        core.borrow(lib.conn, lib.amy, lib.solo_barcode)
    fine_id = lib.conn.execute("SELECT id FROM fines").fetchone()["id"]
    core.settle_fine(lib.conn, fine_id, "paid", "馆员")
    core.borrow(lib.conn, lib.amy, lib.solo_barcode)

    with pytest.raises(LibraryError, match="已经处理过"):
        core.settle_fine(lib.conn, fine_id, "waived", "馆员")


def test_fine_is_capped(lib, clock):
    core.borrow(lib.conn, lib.amy, lib.barcodes[0])
    clock.forward(30 + 400)  # 400 天 × 0.20 = 80 元，超过 50 元上限
    assert core.return_copy(lib.conn, lib.barcodes[0])["fine_cents"] == 5000

    lib.conn.execute("UPDATE settings SET value = '0' WHERE key = 'fine_cap_cents'")  # 0 = 不封顶
    core.settle_fine(lib.conn, 1, "paid")
    core.borrow(lib.conn, lib.amy, lib.barcodes[1])
    clock.forward(30 + 400)
    assert core.return_copy(lib.conn, lib.barcodes[1])["fine_cents"] == 8000


def test_renew_rules(lib, clock):
    loan_id = core.borrow(lib.conn, lib.amy, lib.barcodes[0])["loan_id"]
    assert core.renew(lib.conn, loan_id)["due_date"] == "2026-05-01"  # 在原应还日上顺延 30 天
    with pytest.raises(LibraryError, match="达到上限"):
        core.renew(lib.conn, loan_id)

    other = core.borrow(lib.conn, lib.bob, lib.barcodes[1])["loan_id"]
    clock.forward(31)
    with pytest.raises(LibraryError, match="已逾期"):
        core.renew(lib.conn, other)


def test_cannot_renew_when_others_are_waiting(lib):
    loan_id = core.borrow(lib.conn, lib.amy, lib.solo_barcode)["loan_id"]
    core.reserve(lib.conn, lib.bob, lib.solo)
    with pytest.raises(LibraryError, match="排队预约"):
        core.renew(lib.conn, loan_id)


def test_reservation_rules(lib):
    with pytest.raises(LibraryError, match="直接借阅"):
        core.reserve(lib.conn, lib.bob, lib.solo)  # 有在馆复本时不必预约
    core.borrow(lib.conn, lib.amy, lib.solo_barcode)
    with pytest.raises(LibraryError, match="正在借阅"):
        core.reserve(lib.conn, lib.amy, lib.solo)
    assert core.reserve(lib.conn, lib.bob, lib.solo)["position"] == 1
    assert core.reserve(lib.conn, lib.cat, lib.solo)["position"] == 2
    with pytest.raises(LibraryError, match="已经预约"):
        core.reserve(lib.conn, lib.bob, lib.solo)


def test_returned_copy_is_held_for_first_in_queue(lib):
    core.borrow(lib.conn, lib.amy, lib.solo_barcode)
    core.reserve(lib.conn, lib.bob, lib.solo)
    core.reserve(lib.conn, lib.cat, lib.solo)

    back = core.return_copy(lib.conn, lib.solo_barcode)
    assert back["hold"]["card_no"] == lib.bob
    assert back["hold"]["expires_at"] == "2026-03-05"  # 保留 3 天
    assert lib.copy_status(lib.solo_barcode) == "reserved"

    # 排在后面的人和没预约的人都借不走
    with pytest.raises(LibraryError, match="保留"):
        core.borrow(lib.conn, lib.cat, lib.solo_barcode)
    with pytest.raises(LibraryError, match="保留"):
        core.borrow(lib.conn, lib.amy, lib.solo_barcode)

    core.borrow(lib.conn, lib.bob, lib.solo_barcode)
    statuses = [r["status"] for r in lib.conn.execute("SELECT status FROM reservations ORDER BY id")]
    assert statuses == ["fulfilled", "waiting"]


def test_expired_hold_passes_to_next_reader(lib, clock):
    core.borrow(lib.conn, lib.amy, lib.solo_barcode)
    core.reserve(lib.conn, lib.bob, lib.solo)
    core.reserve(lib.conn, lib.cat, lib.solo)
    core.return_copy(lib.conn, lib.solo_barcode)

    clock.forward(3)
    assert core.expire_holds(lib.conn) == 0  # 保留期最后一天仍然有效
    clock.forward(1)
    assert core.expire_holds(lib.conn) == 1
    rows = lib.conn.execute("SELECT status FROM reservations ORDER BY id").fetchall()
    assert [r["status"] for r in rows] == ["expired", "ready"]
    core.borrow(lib.conn, lib.cat, lib.solo_barcode)


def test_cancel_hold_releases_copy(lib):
    core.borrow(lib.conn, lib.amy, lib.solo_barcode)
    res_id = core.reserve(lib.conn, lib.bob, lib.solo)["id"]
    core.return_copy(lib.conn, lib.solo_barcode)
    core.cancel_reservation(lib.conn, res_id)
    assert lib.copy_status(lib.solo_barcode) == "available"
    with pytest.raises(LibraryError, match="已经结束"):
        core.cancel_reservation(lib.conn, res_id)


def test_new_copy_goes_to_waiting_reader(lib):
    core.borrow(lib.conn, lib.amy, lib.solo_barcode)
    core.reserve(lib.conn, lib.bob, lib.solo)
    (new_code,) = core.add_copies(lib.conn, lib.solo, 1)
    assert lib.copy_status(new_code) == "reserved"


def test_borrowing_another_copy_frees_the_held_one(lib):
    """读者有一册到书待取，却借走了同一本书的另一册：原先保留的那册要放回去。"""
    a, b = lib.barcodes
    core.borrow(lib.conn, lib.amy, a)
    core.borrow(lib.conn, lib.bob, b)
    core.reserve(lib.conn, lib.cat, lib.book)
    core.return_copy(lib.conn, a)  # a 为丙保留
    core.return_copy(lib.conn, b)  # b 在馆
    assert (lib.copy_status(a), lib.copy_status(b)) == ("reserved", "available")
    core.borrow(lib.conn, lib.cat, b)
    assert (lib.copy_status(a), lib.copy_status(b)) == ("available", "loaned")


def test_lost_book_charges_price(lib, clock):
    loan_id = core.borrow(lib.conn, lib.amy, lib.solo_barcode)["loan_id"]
    clock.forward(32)
    result = core.mark_lost(lib.conn, loan_id)
    assert result["fine_cents"] == 8800 + 40  # 定价 + 逾期 2 天
    assert lib.copy_status(lib.solo_barcode) == "lost"
    assert [f["type"] for f in fines(lib.conn, lib.amy)] == ["overdue", "lost"]
    with pytest.raises(LibraryError):
        core.mark_lost(lib.conn, loan_id)


def test_damaged_return(lib):
    core.borrow(lib.conn, lib.amy, lib.solo_barcode)
    core.reserve(lib.conn, lib.bob, lib.solo)
    back = core.return_copy(lib.conn, lib.solo_barcode, condition="damaged", damage_fee_cents=1500)
    assert back["fine_cents"] == 1500 and back["hold"] is None  # 坏书不会留给预约读者
    assert lib.copy_status(lib.solo_barcode) == "damaged"


def test_one_active_loan_per_copy_is_enforced_by_the_database(lib):
    import sqlite3

    core.borrow(lib.conn, lib.amy, lib.solo_barcode)
    with pytest.raises(sqlite3.IntegrityError):
        lib.conn.execute(
            "INSERT INTO loans (copy_id, reader_id, borrowed_at, due_date) "
            "SELECT copy_id, reader_id, borrowed_at, due_date FROM loans"
        )
