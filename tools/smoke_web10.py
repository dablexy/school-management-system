# -*- coding: utf-8 -*-
"""tools/smoke_web10.py —— 第九轮：班级成绩单 ZIP、到书站内通知、箱线图"""

import datetime
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.db import execute, query_one, transaction
from web import create_app

app = create_app()
ok = True
STU = '2507112020202'


def check(name, cond):
    global ok
    print(('  OK   ' if cond else '  FAIL ') + name)
    if not cond:
        ok = False


def main():
    zero_book = query_one("SELECT id FROM book WHERE stock_available = 0 ORDER BY id LIMIT 1",
                          database='library_db')
    cls = query_one("SELECT id, grade, major, name FROM class ORDER BY id LIMIT 1",
                    database='school_db')

    with app.test_client() as c:
        # ---------- 班级成绩单 ZIP ----------
        c.post('/login', data={'username': 'admin', 'password': 'admin123'})
        r = c.get(f'/exam/transcripts/class/{cls["id"]}')
        check('管理员可批量导 ZIP', r.status_code == 200
              and r.mimetype == 'application/zip' and len(r.data) > 1000)
        check('ZIP 内容为 PDF', r.data[:2] == b'PK')
        c.get('/logout')

        c.post('/login', data={'username': 'teacher01', 'password': '123456'})
        body = c.get(f'/exam/transcripts/class/{cls["id"]}',
                     follow_redirects=True).get_data(as_text=True)
        check('教师被拦批量导 ZIP', '你好' in body)
        c.get('/logout')

        # ---------- 箱线图 ----------
        c.post('/login', data={'username': 'admin', 'password': 'admin123'})
        body = c.get('/exam/').get_data(as_text=True)
        check('成绩页含箱线图', '课程分数箱线图' in body and 'box-body' in body)
        c.get('/logout')

        # ---------- 到书通知 ----------
        if zero_book:
            c.post('/login', data={'username': STU, 'password': '123456'})
            c.post('/library/reserve', data={'book_id': zero_book['id']},
                   follow_redirects=True)
            c.get('/logout')

            # 造一条该书在借记录，再用还书接口触发“库存恢复 + 通知”
            future = (datetime.date.today() + datetime.timedelta(days=10)).isoformat()
            with transaction(database='library_db') as conn:
                with conn.cursor() as cur:
                    cur.execute("INSERT INTO borrow (book_id, reader_id, admin_id, "
                                "borrow_date, due_date, status) VALUES (%s, 1, 1, %s, %s, 1)",
                                (zero_book['id'],
                                 datetime.date.today().isoformat(), future))
                    bid = cur.lastrowid

            c.post('/login', data={'username': 'admin', 'password': 'admin123'})
            c.post(f'/library/return/{bid}', follow_redirects=True)
            n = query_one("SELECT COUNT(*) n FROM app_notice WHERE title LIKE %s",
                          ['%已到馆%'], database='portal_db')['n']
            check('还书触发到书通知', n >= 1)
            c.get('/logout')

            c.post('/login', data={'username': STU, 'password': '123456'})
            body = c.get('/me/notices').get_data(as_text=True)
            check('学生看到通知', '已到馆' in body and '未读' in body)
            check('顶栏有未读数', 'class="badge"' in body)
            c.post('/me/notices/read', follow_redirects=True)
            body = c.get('/me/notices').get_data(as_text=True)
            check('全部已读后未读为 0', '未读 0 条' in body)

            # 清理：借阅、预约、通知、库存
            execute("DELETE FROM borrow WHERE id = %s", [bid], database='library_db')
            reserve = query_one("SELECT id FROM reserve WHERE book_id=%s",
                                [zero_book['id']], database='library_db')
            if reserve:
                execute("DELETE FROM reserve WHERE id=%s", [reserve['id']],
                        database='library_db')
            execute("DELETE FROM app_notice WHERE title LIKE %s", ['%已到馆%'],
                    database='portal_db')
            execute("UPDATE book SET stock_available = 0 WHERE id = %s",
                    [zero_book['id']], database='library_db')
            c.get('/logout')

    check('预约数据已清', query_one("SELECT COUNT(*) n FROM reserve",
                                    database='library_db')['n'] == 0)
    check('通知数据已清', query_one("SELECT COUNT(*) n FROM app_notice WHERE title LIKE %s",
                                    ['%已到馆%'], database='portal_db')['n'] == 0)

    print('\n结果：' + ('全部通过' if ok else '有用例失败'))
    return 0 if ok else 1


if __name__ == '__main__':
    raise SystemExit(main())
