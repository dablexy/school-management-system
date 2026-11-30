# -*- coding: utf-8 -*-
"""library/service.py —— 图书库业务层：借还事务、校验、错误翻译"""

# ==================== 区域 1：导入与常量 ====================

from core.db import transaction
# 借书、还书都要事务，这里直接导入事务管理器
from core.errors import BusinessError, NotFoundError, ConflictError
from library import dao

BORROW_DAYS = {1: 30, 2: 60}
# 学生（reader_type=1）借 30 天，教师（2）借 60 天；字典按类型取借期

STATUS_LABEL = {1: '在借', 2: '已还', 3: '逾期未还', 4: '丢失'}


# ==================== 区域 2：错误码翻译 ====================

DB_MESSAGES = {
    1062: '记录重复：ISBN 或读者号已存在',
    1451: '这条记录被借阅历史引用，不能删除',
    1452: '引用的图书或读者不存在',
    1406: '输入内容太长，超出字段长度',
    3819: '数值超出允许范围（库存或罚金）',
}

def _error_code(err):
    args = getattr(err, 'args', ())
    first = args[0] if args else None
    return first if isinstance(first, int) else None

def _describe(err):
    code = _error_code(err)
    if code in DB_MESSAGES:
        return DB_MESSAGES[code]
    return f'数据库操作失败（错误码 {code}）：{err}'


# ==================== 区域 3：图书查询 ====================

def search_books(keyword='', category_id=None, only_available=False,
                 page=1, size=20):
    """分页查图书，返回 rows/total/page/total_pages"""
    keyword = (keyword or '').strip()
    total = dao.count_books(keyword, category_id, only_available)
    total_pages = (total + size - 1) // size if total else 0
    if total_pages:
        page = max(1, min(page, total_pages))
        # 页码夹逼，防越界
    else:
        page = 1
    rows = dao.search_books(keyword, category_id, only_available, page, size)
    return {'rows': rows, 'total': total, 'page': page,
            'total_pages': total_pages, 'size': size}

def get_book(book_id):
    """取一本书，不存在就抛异常"""
    book = dao.get_book(book_id)
    if book is None:
        raise NotFoundError(f'图书 id={book_id} 不存在')
    return book
def list_categories():
    return dao.list_categories() or []

def list_admins():
    return dao.list_admins() or []


# ==================== 区域 4：借书（核心事务） ====================

def borrow(book_id, reader_id, admin_id=None):
    """
    借书：锁库存 → 校验读者 → 写记录 → 扣库存，四步在一个事务里。
    返回新的借阅编号。
    """
    with transaction(database=dao.DB) as conn:
        # database=dao.DB：事务必须开在 library_db 的连接上
        with conn.cursor() as cur:
            # 下面所有语句都在同一个游标上，保证属于同一事务、同一条连接

            book = dao.lock_book(cur, book_id)
            # 第一步先锁图书行。加锁顺序固定为“先锁书、后读读者”，
            # 所有借书请求都按这个顺序，就不会出现两个事务互相等对方锁的死锁
            if book is None:
                raise NotFoundError(f'图书 id={book_id} 不存在')
            if book['stock_available'] <= 0:
                raise BusinessError(f'《{book["title"]}》可借数量为 0，暂时借不到')

            reader = dao.reader_state(cur, reader_id)
            # 锁完书再读读者，顺序不能反过来
            if reader is None:
                raise NotFoundError(f'读者 id={reader_id} 不存在')
            if reader['status'] != 1:
                raise BusinessError('该读者账号不是正常状态，不能借书')

            active = dao.active_count(cur, reader_id)
            # 数他还有几本没还（在借 + 逾期未还都占额度）
            if active >= reader['max_borrow']:
                raise BusinessError(
                    f'该读者已达可借上限（{reader["max_borrow"]} 本），请先归还')

            days = BORROW_DAYS.get(reader['reader_type'], 30)
            # dict.get(键, 默认)：类型读出来异常值时按 30 天兜底

            dao.insert_borrow(cur, book_id, reader_id, admin_id, days)
            # 第三步之一：写借阅记录，due_date 由 SQL 里的 DATE_ADD 算
            new_id = cur.lastrowid
            # lastrowid 是刚插入那行的自增主键

            dao.dec_stock(cur, book_id)
            # 第三步之二：扣减可借数量。
            # 这两条一旦有一条失败，with transaction 会整体回滚，不会出现“记录在、库存没扣”
    return new_id
    # 走到这里表示事务已 commit


# ==================== 区域 5：还书 ====================

def return_book(borrow_id):
    """还书：校验状态后调存储过程"""
    record = dao.get_borrow(borrow_id)
    if record is None:
        raise NotFoundError(f'借阅记录 {borrow_id} 不存在')
    if record['status'] != 1:
        # 已还、逾期已处理、丢失都不该再“还”一次，否则库存会被多加
        raise BusinessError(
            f'该记录当前状态是「{STATUS_LABEL.get(record["status"], record["status"])}」，不能重复归还')
    try:
        return dao.do_return(borrow_id)
        # 存储过程内部：改状态、按 DATEDIFF 算罚金（每天 0.20、上限 20）、库存加回
    except Exception as e:
        raise BusinessError(_describe(e)) from e


# ==================== 区域 6：读者与借阅记录查询 ====================

def search_readers(keyword=''):
    """读者搜索，借书界面用"""
    return dao.list_readers((keyword or '').strip()) or []

def search_borrows(reader_no=None, status=None, page=1, size=20):
    """分页查借阅记录"""
    total = dao.count_borrows(reader_no, status)
    total_pages = (total + size - 1) // size if total else 0
    if total_pages:
        page = max(1, min(page, total_pages))
    else:
        page = 1
    rows = dao.search_borrows(reader_no, status, page, size)
    return {'rows': rows, 'total': total, 'page': page,
            'total_pages': total_pages, 'size': size}

def overdue_list():
    """逾期清单，视图 + 联系方式，界面直接展示"""
    return dao.list_overdue() or []


def overdue_summary(rows):
    """逾期清单的小计：逾期册数、涉及读者、预估罚金合计、最长逾期天数"""
    if not rows:
        return {'count': 0, 'readers': 0, 'fine': 0.0, 'max_days': 0}
    readers = {r['reader_no'] for r in rows}
    # 集合去重：一个读者逾期好几本只算一个人
    fine = sum(float(r['fine_est']) for r in rows)
    return {'count': len(rows), 'readers': len(readers),
            'fine': round(fine, 2),
            'max_days': max(int(r['overdue_days']) for r in rows)}


def overdue_notices(rows):
    """按读者汇总生成催还通知，一人一条"""
    groups = {}
    for r in rows:
        g = groups.setdefault(r['reader_no'], {'reader_no': r['reader_no'],
                                               'name': r['reader_name'],
                                               'phone': r['phone'],
                                               'books': [], 'fine': 0.0})
        g['books'].append(r)
        g['fine'] += float(r['fine_est'])
    notices = []
    for g in groups.values():
        titles = '、'.join(f"《{i['title']}》" for i in g['books'])
        g['fine'] = round(g['fine'], 2)
        g['titles'] = titles
        g['text'] = (f"{g['name']}同学/老师：你借的{titles}已逾期，"
                     f"请尽快到图书馆归还，当前预估罚金合计 {g['fine']} 元。")
        notices.append(g)
    notices.sort(key=lambda x: x['fine'], reverse=True)
    return notices


# ==================== 区域 8：统计报表 ====================

def due_soon(reader_no=None, days=3):
    """即将到期的借阅，默认看未来 3 天（含今天到期）"""
    return dao.list_due_soon(reader_no, days) or []


def library_stats():
    """图书模块首页统计：分类分布、借阅热度、读者结构"""
    cats = dao.category_stats() or []
    times = {r['category_id']: r['times'] for r in (dao.borrow_times_by_category() or [])}
    for c in cats:
        c['times'] = times.get(c['id'], 0)
        # 馆藏册数为 0 的分类，占比按 0 处理，不参与横条长度
    total = sum(c['total'] for c in cats) or 1
    max_kinds = max((c['kinds'] for c in cats), default=1) or 1
    for c in cats:
        c['share'] = round(c['total'] / total * 100, 1)
        c['bar'] = round(c['kinds'] / max_kinds * 100, 1)

    tops = dao.top_books(10) or []
    max_times = max((t['times'] for t in tops), default=1) or 1
    for t in tops:
        t['bar'] = round(t['times'] / max_times * 100, 1)

    readers = dao.reader_stats() or []
    for r in readers:
        r['label'] = '学生' if r['reader_type'] == 1 else '教师'

    monthly = dao.monthly_borrows(12) or []
    max_month = max((m['n'] for m in monthly), default=1) or 1
    for m in monthly:
        m['bar'] = round(m['n'] / max_month * 100, 1)

    return {'cats': cats, 'tops': tops, 'readers': readers,
            'active': dao.active_loan_total(), 'fine_total': float(dao.fine_total() or 0),
            'book_total': sum(c['total'] for c in cats),
            'kind_total': sum(c['kinds'] for c in cats),
            'monthly': monthly}


# ==================== 区域 7：新增图书与读者 ====================

def add_book(isbn, title, author, publisher, category_id, price, stock_total):
    """新增图书"""
    isbn = (isbn or '').strip()
    title = (title or '').strip()
    if len(isbn) != 13 or not isbn.isdigit():
        # isdigit() 判断是否全是数字字符
        raise BusinessError('ISBN 必须是 13 位数字')
    if not title:
        raise BusinessError('书名不能为空')
    if not category_id:
        raise BusinessError('请选择图书分类')
    stock_total = int(stock_total)
    if stock_total <= 0:
        raise BusinessError('馆藏总量必须大于 0')
    try:
        return dao.add_book(isbn, title, author, publisher, category_id,
                            price, stock_total)
    except Exception as e:
        if _error_code(e) == 1062:
            raise ConflictError(f'ISBN {isbn} 已存在，不能重复录入') from e
        raise BusinessError(_describe(e)) from e

def add_reader(reader_no, name, reader_type, phone=None):
    """新增读者，可借上限按类型自动定"""
    reader_no = (reader_no or '').strip()
    name = (name or '').strip()
    if len(reader_no) != 9:
        # 格式：S/T + 8 位数字，共 9 位
        raise BusinessError('读者号应为 9 位，如 S20230001')
    if not name:
        raise BusinessError('姓名不能为空')
    if int(reader_type) not in (1, 2):
        raise BusinessError('读者类型只能是 1 学生、2 教师')
    max_borrow = 5 if int(reader_type) == 1 else 10
    # 三元表达式按类型定上限，和报告口径一致
    try:
        return dao.add_reader(reader_no, name, int(reader_type), max_borrow, phone)
    except Exception as e:
        if _error_code(e) == 1062:
            raise ConflictError(f'读者号 {reader_no} 已存在') from e
        raise BusinessError(_describe(e)) from e


# ==================== 区域 9：续借 ====================

MAX_RENEW = 2
# 同一本最多续借 2 次，每次 +7 天

def renew(borrow_id):
    """续借：只有在借、未逾期、未超过续借次数才能办"""
    record = dao.get_borrow(borrow_id)
    if record is None:
        raise NotFoundError(f'借阅记录 {borrow_id} 不存在')
    if record['status'] != 1:
        raise BusinessError(
            f'该记录当前状态是「{STATUS_LABEL.get(record["status"], record["status"])}」，不能续借')

    from datetime import date
    if record['due_date'] < date.today():
        # 已经过了应还日期，必须先还书交罚金，不能靠在续借上拖
        raise BusinessError('这本书已经逾期，请先还书再借')
    if record['renew_count'] >= MAX_RENEW:
        raise BusinessError(f'最多续借 {MAX_RENEW} 次，这本书已经续借满了')

    affected = dao.extend_due(borrow_id, 7)
    if affected == 0:
        raise NotFoundError(f'借阅记录 {borrow_id} 不存在')
    return affected


# ==================== 区域 10：预约 ====================

def reserve(book_id, reader_id):
    """预约：只有没库存的书才需要预约"""
    book = get_book(book_id)
    reader = dao.get_reader_by_id(reader_id)
    if reader is None:
        raise NotFoundError(f'读者 id={reader_id} 不存在')
    if reader['status'] != 1:
        raise BusinessError('该读者状态不正常，不能预约')
    if book['stock_available'] > 0:
        raise BusinessError('这本书现在有库存，直接借就行，不用预约')

    pending = dao.pending_reserve_count(book_id, reader_id)
    if pending:
        raise ConflictError('你已经预约过这本书了，等有库存会优先借给你')

    try:
        return dao.add_reserve(book_id, reader_id)
    except Exception as e:
        if _error_code(e) == 1062:
            raise ConflictError('你已经预约过这本书了')
        raise BusinessError(_describe(e)) from e


def reserves(reader_no=None, status=None):
    """预约列表：补上排队序号与“已到书”标记"""
    rows = dao.list_reserves(reader_no, status) or []
    return _decorate_reserves(rows)


def _decorate_reserves(rows):
    """给每条预约算排队序号（按同书预约时间先后）以及书是否已到馆"""
    pending = dao.list_reserves(None, 1) or []
    totals = {}
    for p in pending:
        totals[p['book_id']] = totals.get(p['book_id'], 0) + 1
    ordered = sorted(pending, key=lambda x: (x['book_id'], str(x['created_at']), x['id']))
    # created_at 可能相同，再按 id 兜底，保证顺序稳定
    queue = {}
    seen = {}
    for p in ordered:
        seen[p['book_id']] = seen.get(p['book_id'], 0) + 1
        queue[p['id']] = seen[p['book_id']]

    for r in rows:
        r['queue'] = queue.get(r['id'])
        r['waiting_total'] = totals.get(r['book_id'], 0)
        r['arrived'] = bool(r['status'] == 1 and r['stock_available'] > 0)
        # 待取 + 有库存 = 这本书已经回来，可以借了
    return rows


def arrived_reserve_count():
    """待取且书已到馆的预约条数，给管理端做提醒"""
    return len([r for r in _decorate_reserves(dao.list_reserves(None, 1) or [])
                if r['arrived']])

def cancel_reserve(reserve_id):
    affected = dao.cancel_reserve(reserve_id)
    if affected == 0:
        raise NotFoundError('预约记录不存在或已经处理过了')
    return affected

def fill_reserve(book_id, reader_id):
    """借书成功后顺手把预约标记为已满足，失败不影响借书"""
    try:
        dao.fill_reserve(book_id, reader_id)
    except Exception:
        pass
