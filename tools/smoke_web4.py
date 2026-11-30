# -*- coding: utf-8 -*-
"""tools/smoke_web4.py —— 第三轮：教师身份绑定、按课程过滤、学期选择、图表、录入范围"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.db import query_one, query_all
from web import create_app

app = create_app()
ok = True


def check(name, cond):
    global ok
    print(('  OK   ' if cond else '  FAIL ') + name)
    if not cond:
        ok = False


def main():
    course_c003 = query_one("SELECT id FROM course WHERE course_no='C003'",
                            database='school_db')
    me_teacher = query_one("SELECT teacher_id, reader_no FROM app_user "
                           "WHERE username='teacher01'", database='portal_db')

    with app.test_client() as c:
        # ---------- 管理员：全量视图仍含 C003 ----------
        c.post('/login', data={'username': 'admin', 'password': 'admin123'})
        body = c.get('/exam/').get_data(as_text=True)
        check('管理员看得到 C003', 'C003' in body)
        check('管理员页面有图表', 'bar-fill' in body)
        check('管理员有导入表单', '导入成绩文件' in body)
        c.get('/logout')

        # ---------- 教师 ----------
        c.post('/login', data={'username': 'teacher01', 'password': '123456'})
        body = c.get('/me').get_data(as_text=True)
        check('个人中心显示绑定教师身份', '绑定教师身份' in body and '王老师' in body)
        check('教师已绑定 teacher_id', me_teacher and me_teacher['teacher_id'] == 1)

        body = c.get('/exam/').get_data(as_text=True)
        check('教师看得到自己的课 C001', 'C001' in body)
        check('教师看不到别人的课 C003', 'C003' not in body)
        check('教师页面有图表', 'bar-fill' in body)
        check('教师没有整批导入入口', '导入成绩文件' not in body)

        # 教师直接 POST 导入 → 被权限拦下
        r = c.post('/exam/upload', data={'term': '2025-2026-1'}, follow_redirects=True)
        check('教师导入被拦', '没有访问' in r.get_data(as_text=True))

        # 学期参数
        check('指定学期可访问', c.get('/exam/?term=2025-2026-1').status_code == 200)
        r = c.get('/exam/?term=garbage')
        check('非法学期回落默认', r.status_code == 200 and '2025-2026-1' in r.get_data(as_text=True))

        # 报表与导出
        check('教师文本报表', c.get('/exam/report?term=2025-2026-1').status_code == 200)
        r = c.get('/exam/export?term=2025-2026-1')
        check('教师导出 Excel', r.status_code == 200 and len(r.data) > 5000)

        # 录入页：下拉只含自己的课
        body = c.get('/exam/scores/2507112020202').get_data(as_text=True)
        check('录入页不含别人课程 C003', 'C003' not in body)
        check('录入页含自己课程 C001', 'C001' in body)

        # 强行提交别人课程 → 被拦且不写库
        if course_c003:
            before = query_one("SELECT COUNT(*) AS n FROM score WHERE course_id=%s",
                               [course_c003['id']], database='school_db')['n']
            r = c.post('/exam/scores/2507112020202',
                       data={'course_id': str(course_c003['id']), 'term': '2025-2026-1',
                             'exam_type': '1', 'score': '88'},
                       follow_redirects=True)
            after = query_one("SELECT COUNT(*) AS n FROM score WHERE course_id=%s",
                              [course_c003['id']], database='school_db')['n']
            check('教师不能录入别人课程', '只能录入自己课程' in r.get_data(as_text=True))
            check('越权提交没写库', before == after)
        c.get('/logout')

        # ---------- 学生：学期参数不能绕过权限 ----------
        c.post('/login', data={'username': '2507112020202', 'password': '123456'})
        r = c.get('/exam/?term=2025-2026-1', follow_redirects=True)
        check('学生访问成绩看板被导向我的成绩',
              '我的成绩' in r.get_data(as_text=True))
        c.get('/logout')

    print('\n结果：' + ('全部通过' if ok else '有用例失败'))
    return 0 if ok else 1


if __name__ == '__main__':
    raise SystemExit(main())
