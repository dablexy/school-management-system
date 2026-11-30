# -*- coding: utf-8 -*-
"""web/views_admin.py —— 用户管理（仅管理员）：增删、启停、改角色、重置密码、查看日志"""

from flask import Blueprint, flash, redirect, render_template, request, url_for
from werkzeug.security import generate_password_hash

import datetime

from core.db import execute, query_all, query_one
from school import service as school_service
from web import notices
from web.audit import log, recent
from web.auth import current_user, role_required

DB = 'portal_db'
PAGE_SIZE = 20
admin_bp = Blueprint('admin', __name__, url_prefix='/admin')


@admin_bp.route('/users')
@role_required(1)
def users():
    keyword = request.args.get('keyword', '').strip()
    role = request.args.get('role', type=int)
    page = request.args.get('page', 1, type=int)

    where = ['1=1']
    params = []
    if keyword:
        where.append('(username LIKE %s OR real_name LIKE %s)')
        params += ['%' + keyword + '%', '%' + keyword + '%']
    if role in (1, 2, 3, 4):
        where.append('role = %s')
        params.append(role)
    where_sql = ' AND '.join(where)

    total = query_one(f"SELECT COUNT(*) AS total FROM app_user WHERE {where_sql}",
                      params, database=DB)['total']
    total_pages = (total + PAGE_SIZE - 1) // PAGE_SIZE if total else 0
    page = max(1, min(page, total_pages)) if total_pages else 1

    rows = query_all(
        "SELECT id, username, real_name, role, student_no, reader_no, status, created_at "
        f"FROM app_user WHERE {where_sql} ORDER BY id LIMIT %s OFFSET %s",
        params + [PAGE_SIZE, (page - 1) * PAGE_SIZE], database=DB)

    return render_template('admin_users.html', rows=rows, total=total,
                           page=page, total_pages=total_pages,
                           keyword=keyword, role=role)


@admin_bp.route('/user/new', methods=['POST'])
@role_required(1)
def user_new():
    username = request.form.get('username', '').strip()
    password = request.form.get('password', '').strip() or '123456'
    real_name = request.form.get('real_name', '').strip()
    role = request.form.get('role', type=int) or 3
    student_no = request.form.get('student_no', '').strip() or None

    if not (4 <= len(username) <= 20):
        flash('用户名长度需在 4~20 个字符之间', 'warn')
        return redirect(url_for('admin.users'))
    if not real_name:
        flash('姓名不能为空', 'warn')
        return redirect(url_for('admin.users'))
    if role not in (1, 2, 3, 4):
        flash('角色不合法', 'warn')
        return redirect(url_for('admin.users'))
    if role == 3 and student_no and not school_service.student_exists(student_no):
        flash(f'教务库里没有学号 {student_no}，先建学生档案再开账号', 'warn')
        return redirect(url_for('admin.users'))

    try:
        execute("INSERT INTO app_user (username, password_hash, real_name, role, student_no) "
                "VALUES (%s, %s, %s, %s, %s)",
                [username, generate_password_hash(password), real_name, role, student_no],
                database=DB)
    except Exception as e:
        code = e.args[0] if getattr(e, 'args', ()) else None
        flash('这个用户名已经被占用' if code == 1062 else f'创建失败：{e}', 'warn')
        return redirect(url_for('admin.users'))

    log(current_user(), '新增账号', f'{username}（角色 {role}）')
    flash(f'账号 {username} 已创建，初始密码 {password}', 'ok')
    return redirect(url_for('admin.users'))


@admin_bp.route('/user/<int:uid>/student-no', methods=['POST'])
@role_required(1)
def user_student_no(uid):
    """管理员给学生账号绑定学号：必须是教务库里真实存在的 13 位学号"""
    student_no = request.form.get('student_no', '').strip()
    row = query_one("SELECT username, role, student_no FROM app_user WHERE id = %s",
                    [uid], database=DB)
    if not row:
        flash('账号不存在', 'warn')
        return redirect(url_for('admin.users'))
    if row['role'] != 3:
        flash('只有学生账号可以绑定学号', 'warn')
        return redirect(url_for('admin.users'))
    if not student_no:
        execute("UPDATE app_user SET student_no = NULL WHERE id = %s", [uid], database=DB)
        log(current_user(), '解绑学号', row['username'])
        flash(f"{row['username']} 的学号已解绑", 'ok')
        return redirect(url_for('admin.users'))
    if not school_service.student_exists(student_no):
        flash(f'教务库里没有学号 {student_no}，请先在“新增学生”里建档案', 'warn')
        return redirect(url_for('admin.users'))
    other = query_one("SELECT username FROM app_user WHERE student_no = %s AND id <> %s",
                      [student_no, uid], database=DB)
    if other:
        flash(f'学号 {student_no} 已绑定在账号 {other["username"]} 上', 'warn')
        return redirect(url_for('admin.users'))

    execute("UPDATE app_user SET student_no = %s WHERE id = %s", [student_no, uid],
            database=DB)
    log(current_user(), '绑定学号', f"{row['username']} → {student_no}")
    notices.notify(uid, '账号已绑定学号',
                   f"你的账号已绑定学号 {student_no}，可以在“我的信息 / 我的课程”查看档案与课表。",
                   '/school/my-courses')
    flash(f"{row['username']} 已绑定学号 {student_no}", 'ok')
    return redirect(url_for('admin.users', **_keep_filters()))


@admin_bp.route('/user/<int:uid>/status', methods=['POST'])
@role_required(1)
def user_status(uid):
    me = current_user()
    if uid == me['id']:
        flash('不能停用自己当前登录的账号', 'warn')
        return redirect(url_for('admin.users'))
    row = query_one("SELECT username, status FROM app_user WHERE id = %s", [uid], database=DB)
    if not row:
        flash('账号不存在', 'warn')
        return redirect(url_for('admin.users'))

    new_status = 0 if row['status'] == 1 else 1
    execute("UPDATE app_user SET status = %s WHERE id = %s", [new_status, uid], database=DB)
    log(me, '启用/停用账号', f"{row['username']} → {new_status}")
    flash(f"{row['username']} 已{'停用' if new_status == 0 else '恢复'}", 'ok')
    return redirect(url_for('admin.users', **_keep_filters()))


@admin_bp.route('/user/<int:uid>/role', methods=['POST'])
@role_required(1)
def user_role(uid):
    me = current_user()
    if uid == me['id']:
        flash('不能修改自己的角色', 'warn')
        return redirect(url_for('admin.users'))
    role = request.form.get('role', type=int)
    if role not in (1, 2, 3, 4):
        flash('角色不合法', 'warn')
        return redirect(url_for('admin.users'))

    row = query_one("SELECT username FROM app_user WHERE id = %s", [uid], database=DB)
    if not row:
        flash('账号不存在', 'warn')
        return redirect(url_for('admin.users'))

    execute("UPDATE app_user SET role = %s WHERE id = %s", [role, uid], database=DB)
    log(me, '修改角色', f"{row['username']} → {role}")
    flash(f"{row['username']} 的角色已改为 {role}", 'ok')
    return redirect(url_for('admin.users', **_keep_filters()))


@admin_bp.route('/user/<int:uid>/reset', methods=['POST'])
@role_required(1)
def user_reset(uid):
    new_password = request.form.get('password', '').strip() or '123456'
    if len(new_password) < 6:
        flash('重置密码至少 6 位', 'warn')
        return redirect(url_for('admin.users'))

    row = query_one("SELECT username FROM app_user WHERE id = %s", [uid], database=DB)
    if not row:
        flash('账号不存在', 'warn')
        return redirect(url_for('admin.users'))

    execute("UPDATE app_user SET password_hash = %s WHERE id = %s",
            [generate_password_hash(new_password), uid], database=DB)
    log(current_user(), '重置密码', row['username'])
    flash(f"{row['username']} 的密码已重置为 {new_password}", 'ok')
    return redirect(url_for('admin.users', **_keep_filters()))


@admin_bp.route('/user/<int:uid>/delete', methods=['POST'])
@role_required(1)
def user_delete(uid):
    me = current_user()
    if uid == me['id']:
        flash('不能删除自己当前登录的账号', 'warn')
        return redirect(url_for('admin.users'))
    row = query_one("SELECT username FROM app_user WHERE id = %s", [uid], database=DB)
    if not row:
        flash('账号不存在', 'warn')
        return redirect(url_for('admin.users'))

    execute("DELETE FROM app_user WHERE id = %s", [uid], database=DB)
    # 账号删除后，发给它的通知/私信一起清掉，避免留下“无主消息”
    execute("DELETE FROM app_notice WHERE user_id = %s", [uid], database=DB)
    execute("DELETE FROM app_message WHERE to_id = %s OR from_id = %s", [uid, uid],
            database=DB)
    log(me, '删除账号', row['username'])
    flash(f"{row['username']} 已删除", 'ok')
    return redirect(url_for('admin.users', **_keep_filters()))


@admin_bp.route('/logs')
@role_required(1)
def logs():
    username = request.args.get('username', '').strip()
    action = request.args.get('action', '').strip()
    start = request.args.get('start', '').strip()
    end = request.args.get('end', '').strip()
    return render_template('admin_logs.html',
                           rows=recent(200, username or None, action or None,
                                       start or None, end or None),
                           username=username, action=action, start=start, end=end)


@admin_bp.route('/logs/export')
@role_required(1)
def logs_export():
    """把当前筛选条件下的日志导成 CSV（最多 5000 条）"""
    import csv
    import io

    from flask import send_file

    username = request.args.get('username', '').strip()
    action = request.args.get('action', '').strip()
    start = request.args.get('start', '').strip()
    end = request.args.get('end', '').strip()
    rows = recent(5000, username or None, action or None, start or None, end or None)

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(['时间', '操作人', '动作', '详情'])
    for r in rows:
        writer.writerow([r['created_at'], r['username'], r['action'], r['detail'] or ''])

    data = buf.getvalue().encode('utf-8-sig')
    log(current_user(), '导出操作日志', f'共 {len(rows)} 条，筛选：'
                                    f'{username or "-"}/{action or "-"}/'
                                    f'{start or "-"}~{end or "-"}')
    fname = '操作日志_' + datetime.datetime.now().strftime('%Y%m%d%H%M') + '.csv'
    return send_file(io.BytesIO(data), mimetype='text/csv',
                     as_attachment=True, download_name=fname)


def _keep_filters():
    """操作后回到原来的筛选条件"""
    return {k: v for k, v in request.args.items() if k in ('keyword', 'role', 'page')}
