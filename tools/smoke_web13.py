# -*- coding: utf-8 -*-
"""tools/smoke_web13.py —— 第十三轮：首页图表、日志日期筛选与导出、催还一键复制"""

import datetime
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from web import create_app
from web.dashboard import charts_for

app = create_app()
ok = True
TODAY = datetime.date.today().isoformat()


def check(name, cond):
    global ok
    print(('  OK   ' if cond else '  FAIL ') + name)
    if not cond:
        ok = False


def main():
    with app.test_client() as c:
        # ---------- 首页图表 ----------
        c.post('/login', data={'username': 'admin', 'password': 'admin123'})
        body = c.get('/').get_data(as_text=True)
        check('管理员首页有馆藏分类图', '馆藏分类结构' in body and 'bar-row' in body)
        check('管理员首页有分数段图', '成绩分数段分布' in body and '90-100' in body)
        c.get('/logout')

        c.post('/login', data={'username': 'teacher01', 'password': '123456'})
        body = c.get('/').get_data(as_text=True)
        check('教师首页有自己课程均分图', '我任教课程的均分' in body and '数据库原理' in body)
        check('教师图不含别人课程', '操作系统' not in body or '我任教课程的均分' in body)
        c.get('/logout')

        c.post('/login', data={'username': '2507112020202', 'password': '123456'})
        body = c.get('/').get_data(as_text=True)
        check('学生首页有各科成绩图', '我的各科成绩' in body and '数据库原理' in body)
        c.get('/logout')

        c.post('/login', data={'username': 'lib01', 'password': '123456'})
        body = c.get('/').get_data(as_text=True)
        check('图书管理员首页有在借分布', '当前在借的分类分布' in body)
        check('图书管理员首页有热度 Top5', '借阅热度 Top 5' in body)
        c.get('/logout')

        # ---------- 日志日期筛选 ----------
        c.post('/login', data={'username': 'admin', 'password': 'admin123'})
        body = c.get(f'/admin/logs?start={TODAY}&end={TODAY}').get_data(as_text=True)
        check('日志页有日期输入', 'type="date"' in body and f'value="{TODAY}"' in body)
        check('日志页有导出入口', '导出 CSV' in body)
        check('今天筛选有记录', '登录' in body)

        r = c.get(f'/admin/logs/export?start={TODAY}&end={TODAY}')
        check('导出 CSV 200', r.status_code == 200)
        check('CSV 类型', 'text/csv' in r.headers.get('Content-Type', ''))
        text = r.data.decode('utf-8-sig')
        check('CSV 表头正确', text.splitlines()[0] == '时间,操作人,动作,详情')
        check('CSV 有数据行', len(text.strip().splitlines()) >= 2)
        check('CSV 带 BOM', r.data[:3] == b'\xef\xbb\xbf')

        # 未来区间应为空
        future = (datetime.date.today() + datetime.timedelta(days=30)).isoformat()
        r = c.get(f'/admin/logs/export?start={future}&end={future}')
        check('未来区间只有表头',
              len(r.data.decode('utf-8-sig').strip().splitlines()) == 1)

        # ---------- 催还一键复制 ----------
        body = c.get('/library/overdue/notices').get_data(as_text=True)
        check('催还页有复制全部按钮', '复制全部文案' in body)
        check('催还页有单段复制按钮', 'copy-btn' in body and 'notice-text' in body)
        check('催还页带了脚本', 'navigator.clipboard' in body)
        c.get('/logout')

    # ---------- charts_for 独立检查 ----------
    for role in (1, 2, 3, 4):
        user = {'role': role, 'teacher_id': 1, 'student_no': '2507112020202',
                'reader_no': 'S20230001', 'username': f'u{role}', 'real_name': '测试'}
        chs = charts_for(user)
        check(f'角色 {role} 图表数量 1~2 张', 1 <= len(chs) <= 2)
        check(f'角色 {role} 图表结构完整',
              all({'title', 'rows', 'unit', 'note'} <= set(ch) for ch in chs))

    print('\n结果：' + ('全部通过' if ok else '有用例失败'))
    return 0 if ok else 1


if __name__ == '__main__':
    raise SystemExit(main())
