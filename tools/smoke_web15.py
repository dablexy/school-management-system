# -*- coding: utf-8 -*-
"""tools/smoke_web15.py —— 第十五轮：导航吸顶、注册确认密码与自动登录、登录错误提示"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.db import execute, query_one
from web import create_app

app = create_app()
ok = True
UN = 'reg_probe01'


def check(name, cond):
    global ok
    print(('  OK   ' if cond else '  FAIL ') + name)
    if not cond:
        ok = False


def main():
    # ---------- 样式：导航吸顶 ----------
    css = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                            'web', 'static', 'style.css'), encoding='utf-8').read()
    check('导航使用 sticky 定位', 'position: sticky' in css)
    check('吸顶有层级（不被内容盖住）', 'z-index: 100' in css)
    check('窄屏有适配', '@media (max-width: 760px)' in css)

    execute("DELETE FROM app_user WHERE username = %s", [UN], database='portal_db')
    base = {'username': UN, 'real_name': '注册探针', 'role': '2', 'student_no': ''}

    with app.test_client() as c:
        # 两次密码不一致
        r = c.post('/register', data=dict(base, password='abc123456',
                                          password2='abc123457'))
        check('密码不一致被拦', '两次输入的密码不一致' in r.get_data(as_text=True))
        check('密码不一致没入库',
              query_one("SELECT COUNT(*) n FROM app_user WHERE username = %s",
                        [UN], database='portal_db')['n'] == 0)

        # 正常注册 → 自动登录
        r = c.post('/register', data=dict(base, password='abc123456',
                                          password2='abc123456'))
        check('注册后直接跳首页', r.status_code == 302 and r.headers['Location'] == '/')
        body = c.get('/').get_data(as_text=True)
        check('已自动登录（首页有注册探针）', '注册探针' in body and '注册成功' in body)
        check('账号已入库',
              query_one("SELECT COUNT(*) n FROM app_user WHERE username = %s",
                        [UN], database='portal_db')['n'] == 1)
        check('注册动作进了日志',
              query_one("SELECT COUNT(*) n FROM app_log WHERE action = %s AND detail LIKE %s",
                        ['自助注册', '%' + UN + '%'], database='portal_db')['n'] >= 1)
        uid = query_one("SELECT id FROM app_user WHERE username = %s", [UN],
                        database='portal_db')['id']
        check('注册后收到欢迎通知',
              query_one("SELECT COUNT(*) n FROM app_notice WHERE user_id = %s AND title = %s",
                        [uid, '欢迎使用校园管理系统'], database='portal_db')['n'] == 1)
        c.get('/logout')

        # 退出后正常登录
        r = c.post('/login', data={'username': UN, 'password': 'abc123456'})
        check('退出后能重新登录', r.status_code == 302 and r.headers['Location'] == '/')
        c.get('/logout')

        # 密码错
        body = c.post('/login', data={'username': UN,
                                      'password': 'wrong123'} ).get_data(as_text=True)
        check('密码错误有明确提示', '密码不正确' in body)
        # 用户不存在
        body = c.post('/login', data={'username': 'no_such_user',
                                      'password': 'whatever'}).get_data(as_text=True)
        check('未注册用户名有提示', '还没有注册' in body)
        # 重复注册
        r = c.post('/register', data=dict(base, password='abc123456',
                                          password2='abc123456'))
        check('重复用户名被拦', '已经被占用' in r.get_data(as_text=True))

    # ---------- 清理 ----------
    uid = query_one("SELECT id FROM app_user WHERE username = %s", [UN], database='portal_db')
    if uid:
        execute("DELETE FROM app_notice WHERE user_id = %s", [uid['id']], database='portal_db')
        execute("DELETE FROM app_message WHERE to_id = %s OR from_id = %s",
                [uid['id'], uid['id']], database='portal_db')
    execute("DELETE FROM app_user WHERE username = %s", [UN], database='portal_db')
    execute("DELETE FROM app_log WHERE action = %s AND detail LIKE %s",
            ['自助注册', '%' + UN + '%'], database='portal_db')
    check('探针账号已清理',
          query_one("SELECT COUNT(*) n FROM app_user WHERE username = %s",
                    [UN], database='portal_db')['n'] == 0)

    print('\n结果：' + ('全部通过' if ok else '有用例失败'))
    return 0 if ok else 1


if __name__ == '__main__':
    raise SystemExit(main())
