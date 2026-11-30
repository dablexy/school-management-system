# -*- coding: utf-8 -*-
"""tools/smoke_web6.py —— 第五轮：续借、预约、成绩明细筛选、日志筛选"""

import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.db import execute, query_all, query_one
from web import create_app

app = create_app()
ok = True
STU_NO = '2507112020202'


def check(name, cond):
    global ok
    print(('  OK   ' if cond else '  FAIL ') + name)
    if not cond:
        ok = False


def main():
    # 数据准备：找一本没库存的书 + 一条“在借且未逾期”的记录（reader 1 的）
    zero_book = query_one("SELECT id, title FROM book WHERE stock_available = 0 "
                          "ORDER BY id LIMIT 1", database='library_db')
    borrow = query_one("SELECT id, due_date, renew_count FROM borrow "
                       "WHERE reader_id = 1 AND status = 1 ORDER BY id LIMIT 1",
                       database='library_db')
    other_borrow = query_one("SELECT id FROM borrow WHERE reader_id <> 1 AND status = 1 "
                             "ORDER BY id LIMIT 1", database='library_db')

    with app.test_client() as c:
        # ---------- 成绩明细筛选（管理员） ----------
        c.post('/login', data={'username': 'admin', 'password': 'admin123'})
        body = c.get('/exam/?sno=2507112020202').get_data(as_text=True)
        check('按学号筛选有结果', '2507112020202' in body and '没有符合筛选条件' not in body)
        body = c.get('/exam/?sno=9999999999999').get_data(as_text=True)
        check('筛选无结果有提示', '没有符合筛选条件' in body)
        body = c.get('/exam/?cno=C003').get_data(as_text=True)
        m = re.search(r'data-count="(\d+)"', body)
        expect = query_one("SELECT COUNT(*) AS n FROM exam_score "
                           "WHERE course_no='C003' AND term='2025-2026-1'",
                           database='exam_db')['n']
        check('按课程筛选生效', m and int(m.group(1)) == expect)
        body = c.get('/exam/?cls=2023-人工智能1班').get_data(as_text=True)
        check('按班级筛选可访问', '没有服务' not in body)
        c.get('/logout')

        # ---------- 学生：预约 ----------
        c.post('/login', data={'username': STU_NO, 'password': '123456'})
        if zero_book:
            body = c.get('/library/books').get_data(as_text=True)
            check('无库存的书显示预约按钮', '预约' in body)
            r = c.post('/library/reserve', data={'book_id': zero_book['id']},
                       follow_redirects=True)
            check('预约成功', '预约成功' in r.get_data(as_text=True))
            rid = query_one("SELECT id FROM reserve WHERE book_id=%s AND reader_id=1 "
                            "ORDER BY id DESC LIMIT 1", [zero_book['id']],
                            database='library_db')
            check('预约已入库', rid is not None)
            r = c.post('/library/reserve', data={'book_id': zero_book['id']},
                       follow_redirects=True)
            check('重复预约被拦', '已经预约过' in r.get_data(as_text=True))
            body = c.get('/me/reserves').get_data(as_text=True)
            check('我的预约页面可见', zero_book['title'] in body)
            if rid:
                r = c.post(f'/library/reserve/{rid["id"]}/cancel', follow_redirects=True)
                check('取消预约', '预约已取消' in r.get_data(as_text=True))
                execute("DELETE FROM reserve WHERE id = %s", [rid['id']],
                        database='library_db')

        # ---------- 学生：续借 ----------
        if borrow:
            old_due, old_renew = borrow['due_date'], borrow['renew_count']
            r = c.post(f'/library/renew/{borrow["id"]}', follow_redirects=True)
            check('学生自己续借成功', '续借成功' in r.get_data(as_text=True))
            row = query_one("SELECT due_date, renew_count FROM borrow WHERE id=%s",
                            [borrow['id']], database='library_db')
            check('应还日期 +7 天且次数 +1',
                  row and row['due_date'] > old_due and row['renew_count'] == old_renew + 1)

            c.post(f'/library/renew/{borrow["id"]}', follow_redirects=True)
            row2 = query_one("SELECT renew_count FROM borrow WHERE id=%s",
                             [borrow['id']], database='library_db')
            r = c.post(f'/library/renew/{borrow["id"]}', follow_redirects=True)
            check('续借满 2 次后被拦', '最多续借 2 次' in r.get_data(as_text=True))

            # 复原测试数据
            execute("UPDATE borrow SET due_date = %s, renew_count = %s WHERE id = %s",
                    [old_due, old_renew, borrow['id']], database='library_db')

        if other_borrow:
            r = c.post(f'/library/renew/{other_borrow["id"]}', follow_redirects=True)
            check('学生不能续借别人的书', '只能续借自己' in r.get_data(as_text=True))

        check('学生访问预约管理被拦',
              '没有访问' in c.get('/library/reserves', follow_redirects=True).get_data(as_text=True))
        c.get('/logout')

        # ---------- 图书管理员：预约列表 ----------
        c.post('/login', data={'username': 'lib01', 'password': '123456'})
        check('图书管理员预约管理页', c.get('/library/reserves?status=1').status_code == 200)
        check('图书管理员可看续借后的借阅记录',
              '已续' in c.get('/library/loans').get_data(as_text=True))
        c.get('/logout')

        # ---------- 日志筛选 ----------
        c.post('/login', data={'username': 'admin', 'password': 'admin123'})
        check('日志页可访问', c.get('/admin/logs').status_code == 200)
        body = c.get('/admin/logs?action=续借').get_data(as_text=True)
        check('按动作筛选日志', '续借' in body)
        body = c.get('/admin/logs?username=nobody_xyz').get_data(as_text=True)
        check('筛选无匹配时显示空态', '还没有日志记录' in body)

    print('\n结果：' + ('全部通过' if ok else '有用例失败'))
    return 0 if ok else 1


if __name__ == '__main__':
    raise SystemExit(main())
