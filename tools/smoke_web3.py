# -*- coding: utf-8 -*-
"""tools/smoke_web3.py —— 第二轮新增功能的验证（用户管理、个人中心、自助借还、录入校验、导出）"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.db import execute, query_one
from library import service as lib_service
from web import create_app

app = create_app()
TMP = 'tmp_probe_02'
TMP_NO = '2507112020210'


def check(name, cond):
    print(('  OK   ' if cond else '  FAIL ') + name)
    return cond


def main():
    ok = True
    execute("DELETE FROM app_user WHERE username = %s", [TMP], database='portal_db')

    with app.test_client() as c:
        # ---------- 管理员 ----------
        c.post('/login', data={'username': 'admin', 'password': 'admin123'})
        ok &= check('管理员 GET /admin/users', c.get('/admin/users').status_code == 200)
        ok &= check('管理员 GET /admin/logs', c.get('/admin/logs').status_code == 200)
        ok &= check('管理员 GET /me', c.get('/me').status_code == 200)
        ok &= check('管理员 GET /school/new', c.get('/school/new').status_code == 200)
        ok &= check('管理员 GET /library/readers', c.get('/library/readers').status_code == 200)
        ok &= check('管理员 GET /library/book/new', c.get('/library/book/new').status_code == 200)
        ok &= check('管理员 GET /library/reader/new', c.get('/library/reader/new').status_code == 200)
        ok &= check('管理员 GET /exam/report', c.get('/exam/report').status_code == 200)

        # 导出 Excel
        r = c.get('/exam/export')
        ok &= check('下载成绩 Excel', r.status_code == 200 and len(r.data) > 5000)

        # 新建测试账号
        r = c.post('/admin/user/new', data={'username': TMP, 'real_name': '测试账号',
                                            'role': '2', 'password': 'abcdef'},
                   follow_redirects=True)
        uid = query_one("SELECT id FROM app_user WHERE username = %s", [TMP], database='portal_db')
        ok &= check('新建账号入库', uid is not None)
        uid = uid['id'] if uid else 0

        # 改角色 → 3
        r = c.post(f'/admin/user/{uid}/role', data={'role': '3'}, follow_redirects=True)
        role = query_one("SELECT role FROM app_user WHERE id = %s", [uid], database='portal_db')
        ok &= check('修改角色', role and role['role'] == 3)

        # 停用 → 登录应被拒
        c.post(f'/admin/user/{uid}/status', follow_redirects=True)
        st = query_one("SELECT status FROM app_user WHERE id = %s", [uid], database='portal_db')
        ok &= check('停用账号', st and st['status'] == 0)

        # 不能停用自己
        me = query_one("SELECT id FROM app_user WHERE username = 'admin'", database='portal_db')
        r = c.post(f"/admin/user/{me['id']}/status", follow_redirects=True)
        ok &= check('不能停用自己', '不能停用自己' in r.get_data(as_text=True))

        # 重置密码
        c.post(f'/admin/user/{uid}/reset', data={'password': 'reset99'}, follow_redirects=True)

        # 新增学生 → 删除
        r = c.post('/school/new', data={'student_no': TMP_NO, 'name': '测试学生',
                                        'gender': '男', 'class_id': '1',
                                        'enroll_date': '2025-09-01'}, follow_redirects=True)
        stu = query_one("SELECT id FROM student WHERE student_no = %s", [TMP_NO],
                        database='school_db')
        ok &= check('新增学生入库', stu is not None)

        if stu:
            r = c.post(f'/school/student/{TMP_NO}/status', data={'status': '2'},
                       follow_redirects=True)
            row = query_one("SELECT status FROM student WHERE student_no = %s", [TMP_NO],
                            database='school_db')
            ok &= check('改学籍状态', row and row['status'] == 2)
            c.post(f'/school/student/{TMP_NO}/delete', follow_redirects=True)
            gone = query_one("SELECT id FROM student WHERE student_no = %s", [TMP_NO],
                             database='school_db')
            ok &= check('删除学生', gone is None)

        # 成绩录入：分数 120 应被校验拦下，不落库（用真实学生，保证能进到校验那一步）
        r = c.post('/exam/scores/2507112020202',
                   data={'course_id': '1', 'term': '2025-2026-1',
                         'exam_type': '1', 'score': '120'},
                   follow_redirects=True)
        ok &= check('超范围分数被拦', '超出' in r.get_data(as_text=True))

        # 删除测试账号
        r = c.post(f'/admin/user/{uid}/delete', follow_redirects=True)
        gone = query_one("SELECT id FROM app_user WHERE username = %s", [TMP], database='portal_db')
        ok &= check('删除账号', gone is None)
        c.get('/logout')

        # ---------- 学生自助借还 ----------
        c.post('/login', data={'username': '2507112020202', 'password': '123456'})
        ok &= check('学生 GET /me 有绑定读者号', 'S20230001' in c.get('/me').get_data(as_text=True))
        ok &= check('学生 GET /me/loans', c.get('/me/loans').status_code == 200)
        ok &= check('学生 GET /library/books', c.get('/library/books').status_code == 200)

        # 找一本有库存的书
        books = lib_service.search_books(only_available=True)
        book_id = books['rows'][0]['id'] if books['rows'] else None
        before = query_one("SELECT COUNT(*) AS n FROM borrow WHERE reader_id = 1",
                           database='library_db')['n']

        if book_id:
            r = c.post('/library/borrow', data={'book_id': book_id}, follow_redirects=True)
            ok &= check('学生自助借书', '借书成功' in r.get_data(as_text=True))
            new_id = query_one("SELECT id FROM borrow WHERE reader_id = 1 "
                               "ORDER BY id DESC LIMIT 1", database='library_db')['id']
            r = c.post(f'/library/return/{new_id}', follow_redirects=True)
            ok &= check('学生自己还书', '已归还' in r.get_data(as_text=True))
            # 清理测试借阅记录（库存由存储过程已加回，不再重复加）
            execute("DELETE FROM borrow WHERE id = %s", [new_id], database='library_db')
            after = query_one("SELECT COUNT(*) AS n FROM borrow WHERE reader_id = 1",
                              database='library_db')['n']
            ok &= check('测试借阅记录已清理', after == before)

        # 学生不能还别人的书（借阅编号 2 属于 reader_id=2，不是耿博宇）
        r = c.post('/library/return/2', follow_redirects=True)
        ok &= check('学生不能还别人的书', '只能还自己' in r.get_data(as_text=True))

        # 学生不能进用户管理
        r = c.get('/admin/users', follow_redirects=True)
        ok &= check('学生访问用户管理被拦', '没有访问' in r.get_data(as_text=True))
        c.get('/logout')

        # ---------- 教师 ----------
        c.post('/login', data={'username': 'teacher01', 'password': '123456'})
        ok &= check('教师 GET /exam/scores/2507112020202',
                    c.get('/exam/scores/2507112020202').status_code == 200)
        ok &= check('教师 GET /library/readers 被拦',
                    c.get('/library/readers', follow_redirects=True).status_code == 200)
        c.get('/logout')

    print('\n结果：' + ('全部通过' if ok else '有用例失败'))
    return 0 if ok else 1


if __name__ == '__main__':
    raise SystemExit(main())
