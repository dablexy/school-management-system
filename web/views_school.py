# -*- coding: utf-8 -*-
"""web/views_school.py —— 学生信息模块：查询、详情、新增、改状态、删除"""

from flask import Blueprint, flash, redirect, render_template, request, url_for

from core.errors import AppError
from school import service
from web import notices
from web.audit import log
from web.auth import current_user, login_required, role_required

school_bp = Blueprint('school', __name__, url_prefix='/school')


@school_bp.route('/students')
@login_required
def students():
    user = current_user()
    if user['role'] == 3:
        # 学生只能看自己，直接送到自己的详情页
        if not user['student_no']:
            flash('你的账号还没有绑定学号，请联系管理员', 'warn')
            return redirect(url_for('home'))
        return redirect(url_for('school.student_detail', student_no=user['student_no']))
    if user['role'] not in (1, 2):
        flash('没有访问学生管理模块的权限', 'warn')
        return redirect(url_for('home'))

    keyword = request.args.get('keyword', '').strip()
    class_id = request.args.get('class_id', type=int)
    page = request.args.get('page', 1, type=int)

    data = service.search_students(keyword, class_id, page)
    return render_template('school_students.html', data=data,
                           classes=service.list_classes(),
                           keyword=keyword, class_id=class_id)


@school_bp.route('/student/<student_no>')
@login_required
def student_detail(student_no):
    user = current_user()
    if user['role'] == 3 and user['student_no'] != student_no:
        flash('你只能查看自己的信息', 'warn')
        return redirect(url_for('school.student_detail', student_no=user['student_no']))
    if user['role'] not in (1, 2, 3):
        flash('没有访问学生模块的权限', 'warn')
        return redirect(url_for('home'))

    try:
        detail = service.get_student_detail(student_no)
    except AppError as e:
        flash(str(e), 'warn')
        return redirect(url_for('home'))

    if user['role'] == 2:
        # 教师只看到自己课程的分数；没绑定教师身份就提示去绑
        if not user.get('teacher_id'):
            flash('你还没有绑定教师身份，先到个人中心绑定才能查看成绩', 'warn')
            return render_template('school_detail.html', detail={
                'info': detail['info'], 'scores': [],
                'summary': {'count': 0, 'valid_count': 0, 'total': 0, 'avg': 0,
                            'pass_count': 0}}, limited=True)
        codes = service.courses_of_teacher(user['teacher_id'])
        scores = [s for s in detail['scores'] if s['course_no'] in codes]
        detail = {'info': detail['info'], 'scores': scores,
                  'summary': _recalc_summary(scores)}
        return render_template('school_detail.html', detail=detail, limited=True)

    return render_template('school_detail.html', detail=detail)


def _recalc_summary(scores):
    """按筛选后的成绩重算汇总，口径与 service 一致（NULL 不计入）"""
    valid = [s['score'] for s in scores if s['score'] is not None]
    total = float(sum(valid)) if valid else 0.0
    return {'count': len(scores), 'valid_count': len(valid),
            'total': round(total, 2),
            'avg': round(total / len(valid), 2) if valid else 0.0,
            'pass_count': len([s for s in valid if s >= 60])}


@school_bp.route('/new', methods=['GET', 'POST'])
@role_required(1)
def student_new():
    if request.method == 'POST':
        form = request.form
        try:
            service.add_student(form.get('student_no', ''), form.get('name', ''),
                                form.get('gender', ''), form.get('birth_date', ''),
                                form.get('class_id', type=int), form.get('enroll_date', ''))
        except AppError as e:
            flash(str(e), 'warn')
            return render_template('school_new.html', classes=service.list_classes(),
                                   form=form)
        except Exception as e:
            flash(f'新增失败：{e}', 'warn')
            return render_template('school_new.html', classes=service.list_classes(),
                                   form=form)

        log(current_user(), '新增学生', form.get('student_no'))

        # 可选：建档案的同时把登录账号一起开好，省得学生自己注册时学号对不上
        created_account = None
        if form.get('create_account'):
            from werkzeug.security import generate_password_hash

            from core.db import execute, query_one

            username = (form.get('account_username') or '').strip()
            password = (form.get('account_password') or '').strip() or '123456'
            if not (4 <= len(username) <= 20):
                flash('账号未创建：用户名需 4~20 个字符', 'warn')
            elif len(password) < 6:
                flash('账号未创建：密码至少 6 位', 'warn')
            elif query_one("SELECT id FROM app_user WHERE username = %s", [username],
                           database='portal_db'):
                flash(f'账号未创建：用户名 {username} 已被占用', 'warn')
            else:
                execute("INSERT INTO app_user (username, password_hash, real_name, role, "
                        "student_no) VALUES (%s, %s, %s, 3, %s)",
                        [username, generate_password_hash(password),
                         form.get('name'), form.get('student_no')], database='portal_db')
                created_account = username
                log(current_user(), '建学生档案并开账号',
                    f'{form.get("student_no")} / 账号 {username}')

        msg = f"学生 {form.get('name')} 已录入"
        if created_account:
            msg += f"，登录账号 {created_account} 已创建"

        # 通知该学生账号：新档案 / 新账号都让它在自己的消息里看得到
        from core.db import query_one

        target = query_one("SELECT id FROM app_user WHERE student_no = %s AND status = 1",
                           [form.get('student_no')], database='portal_db')
        if target:
            class_label = next((c['label'] for c in service.list_classes()
                                if str(c['id']) == str(form.get('class_id'))), '')
            notices.notify(target['id'], '学籍档案已录入',
                           f"姓名 {form.get('name')}，班级 {class_label}，"
                           f"入学日期 {form.get('enroll_date')}。可在“我的信息”查看档案。",
                           '/school/students')

        flash(msg, 'ok')
        return redirect(url_for('school.students'))

    return render_template('school_new.html', classes=service.list_classes(), form={})


@school_bp.route('/enroll', methods=['GET', 'POST'])
@role_required(1)
def enroll():
    """管理员选课：给学号加课程，按班级过滤查看"""
    if request.method == 'POST':
        try:
            service.add_enrollment(request.form.get('student_no', ''),
                                   request.form.get('course_id', type=int),
                                   request.form.get('term', ''))
        except AppError as e:
            flash(str(e), 'warn')
            return redirect(url_for('school.enroll', class_id=request.form.get('class_id')))
        log(current_user(), '学生选课',
            f"学号={request.form.get('student_no')} 课程={request.form.get('course_id')} "
            f"学期={request.form.get('term')}")
        # 通知学生本人：课表变了
        from core.db import query_one

        student_no = request.form.get('student_no', '')
        course_id = request.form.get('course_id', type=int)
        course = next((c for c in service.courses_detail() if c['id'] == course_id), None)
        target = query_one("SELECT id FROM app_user WHERE student_no = %s AND status = 1",
                           [student_no], database='portal_db')
        if target and course:
            notices.notify(target['id'], '新增课程',
                           f"课程 {course['course_no']} {course['name']}，"
                           f"学期 {request.form.get('term')}，"
                           f"任课教师 {course['teacher_name'] or '待安排'}。",
                           '/school/my-courses')
        flash('选课已添加', 'ok')
        return redirect(url_for('school.enroll', class_id=request.form.get('class_id')))

    class_id = request.args.get('class_id', type=int)
    rows = service.list_enrollments(class_id)
    return render_template('school_enroll.html', rows=rows, classes=service.list_classes(),
                           courses=service.courses_detail(), class_id=class_id,
                           terms=service.list_terms())


@school_bp.route('/enroll/<int:enrollment_id>/delete', methods=['POST'])
@role_required(1)
def enroll_delete(enrollment_id):
    try:
        service.remove_enrollment(enrollment_id)
    except AppError as e:
        flash(str(e), 'warn')
    else:
        log(current_user(), '取消选课', f'选课记录 {enrollment_id}')
        flash('选课记录已删除', 'ok')
    return redirect(url_for('school.enroll', class_id=request.form.get('class_id')))


@school_bp.route('/courses', methods=['GET', 'POST'])
@role_required(1)
def courses():
    """管理员维护课程任课教师：改 course.teacher_id"""
    if request.method == 'POST':
        try:
            service.set_course_teacher(request.form.get('course_id', type=int),
                                       request.form.get('teacher_id', type=int))
        except AppError as e:
            flash(str(e), 'warn')
        else:
            log(current_user(), '调整授课教师',
                f'课程 {request.form.get("course_id")} → 教师 {request.form.get("teacher_id") or "无"}')
            flash('授课教师已更新', 'ok')
        return redirect(url_for('school.courses'))

    return render_template('school_courses.html', courses=service.courses_detail(),
                           teachers=service.list_teachers())


@school_bp.route('/my-courses')
@login_required
def my_courses():
    """学生查看自己选了哪些课，以及这门课目前的成绩"""
    user = current_user()
    if user['role'] != 3:
        flash('只有学生账号可以查看自己的课表', 'warn')
        return redirect(url_for('home'))
    if not user.get('student_no'):
        flash('账号还没有绑定学号，联系管理员', 'warn')
        return redirect(url_for('home'))

    rows = service.enrolled_courses(user['student_no'])
    # 成绩按 (课程编号, 学期) 建索引，课表里能直接显示分数
    scores = {}
    try:
        detail = service.get_student_detail(user['student_no'])
        for s in detail['scores']:
            key = (s['course_no'], s['term'])
            if key not in scores or (s['score'] is not None and scores[key] is None):
                scores[key] = s['score']
    except AppError:
        detail = {'summary': {}}

    for r in rows:
        r['score'] = scores.get((r['course_no'], r['term']))
    return render_template('school_my_courses.html', rows=rows,
                           summary=detail.get('summary', {}))


@school_bp.route('/student/<student_no>/status', methods=['POST'])
@role_required(1)
def student_status(student_no):
    status = request.form.get('status', type=int)
    try:
        service.update_status(student_no, status)
    except AppError as e:
        flash(str(e), 'warn')
        return redirect(url_for('school.student_detail', student_no=student_no))
    log(current_user(), '修改学籍状态', f'{student_no} → {status}')
    flash('学籍状态已更新', 'ok')
    return redirect(url_for('school.student_detail', student_no=student_no))


@school_bp.route('/student/<student_no>/delete', methods=['POST'])
@role_required(1)
def student_delete(student_no):
    try:
        service.remove_student(student_no)
    except AppError as e:
        flash(str(e), 'warn')
        return redirect(url_for('school.student_detail', student_no=student_no))
    log(current_user(), '删除学生', student_no)
    flash(f'学生 {student_no} 已删除', 'ok')
    return redirect(url_for('school.students'))
