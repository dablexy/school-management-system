# -*- coding: utf-8 -*-
"""exam/analysis.py —— 成绩统计：pandas 分组、分段、与 SQL 汇总对账"""

# ==================== 区域 1：导入与常量 ====================

import pandas as pd
from core.db import query_all, transaction
from core.errors import BusinessError

DB = 'exam_db'
DETAIL_SQL = ("SELECT student_no, name, class_name, course_no, course_name, "
              "credit, score, term FROM exam_score")

SUMMARY_SQL = ("INSERT INTO exam_summary (term, course_no, course_name, cnt, "
               "avg_score, pass_rate, max_score, min_score) "
               "VALUES (%s, %s, %s, %s, %s, %s, %s, %s)")


# ==================== 区域 2：取数据 ====================

def load_detail(term=None):
    """把成绩明细读进 DataFrame；term 为 None 表示全部学期"""
    if term:
        rows = query_all(DETAIL_SQL + " WHERE term = %s", [term], database=DB)
    else:
        rows = query_all(DETAIL_SQL, database=DB)
    if not rows:
        raise BusinessError('没有成绩数据，请先导入')
    df = pd.DataFrame(rows)
    # DataFrame(字典列表)：每行一个字典，键自动变成列名
    df['score'] = pd.to_numeric(df['score'], errors='coerce')
    # 库里 score 是 DECIMAL，取回来是 Decimal，转 float 才能算 mean
    df['credit'] = pd.to_numeric(df['credit'], errors='coerce')
    return df


# ==================== 区域 3：总体指标 ====================

def overview(df):
    """一行总览：记录数、学生数、课程数、均分、及格率、最高最低"""
    scores = df['score']
    return {
        'records': len(df),
        'students': int(df['student_no'].nunique()),
        # nunique 去重计数：一个学生多门课只算一人
        'courses': int(df['course_no'].nunique()),
        'avg': round(float(scores.mean()), 2),
        # mean 自动跳过 NaN
        'pass_rate': round(float((scores >= 60).mean() * 100), 2),
        # 布尔序列的 mean 就是 True 占比，乘 100 得百分数
        'max': float(scores.max()),
        'min': float(scores.min()),
    }


# ==================== 区域 4：分组统计 ====================

def by_course(df):
    """按学期 + 课程分组，等价于 SQL 的 GROUP BY 聚合"""
    grouped = df.groupby(['term', 'course_no', 'course_name'], as_index=False).agg(
        # as_index=False 让分组键保持普通列，不变成索引
        cnt=('score', 'count'),
        # 命名聚合：新列名 = (原列, 聚合函数)
        avg=('score', 'mean'),
        max_score=('score', 'max'),
        min_score=('score', 'min'),
        pass_cnt=('score', lambda s: int((s >= 60).sum())),
        # lambda s：临时匿名函数，s 是这一组的分数序列
    )
    grouped['avg'] = grouped['avg'].round(2)
    grouped['pass_rate'] = (grouped['pass_cnt'] / grouped['cnt'] * 100).round(2)
    # 向量化整列运算，不用写循环
    return grouped


def by_class(df):
    """按班级统计人数、均分"""
    grouped = df.groupby(['class_name'], as_index=False).agg(
        cnt=('score', 'count'),
        avg=('score', 'mean'),
        students=('student_no', 'nunique'),
    )
    grouped['avg'] = grouped['avg'].round(2)
    return grouped


def distribution(df):
    """分数分段统计，供柱状图使用"""
    bins = [0, 60, 70, 80, 90, 101]
    labels = ['0-59', '60-69', '70-79', '80-89', '90-100']
    cut = pd.cut(df['score'], bins=bins, labels=labels, right=False)
    # right=False：左闭右开，90 分归到 90-100 而不是 80-89
    counts = cut.value_counts().sort_index()
    # value_counts 数每段人数；sort_index 按分段顺序排
    result = counts.reset_index()
    result.columns = ['segment', 'count']
    # 直接固定列名，避免不同 pandas 版本返回的列名不一致
    return result


def boxplot_by_course(df):
    """按课程算五数概括，供箱线图使用（横轴按 0~100 分定位）"""
    rows = []
    for (cno, cname), g in df.groupby(['course_no', 'course_name']):
        s = g['score'].dropna()
        if len(s) == 0:
            continue
        q1 = float(s.quantile(0.25))
        med = float(s.quantile(0.50))
        q3 = float(s.quantile(0.75))
        mn = float(s.min())
        mx = float(s.max())
        rows.append({
            'course_no': cno, 'course_name': cname, 'cnt': int(len(s)),
            'min': round(mn, 1), 'q1': round(q1, 1), 'med': round(med, 1),
            'q3': round(q3, 1), 'max': round(mx, 1),
            # 百分比位置：0 分在最左、100 分在最右，模板直接当 left/width 用
            'w_left': round(mn, 1), 'w_width': round(mx - mn, 1),
            'b_left': round(q1, 1), 'b_width': round(q3 - q1, 1),
            'm_left': round(med, 1),
        })
    rows.sort(key=lambda r: r['course_no'])
    return rows


# ==================== 区域 5：重算汇总表 ====================

def rebuild_summary(df=None):
    """用 pandas 聚合结果整批重写 exam_summary，返回写入行数"""
    if df is None:
        df = load_detail()
    grouped = by_course(df)

    rows = [(r['term'], r['course_no'], r['course_name'], int(r['cnt']),
             float(r['avg']), float(r['pass_rate']),
             float(r['max_score']), float(r['min_score']))
            for _, r in grouped.iterrows()]
    # iterrows 逐行遍历，返回 (行号, 行)；_ 占位行号
    # 每项都转成 Python 原生类型：numpy 的 int64/float64 直接传 pymysql 会报类型错误

    with transaction(database=DB) as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM exam_summary")
            # 汇总表来源单一、可随时重算，整表替换
            cur.executemany(SUMMARY_SQL, rows)
    return len(rows)


# ==================== 区域 6：与 SQL 汇总对账 ====================

def compare_with_sql(df=None, tolerance=0.01):
    """对比 pandas 结果与 exam_summary，返回差异列表（空列表即完全一致）"""
    if df is None:
        df = load_detail()
    py = by_course(df)
    sql_rows = query_all("SELECT term, course_no, cnt, avg_score, pass_rate "
                         "FROM exam_summary ORDER BY term, course_no", database=DB)

    sql_map = {(r['term'], r['course_no']): r for r in sql_rows}
    # 用 (学期, 课程) 元组当字典键，方便按同样维度对齐

    diffs = []
    for _, r in py.iterrows():
        key = (r['term'], r['course_no'])
        s = sql_map.get(key)
        if s is None:
            diffs.append(f'{key} 汇总表里缺失')
            continue
        if abs(float(r['avg']) - float(s['avg_score'])) > tolerance:
            diffs.append(f'{key} 均分不一致：pandas {r["avg"]} vs SQL {s["avg_score"]}')
        if abs(float(r['pass_rate']) - float(s['pass_rate'])) > tolerance:
            diffs.append(f'{key} 及格率不一致：pandas {r["pass_rate"]} vs SQL {s["pass_rate"]}')
        if int(r['cnt']) != int(s['cnt']):
            diffs.append(f'{key} 人数不一致：pandas {r["cnt"]} vs SQL {s["cnt"]}')
    return diffs
