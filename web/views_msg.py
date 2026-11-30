# -*- coding: utf-8 -*-
"""web/views_msg.py —— 站内私信：收件箱、发件箱、发送、群发"""

from flask import Blueprint, flash, redirect, render_template, request, url_for

from core.db import query_all
from web import messages, notices
from web.audit import log
from web.auth import current_user, login_required

msg_bp = Blueprint('msg', __name__, url_prefix='/msg')


@msg_bp.route('/', strict_slashes=False)
@login_required
def inbox():
    user = current_user()
    only_unread = request.args.get('unread') == '1'
    rows = messages.inbox(user['id'], unread_only=only_unread)
    return render_template('msg_list.html', rows=rows, box='inbox',
                           unread=messages.unread_count(user['id']),
                           notice_unread=notices.unread_count(user['id']),
                           only_unread=only_unread)


@msg_bp.route('/sent')
@login_required
def sent():
    user = current_user()
    rows = messages.outbox(user['id'])
    return render_template('msg_list.html', rows=rows, box='sent',
                           unread=messages.unread_count(user['id']),
                           notice_unread=notices.unread_count(user['id']),
                           only_unread=False)


@msg_bp.route('/<int:mid>')
@login_required
def detail(mid):
    user = current_user()
    row = messages.get(mid)
    if not row:
        flash('消息不存在或已被删除', 'warn')
        return redirect(url_for('msg.inbox'))
    if row['to_id'] != user['id'] and row['from_id'] != user['id']:
        flash('这不是你的消息', 'warn')
        return redirect(url_for('msg.inbox'))
    if row['to_id'] == user['id']:
        messages.mark_read(mid, user['id'])
        row['is_read'] = 1
    return render_template('msg_detail.html', m=row)


@msg_bp.route('/read-all', methods=['POST'])
@login_required
def read_all():
    user = current_user()
    messages.mark_all_read(user['id'])
    flash('收件箱已全部标记为已读', 'ok')
    return redirect(url_for('msg.inbox'))


@msg_bp.route('/new', methods=['GET', 'POST'])
@login_required
def new():
    user = current_user()
    people = messages.recipients_for(user)

    if request.method == 'POST':
        title = request.form.get('title', '').strip()
        body = request.form.get('body', '').strip()
        to_id = request.form.get('to_id', type=int)
        to_role = request.form.get('to_role', '').strip()

        if not title:
            flash('标题不能为空', 'warn')
            return render_template('msg_new.html', people=people, form=request.form)
        if len(title) > messages.MAX_TITLE:
            flash(f'标题不能超过 {messages.MAX_TITLE} 个字', 'warn')
            return render_template('msg_new.html', people=people, form=request.form)
        if not body:
            flash('正文不能为空', 'warn')
            return render_template('msg_new.html', people=people, form=request.form)
        if len(body) > messages.MAX_BODY:
            flash(f'正文不能超过 {messages.MAX_BODY} 个字', 'warn')
            return render_template('msg_new.html', people=people, form=request.form)

        if to_role:
            # 群发：管理员可以发全体学生/教师，教师只能发全体学生
            allowed = {'1': ('3', '2'), '2': ('3',)}.get(str(user['role']), ())
            if to_role not in allowed:
                flash('你没有给这个群体群发消息的权限', 'warn')
                return redirect(url_for('msg.new'))
            targets = query_all("SELECT id, real_name FROM app_user "
                                "WHERE role = %s AND status = 1 AND id <> %s",
                                [int(to_role), user['id']], database='portal_db') or []
            if not targets:
                flash('这个群体里还没有可接收的账号', 'warn')
                return redirect(url_for('msg.new'))
            for t in targets:
                messages.send(user, t['id'], title, body, t['real_name'])
            log(user, '群发消息', f'角色 {to_role} 共 {len(targets)} 人：{title}')
            flash(f'已群发给 {len(targets)} 个账号', 'ok')
            return redirect(url_for('msg.sent'))

        if not to_id:
            flash('请选择收件人', 'warn')
            return render_template('msg_new.html', people=people, form=request.form)
        target = next((p for p in people if p['id'] == to_id), None)
        if not target:
            flash('收件人不存在或已停用', 'warn')
            return render_template('msg_new.html', people=people, form=request.form)
        messages.send(user, target['id'], title, body, target['real_name'])
        log(user, '发送消息', f'发给 {target["username"]}：{title}')
        flash(f'消息已发给 {target["real_name"]}', 'ok')
        return redirect(url_for('msg.sent'))

    return render_template('msg_new.html', people=people, form={})
