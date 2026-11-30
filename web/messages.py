# -*- coding: utf-8 -*-
"""web/messages.py —— 站内私信：任意账号之间发消息，管理员/教师可群发

与 app_notice 的区别：notice 是系统自动提醒（借书到期之类），message 是人发的。
"""

from core.db import execute, query_all, query_one, transaction

DB = 'portal_db'
MAX_TITLE = 80
MAX_BODY = 2000


def send(from_user, to_id, title, body, to_name=None):
    """发一条私信；返回插入后的主键（在同一事务里用 lastrowid，避免新连接取错）"""
    with transaction(database=DB) as conn:
        with conn.cursor() as cur:
            cur.execute("INSERT INTO app_message (from_id, from_name, to_id, to_name, "
                        "title, body) VALUES (%s, %s, %s, %s, %s, %s)",
                        (from_user['id'], from_user['real_name'] or from_user['username'],
                         int(to_id), to_name, title.strip(), body.strip()))
            return cur.lastrowid


def inbox(user_id, limit=100, unread_only=False):
    sql = ("SELECT m.*, u.role AS from_role FROM app_message m "
           "LEFT JOIN app_user u ON u.id = m.from_id "
           "WHERE m.to_id = %s")
    params = [user_id]
    if unread_only:
        sql += " AND m.is_read = 0"
    sql += " ORDER BY m.id DESC LIMIT %s"
    params.append(limit)
    return query_all(sql, params, database=DB) or []


def outbox(user_id, limit=100):
    return query_all("SELECT m.*, u.role AS to_role FROM app_message m "
                     "LEFT JOIN app_user u ON u.id = m.to_id "
                     "WHERE m.from_id = %s ORDER BY m.id DESC LIMIT %s",
                     [user_id, limit], database=DB) or []


def get(msg_id):
    return query_one("SELECT * FROM app_message WHERE id = %s", [msg_id], database=DB)


def unread_count(user_id):
    row = query_one("SELECT COUNT(*) AS n FROM app_message WHERE to_id = %s AND is_read = 0",
                    [user_id], database=DB)
    return row['n'] if row else 0


def mark_read(msg_id, user_id):
    execute("UPDATE app_message SET is_read = 1 WHERE id = %s AND to_id = %s",
            [msg_id, user_id], database=DB)


def mark_all_read(user_id):
    execute("UPDATE app_message SET is_read = 1 WHERE to_id = %s AND is_read = 0",
            [user_id], database=DB)


def recipients_for(user):
    """可选收件人：全部正常账号（排除自己）；管理员额外看到“全体学生/全体教师”选项"""
    rows = query_all("SELECT id, username, real_name, role FROM app_user "
                     "WHERE status = 1 AND id <> %s ORDER BY role, username",
                     [user['id']], database=DB) or []
    return rows
