# -*- coding: utf-8 -*-
"""tools/smoke_web12.py —— 第十二轮：成绩单二维码、馆藏统计导出、每日定时推送"""

import datetime
import io
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.db import execute, query_one, transaction
from exam import transcript
from school import service as school_service
from web import create_app

app = create_app()
ok = True
STU = '2507112020202'
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def check(name, cond):
    global ok
    print(('  OK   ' if cond else '  FAIL ') + name)
    if not cond:
        ok = False


def main():
    detail = school_service.get_student_detail(STU)
    plain = transcript.build_transcript_pdf(detail)
    with_qr = transcript.build_transcript_pdf(
        detail, verify_url='http://127.0.0.1:5000/exam/transcript/verify'
                           '?sno=2507112020202&code=' + transcript.verify_code(detail))
    check('带二维码 PDF 体积更大', len(with_qr) > len(plain))
    check('二维码以图片对象嵌入', b'/Image' in with_qr)

    with app.test_client() as c:
        # ---------- PDF 接口 ----------
        c.post('/login', data={'username': 'admin', 'password': 'admin123'})
        r = c.get(f'/exam/transcript/{STU}')
        check('成绩单下载 200', r.status_code == 200)
        check('下载的 PDF 含水印与图片', b'/Image' in r.data and len(r.data) > 3000)

        # ---------- 馆藏统计导出 ----------
        r = c.get('/library/stats/export')
        check('统计导出 200', r.status_code == 200)
        check('是 xlsx 内容类型', 'spreadsheetml' in r.headers.get('Content-Type', ''))
        import openpyxl
        wb = openpyxl.load_workbook(io.BytesIO(r.data))
        check('五个 sheet', len(wb.sheetnames) == 5)
        check('sheet 名正确',
              wb.sheetnames == ['总览', '分类统计', '借阅热度Top10', '读者结构', '月度趋势'])
        check('分类统计有数据行', wb['分类统计'].max_row >= 2)
        check('总览含馆藏总册数', wb['总览']['A1'].value == '馆藏总册数')
        c.get('/logout')

        c.post('/login', data={'username': 'lib01', 'password': '123456'})
        check('图书管理员也能导出', c.get('/library/stats/export').status_code == 200)
        c.get('/logout')

        c.post('/login', data={'username': 'teacher01', 'password': '123456'})
        r = c.get('/library/stats/export')
        check('教师被拦（302）', r.status_code == 302)
        c.get('/logout')

    # ---------- 每日推送脚本 ----------
    due = (datetime.date.today() + datetime.timedelta(days=2)).isoformat()
    with transaction(database='library_db') as conn:
        with conn.cursor() as cur:
            cur.execute("INSERT INTO borrow (book_id, reader_id, admin_id, borrow_date, "
                        "due_date, status) VALUES (1, 1, 1, %s, %s, 1)",
                        (datetime.date.today().isoformat(), due))
            bid = cur.lastrowid

    def run_script():
        return subprocess.run([sys.executable, os.path.join(ROOT, 'tools',
                                                           'push_due_notices.py')],
                              capture_output=True, text=True, encoding='utf-8')

    p1 = run_script()
    check('脚本退出码 0', p1.returncode == 0)
    n1 = query_one("SELECT COUNT(*) n FROM app_notice WHERE title LIKE %s",
                   ['%即将到期%'], database='portal_db')['n']
    check('脚本发出通知', n1 >= 1)
    p2 = run_script()
    n2 = query_one("SELECT COUNT(*) n FROM app_notice WHERE title LIKE %s",
                   ['%即将到期%'], database='portal_db')['n']
    check('同一天再跑不重复', p2.returncode == 0 and n2 == n1)
    log_path = os.path.join(ROOT, 'logs', 'due_push.log')
    check('推送日志已写', os.path.exists(log_path)
          and '发送通知' in open(log_path, encoding='utf-8').read())

    # ---------- 清理 ----------
    execute("DELETE FROM borrow WHERE id = %s", [bid], database='library_db')
    execute("DELETE FROM app_notice WHERE title LIKE %s", ['%即将到期%'],
            database='portal_db')
    check('借阅恢复 11 条',
          query_one("SELECT COUNT(*) n FROM borrow", database='library_db')['n'] == 11)
    check('到期通知已清',
          query_one("SELECT COUNT(*) n FROM app_notice WHERE title LIKE %s",
                    ['%即将到期%'], database='portal_db')['n'] == 0)

    print('\n结果：' + ('全部通过' if ok else '有用例失败'))
    return 0 if ok else 1


if __name__ == '__main__':
    raise SystemExit(main())
