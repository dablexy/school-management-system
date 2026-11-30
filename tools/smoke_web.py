# -*- coding: utf-8 -*-
"""tools/smoke_web17.py —— 第十七轮：四个身份端到端实测（建档案→通知→选课→录入→私信→越权）

与前面几轮不同：这一轮不只断言页面 200，而是每一步都回库核对“有没有真的写进去、
通知有没有真的发给目标账号、角色权限有没有真的拦住”。
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.db import execute, query_all, query_one
from web import create_app

app = create_app()
ok = True
STU = '2026999900002'
ACC = 'e2e_stu01'
PWD = 'abc123456'


def check(name, cond):
    global ok
    print(('  OK   ' if cond else '  FAIL ') + name)
    if not cond:
        ok = False


def uid_of(username):
    row = query_one("SELECT id FROM app_user WHERE username = %s", [username],
                    database='portal_db')
    return row['id'] if row else None


def main():
    # 清历史残留
    execute("DELETE FROM app_message WHERE title LIKE %s", ['[E2E]%'], database='portal_db')
    execute("DELETE FROM app_user WHERE username = %s", [ACC], database='portal_db')
    execute("DELETE FROM score WHERE student_id IN (SELECT id FROM student WHERE student_no = %s)",
            [STU], database='school_db')
    execute("DELETE FROM enrollment WHERE student_id IN "
            "(SELECT id FROM student WHERE student_no = %s)", [STU], database='school_db')
    execute("DELETE FROM student WHERE student_no = %s", [STU], database='school_db')
    # 记录测试前的真实数据量，避免把用户已有私信与成绩当成测试残留
    base_msg = query_one("SELECT COUNT(*) n FROM app_message", [], database='portal_db')['n']
    base_score = query_one("SELECT COUNT(*) n FROM score", [], database='school_db')['n']

    class_row = query_one("SELECT id FROM class ORDER BY id LIMIT 1", [], database='school_db')
    course = query_one("SELECT id, course_no, name FROM course WHERE course_no = 'C001'",
                       [], database='school_db')
    teacher_uid = uid_of('teacher01')
    admin_uid = uid_of('admin')
    lib_uid = uid_of('lib01')

    # ==================== 1. 管理员：建档案 + 开账号 + 通知 ====================
    with app.test_client() as c:
        c.post('/login', data={'username': 'admin', 'password': 'admin123'})
        r = c.post('/school/new', data={
            'student_no': STU, 'name': '端到端测试生', 'gender': '男',
            'birth_date': '2006-02-02', 'class_id': class_row['id'],
            'enroll_date': '2025-09-01', 'create_account': '1',
            'account_username': ACC, 'account_password': PWD},
            follow_redirects=True).get_data(as_text=True)
        check('建档案成功提示', '已录入' in r)
        check('学生档案入库',
              query_one("SELECT COUNT(*) n FROM student WHERE student_no = %s", [STU],
                        database='school_db')['n'] == 1)
        check('账号入库', uid_of(ACC) is not None)
        check('账号自动绑定学号',
              query_one("SELECT student_no FROM app_user WHERE username = %s", [ACC],
                        database='portal_db')['student_no'] == STU)
        new_uid = uid_of(ACC)
        notices_n = query_one("SELECT COUNT(*) n FROM app_notice WHERE user_id = %s", [new_uid],
                              database='portal_db')['n']
        check('建档案真的给学生发了通知', notices_n >= 1)

        # 选课 + 通知
        r = c.post('/school/enroll', data={'student_no': STU, 'course_id': course['id'],
                                           'term': '2025-2026-1'},
                   follow_redirects=True).get_data(as_text=True)
        check('选课成功', '选课已添加' in r)
        check('选课入库',
              query_one("SELECT COUNT(*) n FROM enrollment e JOIN student s ON s.id=e.student_id "
                        "WHERE s.student_no = %s", [STU], database='school_db')['n'] == 1)
        check('选课给学生发了通知',
              query_one("SELECT COUNT(*) n FROM app_notice WHERE user_id = %s "
                        "AND title = %s", [new_uid, '新增课程'],
                        database='portal_db')['n'] == 1)

        # 解绑再绑定 → 通知
        c.post(f'/admin/user/{new_uid}/student-no', data={'student_no': ''},
               follow_redirects=True)
        check('解绑生效',
              query_one("SELECT student_no FROM app_user WHERE id = %s", [new_uid],
                        database='portal_db')['student_no'] is None)
        r = c.post(f'/admin/user/{new_uid}/student-no', data={'student_no': STU},
                   follow_redirects=True).get_data(as_text=True)
        check('重新绑定成功', '已绑定学号' in r)
        check('绑定学号发了通知',
              query_one("SELECT COUNT(*) n FROM app_notice WHERE user_id = %s "
                        "AND title = %s", [new_uid, '账号已绑定学号'],
                        database='portal_db')['n'] == 1)

        # 私信：管理员 → 新生
        c.post('/msg/new', data={'to_id': new_uid, 'title': '[E2E]管理员私信',
                                 'body': '这是管理员发给新生的消息'}, follow_redirects=True)
        check('管理员私信写入',
              query_one("SELECT COUNT(*) n FROM app_message WHERE title = %s AND to_id = %s",
                        ['[E2E]管理员私信', new_uid], database='portal_db')['n'] == 1)
        c.get('/logout')

    # ==================== 2. 教师：录入成绩 + 私信 ====================
    with app.test_client() as c:
        c.post('/login', data={'username': 'teacher01', 'password': '123456'})
        body = c.get('/exam/').get_data(as_text=True)
        check('教师成绩页只含自己课程', '数据库原理' in body and '操作系统' not in body)

        r = c.post(f'/exam/scores/{STU}', data={'course_id': course['id'],
                                               'term': '2025-2026-1', 'exam_type': '1',
                                               'score': '85', 'exam_date': '2026-01-10'},
                   follow_redirects=True).get_data(as_text=True)
        check('教师录入成绩成功', '成绩已录入' in r)
        check('成绩真的入库',
              query_one("SELECT COUNT(*) n FROM score sc JOIN student s ON s.id=sc.student_id "
                        "WHERE s.student_no = %s", [STU], database='school_db')['n'] == 1)
        check('成绩分数正确',
              query_one("SELECT sc.score FROM score sc JOIN student s ON s.id=sc.student_id "
                        "WHERE s.student_no = %s", [STU], database='school_db')['score'] == 85)
        check('成绩录入给学生发了通知',
              query_one("SELECT COUNT(*) n FROM app_notice WHERE user_id = %s "
                        "AND title = %s", [new_uid, '成绩已录入'],
                        database='portal_db')['n'] == 1)

        c.post('/msg/new', data={'to_id': new_uid, 'title': '[E2E]教师私信',
                                 'body': '作业记得交'}, follow_redirects=True)
        check('教师私信写入',
              query_one("SELECT COUNT(*) n FROM app_message WHERE title = %s AND to_id = %s",
                        ['[E2E]教师私信', new_uid], database='portal_db')['n'] == 1)

        check('教师进不了用户管理', c.get('/admin/users').status_code in (302, 403))
        check('教师进不了选课管理', c.get('/school/enroll').status_code in (302, 403))
        c.get('/logout')

    # ==================== 3. 学生：通知 / 课程 / 成绩 / 私信 / 越权 ====================
    with app.test_client() as c:
        c.post('/login', data={'username': ACC, 'password': PWD})
        body = c.get('/me/notices').get_data(as_text=True)
        check('学生看到档案通知', '学籍档案已录入' in body)
        check('学生看到选课通知', '新增课程' in body)
        check('学生看到绑定通知', '账号已绑定学号' in body)
        check('学生看到成绩通知', '成绩已录入' in body)
        body = c.get('/msg').get_data(as_text=True)
        check('消息中心提示系统通知未读', '系统通知' in body and '未读' in body)

        body = c.get('/school/my-courses').get_data(as_text=True)
        check('学生课表有课程与教师', 'C001' in body and '王老师' in body)
        check('学生课表显示成绩', '>85<' in body or '85' in body)

        body = c.get('/exam/me').get_data(as_text=True)
        check('学生成绩页有 85', '85' in body)
        r = c.get(f'/exam/transcript/{STU}')
        check('学生能下载自己的成绩单', r.status_code == 200 and b'%PDF' in r.data)

        body = c.get('/msg').get_data(as_text=True)
        check('学生收件箱有两条私信', '[E2E]管理员私信' in body and '[E2E]教师私信' in body)
        check('学生首页有未读红点', 'badge' in c.get('/').get_data(as_text=True))

        c.post('/msg/new', data={'to_id': teacher_uid, 'title': '[E2E]学生回复',
                                 'body': '收到，谢谢老师'}, follow_redirects=True)
        check('学生回复写入',
              query_one("SELECT COUNT(*) n FROM app_message WHERE title = %s AND to_id = %s",
                        ['[E2E]学生回复', teacher_uid], database='portal_db')['n'] == 1)

        check('学生进不了用户管理', c.get('/admin/users').status_code in (302, 403))
        check('学生进不了选课管理', c.get('/school/enroll').status_code in (302, 403))
        check('学生进不了馆藏统计', c.get('/library/stats').status_code in (302, 403))
        c.get('/logout')

    # ==================== 4. 图书管理员：消息 / 统计 / 越权 ====================
    with app.test_client() as c:
        c.post('/login', data={'username': 'lib01', 'password': '123456'})
        body = c.get('/msg/new').get_data(as_text=True)
        check('图书管理员能写消息页', '写消息' in body)
        c.post('/msg/new', data={'to_id': admin_uid, 'title': '[E2E]馆员私信',
                                 'body': '新书到了'}, follow_redirects=True)
        check('馆员私信发给管理员',
              query_one("SELECT COUNT(*) n FROM app_message WHERE title = %s AND to_id = %s",
                        ['[E2E]馆员私信', admin_uid], database='portal_db')['n'] == 1)
        check('馆员能导出馆藏统计', c.get('/library/stats/export').status_code == 200)
        check('馆员进不了成绩模块', c.get('/exam/', follow_redirects=False).status_code in (302, 403))
        c.get('/logout')

    # ==================== 5. 管理员复核收到的消息与日志 ====================
    with app.test_client() as c:
        c.post('/login', data={'username': 'admin', 'password': 'admin123'})
        body = c.get('/msg').get_data(as_text=True)
        check('管理员收到馆员私信', '[E2E]馆员私信' in body)
        body = c.get('/admin/logs?action=%E5%BD%95%E5%85%A5%E6%88%90%E7%BB%A9').get_data(as_text=True)
        check('录入成绩进了操作日志', '录入成绩' in body)
        c.get('/logout')

    # 教师收件箱应收到学生的回复
    with app.test_client() as c:
        c.post('/login', data={'username': 'teacher01', 'password': '123456'})
        body = c.get('/msg').get_data(as_text=True)
        check('教师收到学生回复', '[E2E]学生回复' in body)
        c.get('/logout')

    # ==================== 清理 ====================
    execute("DELETE FROM app_message WHERE title LIKE %s", ['[E2E]%'], database='portal_db')
    execute("DELETE FROM app_notice WHERE user_id = %s", [new_uid], database='portal_db')
    execute("DELETE FROM app_user WHERE username = %s", [ACC], database='portal_db')
    execute("DELETE FROM score WHERE student_id IN (SELECT id FROM student WHERE student_no = %s)",
            [STU], database='school_db')
    execute("DELETE FROM enrollment WHERE student_id IN "
            "(SELECT id FROM student WHERE student_no = %s)", [STU], database='school_db')
    execute("DELETE FROM student WHERE student_no = %s", [STU], database='school_db')
    execute("DELETE FROM app_log WHERE action = %s AND detail LIKE %s",
            ['录入成绩', '%' + STU + '%'], database='portal_db')

    check('测试学生与账号已清理',
          query_one("SELECT COUNT(*) n FROM student WHERE student_no = %s", [STU],
                    database='school_db')['n'] == 0
          and uid_of(ACC) is None)
    check('测试通知已清理',
          query_one("SELECT COUNT(*) n FROM app_notice WHERE user_id = %s", [new_uid],
                    database='portal_db')['n'] == 0)
    check('测试私信已清理',
          query_one("SELECT COUNT(*) n FROM app_message", [], database='portal_db')['n'] == base_msg)
    check('成绩总数回到测试前',
          query_one("SELECT COUNT(*) n FROM score", [], database='school_db')['n'] == base_score)
    check('选课表回到空',
          query_one("SELECT COUNT(*) n FROM enrollment", [], database='school_db')['n'] == 0)

    print('\n结果：' + ('全部通过' if ok else '有用例失败'))
    return 0 if ok else 1


if __name__ == '__main__':
    raise SystemExit(main())
