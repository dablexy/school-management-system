# -*- coding: utf-8 -*-
"""tools/smoke_web11.py —— 第十轮：成绩单校验、到期提醒、月度趋势"""

import datetime
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.db import execute, query_one, transaction
from exam import transcript
from school import service as school_service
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
    detail = school_service.get_student_detail(STU)
    code = transcript.verify_code(detail)

    with app.test_client() as c:
        c.post('/login', data={'username': 'admin', 'password': 'admin123'})
        body = c.get(f'/exam/transcript/verify?sno={STU}&code={code}').get_data(as_text=True)
        check('正确校验码通过', '校验通过' in body)
        body = c.get(f'/exam/transcript/verify?sno={STU}&code=DEADBEEF00').get_data(as_text=True)
        check('错误校验码不通过', '校验不通过' in body)
        check('校验码 10 位大写十六进制', len(code) == 10 and code.isalnum() and code.isupper())

        # ---------- 到期提醒 ----------
        due = (datetime.date.today() + datetime.timedelta(days=2)).isoformat()
        with transaction(database='library_db') as conn:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO borrow (book_id, reader_id, admin_id, borrow_date, "
                            "due_date, status) VALUES (1, 1, 1, %s, %s, 1)",
                            (datetime.date.today().isoformat(), due))
                bid = cur.lastrowid

        body = c.get('/library/loans').get_data(as_text=True)
        check('借阅页显示即将到期', '即将到期' in body and '推送到期提醒' in body)
        r = c.post('/library/due-notices', follow_redirects=True)
        check('推送成功有提示', '已发送' in r.get_data(as_text=True))
        n = query_one("SELECT COUNT(*) n FROM app_notice WHERE title LIKE %s",
                      ['%即将到期%'], database='portal_db')['n']
        check('到期通知已写入', n >= 1)
        r = c.post('/library/due-notices', follow_redirects=True)
        check('同日重复推送被去重', '没有新的到期提醒' in r.get_data(as_text=True))
        c.get('/logout')

        c.post('/login', data={'username': STU, 'password': '123456'})
        body = c.get('/me/loans').get_data(as_text=True)
        check('学生借阅页显示即将到期', '即将到期' in body)
        body = c.get('/me/notices').get_data(as_text=True)
        check('学生收到到期通知', '即将到期' in body)
        c.get('/logout')

        # ---------- 月度趋势 ----------
        c.post('/login', data={'username': 'admin', 'password': 'admin123'})
        body = c.get('/library/stats').get_data(as_text=True)
        check('馆藏统计含月度趋势', '月度借阅趋势' in body and datetime.date.today().strftime('%Y-%m') in body)
        c.get('/logout')

        # ---------- 清理 ----------
        execute("DELETE FROM borrow WHERE id = %s", [bid], database='library_db')
        execute("DELETE FROM app_notice WHERE title LIKE %s", ['%即将到期%'],
                database='portal_db')

    check('借阅恢复 11 条',
          query_one("SELECT COUNT(*) n FROM borrow", database='library_db')['n'] == 11)
    check('到期通知已清',
          query_one("SELECT COUNT(*) n FROM app_notice WHERE title LIKE %s",
                    ['%即将到期%'], database='portal_db')['n'] == 0)

    print('\n结果：' + ('全部通过' if ok else '有用例失败'))
    return 0 if ok else 1


if __name__ == '__main__':
    raise SystemExit(main())
