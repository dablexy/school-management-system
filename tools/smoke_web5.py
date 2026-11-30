# -*- coding: utf-8 -*-
"""tools/smoke_web5.py —— 第四轮：首页仪表盘 + 批量录入"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.db import execute, query_all, query_one
from web import create_app

app = create_app()
ok = True
STU_NO = '2507112020202'
TERM = '2025-2026-1'


def check(name, cond):
    global ok
    print(('  OK   ' if cond else '  FAIL ') + name)
    if not cond:
        ok = False


def main():
    stu = query_one("SELECT id FROM student WHERE student_no = %s", [STU_NO],
                    database='school_db')
    c001 = query_one("SELECT id, course_no FROM course WHERE course_no = 'C001'",
                     database='school_db')

    keys = {(r['course_id'], r['term'], r['exam_type'])
            for r in query_all("SELECT sc.course_id, sc.term, sc.exam_type FROM score sc "
                               "JOIN student s ON s.id = sc.student_id "
                               "WHERE s.student_no = %s", [STU_NO], database='school_db')}
    free_type = next(t for t in (3, 2, 1) if (c001['id'], TERM, t) not in keys)

    with app.test_client() as c:
        # ---------- 四身份首页仪表盘 ----------
        c.post('/login', data={'username': 'admin', 'password': 'admin123'})
        body = c.get('/').get_data(as_text=True)
        check('管理员首页有总览', '在读学生' in body and '成绩记录' in body)
        c.get('/logout')

        c.post('/login', data={'username': 'teacher01', 'password': '123456'})
        body = c.get('/').get_data(as_text=True)
        check('教师首页有总览', '我的课程' in body and '我的课程及格率' in body)
        check('教师首页课程数=3', '>3</b>' in body or '3<small' in body)

        # ---------- 批量录入 ----------
        # 1) 超范围分数被拦
        r = c.post(f'/exam/scores/{STU_NO}',
                   data={'batch': '1', 'batch_term': TERM,
                         'batch_exam_type': str(free_type),
                         f'score_{c001["id"]}': '120'},
                   follow_redirects=True)
        check('批量录入超范围被拦', '超出 0~100' in r.get_data(as_text=True))

        # 2) 正常批量录入
        r = c.post(f'/exam/scores/{STU_NO}',
                   data={'batch': '1', 'batch_term': TERM,
                         'batch_exam_type': str(free_type),
                         f'score_{c001["id"]}': '75'},
                   follow_redirects=True)
        check('批量录入成功', '已批量录入 1 门' in r.get_data(as_text=True))
        inserted = query_one("SELECT id FROM score WHERE student_id = %s AND course_id = %s "
                             "AND term = %s AND exam_type = %s",
                             [stu['id'], c001['id'], TERM, free_type], database='school_db')
        check('成绩已写库', inserted is not None)

        # 3) 重复提交 → 跳过，不报错
        r = c.post(f'/exam/scores/{STU_NO}',
                   data={'batch': '1', 'batch_term': TERM,
                         'batch_exam_type': str(free_type),
                         f'score_{c001["id"]}': '80'},
                   follow_redirects=True)
        check('重复组合被跳过', ('跳过已有成绩' in r.get_data(as_text=True))
              or ('没有需要新增' in r.get_data(as_text=True)))
        cnt = query_one("SELECT COUNT(*) AS n FROM score WHERE student_id = %s AND course_id = %s "
                        "AND term = %s AND exam_type = %s",
                        [stu['id'], c001['id'], TERM, free_type], database='school_db')['n']
        check('重复提交没多写一行', cnt == 1)

        # 4) 留空全部跳过
        r = c.post(f'/exam/scores/{STU_NO}',
                   data={'batch': '1', 'batch_term': TERM, 'batch_exam_type': '1',
                         f'score_{c001["id"]}': ''},
                   follow_redirects=True)
        check('全部留空时给出提示', '没有需要新增' in r.get_data(as_text=True))

        # 清掉测试成绩
        if inserted:
            execute("DELETE FROM score WHERE id = %s", [inserted['id']], database='school_db')
        c.get('/logout')

        # ---------- 学生与图书管理员首页 ----------
        c.post('/login', data={'username': STU_NO, 'password': '123456'})
        body = c.get('/').get_data(as_text=True)
        check('学生首页有总览', '我的平均分' in body and '及格门数' in body)
        c.get('/logout')

        c.post('/login', data={'username': 'lib01', 'password': '123456'})
        body = c.get('/').get_data(as_text=True)
        check('图书管理员首页有总览', '读者人数' in body and '逾期未还' in body)

    print('\n结果：' + ('全部通过' if ok else '有用例失败'))
    return 0 if ok else 1


if __name__ == '__main__':
    raise SystemExit(main())
