# -*- coding: utf-8 -*-
"""tools/smoke_web9.py —— 第八轮：成绩单 PDF、学生学期走势、预约排队与到书提醒"""

import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.db import execute, query_one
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

    with app.test_client() as c:
        c.post('/login', data={'username': 'admin', 'password': 'admin123'})
        r = c.get(f'/exam/transcript/{STU}')
        check('管理员可导成绩单 PDF', r.status_code == 200
              and r.mimetype == 'application/pdf')
        check('PDF 内容非空', r.data[:4] == b'%PDF' and len(r.data) > 1000)
        c.get('/logout')

        # ---------- 学生：自己的 PDF 可导，别人的被拦 ----------
        c.post('/login', data={'username': STU, 'password': '123456'})
        check('学生可导自己的成绩单',
              c.get(f'/exam/transcript/{STU}').status_code == 200)
        r = c.get('/exam/transcript/2507112020301', follow_redirects=True)
        check('学生不能导别人的成绩单', '只能下载自己的成绩单' in r.get_data(as_text=True))
        body = c.get('/exam/me').get_data(as_text=True)
        check('我的成绩含学期走势', '学期走势' in body)
        check('我的成绩有 PDF 入口', '下载成绩单 PDF' in body)

        # ---------- 预约排队 ----------
        if zero_book:
            c.post('/library/reserve', data={'book_id': zero_book['id']},
                   follow_redirects=True)
            body = c.get('/me/reserves').get_data(as_text=True)
            check('显示排队序号', bool(re.search(r'<b>1</b>\s*/\s*1', body)))
            check('待取状态正常', '待取' in body)

            # 模拟“书已到馆”：库存临时 +1，则应显示已到书并给出提醒
            execute("UPDATE book SET stock_available = 1 WHERE id = %s",
                    [zero_book['id']], database='library_db')
            body = c.get('/me/reserves').get_data(as_text=True)
            check('到书提醒出现', '已经到馆' in body)
            check('状态变为已到书', '已到书' in body)
            execute("UPDATE book SET stock_available = 0 WHERE id = %s",
                    [zero_book['id']], database='library_db')

            rid = query_one("SELECT id FROM reserve WHERE book_id=%s AND reader_id=1 "
                            "ORDER BY id DESC LIMIT 1", [zero_book['id']],
                            database='library_db')
            if rid:
                c.post(f'/library/reserve/{rid["id"]}/cancel', follow_redirects=True)
                execute("DELETE FROM reserve WHERE id=%s", [rid['id']],
                        database='library_db')
        check('预约数据已清干净',
              query_one("SELECT COUNT(*) n FROM reserve", database='library_db')['n'] == 0)
        c.get('/logout')

        # ---------- 图书管理员：看不到成绩单 ----------
        c.post('/login', data={'username': 'lib01', 'password': '123456'})
        r = c.get(f'/exam/transcript/{STU}', follow_redirects=True)
        check('图书管理员被拦成绩单', '没有访问成绩模块' in r.get_data(as_text=True))
        check('预约管理页可访问', c.get('/library/reserves').status_code == 200)
        c.get('/logout')

    print('\n结果：' + ('全部通过' if ok else '有用例失败'))
    return 0 if ok else 1


if __name__ == '__main__':
    raise SystemExit(main())
