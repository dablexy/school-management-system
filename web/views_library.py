# -*- coding: utf-8 -*-
"""web/views_library.py —— 图书借阅模块

权限：
  浏览图书        所有登录用户
  借书            学生/教师用自己绑定的读者号自助借；管理员/图书管理员可代任意读者借
  借阅记录        管理员/图书管理员看全部；学生/教师只看自己的
  还书            管理员/图书管理员任意还；学生/教师只能还自己的
  逾期清单        管理员/图书管理员看全部；学生/教师只看自己的
  新增图书/读者   管理员、图书管理员
"""

from flask import (Blueprint, Response, flash, redirect, render_template, request,
                   send_file, url_for)

import csv
import datetime
import io

from core.errors import AppError
from library import dao as lib_dao
from library import service
from web import notices
from web.audit import log
from web.auth import current_user, login_required, role_required

library_bp = Blueprint('library', __name__, url_prefix='/library')


def own_reader(user):
    """取当前账号绑定的读者信息；没绑返回 None"""
    if user and user.get('reader_no'):
        return lib_dao.get_reader_by_no(user['reader_no'])
    return None


# ==================== 图书 ====================

@library_bp.route('/books')
@login_required
def books():
    keyword = request.args.get('keyword', '').strip()
    category_id = request.args.get('category_id', type=int)
    page = request.args.get('page', 1, type=int)
    only_avail = request.args.get('only_avail') == '1'
    data = service.search_books(keyword, category_id, only_avail, page)
    user = current_user()
    return render_template('library_books.html', data=data,
                           keyword=keyword, only_avail=only_avail,
                           category_id=category_id,
                           categories=service.list_categories(),
                           bound_reader=own_reader(user))


@library_bp.route('/borrow', methods=['POST'])
@login_required
def borrow():
    user = current_user()
    book_id = request.form.get('book_id', type=int)
    if not book_id:
        flash('请选择图书', 'warn')
        return redirect(url_for('library.books'))

    if user['role'] in (2, 3):
        # 自助借书：只认账号绑定的读者号，不能让前端传 readers 冒充别人
        reader = own_reader(user)
        if not reader:
            flash('你还没有绑定读者号，先去个人中心绑定', 'warn')
            return redirect(url_for('me.index'))
    else:
        reader_no = request.form.get('reader_no', '').strip().upper()
        if not reader_no:
            flash('请填写读者号', 'warn')
            return redirect(url_for('library.books'))
        reader = lib_dao.get_reader_by_no(reader_no)
        if not reader:
            flash(f'读者号 {reader_no} 不存在', 'warn')
            return redirect(url_for('library.books'))

    try:
        new_id = service.borrow(book_id, reader['id'], None)
    except AppError as e:
        flash(str(e), 'warn')
        return redirect(url_for('library.books'))

    service.fill_reserve(book_id, reader['id'])
    # 如果之前预约过这本书，借到就顺手把预约标成“已满足”
    log(user, '借书', f'book_id={book_id} reader={reader["reader_no"]} 借阅编号={new_id}')
    flash(f'借书成功，借阅编号 {new_id}', 'ok')
    if user['role'] in (2, 3):
        return redirect(url_for('me.loans'))
    return redirect(url_for('library.loans'))


@library_bp.route('/book/new', methods=['GET', 'POST'])
@role_required(1, 4)
def book_new():
    if request.method == 'POST':
        form = request.form
        try:
            service.add_book(form.get('isbn', ''), form.get('title', ''),
                             form.get('author', '') or None, form.get('publisher', '') or None,
                             form.get('category_id', type=int),
                             form.get('price', type=float), form.get('stock_total', type=int))
        except AppError as e:
            flash(str(e), 'warn')
            return render_template('library_book_new.html',
                                   categories=service.list_categories(), form=form)
        except Exception as e:
            flash(f'新增失败：{e}', 'warn')
            return render_template('library_book_new.html',
                                   categories=service.list_categories(), form=form)
        log(current_user(), '新增图书', form.get('title'))
        flash(f"《{form.get('title')}》已入库", 'ok')
        return redirect(url_for('library.books'))

    return render_template('library_book_new.html', categories=service.list_categories(), form={})


# ==================== 读者 ====================

@library_bp.route('/readers')
@role_required(1, 4)
def readers():
    keyword = request.args.get('keyword', '').strip()
    rows = service.search_readers(keyword)
    return render_template('library_readers.html', rows=rows, keyword=keyword)


@library_bp.route('/reader/new', methods=['GET', 'POST'])
@role_required(1, 4)
def reader_new():
    if request.method == 'POST':
        form = request.form
        try:
            service.add_reader(form.get('reader_no', ''), form.get('name', ''),
                               form.get('reader_type', type=int),
                               form.get('phone', '') or None)
        except AppError as e:
            flash(str(e), 'warn')
            return render_template('library_reader_new.html', form=form)
        except Exception as e:
            flash(f'新增失败：{e}', 'warn')
            return render_template('library_reader_new.html', form=form)
        log(current_user(), '新增读者', form.get('reader_no'))
        flash(f"读者 {form.get('name')} 已登记", 'ok')
        return redirect(url_for('library.readers'))

    return render_template('library_reader_new.html', form={})


# ==================== 借阅记录 ====================

@library_bp.route('/loans')
@login_required
def loans():
    user = current_user()
    if user['role'] in (2, 3):
        return redirect(url_for('me.loans'))

    reader_no = request.args.get('reader_no', '').strip() or None
    status = request.args.get('status', type=int)
    page = request.args.get('page', 1, type=int)
    data = service.search_borrows(reader_no, status, page)
    return render_template('library_loans.html', data=data,
                           reader_no=reader_no or '', status=status,
                           can_return=True, due_rows=service.due_soon(None, 3))


@library_bp.route('/due-notices', methods=['POST'])
@role_required(1, 4)
def due_notices():
    """手动推送到期提醒：给未来 3 天内到期且已绑定账号的读者发站内通知"""
    rows = service.due_soon(None, 3)
    count = notices.notify_due_soon(rows)
    log(current_user(), '推送到期提醒', f'待到期 {len(rows)} 条，实际发送 {count} 条')
    if count:
        flash(f'已发送 {count} 条到期提醒，读者在“消息”里能看到', 'ok')
    else:
        flash('没有新的到期提醒需要发送（可能今天已经发过，或读者未绑定账号）', 'warn')
    return redirect(url_for('library.loans'))


@library_bp.route('/renew/<int:borrow_id>', methods=['POST'])
@login_required
def renew(borrow_id):
    user = current_user()
    record = lib_dao.get_borrow(borrow_id)
    if not record:
        flash(f'借阅记录 {borrow_id} 不存在', 'warn')
        return redirect(url_for('library.loans'))

    if user['role'] in (2, 3):
        reader = own_reader(user)
        if not reader or record['reader_id'] != reader['id']:
            flash('你只能续借自己借的书', 'warn')
            return redirect(url_for('me.loans'))

    try:
        service.renew(borrow_id)
    except AppError as e:
        flash(str(e), 'warn')
        return redirect(url_for('me.loans') if user['role'] in (2, 3)
                        else url_for('library.loans'))

    new_due = lib_dao.get_borrow(borrow_id)['due_date']
    log(user, '续借', f'借阅编号={borrow_id} 新应还日期={new_due}')
    flash(f'续借成功，应还日期延长到 {new_due}', 'ok')
    if user['role'] in (2, 3):
        return redirect(url_for('me.loans'))
    return redirect(url_for('library.loans'))


@library_bp.route('/reserve', methods=['POST'])
@login_required
def reserve():
    user = current_user()
    book_id = request.form.get('book_id', type=int)
    if user['role'] not in (2, 3):
        flash('预约仅对学生和教师开放，管理员可以直接代借', 'warn')
        return redirect(url_for('library.books'))

    reader = own_reader(user)
    if not reader:
        flash('你还没有绑定读者号，先去个人中心绑定', 'warn')
        return redirect(url_for('me.index'))

    try:
        service.reserve(book_id, reader['id'])
    except AppError as e:
        flash(str(e), 'warn')
        return redirect(url_for('library.books'))

    log(user, '预约图书', f'book_id={book_id} reader={reader["reader_no"]}')
    flash('预约成功，等这本书有库存时优先借给你', 'ok')
    return redirect(url_for('me.reserves'))


@library_bp.route('/reserves')
@role_required(1, 4)
def reserves():
    status = request.args.get('status', type=int) or 1
    rows = service.reserves(None, status)
    return render_template('library_reserves.html', rows=rows, status=status)


@library_bp.route('/reserve/<int:reserve_id>/cancel', methods=['POST'])
@login_required
def cancel_reserve(reserve_id):
    user = current_user()
    try:
        service.cancel_reserve(reserve_id)
    except AppError as e:
        flash(str(e), 'warn')
        return redirect(url_for('me.reserves') if user['role'] in (2, 3)
                        else url_for('library.reserves'))
    log(user, '取消预约', f'预约编号={reserve_id}')
    flash('预约已取消', 'ok')
    if user['role'] in (2, 3):
        return redirect(url_for('me.reserves'))
    return redirect(url_for('library.reserves'))


@library_bp.route('/return/<int:borrow_id>', methods=['POST'])
@login_required
def return_book(borrow_id):
    user = current_user()
    record = lib_dao.get_borrow(borrow_id)
    if not record:
        flash(f'借阅记录 {borrow_id} 不存在', 'warn')
        return redirect(url_for('library.loans'))

    if user['role'] in (2, 3):
        reader = own_reader(user)
        if not reader or record['reader_id'] != reader['id']:
            flash('你只能还自己借的书', 'warn')
            return redirect(url_for('me.loans'))

    try:
        service.return_book(borrow_id)
    except AppError as e:
        flash(str(e), 'warn')
        return redirect(url_for('library.loans') if user['role'] in (1, 4)
                        else url_for('me.loans'))

    log(user, '还书', f'借阅编号={borrow_id}')
    notices.notify_book_arrived(record['book_id'])
    # 书回到架上后，给还在排队的人发站内通知
    record2 = lib_dao.get_borrow(borrow_id)
    fine = float(record2['fine'] or 0) if record2 else 0.0
    if fine > 0:
        flash(f'借阅编号 {borrow_id} 已归还，逾期罚金 {fine} 元已记入记录', 'warn')
        # 有罚金时用 warn 样式，提醒读者这次是逾期归还
    else:
        flash(f'借阅编号 {borrow_id} 已归还', 'ok')
    if user['role'] in (2, 3):
        return redirect(url_for('me.loans'))
    return redirect(url_for('library.loans'))


@library_bp.route('/overdue')
@login_required
def overdue():
    user = current_user()
    rows = service.overdue_list()
    if user['role'] in (2, 3):
        reader = own_reader(user)
        if not reader:
            flash('你还没有绑定读者号，先去个人中心绑定', 'warn')
            return redirect(url_for('me.index'))
        rows = [r for r in rows if r['reader_no'] == reader['reader_no']]
        return render_template('library_overdue.html', rows=rows,
                               summary=service.overdue_summary(rows), mine=True)
    return render_template('library_overdue.html', rows=rows,
                           summary=service.overdue_summary(rows), mine=False)


@library_bp.route('/overdue/notices')
@role_required(1, 4)
def overdue_notices():
    """催还清单：把逾期记录按读者汇总成一段可直接发出去的通知"""
    rows = service.overdue_list()
    return render_template('library_overdue_notices.html',
                           notices=service.overdue_notices(rows),
                           summary=service.overdue_summary(rows))


@library_bp.route('/overdue/export')
@role_required(1, 4)
def overdue_export():
    """逾期清单导出 CSV，给线下催还或存档用"""
    rows = service.overdue_list()
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(['借阅编号', '书名', '读者号', '姓名', '联系方式', '应还日期',
                     '逾期天数', '预估罚金'])
    for r in rows:
        writer.writerow([r['borrow_id'], r['title'], r['reader_no'], r['reader_name'],
                         r['phone'] or '', r['due_date'], r['overdue_days'], r['fine_est']])
    data = '\ufeff' + buf.getvalue()
    # 加 BOM，Excel 双击打开中文不乱码
    fname = 'overdue_' + datetime.date.today().strftime('%Y%m%d') + '.csv'
    return Response(data, mimetype='text/csv; charset=utf-8',
                    headers={'Content-Disposition': f'attachment; filename={fname}'})


@library_bp.route('/stats')
@role_required(1, 4)
def stats():
    """图书模块统计：分类分布、借阅热度、读者结构"""
    return render_template('library_stats.html', s=service.library_stats())


@library_bp.route('/stats/export')
@role_required(1, 4)
def stats_export():
    """馆藏统计导出 Excel：一个 sheet 一个维度"""
    import pandas as pd

    s = service.library_stats()
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine='openpyxl') as writer:
        pd.DataFrame([{
            '馆藏总册数': s['book_total'], '图书品种': s['kind_total'],
            '当前在借册数': s['active'], '已结算罚金': s['fine_total'],
        }]).to_excel(writer, sheet_name='总览', index=False)

        pd.DataFrame([{'分类': c['name'], '品种数': c['kinds'], '馆藏册数': c['total'],
                       '可借册数': c['avail'], '在借册数': c['out_cnt'],
                       '累计借出次数': c['times'], '册数占比%': float(c['share'])}
                      for c in s['cats']]).to_excel(writer, sheet_name='分类统计', index=False)

        pd.DataFrame([{'排名': i, '书名': t['title'], '借阅次数': t['times']}
                      for i, t in enumerate(s['tops'], 1)]).to_excel(
            writer, sheet_name='借阅热度Top10', index=False)

        pd.DataFrame([{'读者类型': r['label'], '人数': r['readers'],
                       '当前在借册数': r['active']}
                      for r in s['readers']]).to_excel(writer, sheet_name='读者结构', index=False)

        pd.DataFrame([{'月份': m['ym'], '借出次数': m['n']}
                      for m in s['monthly']]).to_excel(writer, sheet_name='月度趋势', index=False)

    buf.seek(0)
    log(current_user(), '导出馆藏统计', 'Excel 五个维度')
    fname = '馆藏统计_' + datetime.date.today().strftime('%Y%m%d') + '.xlsx'
    return send_file(buf, mimetype='application/vnd.openxmlformats-officedocument.'
                                  'spreadsheetml.sheet',
                     as_attachment=True, download_name=fname)
