# -*- coding: utf-8 -*-
"""school/service.py —— 学生库业务层：校验 → 调 dao → 错误翻中文"""

# ==================== 区域 1：导入与常量 ====================

import re
# 正则校验学号
from core.errors import BusinessError, NotFoundError, ConflictError
from school import dao

STUDENT_NO_RE = re.compile(r'^\d{13}$')
# 预编译：^ 开头、\d 数字、{13} 恰好 13 位、$ 结尾
VALID_GENDERS = ('男', '女')
# 与库里现有数据一致，不是 M/F
VALID_STATUS = (1, 2, 3)
# 1 在读 2 毕业 3 退学


# ==================== 区域 2：错误码翻译 ====================

DB_MESSAGES = {
    1062: '记录重复：该学号或该课程成绩已经存在',
    1451: '该学生已有成绩记录，不能直接删除，请把状态改为“毕业”或“退学”',
    1452: '引用的班级不存在，请重新选择班级',
    1406: '输入内容太长，超出字段允许的长度',
    1048: '有必填字段为空，请补全',
    3819: '数值超出允许范围，请检查分数或状态值',
}

def _error_code(err):
    """从异常里取 MySQL 错误码，取不到给 None"""
    args = getattr(err, 'args', ())
    first = args[0] if args else None
    return first if isinstance(first, int) else None
    # 只有 int 才当错误码

def _describe(err):
    """异常翻译成中文"""
    code = _error_code(err)
    if code in DB_MESSAGES:
        return DB_MESSAGES[code]
    return f'数据库操作失败（错误码 {code}）：{err}'


# ==================== 区域 3：学生写操作 ====================
# 三处校验抽成私有函数，写操作里复用

def _check_student_no(student_no):
    """学号必须 13 位数字"""
    if not student_no or not STUDENT_NO_RE.fullmatch(str(student_no)):
        # fullmatch 要求整串匹配，比 match 严格
        raise BusinessError('学号必须是 13 位数字，例如 2507112020202')

def _check_name(name, field='姓名'):
    """姓名非空且不超 20 字，返回去空格后的值"""
    text = (name or '').strip()
    # 先兜住 None，再 strip 去首尾空格
    if not text:
        raise BusinessError(f'{field}不能为空')
    if len(text) > 20:
        raise BusinessError(f'{field}不能超过 20 个字符')
    return text

def add_student(student_no, name, gender, birth_date, class_id, enroll_date):
    """新增学生"""
    student_no = (student_no or '').strip()
    _check_student_no(student_no)
    name = _check_name(name)
    if gender not in VALID_GENDERS:
        raise BusinessError('性别只能填“男”或“女”')
    if not class_id:
        raise BusinessError('请选择所属班级')
    if not enroll_date:
        raise BusinessError('入学日期不能为空')
    try:
        return dao.add_student(student_no, name, gender,
                               birth_date or None, class_id, enroll_date)
                               # 空字符串转 None，写库时是 NULL
    except Exception as e:
        if _error_code(e) == 1062:
            raise ConflictError(f'学号 {student_no} 已存在，不能重复录入') from e
        raise BusinessError(_describe(e)) from e
        # from e 保留异常链，日志里还能看到原始错误码

def update_status(student_no, status):
    """改学籍状态"""
    _check_student_no(student_no)
    status = int(status)
    if status not in VALID_STATUS:
        raise BusinessError('状态只能是 1 在读、2 毕业、3 退学')
    affected = dao.set_student_status(student_no, status)
    if affected == 0:
        # 一行都没改说明学号不存在
        raise NotFoundError(f'未找到学号 {student_no} 的学生')
    return affected

def remove_student(student_no):
    """删除学生，有成绩时提示改状态"""
    _check_student_no(student_no)
    try:
        affected = dao.delete_student(student_no)
    except Exception as e:
        if _error_code(e) == 1451:
            raise BusinessError(DB_MESSAGES[1451]) from e
        raise BusinessError(_describe(e)) from e
    if affected == 0:
        raise NotFoundError(f'未找到学号 {student_no} 的学生')
    return affected


# ==================== 区域 4：查询业务 ====================

def search_students(keyword='', class_id=None, page=1, size=dao.PAGE_SIZE):
    """分页查学生，返回 rows/total/page/total_pages/size"""
    keyword = (keyword or '').strip()
    total = dao.count_students(keyword, class_id)
    # 先数总数，才能算页数和夹页码
    total_pages = (total + size - 1) // size if total else 0
    # 向上取整：10 条每页 20 → 1 页
    if total_pages:
        page = max(1, min(page, total_pages))
        # 夹逼页码，防越界查出空页
    else:
        page = 1
    rows = dao.search_students(keyword, class_id, page, size)
    return {'rows': rows, 'total': total, 'page': page,
            'total_pages': total_pages, 'size': size}

def get_student_detail(student_no):
    """学生详情 + 成绩 + 汇总"""
    _check_student_no(student_no)
    info = dao.get_student_by_no(student_no)
    if info is None:
        raise NotFoundError(f'未找到学号 {student_no} 的学生')
    rows = dao.list_scores_by_student_no(student_no)
    valid = [r['score'] for r in rows if r['score'] is not None]
    # 只取有分数的记录，NULL 补考不参与统计
    total = float(sum(valid)) if valid else 0.0
    # sum 求和，float 转管道显示
    avg = round(total / len(valid), 2) if valid else 0.0
    # round(值, 2) 四舍五入两位
    pass_count = len([s for s in valid if s >= 60])
    # 再套推导式数及格条数
    return {'info': info, 'scores': rows,
            'summary': {'count': len(rows), 'valid_count': len(valid),
                        'total': round(total, 2), 'avg': avg,
                        'pass_count': pass_count}}


def students_of_class(class_id):
    """某个班的全部学生，班级不存在就抛异常"""
    class_row = next((c for c in (dao.list_classes() or []) if c['id'] == class_id), None)
    if class_row is None:
        raise NotFoundError(f'班级 id={class_id} 不存在')
    return class_row, dao.list_students_by_class(class_id) or []


# ==================== 区域 5：成绩录入 ====================

def save_scores(student_no, items):
    """批量保存成绩，先校验再入库"""
    _check_student_no(student_no)
    info = dao.get_student_by_no(student_no)
    if info is None:
        raise NotFoundError(f'未找到学号 {student_no} 的学生')
    if not items:
        raise BusinessError('没有要保存的成绩')

    checked = []
    # 先全查完，只要一条不合法就整批不写
    for item in items:
        course_id, term, exam_type, score, exam_date = item
        # 元组解包，个数不符会 ValueError
        if not course_id:
            raise BusinessError('课程不能为空')
        if not term:
            raise BusinessError('学期不能为空')
        if int(exam_type) not in (1, 2, 3):
            raise BusinessError('考试类型只能是 1 期末、2 补考、3 重修')
        if score is not None:
            # None 表示缺考，允许
            value = float(score)
            if value < 0 or value > 100:
                raise BusinessError(f'分数 {score} 超出 0~100 范围')
        checked.append((course_id, term, int(exam_type), score, exam_date))

    try:
        return dao.add_scores(info['id'], checked)
        # 传主键 id，不是学号
    except ConflictError:
        raise
        # dao 已给出具体课与学期的提示，直接上抛
    except Exception as e:
        raise BusinessError(_describe(e)) from e


# ==================== 区域 6：统计 ====================

def class_summary():
    return dao.class_summary() or []
    # or []：万一返回 None，界面遍历不崩

def course_pass_rate(term=None):
    return dao.course_pass_rate(term) or []


# ==================== 区域 7：下拉框数据 ====================

def list_classes():
    return dao.list_classes() or []

def list_courses():
    return dao.list_courses() or []

def list_terms():
    return dao.list_terms()

def list_teachers():
    """教师列表，个人中心绑定用"""
    return dao.list_teachers() or []

def courses_of_teacher(teacher_id):
    """某位老师教的课程编号；用于成绩模块按教师过滤"""
    return dao.courses_of_teacher(teacher_id) or []

def score_keys(student_no):
    """某学生已有成绩的 (course_id, term, exam_type) 集合，批量录入去重用"""
    rows = dao.list_score_keys(student_no) or []
    return {(r['course_id'], r['term'], r['exam_type']) for r in rows} or []


# ==================== 区域 8：选课与授课 ====================

TERM_RE = re.compile(r'^\d{4}-\d{4}-[12]$')


def student_exists(student_no):
    """教务库里有没有这个学号（注册账号、绑定账号时用）"""
    student_no = (student_no or '').strip()
    if not STUDENT_NO_RE.fullmatch(student_no):
        return False
    return dao.get_student_by_no(student_no) is not None


def list_enrollments(class_id=None):
    return dao.list_enrollments(class_id) or []


def add_enrollment(student_no, course_id, term):
    """管理员给学生选课：校验学号、课程、学期，重复由唯一键拦下"""
    student_no = (student_no or '').strip()
    _check_student_no(student_no)
    if not dao.get_student_by_no(student_no):
        raise NotFoundError(f'教务库里没有学号 {student_no}')
    if not course_id:
        raise BusinessError('请选择课程')
    term = (term or '').strip()
    if not TERM_RE.fullmatch(term):
        raise BusinessError('学期格式应为 2025-2026-1 这种形式')
    if not any(c['id'] == int(course_id) for c in (dao.list_courses() or [])):
        raise NotFoundError('选择的课程不存在')
    try:
        return dao.add_enrollment(student_no, int(course_id), term)
    except Exception as e:
        if _error_code(e) == 1062:
            raise ConflictError('这个学生该学期已经选了这门课')
        raise BusinessError(_describe(e)) from e


def remove_enrollment(enrollment_id):
    affected = dao.delete_enrollment(int(enrollment_id))
    if affected == 0:
        raise NotFoundError('选课记录不存在')
    return affected


def enrolled_courses(student_no):
    """学生选过的课；没选课的学生返回空列表"""
    _check_student_no(student_no)
    return dao.list_enrolled_courses(student_no) or []


def courses_detail():
    return dao.list_courses_detail() or []


def set_course_teacher(course_id, teacher_id):
    """管理员改某门课的任课教师；teacher_id 为空表示取消任课教师"""
    if not any(c['id'] == int(course_id) for c in (dao.list_courses() or [])):
        raise NotFoundError('课程不存在')
    if teacher_id:
        if not any(t['id'] == int(teacher_id) for t in (dao.list_teachers() or [])):
            raise NotFoundError('教师不存在')
        teacher_id = int(teacher_id)
    else:
        teacher_id = None
    return dao.set_course_teacher(int(course_id), teacher_id)
