# -*- coding: utf-8 -*-
"""web/notices.py —— 站内通知：写库、未读数、标记已读"""

from core.db import execute, query_all, query_one

DB = 'portal_db'


def notify(user_id, title, detail=None, url=None):
    """给某个账号写一条通知，失败不影响主流程"""
    if not user_id:
        return 0
    try:
        return execute("INSERT INTO app_notice (user_id, title, detail, url) "
                       "VALUES (%s, %s, %s, %s)",
                       [user_id, title[:120], (detail or '')[:255], (url or '')[:120]],
                       database=DB)
    except Exception:
        return 0


def unread_count(user_id):
    if not user_id:
        return 0
    row = query_one("SELECT COUNT(*) AS n FROM app_notice WHERE user_id = %s AND is_read = 0",
                    [user_id], database=DB)
    return row['n'] if row else 0


def recent(user_id, limit=50, only_unread=False):
    sql = ("SELECT id, title, detail, url, is_read, created_at FROM app_notice "
           "WHERE user_id = %s")
    params = [user_id]
    if only_unread:
        sql += " AND is_read = 0"
    sql += " ORDER BY id DESC LIMIT %s"
    params.append(limit)
    return query_all(sql, params, database=DB) or []


def mark_all_read(user_id):
    return execute("UPDATE app_notice SET is_read = 1 WHERE user_id = %s AND is_read = 0",
                   [user_id], database=DB)


def mark_read(notice_id, user_id):
    return execute("UPDATE app_notice SET is_read = 1 WHERE id = %s AND user_id = %s",
                   [notice_id, user_id], database=DB)


def notify_due_soon(rows, days=3):
    """给“即将到期”的读者发提醒；同一天同一本书只发一次，避免手动点两次刷屏"""
    if not rows:
        return 0
    reader_nos = sorted({r['reader_no'] for r in rows})
    users = query_all("SELECT id, reader_no FROM app_user WHERE status = 1 "
                      "AND reader_no IN (" + ','.join(['%s'] * len(reader_nos)) + ")",
                      reader_nos, database=DB) or []
    user_map = {u['reader_no']: u['id'] for u in users}
    count = 0
    for r in rows:
        uid = user_map.get(r['reader_no'])
        if not uid:
            continue
        title = f"《{r['title']}》即将到期"
        detail = f"应还日期 {r['due_date']}，还剩 {r['left_days']} 天，请及时归还或续借。"
        exists = query_one("SELECT id FROM app_notice WHERE user_id = %s AND title = %s "
                           "AND detail = %s AND DATE(created_at) = CURDATE()",
                           [uid, title, detail], database=DB)
        if exists:
            continue
        count += notify(uid, title, detail, '/me/loans')
    return count


def notify_book_arrived(book_id):
    """有书归还且库存恢复时，给所有还在这本书排队的人发“到书”通知"""
    from library import dao as lib_dao

    book = lib_dao.get_book(book_id)
    if not book or book['stock_available'] <= 0:
        return 0
    pending = [r for r in (lib_dao.list_reserves(None, 1) or [])
               if r['book_id'] == book_id]
    if not pending:
        return 0

    reader_nos = [r['reader_no'] for r in pending]
    users = query_all("SELECT id, reader_no FROM app_user WHERE status = 1 "
                      "AND reader_no IN (" + ','.join(['%s'] * len(reader_nos)) + ")",
                      reader_nos, database=DB) or []
    count = 0
    for u in users:
        count += notify(u['id'], f'《{book["title"]}》已到馆',
                        '你预约的书已经归还并回到架上，请尽快到图书馆借阅。',
                        '/me/reserves')
    return count
