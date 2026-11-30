# -*- coding: utf-8 -*-
"""web/auth.py —— 登录、注册、登出，以及权限装饰器"""

from functools import wraps

from flask import Blueprint, flash, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from core.db import execute, query_one
from core.errors import BusinessError
from web.audit import log

DB = 'portal_db'
auth_bp = Blueprint('auth', __name__)

# 允许自助注册的角色：2 教师、3 学生、4 图书管理员
# 管理员（1）不开放注册，只能由已存在的管理员开通，避免谁都能给自己发最高权限
SELF_ROLES = {2: '教师', 3: '学生', 4: '图书管理员'}


# ==================== 当前登录用户 ====================

def current_user():
    """从 session 取 uid，再回库查一次，保证拿到的是最新状态"""
    uid = session.get('uid')
    if not uid:
        return None
    return query_one(
        "SELECT id, username, real_name, role, student_no, reader_no, teacher_id "
        "FROM app_user WHERE id = %s AND status = 1",
        [uid], database=DB)


# ==================== 装饰器 ====================

def login_required(view):
    """未登录跳登录页"""
    @wraps(view)
    def wrapper(*args, **kwargs):
        if not current_user():
            flash('请先登录', 'warn')
            return redirect(url_for('auth.login'))
        return view(*args, **kwargs)
    return wrapper


def role_required(*roles):
    """限定角色访问；写 @role_required(1, 4) 表示只允许管理员和图书管理员"""
    def deco(view):
        @wraps(view)
        def wrapper(*args, **kwargs):
            user = current_user()
            if not user:
                flash('请先登录', 'warn')
                return redirect(url_for('auth.login'))
            if user['role'] not in roles:
                flash('没有访问这个页面的权限', 'warn')
                return redirect(url_for('home'))
            return view(*args, **kwargs)
        return wrapper
    return deco


# ==================== 登录 ====================

@auth_bp.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')

        user = query_one("SELECT * FROM app_user WHERE username = %s",
                         [username], database=DB)
        # 用户名不存在和密码错误分开提示，方便同学自己排查是不是打错字
        if not user:
            flash('这个用户名还没有注册，请先注册或检查拼写', 'warn')
            return render_template('login.html', username=username)
        if not check_password_hash(user['password_hash'], password):
            flash('密码不正确（账号已注册，密码区分大小写）', 'warn')
            return render_template('login.html', username=username)
        if user['status'] != 1:
            flash('该账号已被停用，请联系管理员', 'warn')
            return render_template('login.html', username=username)

        session.clear()
        session['uid'] = user['id']
        # 只把主键放进 session，其余信息每次回库查，避免状态不同步
        log(user, '登录', f"角色 {user['role']}")
        return redirect(url_for('home'))

    return render_template('login.html')


# ==================== 注册 ====================

@auth_bp.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')
        password2 = request.form.get('password2', '')
        real_name = request.form.get('real_name', '').strip()
        role = request.form.get('role', '')
        student_no = request.form.get('student_no', '').strip() or None

        try:
            if not (4 <= len(username) <= 20):
                raise BusinessError('用户名长度需在 4~20 个字符之间')
            if len(password) < 6:
                raise BusinessError('密码至少 6 位')
            if password != password2:
                raise BusinessError('两次输入的密码不一致，请重新输入')
            if not real_name:
                raise BusinessError('请填写姓名')
            if role not in ('2', '3', '4'):
                raise BusinessError('请选择注册身份')
            if role == '3':
                if not student_no or len(student_no) != 13 or not student_no.isdigit():
                    raise BusinessError('学生注册需填写 13 位学号')
                from school import service as school_service
                if not school_service.student_exists(student_no):
                    raise BusinessError('教务库里没有这个学号，先让管理员在“新增学生”里建档案')

            execute("INSERT INTO app_user (username, password_hash, real_name, role, student_no) "
                    "VALUES (%s, %s, %s, %s, %s)",
                    [username, generate_password_hash(password), real_name,
                     int(role), student_no], database=DB)
        except Exception as e:
            code = e.args[0] if getattr(e, 'args', ()) else None
            if code == 1062:
                flash('这个用户名已经被占用', 'warn')
            else:
                flash(str(e), 'warn')
            return render_template('register.html', form=request.form)

        # 注册完直接登录，省掉“注册成功后可能输错密码”的来回
        row = query_one("SELECT * FROM app_user WHERE username = %s", [username], database=DB)
        if row:
            log(row, '自助注册', f'{username}（角色 {role}）')
            from web.notices import notify
            notify(row['id'], '欢迎使用校园管理系统',
                   f'账号 {username} 注册成功，当前身份 {SELF_ROLES.get(int(role), "用户")}。'
                   '导航里可以查看消息、课程与借阅。', '/')
            session.clear()
            session['uid'] = row['id']
            flash('注册成功，已自动登录', 'ok')
            return redirect(url_for('home'))

        flash('注册成功，请登录', 'ok')
        return redirect(url_for('auth.login'))

    return render_template('register.html', form={})


# ==================== 登出 ====================

@auth_bp.route('/logout')
def logout():
    session.clear()
    flash('已退出登录', 'ok')
    return redirect(url_for('auth.login'))
