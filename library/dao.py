# -*- coding: utf-8 -*-
"""library/dao.py —— 图书库数据访问层：只写针对 library_db 的 SQL"""

# ==================== 区域 1：导入与常量 ====================

from core.db import query_all, query_one, execute
# 本层只用这三件套；事务由 service 用 core.db.transaction() 开，再把游标传进来

DB = 'library_db'
# 本库专用库名。db.py 的每个执行器都支持 database 参数，所以一行不同就能连另一个库

BORROW_STATUS = {1: '在借', 2: '已还', 3: '逾期未还', 4: '丢失'}
# 状态中文，界面直接用


# ==================== 区域 2：分类与图书 ====================

def list_categories():
    """取全部分类，下拉框用"""
    return query_all("SELECT id, name FROM category ORDER BY id", database=DB)
    # database=DB 指定连哪个库；不传就会落到默认的 school_db

def _book_where(keyword='', category_id=None, only_available=False):
    """拼图书列表的 WHERE 片段"""
    where = []
    params = []
    if keyword:
        where.append("(b.title LIKE %s OR b.author LIKE %s OR b.isbn LIKE %s)")
        # 书名、作者、ISBN 三个都能搜
        kw = '%' + keyword + '%'
        params += [kw, kw, kw]
        # 三个占位符 → 三份同样的值
    if category_id:
        where.append("b.category_id = %s")
        params.append(category_id)
    if only_available:
        where.append("b.stock_available > 0")
        # 只列还有库存的书；这条件没有值，不用加 params
    return (' AND '.join(where) if where else '1=1'), params

def count_books(keyword='', category_id=None, only_available=False):
    """统计图书总数"""
    where_sql, params = _book_where(keyword, category_id, only_available)
    sql = "SELECT COUNT(*) AS total FROM book b WHERE " + where_sql
    row = query_one(sql, params, database=DB)
    return row['total'] if row else 0

def search_books(keyword='', category_id=None, only_available=False, page=1, size=20):
    """分页取图书列表"""
    where_sql, params = _book_where(keyword, category_id, only_available)
    offset = (page - 1) * size
    sql = ("SELECT b.id, b.isbn, b.title, b.author, b.publisher, b.price, "
           "b.stock_total, b.stock_available, c.name AS category_name "
           "FROM book b JOIN category c ON c.id = b.category_id "
           "WHERE " + where_sql +
           " ORDER BY b.id LIMIT %s OFFSET %s")
    params = params + [size, offset]
    return query_all(sql, params, database=DB)

def get_book(book_id):
    """按主键取一本书"""
    return query_one("SELECT * FROM book WHERE id = %s", [book_id], database=DB)
    # SELECT * 在这里可以用：是本层内部按 id 取整行，不用于界面输出
def list_admins():
    """取全部管理员，借书时选经办人"""
    return query_all("SELECT id, admin_no, name FROM admin ORDER BY admin_no", database=DB)


# ==================== 区域 3：读者 ====================

def list_readers(keyword=''):
    """读者列表，借书时给下拉框/搜索用"""
    sql = ("SELECT id, reader_no, name, reader_type, max_borrow, status "
           "FROM reader")
    params = []
    if keyword:
        sql += " WHERE reader_no LIKE %s OR name LIKE %s"
        # 注意 OR 两侧要各自完整，这里没有其他条件，所以不加括号也安全
        kw = '%' + keyword + '%'
        params += [kw, kw]
    sql += " ORDER BY reader_no"
    return query_all(sql, params, database=DB)

def get_reader_by_no(reader_no):
    """按读者号取一个读者"""
    return query_one("SELECT * FROM reader WHERE reader_no = %s",
                     [reader_no], database=DB)


def get_reader_by_id(reader_id):
    """按主键取一个读者"""
    return query_one("SELECT * FROM reader WHERE id = %s", [reader_id], database=DB)


# ==================== 区域 4：借阅记录查询 ====================

def _borrow_where(reader_no=None, status=None):
    """拼借阅列表条件"""
    where = []
    params = []
    if reader_no:
        where.append("r.reader_no = %s")
        params.append(reader_no)
    if status:
        where.append("b.status = %s")
        params.append(status)
    return (' AND '.join(where) if where else '1=1'), params

def count_borrows(reader_no=None, status=None):
    """统计借阅记录数"""
    where_sql, params = _borrow_where(reader_no, status)
    sql = ("SELECT COUNT(*) AS total FROM borrow b "
           "JOIN reader r ON r.id = b.reader_id WHERE " + where_sql)
    row = query_one(sql, params, database=DB)
    return row['total'] if row else 0

def search_borrows(reader_no=None, status=None, page=1, size=20):
    """分页取借阅记录，带书名与读者名"""
    where_sql, params = _borrow_where(reader_no, status)
    offset = (page - 1) * size
    sql = ("SELECT b.id, b.book_id, b.reader_id, b.borrow_date, b.due_date, "
           "b.return_date, b.status, b.fine, b.renew_count, "
           "bk.title, r.reader_no, r.name AS reader_name, a.name AS admin_name "
           "FROM borrow b "
           "JOIN book bk ON bk.id = b.book_id "
           "JOIN reader r ON r.id = b.reader_id "
           "LEFT JOIN admin a ON a.id = b.admin_id "
           # LEFT JOIN admin：自助借书时 admin_id 为 NULL，不能把整行过滤掉
           "WHERE " + where_sql +
           " ORDER BY b.borrow_date DESC, b.id DESC LIMIT %s OFFSET %s")
           # 按借出日期倒序，最新的在最上面
    params = params + [size, offset]
    return query_all(sql, params, database=DB)

def list_overdue():
    """逾期清单：视图 v_overdue 补上联系方式、借出日期、续借次数"""
    sql = ("SELECT v.borrow_id, v.title, v.reader_no, v.reader_name, v.due_date, "
           "v.overdue_days, v.fine_est, b.borrow_date, b.renew_count, "
           "r.phone, r.reader_type "
           "FROM v_overdue v "
           "JOIN borrow b ON b.id = v.borrow_id "
           "JOIN reader r ON r.reader_no = v.reader_no "
           "ORDER BY v.overdue_days DESC, v.borrow_id")
    return query_all(sql, database=DB)


# ==================== 区域 7：统计报表 ====================

def category_stats():
    """按分类统计：品种数、馆藏册数、可借册数、在借册数"""
    sql = ("SELECT c.id, c.name, "
           "COUNT(b.id) AS kinds, "
           "COALESCE(SUM(b.stock_total), 0) AS total, "
           "COALESCE(SUM(b.stock_available), 0) AS avail, "
           "COALESCE(SUM(b.stock_total - b.stock_available), 0) AS out_cnt "
           "FROM category c LEFT JOIN book b ON b.category_id = c.id "
           "GROUP BY c.id, c.name ORDER BY total DESC, c.id")
    return query_all(sql, database=DB)


def borrow_times_by_category():
    """每个分类累计被借出的次数（含已还），用来算借阅热度"""
    sql = ("SELECT b.category_id, COUNT(*) AS times FROM borrow bo "
           "JOIN book b ON b.id = bo.book_id GROUP BY b.category_id")
    return query_all(sql, database=DB)


def top_books(limit=10):
    """借阅次数最多的图书"""
    sql = ("SELECT bk.id, bk.title, COUNT(*) AS times, "
           "COUNT(DISTINCT bo.reader_id) AS readers "
           "FROM borrow bo JOIN book bk ON bk.id = bo.book_id "
           "GROUP BY bk.id, bk.title ORDER BY times DESC, readers DESC, bk.id LIMIT %s")
    return query_all(sql, [limit], database=DB)


def reader_stats():
    """按读者类型统计人数与当前在借册数"""
    sql = ("SELECT r.reader_type, COUNT(*) AS readers, "
           "COALESCE(SUM(CASE WHEN b.status IN (1,3) THEN 1 ELSE 0 END), 0) AS active "
           "FROM reader r LEFT JOIN borrow b ON b.reader_id = r.id "
           "GROUP BY r.reader_type ORDER BY r.reader_type")
    return query_all(sql, database=DB)


def active_loan_total():
    """当前在借 + 逾期的总册数"""
    row = query_one("SELECT COUNT(*) AS n FROM borrow WHERE status IN (1,3)", database=DB)
    return row['n'] if row else 0


def fine_total():
    """已归还记录上累计收取的罚金"""
    row = query_one("SELECT COALESCE(SUM(fine), 0) AS n FROM borrow WHERE status = 2",
                    database=DB)
    return row['n'] if row else 0


# ==================== 区域 5：事务内的四条语句（接收 cur） ====================
# 为什么要把 cur 传进来：事务必须落在同一条连接上，
# 所以 service 里 with transaction() as conn 之后，只能在这条连接的游标上执行所有语句。
# 这也是同一个事务为什么不能“再调一个会自己拿连接的函数”——那会跑到另一条连接去，事务就断了。

def lock_book(cur, book_id):
    """第 1 步：锁住图书行并读库存"""
    cur.execute("SELECT stock_available, title FROM book WHERE id = %s FOR UPDATE", (book_id,))
    # FOR UPDATE：给这一行加排他锁，别的事务读到/改到这一行时只能等
    # 不加它，两个人同时读到“还剩 1 本”，就会各扣一次，超卖
    return cur.fetchone()

def reader_state(cur, reader_id):
    """第 2 步：取读者状态、可借上限、读者类型"""
    cur.execute("SELECT status, max_borrow, reader_type FROM reader WHERE id = %s", (reader_id,))
    return cur.fetchone()


def active_count(cur, reader_id):
    """第 2 步续：数这个读者当前未归还的数量"""
    cur.execute("SELECT COUNT(*) AS n FROM borrow "
                "WHERE reader_id = %s AND status IN (1,3)", (reader_id,))
                # 在借和逾期未还都占着他的可借额度
    return cur.fetchone()['n']

def insert_borrow(cur, book_id, reader_id, admin_id, days):
    """第 3 步：写借阅记录"""
    cur.execute("INSERT INTO borrow (book_id, reader_id, admin_id, borrow_date, "
                "due_date, status) VALUES (%s, %s, %s, CURDATE(), "
                "DATE_ADD(CURDATE(), INTERVAL %s DAY), 1)",
                (book_id, reader_id, admin_id, days))
                # CURDATE() 在数据库端取今天，避免客户端时区与数据库不一致

def dec_stock(cur, book_id):
    """第 3 步续：扣减可借数量"""
    cur.execute("UPDATE book SET stock_available = stock_available - 1 "
                "WHERE id = %s", (book_id,))


# ==================== 区域 6：还书、新增 ====================

def do_return(borrow_id):
    """调用存储过程还书：改状态 + 算罚金 + 加库存，一次完成"""
    return execute("CALL sp_return_book(%s)", [borrow_id], database=DB)
    # 存储过程内部自带 FOR UPDATE 和三条语句，调用方只能整体成功或整体失败

def add_book(isbn, title, author, publisher, category_id, price, stock_total):
    """新增图书，可借数量初始等于总量"""
    sql = ("INSERT INTO book (isbn, title, author, publisher, category_id, "
           "price, stock_total, stock_available) "
           "VALUES (%s, %s, %s, %s, %s, %s, %s, %s)")
    return execute(sql, [isbn, title, author, publisher, category_id,
                         price, stock_total, stock_total], database=DB)
    # stock_total 传两次：总量和初始可借数量是同一个值

def add_reader(reader_no, name, reader_type, max_borrow, phone):
    """新增读者；学生默认可借 5 本，教师 10 本"""
    sql = ("INSERT INTO reader (reader_no, name, reader_type, max_borrow, phone) "
           "VALUES (%s, %s, %s, %s, %s)")
    return execute(sql, [reader_no, name, reader_type, max_borrow, phone], database=DB)
def get_borrow(borrow_id):
    """按借阅编号取一条记录，还书前校验状态用"""
    return query_one("SELECT * FROM borrow WHERE id = %s", [borrow_id], database=DB)


def list_due_soon(reader_no=None, days=3):
    """即将到期（含今天）：status=1 且应还日期在未来 days 天内"""
    sql = ("SELECT b.id, b.book_id, b.reader_id, b.borrow_date, b.due_date, b.status, "
           "DATEDIFF(b.due_date, CURDATE()) AS left_days, "
           "bk.title, r.reader_no, r.name AS reader_name "
           "FROM borrow b JOIN book bk ON bk.id = b.book_id "
           "JOIN reader r ON r.id = b.reader_id "
           "WHERE b.status = 1 "
           "AND b.due_date BETWEEN CURDATE() AND DATE_ADD(CURDATE(), INTERVAL %s DAY)")
    params = [days]
    if reader_no:
        sql += " AND r.reader_no = %s"
        params.append(reader_no)
    sql += " ORDER BY b.due_date, b.id"
    return query_all(sql, params, database=DB)


def monthly_borrows(months=12):
    """按月统计借出次数，最近 months 个月"""
    sql = ("SELECT DATE_FORMAT(borrow_date, '%%Y-%%m') AS ym, COUNT(*) AS n "
           "FROM borrow GROUP BY ym ORDER BY ym DESC LIMIT %s")
    rows = query_all(sql, [months], database=DB)
    return list(reversed(rows))
    # SQL 按月份倒序取最近 N 个月，再反转成时间正序，画图从左到右


# ==================== 区域 8：续借与预约 ====================

def extend_due(borrow_id, days=7):
    """续借：应还日期往后推 days 天，续借次数 +1"""
    sql = ("UPDATE borrow SET due_date = DATE_ADD(due_date, INTERVAL %s DAY), "
           "renew_count = renew_count + 1 WHERE id = %s")
    return execute(sql, [days, borrow_id], database=DB)


def list_reserves(reader_no=None, status=None):
    """预约列表：可按读者号、状态过滤"""
    sql = ("SELECT r.id, r.book_id, r.reader_id, r.status, r.created_at, "
           "b.title, rd.reader_no, rd.name AS reader_name, b.stock_available "
           "FROM reserve r "
           "JOIN book b ON b.id = r.book_id "
           "JOIN reader rd ON rd.id = r.reader_id WHERE 1=1")
    params = []
    if reader_no:
        sql += " AND rd.reader_no = %s"
        params.append(reader_no)
    if status in (1, 2, 3):
        sql += " AND r.status = %s"
        params.append(status)
    sql += " ORDER BY r.created_at DESC, r.id DESC"
    return query_all(sql, params, database=DB)


def add_reserve(book_id, reader_id):
    """新增一条预约（待取状态）"""
    return execute("INSERT INTO reserve (book_id, reader_id, status) VALUES (%s, %s, 1)",
                   [book_id, reader_id], database=DB)


def cancel_reserve(reserve_id):
    """取消预约：状态置 2"""
    return execute("UPDATE reserve SET status = 2 WHERE id = %s AND status = 1",
                   [reserve_id], database=DB)


def fill_reserve(book_id, reader_id):
    """借到书之后把待取预约标成已满足（3）"""
    return execute("UPDATE reserve SET status = 3 WHERE book_id = %s "
                   "AND reader_id = %s AND status = 1",
                   [book_id, reader_id], database=DB)


def pending_reserve_count(book_id, reader_id):
    """该读者在这本书上有没有待取预约"""
    row = query_one("SELECT COUNT(*) AS n FROM reserve WHERE book_id = %s "
                    "AND reader_id = %s AND status = 1", [book_id, reader_id], database=DB)
    return row['n'] if row else 0
