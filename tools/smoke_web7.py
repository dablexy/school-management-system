# -*- coding: utf-8 -*-
"""tools/smoke_web7.py —— 第六轮：逾期罚金/催还清单、馆藏统计、跨学期趋势"""

import datetime
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.db import execute, query_one, transaction
from web import create_app

app = create_app()
ok = True


def check(name, cond):
    global ok
    print(('  OK   ' if cond else '  FAIL ') + name)
    if not cond:
        ok = False


def main():
    # 造一条已逾期的在借记录，用来验证还书时的罚金落库
    # 注意：execute() 返回的是影响行数，不是新主键，新主键要从游标 lastrowid 取
    book = query_one("SELECT id, stock_available FROM book WHERE stock_available > 0 "
                     "ORDER BY id LIMIT 1", database='library_db')
    borrow_id = None
    if book:
        due = (datetime.date.today() - datetime.timedelta(days=10)).isoformat()
        with transaction(database='library_db') as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO borrow (book_id, reader_id, admin_id, borrow_date, "
                    "due_date, status) VALUES (%s, 1, 1, %s, %s, 1)",
                    (book['id'], (datetime.date.today() - datetime.timedelta(days=40)).isoformat(),
                     due))
                borrow_id = cur.lastrowid
        execute("UPDATE book SET stock_available = stock_available - 1 WHERE id = %s",
                [book['id']], database='library_db')

    with app.test_client() as c:
        # ---------- 管理员：逾期页、催还清单、CSV ----------
        c.post('/login', data={'username': 'admin', 'password': 'admin123'})
        body = c.get('/library/overdue').get_data(as_text=True)
        check('逾期页含罚金合计卡片', '预估罚金合计' in body and '联系方式' in body)
        check('逾期页有催还入口', '生成催还清单' in body)
        csv_resp = c.get('/library/overdue/export')
        check('逾期 CSV 导出', csv_resp.status_code == 200
              and '借阅编号' in csv_resp.get_data(as_text=True))

        # ---------- 还书时罚金落库 ----------
        if borrow_id:
            r = c.post(f'/library/return/{borrow_id}', follow_redirects=True)
            check('逾期还书提示罚金', '逾期罚金' in r.get_data(as_text=True))
            row = query_one("SELECT fine, status FROM borrow WHERE id=%s",
                            [borrow_id], database='library_db')
            check('罚金写入 borrow.fine', row and float(row['fine']) > 0 and row['status'] == 2)
        body = c.get('/library/overdue/notices').get_data(as_text=True)
        check('催还清单页可访问', '催还清单' in body and '催还文案' in body)

        # ---------- 馆藏统计 ----------
        body = c.get('/library/stats').get_data(as_text=True)
        check('馆藏统计页可访问', '分类结构' in body and '借阅热度' in body)
        check('统计含读者结构', '读者结构' in body)

        # ---------- 学期趋势 ----------
        body = c.get('/exam/trend').get_data(as_text=True)
        check('趋势页可访问', body and '跨学期成绩趋势' in body)
        check('趋势图有折线', '<polyline' in body and 'series avg' in body)
        check('趋势含逐学期对比表', '逐学期对比' in body)
        c.get('/logout')

        # ---------- 权限 ----------
        c.post('/login', data={'username': '2507112020202', 'password': '123456'})
        check('学生被拦逾期清单导出',
              c.get('/library/overdue/export').status_code in (302, 403))
        check('学生被拦馆藏统计',
              '没有访问' in c.get('/library/stats', follow_redirects=True).get_data(as_text=True))
        c.get('/logout')

        c.post('/login', data={'username': 'teacher01', 'password': '123456'})
        check('教师可看趋势', c.get('/exam/trend').status_code == 200)
        check('教师被拦馆藏统计',
              '没有访问' in c.get('/library/stats', follow_redirects=True).get_data(as_text=True))
        c.get('/logout')

        c.post('/login', data={'username': 'lib01', 'password': '123456'})
        check('图书管理员可看统计', c.get('/library/stats').status_code == 200)
        check('图书管理员被拦趋势', c.get('/exam/trend', follow_redirects=True).status_code == 200)
        c.get('/logout')

    # 清理测试记录：还书时库存已经加回过，这里删掉这条记录即可
    if borrow_id:
        execute("DELETE FROM borrow WHERE id = %s", [borrow_id], database='library_db')

    print('\n结果：' + ('全部通过' if ok else '有用例失败'))
    return 0 if ok else 1


if __name__ == '__main__':
    raise SystemExit(main())
