# -*- coding: utf-8 -*-
"""web/views_me.py —— 个人中心：改密码、绑定读者号、我的借阅"""

from flask import Blueprint, flash, redirect, render_template, request, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from core.db import execute, query_one
from library import dao as lib_dao
from library import service as lib_service
from school import service as school_service
from web import notices
from web.audit import log
from web.auth import current_user, login_required

DB = 'portal_db'
me_bp = Blueprint('me', __name__, url_prefix='/me')


@me_bp.route('/', strict_slashes=False)
@login_required
def index():
    user = current_user()
    reader = None
    if user.get('reader_no'):
        reader = lib_dao.get_reader_by_no(user['reader_no'])

    teachers = []
    my_teacher = None
    if user['role'] == 2:
        teachers = school_service.list_teachers()
        t_id = user.get('teacher_id')
        if t_id:
            my_teacher = next((t for t in teachers if t['id'] == t_id), None)

    return render_template('me.html', reader=reader,
                           teachers=teachers, my_teacher=my_teacher)


@me_bp.route('/password', methods=['POST'])
@login_required
def change_password():
    user = current_user()
    old = request.form.get('old_password', '')
    new = request.form.get('new_password', '')

    row = query_one("SELECT password_hash FROM app_user WHERE id = %s",
                    [user['id']], database=DB)
    if not row or not check_password_hash(row['password_hash'], old):
        flash('原密码不正确', 'warn')
        return redirect(url_for('me.index'))
    if len(new) < 6:
        flash('新密码至少 6 位', 'warn')
        return redirect(url_for('me.index'))

    execute("UPDATE app_user SET password_hash = %s WHERE id = %s",
            [generate_password_hash(new), user['id']], database=DB)
    log(user, '修改密码', f'用户 {user["username"]}')
    flash('密码已修改', 'ok')
    return redirect(url_for('me.index'))


@me_bp.route('/bind', methods=['POST'])
@login_required
def bind_reader():
    """把账号绑定到 library_db 的读者号，用于学生/教师自助借书"""
    user = current_user()
    reader_no = request.form.get('reader_no', '').strip().upper()

    if user['role'] not in (2, 3):
        flash('只有学生和教师账号可以绑定读者号', 'warn')
        return redirect(url_for('me.index'))
    if len(reader_no) != 9:
        flash('读者号应为 9 位，例如 S20230001', 'warn')
        return redirect(url_for('me.index'))

    reader = lib_dao.get_reader_by_no(reader_no)
    if not reader:
        flash(f'读者号 {reader_no} 在图书系统里不存在', 'warn')
        return redirect(url_for('me.index'))

    expect_type = 1 if user['role'] == 3 else 2
    if reader['reader_type'] != expect_type:
        flash('读者类型和你的身份不一致（学生绑 S 开头，教师绑 T 开头）', 'warn')
        return redirect(url_for('me.index'))

    other = query_one("SELECT username FROM app_user WHERE reader_no = %s AND id <> %s",
                      [reader_no, user['id']], database=DB)
    if other:
        flash(f'这个读者号已经被账号 {other["username"]} 绑定', 'warn')
        return redirect(url_for('me.index'))

    execute("UPDATE app_user SET reader_no = %s WHERE id = %s",
            [reader_no, user['id']], database=DB)
    log(user, '绑定读者号', reader_no)
    flash(f'已绑定读者号 {reader_no}（{reader["name"]}）', 'ok')
    return redirect(url_for('me.index'))


@me_bp.route('/bind-teacher', methods=['POST'])
@login_required
def bind_teacher():
    """教师账号绑定 school_db 的 teacher 记录，成绩模块按“自己带的课”过滤"""
    user = current_user()
    if user['role'] != 2:
        flash('只有教师账号可以绑定教师身份', 'warn')
        return redirect(url_for('me.index'))

    teacher_id = request.form.get('teacher_id', type=int)
    if not teacher_id:
        flash('请选择要绑定的教师', 'warn')
        return redirect(url_for('me.index'))

    teacher = query_one("SELECT id, name, teacher_no FROM teacher WHERE id = %s",
                        [teacher_id], database='school_db')
    if not teacher:
        flash('该教师记录不存在', 'warn')
        return redirect(url_for('me.index'))

    other = query_one("SELECT username FROM app_user WHERE teacher_id = %s AND id <> %s",
                      [teacher_id, user['id']], database=DB)
    if other:
        flash(f'教师 {teacher["name"]} 已经被账号 {other["username"]} 绑定', 'warn')
        return redirect(url_for('me.index'))

    execute("UPDATE app_user SET teacher_id = %s WHERE id = %s",
            [teacher_id, user['id']], database=DB)
    log(user, '绑定教师身份', f'{teacher["name"]}（{teacher["teacher_no"]}）')
    flash(f'已绑定教师身份：{teacher["name"]}', 'ok')
    return redirect(url_for('me.index'))


@me_bp.route('/reserves')
@login_required
def reserves():
    user = current_user()
    if user['role'] not in (2, 3):
        return redirect(url_for('library.reserves'))
    if not user.get('reader_no'):
        flash('还没有绑定读者号，先在个人中心绑定', 'warn')
        return redirect(url_for('me.index'))
    rows = lib_service.reserves(user['reader_no'], None)
    return render_template('me_reserves.html', rows=rows)


@me_bp.route('/notices')
@login_required
def notice_list():
    """站内通知：预约到书等提醒"""
    user = current_user()
    only_unread = request.args.get('unread') == '1'
    rows = notices.recent(user['id'], only_unread=only_unread)
    return render_template('me_notices.html', rows=rows,
                           unread=notices.unread_count(user['id']),
                           only_unread=only_unread)


@me_bp.route('/notices/read', methods=['POST'])
@login_required
def notice_read():
    user = current_user()
    notice_id = request.form.get('id', type=int)
    if notice_id:
        notices.mark_read(notice_id, user['id'])
    else:
        notices.mark_all_read(user['id'])
    return redirect(url_for('me.notice_list'))


@me_bp.route('/loans')
@login_required
def loans():
    user = current_user()
    if user['role'] not in (2, 3):
        return redirect(url_for('library.loans'))
    if not user.get('reader_no'):
        flash('还没有绑定读者号，先在个人中心绑定', 'warn')
        return redirect(url_for('me.index'))

    status = request.args.get('status', type=int)
    page = request.args.get('page', 1, type=int)
    data = lib_service.search_borrows(user['reader_no'], status, page)
    due_rows = lib_service.due_soon(user['reader_no'], 3)
    return render_template('me_loans.html', data=data, status=status,
                           reader_no=user['reader_no'], due_rows=due_rows)
