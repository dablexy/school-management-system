# -*- coding: utf-8 -*-
"""tools/cross_device_check.py —— 用两个互不共享 Cookie 的会话模拟“手机 + 电脑”

手机会话：注册学生账号；电脑会话：管理员登录。
验证：账号、选课、私信是否在两个设备之间互通，登录状态互不影响。
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import requests

from core.db import execute, query_one

BASE = 'http://127.0.0.1:5000'
STU = '2026999900003'
ACC = 'phone_stu01'
PWD = 'abc123456'
ok = True


def check(name, cond):
    global ok
    print(('  OK   ' if cond else '  FAIL ') + name)
    if not cond:
        ok = False


def main():
    # 找一个教务库有档案、但还没被账号占用的学生
    free = query_one("SELECT s.student_no, s.name FROM student s "
                     "LEFT JOIN portal_db.app_user u ON u.student_no = s.student_no "
                     "WHERE u.id IS NULL AND s.status = 1 LIMIT 1", [], database='school_db')
    check('有可注册的学生档案', free is not None)
    no = free['student_no']

    # 清历史
    execute("DELETE FROM app_user WHERE username = %s", [ACC], database='portal_db')
    execute("DELETE FROM app_message WHERE title LIKE %s", ['[跨设备]%'], database='portal_db')

    phone = requests.Session()   # 手机：独立 Cookie
    pc = requests.Session()      # 电脑：独立 Cookie

    # ---------- 电脑：管理员登录 ----------
    r = pc.post(BASE + '/login', data={'username': 'admin', 'password': 'admin123'},
                allow_redirects=False)
    check('电脑端管理员登录成功', r.status_code == 302)
    check('电脑端首页可访问', pc.get(BASE + '/').status_code == 200)

    # ---------- 手机：注册学生账号 ----------
    r = phone.post(BASE + '/register', data={'username': ACC, 'password': PWD,
                                             'password2': PWD, 'real_name': free['name'],
                                             'role': '3', 'student_no': no},
                   allow_redirects=False)
    check('手机端注册成功并直接登录', r.status_code == 302 and r.headers['Location'] == '/')
    check('手机端首页是自己的账号', free['name'] in phone.get(BASE + '/').text)

    # ---------- 电脑：管理员能看到手机注册的账号 ----------
    check('电脑端用户管理出现新账号', ACC in pc.get(BASE + '/admin/users').text)
    # 两个会话互不影响
    check('手机注册没有把电脑踢下线', '系统管理员' in pc.get(BASE + '/').text)
    check('电脑登录不影响手机登录', '我的课程' in phone.get(BASE + '/').text)

    uid = query_one("SELECT id FROM app_user WHERE username = %s", [ACC],
                    database='portal_db')['id']

    # ---------- 电脑发消息 → 手机收 ----------
    pc.post(BASE + '/msg/new', data={'to_id': uid, 'title': '[跨设备]电脑发给手机',
                                     'body': '这条消息应该出现在手机的消息中心'})
    body = phone.get(BASE + '/msg').text
    check('手机收到电脑发的私信', '[跨设备]电脑发给手机' in body)
    check('手机顶栏出现未读红点', 'badge' in phone.get(BASE + '/').text)

    # ---------- 手机回复 → 电脑收 ----------
    phone.post(BASE + '/msg/new', data={'to_id': query_one(
        "SELECT id FROM app_user WHERE username = 'admin'", [], database='portal_db')['id'],
                                       'title': '[跨设备]手机回复电脑',
                                       'body': '手机这边能收到，并且能回复'})
    body = pc.get(BASE + '/msg').text
    check('电脑收到手机回复', '[跨设备]手机回复电脑' in body)

    # ---------- 电脑选课 → 手机看课表 ----------
    course = query_one("SELECT id FROM course WHERE course_no = 'C001'", [],
                       database='school_db')
    pc.post(BASE + '/school/enroll', data={'student_no': no, 'course_id': course['id'],
                                           'term': '2025-2026-1'})
    body = phone.get(BASE + '/school/my-courses').text
    check('手机看到电脑配的课', 'C001' in body)
    body = phone.get(BASE + '/me/notices').text
    check('手机收到选课通知', '新增课程' in body)

    # ---------- 电脑删账号 → 手机立刻失效 ----------
    pc.post(BASE + f'/admin/user/{uid}/delete')
    r = phone.get(BASE + '/', allow_redirects=False)
    check('账号被删后手机访问被踢回登录', r.status_code == 302)

    # ---------- 清理 ----------
    execute("DELETE FROM app_message WHERE title LIKE %s", ['[跨设备]%'], database='portal_db')
    execute("DELETE FROM app_notice WHERE user_id = %s", [uid], database='portal_db')
    execute("DELETE FROM app_user WHERE username = %s", [ACC], database='portal_db')
    execute("DELETE FROM enrollment WHERE student_id IN "
            "(SELECT id FROM student WHERE student_no = %s)", [no], database='school_db')
    check('测试数据已清理',
          query_one("SELECT COUNT(*) n FROM app_user WHERE username = %s", [ACC],
                    database='portal_db')['n'] == 0)

    print('\n结果：' + ('全部通过' if ok else '有用例失败'))
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
