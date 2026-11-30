# -*- coding: utf-8 -*-
"""tools/smoke_web8.py —— 第七轮：第二学期趋势、图书分类筛选"""

import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.db import query_one
from web import create_app

app = create_app()
ok = True


def check(name, cond):
    global ok
    print(('  OK   ' if cond else '  FAIL ') + name)
    if not cond:
        ok = False


def main():
    check('exam_score 已含两个学期',
          query_one("SELECT COUNT(DISTINCT term) n FROM exam_score",
                    database='exam_db')['n'] == 2)
    check('exam_summary 重算为 8 行',
          query_one("SELECT COUNT(*) n FROM exam_summary", database='exam_db')['n'] == 8)

    with app.test_client() as c:
        c.post('/login', data={'username': 'admin', 'password': 'admin123'})

        # ---------- 趋势：两个学期应连成折线 ----------
        body = c.get('/exam/trend').get_data(as_text=True)
        check('趋势页无单学期提示', '只有一个点' not in body)
        pts = re.search(r'<polyline class="series avg"\s+points="([^"]+)"', body)
        check('均分折线有两个点', pts and len(pts.group(1).split()) == 2)
        check('逐学期表两行', body.count('<tr>') >= 2 and '2025-2026-2' in body)
        check('出现环比涨跌', bool(re.search(r'class="up">\+|class="warn">[\-−]', body)))

        # ---------- 切到第二学期看板 ----------
        body = c.get('/exam/?term=2025-2026-2').get_data(as_text=True)
        check('第二学期看板有数据', '2025-2026-2' in body and '成绩明细' in body)
        check('第二学期明细 7 条', 'data-count="7"' in body)

        # ---------- 图书分类筛选 ----------
        cat = query_one("SELECT id, name, (SELECT COUNT(*) FROM book b WHERE b.category_id=c.id) "
                        "AS n FROM category c WHERE EXISTS (SELECT 1 FROM book b "
                        "WHERE b.category_id=c.id) ORDER BY n DESC LIMIT 1",
                        database='library_db')
        body = c.get(f'/library/books?category_id={cat["id"]}').get_data(as_text=True)
        m = re.search(r'data-count="(\d+)"', body)
        check('分类筛选条数正确', m and int(m.group(1)) == cat['n'])
        check('分类下拉保留选中项', f'value="{cat["id"]}" selected' in body)
        c.get('/logout')

    print('\n结果：' + ('全部通过' if ok else '有用例失败'))
    return 0 if ok else 1


if __name__ == '__main__':
    raise SystemExit(main())
