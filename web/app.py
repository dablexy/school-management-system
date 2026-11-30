# -*- coding: utf-8 -*-
"""web/app.py —— 应用工厂：装配蓝图、首页、错误处理"""

import os

from flask import Flask, render_template, redirect, url_for

from core.errors import AppError
from web.auth import auth_bp, current_user
from web.dashboard import charts_for, stats_for
from web import notices
from web import messages as msg_store
from web.views_admin import admin_bp
from web.views_exam import exam_bp
from web.views_library import library_bp
from web.views_me import me_bp
from web.views_msg import msg_bp
from web.views_school import school_bp
from web.serverinfo import access_bp

ROLE_LABELS = {1: '管理员', 2: '教师', 3: '学生', 4: '图书管理员'}


def create_app():
    app = Flask(__name__, template_folder='templates', static_folder='static')
    app.secret_key = os.environ.get('SECRET_KEY', 'dev-only-secret')
    # 密钥从环境变量 SECRET_KEY 读取；本地不设置时用开发用默认值，部署时务必配置
    app.config['MAX_CONTENT_LENGTH'] = 8 * 1024 * 1024
    # 上传文件最大 8MB，超出直接拒绝

    app.register_blueprint(auth_bp)
    app.register_blueprint(school_bp)
    app.register_blueprint(library_bp)
    app.register_blueprint(exam_bp)
    app.register_blueprint(me_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(access_bp)
    app.register_blueprint(msg_bp)

    @app.context_processor
    def inject_user():
        # 所有模板都能直接用 user / ROLE_LABELS，不用每个视图手动传
        user = current_user()
        unread = 0
        if user:
            # 红点 = 系统通知未读 + 私信未读
            unread = notices.unread_count(user['id']) + msg_store.unread_count(user['id'])
        # 未读通知数给顶栏红点用；未登录时直接 0，不查库
        return {'user': user, 'ROLE_LABELS': ROLE_LABELS, 'unread_notices': unread}

    @app.route('/')
    def home():
        user = current_user()
        if not user:
            return redirect(url_for('auth.login'))
        return render_template('home.html', stats=stats_for(user), charts=charts_for(user))

    @app.errorhandler(AppError)
    def handle_app_error(e):
        # 业务异常统一渲染成错误页，而不是 500 白屏
        return render_template('error.html', message=str(e)), 400

    return app
