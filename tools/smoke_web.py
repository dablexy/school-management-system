# -*- coding: utf-8 -*-
"""tools/smoke_web.py —— 不开浏览器，直接用 Flask 测试客户端跑一遍主要页面"""

import os
import sys

# 允许用 python tools\smoke_web.py 直接运行：把项目根加进模块搜索路径
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from web import create_app

app = create_app()
app.config['WTF_CSRF_ENABLED'] = False


def login(client, username, password):
    return client.post('/login', data={'username': username, 'password': password},
                       follow_redirects=True)


ok = True


def main():
    with app.test_client() as c:
        # 未登录访问首页应跳登录页
        r = c.get('/', follow_redirects=True)
        check('匿名访问首页 → 登录页', r.status_code == 200 and '登录' in r.get_data(as_text=True))
        check('匿名访问学生页 → 登录页', c.get('/school/students').status_code == 302)

        # ---------- 管理员 ----------
        r = login(c, 'admin', 'admin123')
        check('管理员登录', '系统管理员' in r.get_data(as_text=True))
        for url, word in [('/school/students', '学生信息'),
                          ('/school/student/2507112020202', '耿博宇'),
                          ('/library/books', '图书列表'),
                          ('/library/loans', '借阅记录'),
                          ('/library/overdue', '逾期清单'),
                          ('/exam/', '考试成绩分析')]:
            r = c.get(url)
            check(f'管理员 GET {url}', r.status_code == 200 and word in r.get_data(as_text=True))
        c.get('/logout')

        # ---------- 教师 ----------
        login(c, 'teacher01', '123456')
        check('教师 GET /school/students', c.get('/school/students').status_code == 200)
        check('教师 GET /exam/', c.get('/exam/').status_code == 200)
        # 新方案：教师可以浏览图书并自助借书，但读者管理仍然不开放
        r = c.get('/library/books')
        check('教师可浏览图书', r.status_code == 200 and '图书列表' in r.get_data(as_text=True))
        r = c.get('/library/readers', follow_redirects=True)
        check('教师访问读者管理被拦', '没有访问' in r.get_data(as_text=True))
        c.get('/logout')

        # ---------- 学生 ----------
        r = login(c, '2507112020202', '123456')
        check('学生登录', '耿博宇' in r.get_data(as_text=True))
        r = c.get('/school/students', follow_redirects=True)
        check('学生访问学生列表 → 自己的详情', '2507112020202' in r.get_data(as_text=True))
        check('学生 GET /exam/me', c.get('/exam/me').status_code == 200)
        r = c.get('/school/student/2507112020203', follow_redirects=True)
        check('学生越权查看别人 → 被拦', '只能查看自己' in r.get_data(as_text=True))
        c.get('/logout')

        # ---------- 图书管理员 ----------
        login(c, 'lib01', '123456')
        check('图书管理员 GET /library/books', c.get('/library/books').status_code == 200)
        r = c.get('/exam/', follow_redirects=True)
        check('图书管理员访问成绩模块被拦', '没有访问' in r.get_data(as_text=True))

    print('\n结果：' + ('全部通过' if ok else '有用例失败'))
    return 0 if ok else 1


def check(name, cond):
    global ok
    print(('  OK   ' if cond else '  FAIL ') + name)
    if not cond:
        ok = False


if __name__ == '__main__':
    raise SystemExit(main())
