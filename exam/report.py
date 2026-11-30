# -*- coding: utf-8 -*-
"""exam/report.py —— 报表：读汇总表、生成文本报表、导出 Excel"""

import pandas as pd
from core.db import query_all
from core.errors import BusinessError
from exam import analysis
# 报表要复用 analysis 的总体指标，不重复实现

DB = 'exam_db'

SUMMARY_COLS = ("term, course_no, course_name, cnt, avg_score, "
                "pass_rate, max_score, min_score")


# ==================== 区域 1：取数据 ====================

def summary_table(term=None):
    """读预聚合的汇总表，毫秒级"""
    sql = f"SELECT {SUMMARY_COLS} FROM exam_summary"
    # f-string 只拼列名常量，不拼用户输入
    if term:
        return query_all(sql + " WHERE term = %s", [term], database=DB)
        # 学期走参数，不拼进字符串
    return query_all(sql + " ORDER BY term, course_no", database=DB)

def detail_table(term=None):
    """读明细，用于导出和明细页"""
    sql = ("SELECT student_no, name, class_name, course_no, course_name, "
           "credit, score, term FROM exam_score")
    if term:
        return query_all(sql + " WHERE term = %s", [term], database=DB)
    return query_all(sql + " ORDER BY term, course_no, student_no", database=DB)


# ==================== 区域 2：文本报表 ====================

def build_text(term=None, rows=None):
    """拼一份可以直接贴进报告的文本报表；rows 可传入已过滤的明细"""
    rows = rows if rows is not None else detail_table(term)
    if not rows:
        raise BusinessError('没有成绩数据，请先导入')

    df = pd.DataFrame(rows)
    df['score'] = pd.to_numeric(df['score'], errors='coerce')
    ov = analysis.overview(df)
    by_course = analysis.by_course(df)

    lines = []
    lines.append('=' * 52)
    lines.append(f'成绩分析报表    学期：{term or "全部"}')
    lines.append('=' * 52)
    lines.append(f'记录数 {ov["records"]}   学生 {ov["students"]} 人   '
                 f'课程 {ov["courses"]} 门')
    lines.append(f'平均分 {ov["avg"]}   及格率 {ov["pass_rate"]}%   '
                 f'最高 {ov["max"]}   最低 {ov["min"]}')
    lines.append('-' * 52)
    lines.append(f'{"课程编号":<10}{"课程名称":<18}{"人数":>6}{"均分":>8}{"及格率":>9}')
    for _, r in by_course.iterrows():
        lines.append(f'{r["course_no"]:<14}{r["course_name"]:<20}'
                     f'{int(r["cnt"]):>6}{r["avg"]:>8}{r["pass_rate"]:>8}%')
    lines.append('-' * 52)
    return '\n'.join(lines)


# ==================== 区域 3：导出 Excel ====================

def export_excel(path, term=None, rows=None, summary=None):
    """
    导出三张工作表：成绩明细、课程汇总、总体指标。
    参数：path —— 目标文件路径（.xlsx）
          rows / summary —— 可传入已过滤的数据（教师只看自己带的课）
    """
    detail_rows = rows if rows is not None else detail_table(term)
    if not detail_rows:
        raise BusinessError('没有成绩数据，请先导入')
    detail = pd.DataFrame(detail_rows)
    detail['score'] = pd.to_numeric(detail['score'], errors='coerce')
    detail['credit'] = pd.to_numeric(detail['credit'], errors='coerce')

    summary_rows = summary if summary is not None else (summary_table(term) or [])
    summary = pd.DataFrame(summary_rows or [])
    ov = analysis.overview(detail)
    ov_df = pd.DataFrame([
        {'指标': '记录数', '值': ov['records']},
        {'指标': '学生人数', '值': ov['students']},
        {'指标': '课程数', '值': ov['courses']},
        {'指标': '平均分', '值': ov['avg']},
        {'指标': '及格率(%)', '值': ov['pass_rate']},
        {'指标': '最高分', '值': ov['max']},
        {'指标': '最低分', '值': ov['min']},
    ])
    # DataFrame(字典列表)：每行一条指标，导出成规整的两列表

    with pd.ExcelWriter(path, engine='openpyxl') as writer:
        # 上下文管理器：结束时自动保存并关闭文件
        detail.to_excel(writer, sheet_name='成绩明细', index=False)
        # index=False：不把行号写进 Excel，否则会多一列无意义的 0、1、2
        summary.to_excel(writer, sheet_name='课程汇总', index=False)
        ov_df.to_excel(writer, sheet_name='总体指标', index=False)
    return path
