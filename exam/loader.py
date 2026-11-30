# -*- coding: utf-8 -*-
"""exam/loader.py —— 成绩明细导入：读文件 → 清洗 → 整批替换入库"""

# ==================== 区域 1：导入与常量 ====================

import pandas as pd
# pandas 负责读表格和清洗；约定俗成缩写成 pd
from core.db import executemany, transaction
from core.errors import BusinessError

DB = 'exam_db'
# 本模块只写 exam_db

COLUMNS = ['student_no', 'name', 'class_name', 'course_no',
           'course_name', 'credit', 'score', 'term']
# 入库时的列顺序，必须和下面 INSERT 的列清单完全一致

SQL = ("INSERT INTO exam_score (student_no, name, class_name, course_no, "
       "course_name, credit, score, term) "
       "VALUES (%s, %s, %s, %s, %s, %s, %s, %s)")
# %s 占位符数量必须与 COLUMNS 数量相等，否则 1136


# ==================== 区域 2：读文件 ====================

def read_file(path):
    """
    按扩展名选择读取方式，统一返回字符串表格。
    参数：path —— 文件路径，.csv 或 .xlsx/.xls
    """
    if path.lower().endswith('.csv'):
        # endswith 判断后缀，lower 兼容 .CSV 这种大写
        raw = pd.read_csv(path, dtype=str, encoding='utf-8-sig')
        # dtype=str：所有列按字符串读，学号不会被转成数字（否则前导零会丢、13 位会变科学计数）
        # encoding='utf-8-sig'：兼容带 BOM 的 CSV，Excel 另存的 CSV 常带 BOM，不写这个首列名会多出 \ufeff
    elif path.lower().endswith(('.xlsx', '.xls')):
        # endswith 传元组：任意一个后缀命中就为真
        raw = pd.read_excel(path, dtype=str)
        # 读 Excel 需要 openpyxl
    else:
        raise BusinessError('只支持 .csv / .xlsx / .xls 文件')
    return raw


# ==================== 区域 3：清洗 ====================

def clean(raw):
    """
    把脏数据挑出来：缺列、空值、类型不对、越界、重复。
    返回 (干净的 DataFrame, 统计字典)
    """
    df = raw.copy()
    # copy() 拷一份，不改调用方传进来的原表

    df.columns = [c.strip() for c in df.columns]
    # 列名去空格：源文件常有 “score ” 这种尾巴，不处理会报 KeyError

    missing = [c for c in COLUMNS if c not in df.columns]
    # 列表推导式筛出缺失的列名
    if missing:
        raise BusinessError(f'文件缺少这些列：{missing}')

    for col in COLUMNS:
        # 逐列做统一的字符串清洗
        df[col] = df[col].fillna('').astype(str).str.strip()
        # fillna('')：空单元格先变空串，避免出现字符串 'nan'
        # astype(str)：统一成字符串
        # .str.strip()：逐元素去首尾空格

    df['score'] = pd.to_numeric(df['score'].str.replace('分', '', regex=False),
                                errors='coerce')
    # .str.replace(旧, 新, regex=False)：按普通文本替换，'92分' → '92'
    # to_numeric(errors='coerce')：转数字，转不了的变 NaN（而不是抛异常）
    df['credit'] = pd.to_numeric(df['credit'], errors='coerce')
    # 学分同理；空的会变 NaN，入库时转成 NULL

    total = len(df)
    # 原始行数，最后统计“丢了多少”要用

    df = df[df['student_no'].str.fullmatch(r'\d{13}')]
    # str.fullmatch：整串匹配 13 位数字，学号写错的行直接筛掉

    df = df[df['name'] != '']
    df = df[df['course_no'] != '']
    df = df[df['term'] != '']
    # 姓名、课程编号、学期是 NOT NULL 的，空的行留着入库也会报 1048

    df = df[df['score'].notna()]
    # 分数空的（缺考）在明细表里不允许，筛掉
    df = df[(df['score'] >= 0) & (df['score'] <= 100)]
    # 越界的在应用层先挡，别让数据库靠 3819 报错

    before_dedup = len(df)
    df = df.drop_duplicates(subset=['student_no', 'course_no', 'term'], keep='last')
    # subset 指定判重字段：同人同课同学期算重复
    # keep='last' 保留后出现的那条（源文件后写的一般更可信）

    stats = {
        'total': total,
        'kept': len(df),
        'dropped': total - len(df),
        'duplicates': before_dedup - len(df),
    }
    # 统计字典，界面/报表直接展示“收了多少、丢了多少、重复多少”
    return df, stats


# ==================== 区域 4：整批替换入库 ====================

def load(path, term=None):
    """
    导入一个文件；同一学期先删后插，保证“整批替换”。
    参数：
      path —— 文件路径
      term —— 只替换这个学期的旧数据；不传则替换全部
    返回：清洗统计
    """
    raw = read_file(path)
    df, stats = clean(raw)
    if df.empty:
        raise BusinessError('清洗后没有有效数据，未写入')

    rows = df[COLUMNS].values.tolist()
    # values 取二维数组，tolist 转成 Python 列表：[[值, 值...], ...]
    # 顺序就是 COLUMNS 的顺序，与 INSERT 的列清单严格对应
    rows = [[None if (isinstance(v, float) and pd.isna(v)) else v for v in r]
            for r in rows]
    # 把 NaN（学分空的情况）换成 None，pymysql 才会写成 NULL 而不是字符串 'nan'
    # isinstance(v, float) and pd.isna(v)：只有真 NaN 才替换

    with transaction(database=DB) as conn:
        # 整批替换必须在一个事务里：要么旧数据删掉+新数据全进，要么都不动
        with conn.cursor() as cur:
            if term:
                cur.execute("DELETE FROM exam_score WHERE term = %s", (term,))
                # 按学期替换，不动别的学期
            else:
                cur.execute("DELETE FROM exam_score")
                # 不指定学期就全清空，用于“一次性重导”
            cur.executemany(SQL, rows)
            # executemany 分批循环执行同一模板，比逐条 execute 快得多
            # （报告实测：8 万行从 68 秒降到 5.2 秒）

    stats['written'] = len(rows)
    return stats
