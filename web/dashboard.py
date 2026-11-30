# -*- coding: utf-8 -*-
"""web/dashboard.py —— 首页总览：按身份给关键数字 + 一组横向条形图

数字用 _card 返回，图表用 _chart 返回（都只是数据，模板负责渲染）。
"""

from core.db import query_all, query_one
from library import dao as library_dao
from school import service as school_service


def _n(sql, database, params=None):
    row = query_one(sql, params or [], database=database)
    return row['n'] if row else 0


def _card(label, value, unit=''):
    return {'label': label, 'value': value, 'unit': unit}


def _chart(title, rows, unit='', note=''):
    """rows 里每条 {label, value}，按最大值算百分比，供 CSS 画条"""
    if not rows:
        return {'title': title, 'rows': [], 'unit': unit, 'note': note}
    top = max(float(r['value']) for r in rows) or 1
    for r in rows:
        r['pct'] = round(float(r['value']) / top * 100, 1)
    return {'title': title, 'rows': rows, 'unit': unit, 'note': note}


def stats_for(user):
    """返回 [{label, value, unit}]，模板只管渲染"""
    role = user['role']

    if role == 1:
        return [
            _card('在读学生', _n("SELECT COUNT(*) AS n FROM student WHERE status = 1",
                               'school_db'), '人'),
            _card('在用账号', _n("SELECT COUNT(*) AS n FROM app_user WHERE status = 1",
                               'portal_db'), '个'),
            _card('图书总数', _n("SELECT COUNT(*) AS n FROM book", 'library_db'), '本'),
            _card('在借图书', _n("SELECT COUNT(*) AS n FROM borrow WHERE status = 1",
                               'library_db'), '本'),
            _card('逾期未还', _n("SELECT COUNT(*) AS n FROM v_overdue", 'library_db'), '条'),
            _card('成绩记录', _n("SELECT COUNT(*) AS n FROM exam_score", 'exam_db'), '条'),
        ]

    if role == 2:
        tid = user.get('teacher_id')
        if not tid:
            return [_card('我的课程', 0, '门')]
        # 只统计自己带的课
        own = ("FROM score sc JOIN course c ON c.id = sc.course_id "
               "WHERE c.teacher_id = %s")
        avg = query_one("SELECT ROUND(AVG(sc.score), 2) AS a " + own, [tid],
                        database='school_db')
        passed = _n("SELECT COUNT(*) AS n " + own + " AND sc.score >= 60", 'school_db', [tid])
        total = _n("SELECT COUNT(*) AS n " + own + " AND sc.score IS NOT NULL",
                   'school_db', [tid])
        rate = round(passed / total * 100, 2) if total else 0
        return [
            _card('我的课程', len(school_service.courses_of_teacher(tid)), '门'),
            _card('我的成绩记录', _n("SELECT COUNT(*) AS n " + own, 'school_db', [tid]), '条'),
            _card('我的课程均分', (avg or {}).get('a') or 0, '分'),
            _card('我的课程及格率', rate, '%'),
        ]

    if role == 3:
        no = user.get('student_no')
        if not no:
            return [_card('我的成绩', 0, '条')]
        rows = query_one("SELECT COUNT(*) AS n, ROUND(AVG(sc.score), 2) AS a "
                         "FROM score sc JOIN student s ON s.id = sc.student_id "
                         "WHERE s.student_no = %s AND sc.score IS NOT NULL",
                         [no], database='school_db')
        passed = _n("SELECT COUNT(*) AS n FROM score sc JOIN student s ON s.id = sc.student_id "
                    "WHERE s.student_no = %s AND sc.score >= 60", 'school_db', [no])
        active = 0
        if user.get('reader_no'):
            active = _n("SELECT COUNT(*) AS n FROM borrow b JOIN reader r ON r.id = b.reader_id "
                        "WHERE r.reader_no = %s AND b.status = 1", 'library_db',
                        [user['reader_no']])
        return [
            _card('我的成绩条数', rows['n'], '条'),
            _card('我的平均分', rows['a'] or 0, '分'),
            _card('及格门数', passed, '门'),
            _card('在借图书', active, '本'),
        ]

    # 图书管理员
    return [
        _card('图书总数', _n("SELECT COUNT(*) AS n FROM book", 'library_db'), '本'),
        _card('在借图书', _n("SELECT COUNT(*) AS n FROM borrow WHERE status = 1",
                           'library_db'), '本'),
        _card('逾期未还', _n("SELECT COUNT(*) AS n FROM v_overdue", 'library_db'), '条'),
        _card('读者人数', _n("SELECT COUNT(*) AS n FROM reader", 'library_db'), '人'),
    ]


def charts_for(user):
    """按身份给 1~2 张横向条形图"""
    role = user['role']

    if role == 1:
        cats = query_all(
            "SELECT c.name, COALESCE(SUM(b.stock_total), 0) AS v "
            "FROM category c LEFT JOIN book b ON b.category_id = c.id "
            "GROUP BY c.id, c.name ORDER BY v DESC", database='library_db') or []
        segs = query_all(
            "SELECT CASE WHEN sc.score < 60 THEN '不及格' "
            "WHEN sc.score < 70 THEN '60-69' WHEN sc.score < 80 THEN '70-79' "
            "WHEN sc.score < 90 THEN '80-89' ELSE '90-100' END AS seg, "
            "COUNT(*) AS v FROM score sc WHERE sc.score IS NOT NULL "
            "GROUP BY seg", database='school_db') or []
        order = ['不及格', '60-69', '70-79', '80-89', '90-100']
        seg_map = {r['seg']: r['v'] for r in segs}
        return [
            _chart('馆藏分类结构', [{'label': r['name'], 'value': r['v']} for r in cats],
                   '册', '按各分类馆藏册数'),
            _chart('成绩分数段分布', [{'label': s, 'value': seg_map.get(s, 0)} for s in order],
                   '条', '全校 score 表有效成绩'),
        ]

    if role == 2:
        tid = user.get('teacher_id')
        if not tid:
            return []
        rows = query_all(
            "SELECT c.name, ROUND(AVG(sc.score), 2) AS v FROM score sc "
            "JOIN course c ON c.id = sc.course_id WHERE c.teacher_id = %s "
            "AND sc.score IS NOT NULL GROUP BY c.id, c.name ORDER BY v DESC",
            [tid], database='school_db') or []
        return [_chart('我任教课程的均分', [{'label': r['name'], 'value': r['v']} for r in rows],
                       '分', '只统计你名下课程的有效成绩')]

    if role == 3:
        no = user.get('student_no')
        if not no:
            return []
        rows = query_all(
            "SELECT c.name, sc.score AS v FROM score sc JOIN course c ON c.id = sc.course_id "
            "JOIN student s ON s.id = sc.student_id WHERE s.student_no = %s "
            "AND sc.score IS NOT NULL ORDER BY sc.score DESC", [no], database='school_db') or []
        return [_chart('我的各科成绩', [{'label': r['name'], 'value': r['v']} for r in rows],
                       '分', '按分数从高到低')]

    # 图书管理员：在借分布 + 借阅热度
    cats = query_all(
        "SELECT c.name, COUNT(*) AS v FROM borrow b JOIN book bk ON bk.id = b.book_id "
        "JOIN category c ON c.id = bk.category_id WHERE b.status = 1 "
        "GROUP BY c.id, c.name ORDER BY v DESC", database='library_db') or []
    tops = library_dao.top_books(5) or []
    return [
        _chart('当前在借的分类分布', [{'label': r['name'], 'value': r['v']} for r in cats],
               '册', '只统计未归还的借阅'),
        _chart('借阅热度 Top 5', [{'label': r['title'], 'value': r['times']} for r in tops],
               '次', '含已归还的历史借阅'),
    ]
