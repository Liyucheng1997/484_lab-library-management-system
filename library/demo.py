"""示例数据：一批图书、读者，以及用真实借还规则「模拟」出来的两个多月流通记录。

书名、作者、出版社是真实的；ISBN 是演示用的占位编号，定价和索书号仅供参考，
读者姓名和电话都是虚构的。
"""
import random
from datetime import datetime, time, timedelta

from . import core
from .core import LibraryError

# 书名, 作者, 出版社, 出版年, 分类号, 索书号, 定价(元), 复本数, 热度
BOOKS = [
    ("活着", "余华", "作家出版社", 2012, "I", "I247.57/1", 35, 3, 9),
    ("三体", "刘慈欣", "重庆出版社", 2008, "I", "I247.55/2", 38, 2, 10),
    ("平凡的世界", "路遥", "北京十月文艺出版社", 2017, "I", "I247.57/3", 108, 3, 7),
    ("围城", "钱锺书", "人民文学出版社", 1991, "I", "I246.5/4", 39, 2, 6),
    ("红楼梦", "曹雪芹", "人民文学出版社", 2008, "I", "I242.47/5", 59.7, 3, 5),
    ("百年孤独", "加西亚·马尔克斯", "南海出版公司", 2011, "I", "I775.45/6", 55, 2, 8),
    ("解忧杂货店", "东野圭吾", "南海出版公司", 2014, "I", "I313.45/7", 39.5, 2, 9),
    ("白夜行", "东野圭吾", "南海出版公司", 2013, "I", "I313.45/8", 39.5, 2, 7),
    ("小王子", "圣埃克苏佩里", "人民文学出版社", 2003, "I", "I565.88/9", 22, 3, 6),
    ("明朝那些事儿", "当年明月", "浙江人民出版社", 2017, "K", "K248.09/1", 358.2, 2, 7),
    ("万历十五年", "黄仁宇", "生活·读书·新知三联书店", 1997, "K", "K248.3/2", 26, 2, 5),
    ("人类简史", "尤瓦尔·赫拉利", "中信出版社", 2014, "K", "K02/3", 68, 2, 8),
    ("枪炮、病菌与钢铁", "贾雷德·戴蒙德", "上海译文出版社", 2016, "K", "K02/4", 45, 2, 4),
    ("乡土中国", "费孝通", "人民出版社", 2008, "C", "C912.82/1", 36, 2, 5),
    ("算法导论", "Thomas H. Cormen 等", "机械工业出版社", 2013, "T", "TP301.6/1", 128, 2, 6),
    ("深入理解计算机系统", "Randal E. Bryant 等", "机械工业出版社", 2016, "T", "TP3/2", 139, 2, 5),
    ("Python编程：从入门到实践", "Eric Matthes", "人民邮电出版社", 2020, "T", "TP312.8/3", 109.8, 3, 8),
    ("设计模式：可复用面向对象软件的基础", "Erich Gamma 等", "机械工业出版社", 2019, "T", "TP311.5/4", 79, 2, 4),
    ("代码大全", "Steve McConnell", "电子工业出版社", 2011, "T", "TP311.5/5", 148, 1, 4),
    ("数学之美", "吴军", "人民邮电出版社", 2020, "T", "TP391/6", 69, 2, 6),
    ("经济学原理", "N. 格里高利·曼昆", "北京大学出版社", 2015, "F", "F0/1", 128, 2, 5),
    ("国富论", "亚当·斯密", "商务印书馆", 2015, "F", "F091.33/2", 78, 1, 3),
    ("时间简史", "史蒂芬·霍金", "湖南科学技术出版社", 2010, "P", "P159/1", 45, 2, 6),
    ("宇宙", "卡尔·萨根", "吉林人民出版社", 2011, "P", "P1/2", 48, 1, 3),
    ("从一到无穷大", "乔治·伽莫夫", "科学出版社", 2002, "N", "N49/1", 29, 2, 4),
    ("物种起源", "达尔文", "商务印书馆", 1995, "Q", "Q111.2/1", 36, 1, 3),
    ("昆虫记", "法布尔", "作家出版社", 2009, "Q", "Q96/2", 29, 2, 4),
    ("寂静的春天", "蕾切尔·卡森", "上海译文出版社", 2008, "X", "X/1", 28, 1, 3),
    ("苏菲的世界", "乔斯坦·贾德", "作家出版社", 2007, "B", "B/1", 38, 2, 5),
    ("中国哲学简史", "冯友兰", "北京大学出版社", 2013, "B", "B2/2", 38, 2, 4),
    ("艺术的故事", "E. H. 贡布里希", "广西美术出版社", 2008, "J", "J110.9/1", 280, 1, 3),
    ("现代汉语词典", "中国社会科学院语言研究所词典编辑室", "商务印书馆", 2016, "H", "H164/1", 109, 2, 2),
    ("孙子兵法", "孙武", "中华书局", 2011, "E", "E892.25/1", 22, 1, 3),
    ("黄帝内经", "佚名", "中华书局", 2010, "R", "R221/1", 68, 1, 2),
    ("资本论", "马克思", "人民出版社", 2004, "A", "A123/1", 138, 1, 2),
    ("给教师的建议", "苏霍姆林斯基", "教育科学出版社", 1984, "G", "G40/1", 36, 2, 3),
    ("论法的精神", "孟德斯鸠", "商务印书馆", 2012, "D", "D909/1", 98, 1, 2),
]

LOCATIONS = {
    "I": "二楼 文学区", "K": "二楼 历史区", "T": "三楼 科技区", "F": "三楼 经管区",
    "P": "三楼 自然科学区", "N": "三楼 自然科学区", "Q": "三楼 自然科学区",
}

# 姓名, 性别, 类型, 借书积极度, 是否拖拉
READERS = [
    ("张晓明", "男", "学生", 8, False),
    ("李思雨", "女", "学生", 9, False),
    ("王建国", "男", "教师", 6, False),
    ("陈静", "女", "教师", 7, False),
    ("刘洋", "男", "学生", 7, True),
    ("赵敏", "女", "普通读者", 5, False),
    ("孙浩然", "男", "学生", 6, False),
    ("周婷", "女", "学生", 8, False),
    ("吴磊", "男", "普通读者", 4, True),
    ("郑雅琪", "女", "学生", 6, False),
    ("冯志强", "男", "普通读者", 3, False),
    ("林可欣", "女", "学生", 7, False),
    ("何子轩", "男", "学生", 5, False),
    ("许文静", "女", "教师", 4, False),
]


def _placeholder_isbn(n):
    """生成校验位正确、但并非真实出版物的 13 位占位 ISBN。"""
    digits = f"978700000{n:03d}"
    total = sum(int(d) * (1 if i % 2 == 0 else 3) for i, d in enumerate(digits))
    return digits + str((10 - total % 10) % 10)


def load_demo(conn, days=75, seed=484):
    """写入示例数据。只能在还没有任何图书和读者时使用。"""
    if conn.execute("SELECT COUNT(*) FROM books").fetchone()[0] or conn.execute(
        "SELECT COUNT(*) FROM readers"
    ).fetchone()[0]:
        raise LibraryError("已经有图书或读者数据了，不能再载入示例数据", 409)

    rng = random.Random(seed)
    real_now = core.now
    end = real_now()
    clock = [datetime.combine(end.date() - timedelta(days=days), time(9, 0))]
    core.now = lambda: clock[0]
    op = "示例数据"
    try:
        categories = {r["code"]: r["id"] for r in conn.execute("SELECT id, code FROM categories")}
        types = {r["name"]: r["id"] for r in conn.execute("SELECT id, name FROM reader_types")}

        books = []  # (book_id, 热度)
        for i, (title, author, publisher, year, code, call_no, price, copies, heat) in enumerate(BOOKS, start=1):
            book_id = conn.execute(
                """INSERT INTO books (isbn, title, author, publisher, publish_year, category_id, call_number,
                                      price_cents, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (_placeholder_isbn(i), title, author, publisher, year, categories.get(code), call_no,
                 round(price * 100), core.ts()),
            ).lastrowid
            core.add_copies(conn, book_id, copies, LOCATIONS.get(code, "一楼 综合区"))
            books.append((book_id, heat))

        readers = []  # (card_no, 积极度, 拖拉)
        for i, (name, gender, type_name, eagerness, lazy) in enumerate(READERS, start=1):
            card_no = core.next_card_no(conn)
            conn.execute(
                """INSERT INTO readers (card_no, name, gender, phone, type_id, registered_at, expire_date)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (card_no, name, gender, f"138-0000-{1000 + i}", types.get(type_name) or next(iter(types.values())),
                 core.today().isoformat(), (end.date() + timedelta(days=rng.randint(200, 700))).isoformat()),
            )
            readers.append((card_no, eagerness, lazy))
        lazy_cards = {c for c, _, lazy in readers if lazy}

        def tick():
            clock[0] = min(clock[0] + timedelta(minutes=rng.randint(4, 30)), end)

        for offset in range(days, -1, -1):
            day = end.date() - timedelta(days=offset)
            start = datetime.combine(day, time(9, 0))
            clock[0] = min(start, end) if offset else max(datetime.combine(day, time(0, 5)), end - timedelta(hours=3))
            core.expire_holds(conn)

            # 还书（偶尔先续借）
            for loan in conn.execute(
                """SELECT l.id, l.due_date, l.borrowed_at, l.renew_count, c.barcode, r.card_no
                   FROM loans l JOIN copies c ON c.id = l.copy_id JOIN readers r ON r.id = l.reader_id
                   WHERE l.status = 'active'"""
            ).fetchall():
                lazy = loan["card_no"] in lazy_cards
                left = (datetime.fromisoformat(loan["due_date"]).date() - day).days
                held = (day - datetime.fromisoformat(loan["borrowed_at"]).date()).days
                if held < 3:
                    continue
                if left < 0:
                    p = 0.03 if lazy else 0.45
                elif left <= 4:
                    p = 0.08 if lazy else 0.3
                    if not lazy and loan["renew_count"] == 0 and rng.random() < 0.08:
                        try:
                            tick()
                            core.renew(conn, loan["id"], op)
                        except LibraryError:
                            pass
                        continue
                else:
                    p = 0.02 if lazy else 0.07
                if rng.random() < p:
                    tick()
                    core.return_copy(conn, loan["barcode"], op)

            # 缴罚款
            for fine in conn.execute(
                "SELECT f.id, r.card_no FROM fines f JOIN readers r ON r.id = f.reader_id WHERE f.status = 'unpaid'"
            ).fetchall():
                if rng.random() < (0.04 if fine["card_no"] in lazy_cards else 0.5):
                    tick()
                    core.settle_fine(conn, fine["id"], "paid", op)

            # 预约到书的读者来取书
            for hold in conn.execute(
                """SELECT r.card_no, c.barcode FROM reservations v
                   JOIN readers r ON r.id = v.reader_id JOIN copies c ON c.id = v.copy_id
                   WHERE v.status = 'ready'"""
            ).fetchall():
                if rng.random() < 0.55:
                    try:
                        tick()
                        core.borrow(conn, hold["card_no"], hold["barcode"], op)
                    except LibraryError:
                        pass

            # 新借书；想借的书没有在馆复本时，有一定概率去预约
            for _ in range(rng.randint(2, 7) if day.weekday() < 5 else rng.randint(4, 10)):
                card_no = rng.choices([r[0] for r in readers], weights=[r[1] for r in readers])[0]
                book_id = rng.choices([b[0] for b in books], weights=[b[1] for b in books])[0]
                copy = conn.execute(
                    "SELECT barcode FROM copies WHERE book_id = ? AND status = 'available' LIMIT 1", (book_id,)
                ).fetchone()
                try:
                    tick()
                    if copy:
                        core.borrow(conn, card_no, copy["barcode"], op)
                    elif rng.random() < 0.4:
                        core.reserve(conn, card_no, book_id, op)
                except LibraryError:
                    pass

            # 中途有一位读者报失一本书
            if offset == days // 3:
                loan = conn.execute("SELECT id FROM loans WHERE status = 'active' ORDER BY id LIMIT 1").fetchone()
                if loan:
                    tick()
                    core.mark_lost(conn, loan["id"], op)
    finally:
        core.now = real_now
    core.log(conn, op, "载入示例数据", f"{len(BOOKS)} 种图书、{len(READERS)} 位读者")
