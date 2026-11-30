# -*- coding: utf-8 -*-
"""tools/smoke_web2.py —— 注册流程 + 借书异常路径（不写脏数据）"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.db import execute, query_one
from web import create_app

app = create_app()
TMP_USER = 'tmp_probe_01'


def main():
    with app.test_client() as c:
        # 先删掉上一轮可能残留的探针账号
        execute("DELETE FROM app_user WHERE username = %s", [TMP_USER], database='portal_db')

        # 1. 学生注册缺学号 → 应被拦
        r = c.post('/register', data={'username': TMP_USER, 'password': 'abcdef',
                                      'real_name': '探针', 'role': '3', 'student_no': ''},
                   follow_redirects=True)
        print('缺学号注册被拦：', '13 位学号' in r.get_data(as_text=True))

        # 2. 正常注册一个学生 → 成功并在库里出现
        r = c.post('/register', data={'username': TMP_USER, 'password': 'abcdef',
                                      'real_name': '探针', 'role': '3',
                                      'student_no': '2507112020209'},
                   follow_redirects=True)
        print('正常注册：', '注册成功' in r.get_data(as_text=True))
        row = query_one("SELECT username, role, student_no FROM app_user WHERE username = %s",
                        [TMP_USER], database='portal_db')
        print('入库确认：', row)

        # 3. 重复用户名 → 1062 翻成人话
        c.get('/logout')
        r = c.post('/register', data={'username': TMP_USER, 'password': 'abcdef',
                                      'real_name': '探针', 'role': '2'},
                   follow_redirects=True)
        print('重名注册：', '已经被占用' in r.get_data(as_text=True))

        # 4. 借书用不存在的读者号 → 应该提示且不写记录
        c.post('/login', data={'username': 'lib01', 'password': '123456'})
        r = c.post('/library/borrow', data={'book_id': 1, 'reader_no': 'NOPE0001'},
                   follow_redirects=True)
        print('不存在读者借书被拦：', '不存在' in r.get_data(as_text=True))

        # 5. 还一本不存在的借阅记录
        r = c.post('/library/return/99999', follow_redirects=True)
        print('还不存在的记录被拦：', '不存在' in r.get_data(as_text=True))

    execute("DELETE FROM app_user WHERE username = %s", [TMP_USER], database='portal_db')
    print('探针账号已清理')


if __name__ == '__main__':
    main()
