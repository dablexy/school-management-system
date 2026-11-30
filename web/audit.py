# -*- coding: utf-8 -*-
"""web/audit.py —— 轻量操作日志：关键写操作记一条，管理员可查"""

from core.db import execute, query_all

DB = 'portal_db'


def log(user, action, detail=None):
    """记一条操作日志；写日志失败不影响主业务"""
    try:
        execute("INSERT INTO app_log (user_id, username, action, detail) "
                "VALUES (%s, %s, %s, %s)",
                [user['id'] if user else None,
                 user['username'] if user else '匿名',
                 action, detail], database=DB)
    except Exception:
        pass


def recent(limit=200, username=None, action=None, start=None, end=None):
    """按操作人、动作关键字、日期区间过滤后取最近日志"""
    sql = ("SELECT id, username, action, detail, created_at FROM app_log WHERE 1=1")
    params = []
    if username:
        sql += " AND username LIKE %s"
        params.append('%' + username + '%')
    if action:
        sql += " AND (action LIKE %s OR detail LIKE %s)"
        params += ['%' + action + '%', '%' + action + '%']
    if start:
        sql += " AND DATE(created_at) >= %s"
        params.append(start)
    if end:
        sql += " AND DATE(created_at) <= %s"
        params.append(end)
    sql += " ORDER BY id DESC LIMIT %s"
    params.append(limit)
    return query_all(sql, params, database=DB) or []
