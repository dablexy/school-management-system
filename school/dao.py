# -*- coding: utf-8 -*-
"""school/dao.py —— 学生库数据访问层：只写 SQL、只处理结果"""

# ==================== 区域 1：导入与常量 ====================

from core.db import query_all, query_one, execute, executemany, transaction
# 五个执行器：查多行、查一行、单条写、批量写、事务
from core.errors import BusinessError, NotFoundError, ConflictError
# 本层一般只抛 ConflictError，其余交给 service

PAGE_SIZE = 20
# 每页 20 条
STATUS_NORMAL = 1
# 学籍状态 1=在读 2=毕业 3=退学


# ==================== 区域 2：下拉框数据源 ====================

def list_classes():
    """取全部班级"""
    sql = ("SELECT c.id, c.name, c.grade, c.major, "
           "CONCAT_WS(' ', c.grade, c.name) AS label "
           # CONCAT_WS(分隔符, 值…)：拼接并跳过 NULL；数字会自动转字符串
           "FROM class c ORDER BY c.id")
    return query_all(sql)

def list_courses():
    """取全部课程"""
    sql = ("SELECT co.id, co.course_no, co.name, co.credit, co.hours, "
           "t.name AS teacher_name "
           "FROM course co LEFT JOIN teacher t ON t.id = co.teacher_id "
           # LEFT JOIN：没配老师的课程也保留，teacher_name 为 NULL
           "ORDER BY co.course_no")
    return query_all(sql)

def list_terms():
    """取出现过的学期"""
    sql = "SELECT DISTINCT term FROM score ORDER BY term DESC"
    # DISTINCT 去重，DESC 倒序把新学期排前面
    return [row['term'] for row in query_all(sql)]
    # 列表推导式：从字典列表里只抽 term，返回纯字符串列表


def list_teachers():
    """取全部教师，供个人中心绑定教师身份用"""
    sql = "SELECT id, teacher_no, name, title, dept FROM teacher ORDER BY teacher_no"
    return query_all(sql)


def courses_of_teacher(teacher_id):
    """取某位老师教的课程编号列表，用于“只看自己带的课”"""
    sql = "SELECT course_no FROM course WHERE teacher_id = %s ORDER BY course_no"
    return [row['course_no'] for row in query_all(sql, [teacher_id])]


def list_score_keys(student_no):
    """取某学生已有成绩的 (课程, 学期, 考试类型)，批量录入时用来跳过重复"""
    sql = ("SELECT sc.course_id, sc.term, sc.exam_type "
           "FROM score sc JOIN student s ON s.id = sc.student_id "
           "WHERE s.student_no = %s")
    return query_all(sql, [student_no])


# ==================== 区域 3：条件拼装（私有） ====================

def _build_where(keyword='', class_id=None, status=STATUS_NORMAL):
    """拼 WHERE 片段，供计数和取列表共用"""
    where = []
    params = []
    if status is not None:
        # is not None 能区分“没传”和 0
        where.append("s.status = %s")
        params.append(status)
    if keyword:
        # 空字符串为假，等于不加这个条件
        where.append("(s.student_no LIKE %s OR s.name LIKE %s)")
        # 括号必须写，OR 优先级低于 AND
        kw = '%' + keyword + '%'
        # 通配符拼在值里，不进 SQL 结构，防注入
        params += [kw, kw]
    if class_id:
        where.append("s.class_id = %s")
        params.append(class_id)
    where_sql = ' AND '.join(where) if where else '1=1'
    # join 用 AND 连接；空条件用 1=1 顶上，避免语法错
    return where_sql, params


# ==================== 区域 4：学生列表 ====================

def count_students(keyword='', class_id=None):
    """统计满足条件的学生数"""
    where_sql, params = _build_where(keyword, class_id)
    sql = ("SELECT COUNT(*) AS total "
           "FROM student s JOIN class c ON c.id = s.class_id "
           "WHERE " + where_sql)
    row = query_one(sql, params)
    return row['total'] if row else 0
    # 三元表达式兜住空结果

def search_students(keyword='', class_id=None, page=1, size=PAGE_SIZE):
    """分页取学生列表"""
    where_sql, params = _build_where(keyword, class_id)
    offset = (page - 1) * size
    # 第 1 页偏移 0，第 2 页偏移 20
    sql = ("SELECT s.student_no, s.name, s.gender, s.status, "
           "c.name AS class_name, "
           "CONCAT_WS('-', c.grade, c.major) AS class_full "
           "FROM student s JOIN class c ON c.id = s.class_id "
           "WHERE " + where_sql +
           " ORDER BY s.student_no LIMIT %s OFFSET %s")
           # ORDER BY 在 WHERE 后、LIMIT 前，顺序错直接 1064
    params = params + [size, offset]
    # LIMIT/OFFSET 的值必须追加在末尾，顺序与占位符一致
    return query_all(sql, params)


def list_students_by_class(class_id):
    """某个班的全部学生（不分页，导出成绩单用）"""
    return query_all("SELECT s.student_no, s.name FROM student s "
                     "JOIN class c ON c.id = s.class_id WHERE s.class_id = %s "
                     "ORDER BY s.student_no", [class_id])


# ==================== 区域 5：详情与成绩明细 ====================

def get_student_by_no(student_no):
    """按学号取一个学生"""
    sql = ("SELECT s.id, s.student_no, s.name, s.gender, s.birth_date, "
           "s.enroll_date, s.status, s.class_id, "
           "c.name AS class_name, c.grade, c.major "
           "FROM student s JOIN class c ON c.id = s.class_id "
           "WHERE s.student_no = %s")
           # 返回 s.id：写成绩要用主键，不是学号
    return query_one(sql, [student_no])

def list_scores_by_student_no(student_no):
    """按学号取全部成绩（三表关联）"""
    sql = ("SELECT sc.term, sc.exam_type, sc.score, sc.exam_date, "
           "co.course_no, co.name AS course_name, co.credit, "
           "t.name AS teacher_name "
           "FROM score sc "
           "JOIN student s ON s.id = sc.student_id "
           "JOIN course co ON co.id = sc.course_id "
           "LEFT JOIN teacher t ON t.id = co.teacher_id "
           # LEFT JOIN：课程可能没配老师
           "WHERE s.student_no = %s "
           "ORDER BY sc.term, co.course_no, sc.exam_type")
    return query_all(sql, [student_no])


# ==================== 区域 6：学生写操作 ====================

def add_student(student_no, name, gender, birth_date, class_id, enroll_date):
    """新增学生，返回受影响行数"""
    sql = ("INSERT INTO student "
           "(student_no, name, gender, birth_date, class_id, enroll_date) "
           "VALUES (%s, %s, %s, %s, %s, %s)")
           # status 不写：有 DEFAULT 1 自动落在在读
    return execute(sql, [student_no, name, gender, birth_date, class_id, enroll_date])

def set_student_status(student_no, status):
    """改学籍状态"""
    sql = "UPDATE student SET status = %s WHERE student_no = %s"
    # 占位符顺序 = 参数顺序
    return execute(sql, [status, student_no])

def delete_student(student_no):
    """物理删除；有成绩会被外键拦下（1451）"""
    sql = "DELETE FROM student WHERE student_no = %s"
    return execute(sql, [student_no])


# ==================== 区域 7.5：选课与授课 ====================

def list_enrollments(class_id=None):
    """选课记录：按班级或全部，返回 学生/课程/学期/任课教师"""
    sql = ("SELECT e.id, e.term, s.student_no, s.name AS student_name, "
           "s.class_id, co.id AS course_id, co.course_no, co.name AS course_name, "
           "co.credit, t.name AS teacher_name "
           "FROM enrollment e "
           "JOIN student s ON s.id = e.student_id "
           "JOIN course co ON co.id = e.course_id "
           "LEFT JOIN teacher t ON t.id = co.teacher_id ")
    params = []
    if class_id:
        sql += "WHERE s.class_id = %s "
        params.append(class_id)
    sql += "ORDER BY s.student_no, e.term, co.course_no"
    return query_all(sql, params)


def add_enrollment(student_no, course_id, term):
    """给某学生加一门课；学号/课程/学期任一不存在或重复都会由数据库报错"""
    sql = ("INSERT INTO enrollment (student_id, course_id, term) "
           "SELECT s.id, %s, %s FROM student s WHERE s.student_no = %s")
    return execute(sql, [course_id, term, student_no])


def delete_enrollment(enrollment_id):
    sql = "DELETE FROM enrollment WHERE id = %s"
    return execute(sql, [enrollment_id])


def list_enrolled_courses(student_no):
    """某学生选了哪些课（含任课教师），学生端“我的课程”用"""
    sql = ("SELECT e.id, e.term, co.course_no, co.name AS course_name, co.credit, "
           "t.name AS teacher_name "
           "FROM enrollment e JOIN student s ON s.id = e.student_id "
           "JOIN course co ON co.id = e.course_id "
           "LEFT JOIN teacher t ON t.id = co.teacher_id "
           "WHERE s.student_no = %s ORDER BY e.term DESC, co.course_no")
    return query_all(sql, [student_no])


def list_courses_detail():
    """课程 + 任课教师 id，供管理员改授课教师"""
    sql = ("SELECT co.id, co.course_no, co.name, co.credit, "
           "co.teacher_id, t.name AS teacher_name "
           "FROM course co LEFT JOIN teacher t ON t.id = co.teacher_id "
           "ORDER BY co.course_no")
    return query_all(sql)


def set_course_teacher(course_id, teacher_id):
    sql = "UPDATE course SET teacher_id = %s WHERE id = %s"
    return execute(sql, [teacher_id, course_id])


# ==================== 区域 7：成绩批量写入（事务） ====================

def add_scores(student_id, items):
    """
    批量插一个学生的多门成绩，整批成功或整批回滚。
    items 每项：(course_id, term, exam_type, score, exam_date)
    """
    sql = ("INSERT INTO score "
           "(student_id, course_id, term, exam_type, score, exam_date) "
           "VALUES (%s, %s, %s, %s, %s, %s)")
    rows = [(student_id,) + tuple(item) for item in items]
    # 推导式给每项补上 student_id；(student_id,) 带逗号才是元组
    inserted = 0
    with transaction() as conn:
        # 进事务；正常退出 commit，异常 rollback
        with conn.cursor() as cur:
            for row in rows:
                try:
                    cur.execute(sql, row)
                except Exception as e:
                    code = e.args[0] if e.args else None
                    # pymysql 异常首参是错误码
                    if code == 1062:
                        raise ConflictError(
                            f"课程 id={row[1]} 在 {row[2]} 学期已有同类型成绩，整批已回滚"
                        ) from e
                        # 带出具体课与学期，界面提示才具体
                    raise
                    # 其它错误原样上抛，同样触发回滚
                inserted += 1
    return inserted


# ==================== 区域 8：统计 ====================

def class_summary():
    """按班级汇总人数、成绩条数、总分、均分"""
    sql = ("SELECT c.id, c.name AS class_name, c.grade, c.major, "
           "COUNT(DISTINCT s.id) AS stu_count, "
           # DISTINCT 去重：LEFT JOIN 成绩会让一个学生占多行
           "COUNT(sc.id) AS score_count, "
           # COUNT(列) 不数 NULL，得到真实成绩条数
           "ROUND(SUM(sc.score), 2) AS total_score, "
           "ROUND(AVG(sc.score), 2) AS avg_score "
           # SUM/AVG 自动跳过 NULL
           "FROM class c "
           "JOIN student s ON s.class_id = c.id AND s.status = 1 "
           # 只统计在读学生，条件写在 ON 里也成立
           "LEFT JOIN score sc ON sc.student_id = s.id "
           "GROUP BY c.id, c.name, c.grade, c.major "
           # 分组列写全，避免 ONLY_FULL_GROUP_BY 报 1055
           "ORDER BY c.id")
    return query_all(sql)

def course_pass_rate(term=None):
    """按课程算及格率，term 为 None 表示全部学期"""
    parts = ["SELECT co.course_no, co.name AS course_name, "
             "COUNT(sc.id) AS exam_count, "
             "SUM(CASE WHEN sc.score >= 60 THEN 1 ELSE 0 END) AS pass_count, "
             # CASE WHEN 返回 1/0，外层 SUM 累加即条件计数
             "ROUND(SUM(CASE WHEN sc.score >= 60 THEN 1 ELSE 0 END) "
             "* 100.0 / COUNT(sc.id), 2) AS pass_rate "
             "FROM course co JOIN score sc ON sc.course_id = co.id "
             "WHERE sc.score IS NOT NULL "]
             # 排除 NULL 补考，否则它不进分子却进了分母
    params = []
    if term:
        parts.append("AND sc.term = %s ")
        params.append(term)
    parts.append("GROUP BY co.id, co.course_no, co.name ORDER BY co.course_no")
    return query_all(''.join(parts), params)
    # join('') 把列表拼成一条完整 SQL
