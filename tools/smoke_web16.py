# -*- coding: utf-8 -*-
"""tools/smoke_web16.py —— 第十六轮：注册绑学号、管理员绑学号/开账号、选课与授课、站内私信"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.db import execute, query_one
from web import create_app

app = create_app()
ok = True
NEW_STU = '2026999900001'
ACC = 'reg_new_stu'


def check(name, cond):
    global ok
    print(('  OK   ' if cond else '  FAIL ') + name)
    if not cond:
        ok = False


def main():
    # 找一个“教务库有档案、但还没有账号绑定”的学生，用于注册测试
    free = query_one("SELECT s.student_no, s.name FROM student s "
                     "LEFT JOIN portal_db.app_user u ON u.student_no = s.student_no "
                     "WHERE u.id IS NULL LIMIT 1", [], database='school_db')
    check('存在未绑定账号的学生档案', free is not None)
    free_no = free['student_no']

    # 清理历史残留
    execute("DELETE FROM app_user WHERE username IN (%s, %s)", [ACC, 'reg_probe16'],
            database='portal_db')
    execute("DELETE FROM app_message WHERE title LIKE %s", ['[TEST]%'], database='portal_db')
    execute("DELETE FROM enrollment WHERE student_id IN "
            "(SELECT id FROM student WHERE student_no = %s)", ['2507112020202'],
            database='school_db')
    # 记录测试前的真实私信条数，避免把用户已有私信当成测试残留
    base_msg = query_one("SELECT COUNT(*) n FROM app_message", [], database='portal_db')['n']

    with app.test_client() as c:
        # ---------- 注册校验学号 ----------
        r = c.post('/register', data={'username': 'reg_probe16', 'password': 'abc123456',
                                      'password2': 'abc123456', 'real_name': '探针',
                                      'role': '3', 'student_no': '1234567890123'})
        check('假学号注册被拦', '教务库里没有这个学号' in r.get_data(as_text=True))
        check('假学号没入库',
              query_one("SELECT COUNT(*) n FROM app_user WHERE username = %s",
                        ['reg_probe16'], database='portal_db')['n'] == 0)

        r = c.post('/register', data={'username': 'reg_probe16', 'password': 'abc123456',
                                      'password2': 'abc123456', 'real_name': '探针',
                                      'role': '3', 'student_no': free_no})
        check('真学号注册成功并自动登录', r.status_code == 302 and r.headers['Location'] == '/')
        c.get('/logout')

        # ---------- 管理员绑定学号 ----------
        c.post('/login', data={'username': 'admin', 'password': 'admin123'})
        uid = query_one("SELECT id FROM app_user WHERE username = %s", ['reg_probe16'],
                        database='portal_db')['id']
        # 先解绑，再绑定不存在的学号，最后绑回真学号
        c.post(f'/admin/user/{uid}/student-no', data={'student_no': ''})
        check('解绑学号生效',
              query_one("SELECT student_no FROM app_user WHERE id = %s", [uid],
                        database='portal_db')['student_no'] is None)
        body = c.post(f'/admin/user/{uid}/student-no',
                      data={'student_no': '9999999999999'},
                      follow_redirects=True).get_data(as_text=True)
        check('绑定假学号被拦', '教务库里没有学号' in body)
        body = c.post(f'/admin/user/{uid}/student-no',
                      data={'student_no': free_no},
                      follow_redirects=True).get_data(as_text=True)
        check('绑定真学号成功', '已绑定学号' in body)
        body = c.get('/admin/users').get_data(as_text=True)
        check('用户管理有绑定按钮', '绑定' in body and 'student_no' in body)
        c.get('/logout')

        # ---------- 新增学生同时开账号 ----------
        c.post('/login', data={'username': 'admin', 'password': 'admin123'})
        classes = query_one("SELECT id FROM class ORDER BY id LIMIT 1", [], database='school_db')
        r = c.post('/school/new', data={'student_no': NEW_STU, 'name': '测试新生',
                                        'gender': '男', 'birth_date': '2006-01-01',
                                        'class_id': classes['id'], 'enroll_date': '2025-09-01',
                                        'create_account': '1', 'account_username': ACC,
                                        'account_password': 'abc123456'},
                    follow_redirects=True).get_data(as_text=True)
        check('学生档案已建',
              query_one("SELECT COUNT(*) n FROM student WHERE student_no = %s", [NEW_STU],
                        database='school_db')['n'] == 1)
        check('账号同时创建',
              query_one("SELECT COUNT(*) n FROM app_user WHERE username = %s", [ACC],
                        database='portal_db')['n'] == 1)
        check('页面提示账号已创建', '登录账号' in r)
        check('新账号自动绑学号',
              query_one("SELECT student_no FROM app_user WHERE username = %s", [ACC],
                        database='portal_db')['student_no'] == NEW_STU)

        # ---------- 选课 ----------
        courses = query_one("SELECT id, course_no, name FROM course ORDER BY id LIMIT 1", [],
                            database='school_db')
        body = c.get('/school/enroll').get_data(as_text=True)
        check('选课页可打开', '给学号加一门课' in body)
        r = c.post('/school/enroll', data={'student_no': '2507112020202',
                                           'course_id': courses['id'],
                                           'term': '2025-2026-1'},
                   follow_redirects=True).get_data(as_text=True)
        check('选课成功', '选课已添加' in r)
        check('选课入库',
              query_one("SELECT COUNT(*) n FROM enrollment e JOIN student s ON s.id=e.student_id "
                        "WHERE s.student_no = %s", ['2507112020202'],
                        database='school_db')['n'] == 1)
        body = c.post('/school/enroll', data={'student_no': '2507112020202',
                                              'course_id': courses['id'],
                                              'term': '2025-2026-1'},
                      follow_redirects=True).get_data(as_text=True)
        check('重复选课被拦', '已经选了这门课' in body)
        body = c.post('/school/enroll', data={'student_no': '2507112020202',
                                              'course_id': courses['id'],
                                              'term': '乱写学期'},
                      follow_redirects=True).get_data(as_text=True)
        check('学期格式校验', '学期格式应为' in body)
        c.get('/logout')

        # 学生端看到课表
        c.post('/login', data={'username': '2507112020202', 'password': '123456'})
        body = c.get('/school/my-courses').get_data(as_text=True)
        check('学生课表显示选课', courses['course_no'] in body and '我的课程' in body)
        c.get('/logout')

        # ---------- 授课教师 ----------
        c.post('/login', data={'username': 'admin', 'password': 'admin123'})
        teachers = query_one("SELECT id, name FROM teacher ORDER BY id LIMIT 2", [],
                             database='school_db')
        body = c.get('/school/courses').get_data(as_text=True)
        check('课程教师页可打开', '课程与授课教师' in body)
        r = c.post('/school/courses', data={'course_id': courses['id'],
                                            'teacher_id': teachers['id']},
                   follow_redirects=True).get_data(as_text=True)
        check('改授课教师成功', '授课教师已更新' in r)
        check('库里教师已改',
              query_one("SELECT teacher_id FROM course WHERE id = %s", [courses['id']],
                        database='school_db')['teacher_id'] == teachers['id'])

        # ---------- 私信 ----------
        stu_uid = query_one("SELECT id FROM app_user WHERE username = %s",
                            ['2507112020202'], database='portal_db')['id']
        body = c.get('/msg').get_data(as_text=True)
        check('消息中心可打开', '消息中心' in body and '收件箱' in body)
        r = c.post('/msg/new', data={'to_id': stu_uid, 'title': '[TEST]通知',
                                     'body': '这是一条测试私信'}, follow_redirects=True)
        check('发个人消息成功', '消息已发给' in r.get_data(as_text=True))
        check('发件箱有记录',
              query_one("SELECT COUNT(*) n FROM app_message WHERE title = %s",
                        ['[TEST]通知'], database='portal_db')['n'] == 1)

        r = c.post('/msg/new', data={'to_role': '3', 'title': '[TEST]群发',
                                     'body': '全体学生注意'}, follow_redirects=True)
        check('管理员群发学生成功', '已群发给' in r.get_data(as_text=True))
        n_all = query_one("SELECT COUNT(*) n FROM app_message WHERE title = %s",
                          ['[TEST]群发'], database='portal_db')['n']
        n_role3 = query_one("SELECT COUNT(*) n FROM app_user WHERE role = 3 AND status = 1",
                            [], database='portal_db')['n']
        check('群发覆盖全部学生账号', n_all == n_role3)
        c.get('/logout')

        # 学生收件箱 + 已读
        c.post('/login', data={'username': '2507112020202', 'password': '123456'})
        body = c.get('/msg').get_data(as_text=True)
        check('学生收到私信', '[TEST]通知' in body and '[TEST]群发' in body)
        check('未读徽标有数字', 'badge' in body)
        mid = query_one("SELECT id FROM app_message WHERE title = %s AND to_id = %s",
                        ['[TEST]通知', stu_uid], database='portal_db')['id']
        body = c.get(f'/msg/{mid}').get_data(as_text=True)
        check('能打开消息详情', '这是一条测试私信' in body)
        check('打开即已读',
              query_one("SELECT is_read FROM app_message WHERE id = %s", [mid],
                        database='portal_db')['is_read'] == 1)
        c.post('/msg/read-all')
        check('全部已读生效',
              query_one("SELECT COUNT(*) n FROM app_message WHERE to_id = %s AND is_read = 0",
                        [stu_uid], database='portal_db')['n'] == 0)
        c.get('/logout')

        # 越权：学生不能看别人的消息
        c.post('/login', data={'username': 'lib01', 'password': '123456'})
        r = c.get(f'/msg/{mid}')
        check('别人消息被拦', r.status_code == 302)
        c.get('/logout')

    # ---------- 清理 ----------
    execute("DELETE FROM app_message WHERE title LIKE %s", ['[TEST]%'], database='portal_db')
    execute("DELETE FROM app_user WHERE username IN (%s, %s)", [ACC, 'reg_probe16'],
            database='portal_db')
    execute("DELETE FROM student WHERE student_no = %s", [NEW_STU], database='school_db')
    execute("DELETE FROM enrollment WHERE student_id IN "
            "(SELECT id FROM student WHERE student_no = %s)", ['2507112020202'],
            database='school_db')
    execute("UPDATE course SET teacher_id = %s WHERE id = %s",
            [teachers['id'], courses['id']], database='school_db')

    check('测试账号已清理',
          query_one("SELECT COUNT(*) n FROM app_user WHERE username IN (%s, %s)",
                    [ACC, 'reg_probe16'], database='portal_db')['n'] == 0)
    check('测试学生已清理',
          query_one("SELECT COUNT(*) n FROM student WHERE student_no = %s", [NEW_STU],
                    database='school_db')['n'] == 0)
    check('选课记录已清理',
          query_one("SELECT COUNT(*) n FROM enrollment", [], database='school_db')['n'] == 0)
    check('私信已清理',
          query_one("SELECT COUNT(*) n FROM app_message", [], database='portal_db')['n'] == base_msg)

    print('\n结果：' + ('全部通过' if ok else '有用例失败'))
    return 0 if ok else 1


if __name__ == '__main__':
    raise SystemExit(main())
