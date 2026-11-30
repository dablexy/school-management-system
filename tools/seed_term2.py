# -*- coding: utf-8 -*-
"""tools/seed_term2.py —— 补一学期演示成绩（2025-2026-2），让跨学期趋势有第二个点
可重复运行：先删该学期旧数据再插入，最后重算 exam_summary。
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.db import execute, query_all
from exam import analysis

TARGET = '2025-2026-2'


def main():
    rows = query_all("SELECT student_no, name, class_name, course_no, course_name, credit, "
                     "score FROM exam_score WHERE term = '2025-2026-1' ORDER BY student_no, course_no",
                     database='exam_db')
    # 各课程在第二学期的整体涨跌（分），模拟“有的课进步、有的课退步”
    offset = {'C001': 3, 'C002': -2, 'C003': 4, 'C004': 5}

    execute("DELETE FROM exam_score WHERE term = %s", [TARGET], database='exam_db')
    inserted = 0
    for r in rows:
        if r['score'] is None:
            new_score = None
        else:
            delta = offset.get(r['course_no'], 0)
            new_score = max(0, min(100, float(r['score']) + delta))
        execute("INSERT INTO exam_score (student_no, name, class_name, course_no, "
                "course_name, credit, score, term) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                [r['student_no'], r['name'], r['class_name'], r['course_no'],
                 r['course_name'], r['credit'], new_score, TARGET],
                database='exam_db')
        inserted += 1

    summary_rows = analysis.rebuild_summary()
    # rebuild_summary 会按全部学期重算 exam_summary
    out = {'term_rows': inserted, 'summary_rows': summary_rows,
           'total': query_all("SELECT COUNT(*) n FROM exam_score", database='exam_db')[0]['n']}
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        'seed_term2_result.json')
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False)
    print('DONE')


if __name__ == '__main__':
    main()
