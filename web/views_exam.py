# -*- coding: utf-8 -*-
"""web/views_exam.py —— 成绩模块

权限要点：
  管理员：全部学期、全部课程，可整批导入
  教师：  只看自己带的课（需在个人中心绑定教师身份），可逐条录入自己课的成绩
  学生：  只看自己的成绩
"""

import os
import re
import io
from datetime import datetime

from flask import (Blueprint, current_app, flash, redirect, render_template,
                   request, send_file, url_for)

import pandas as pd

from core.db import query_all
from core.errors import AppError, BusinessError
from exam import analysis, loader, report
from exam import transcript as transcript_pdf
from school import service as school_service
from web import notices
from web.audit import log
from web.auth import current_user, login_required, role_required

exam_bp = Blueprint('exam', __name__, url_prefix='/exam')

DEFAULT_TERM = '2025-2026-1'
TERM_RE = re.compile(r'^\d{4}-\d{4}-[12]$')
TERM_DB = 'exam_db'


# ==================== 辅助：学期与教师范围 ====================

def all_terms():
    rows = query_all("SELECT DISTINCT term FROM exam_score ORDER BY term DESC",
                     database=TERM_DB)
    return [r['term'] for r in rows] or [DEFAULT_TERM]


def current_term():
    """页面上选的学期，没传就用默认；格式不合法一律回落默认值"""
    term = (request.args.get('term') or '').strip()
    return term if TERM_RE.match(term) else DEFAULT_TERM


def teacher_codes(user):
    """返回 None 表示不受限；返回列表表示只允许这些课程编号（空列表=还没绑定）"""
    if user['role'] != 2:
        return None
    tid = user.get('teacher_id')
    if not tid:
        return []
    return school_service.courses_of_teacher(tid)


def filter_by_codes(rows, codes):
    if codes is None:
        return rows
    return [r for r in rows if r['course_no'] in codes]


def _summary(scores):
    """按筛选后的成绩重算汇总：NULL 不计入，口径与 service 一致"""
    valid = [s['score'] for s in scores if s['score'] is not None]
    total = float(sum(valid)) if valid else 0.0
    return {'count': len(scores), 'valid_count': len(valid),
            'total': round(total, 2),
            'avg': round(total / len(valid), 2) if valid else 0.0,
            'pass_count': len([s for s in valid if s >= 60])}


# ==================== 看板 ====================

@exam_bp.route('/')
@login_required
def index():
    user = current_user()
    if user['role'] == 3:
        return redirect(url_for('exam.mine'))
    if user['role'] not in (1, 2):
        flash('没有访问成绩分析模块的权限', 'warn')
        return redirect(url_for('home'))

    term = current_term()
    codes = teacher_codes(user)

    if codes == []:
        # 教师还没绑定教师身份：给出提示，不显示任何数据
        return render_template('exam_index.html', overview=None, summary=[], rows=[],
                               by_class=[], dist=[], terms=all_terms(),
                               term=term, need_bind=True, course_avg=[])

    try:
        df = analysis.load_detail(term)
    except AppError:
        return render_template('exam_index.html', overview=None, summary=[], rows=[],
                               by_class=[], dist=[], terms=all_terms(),
                               term=term, need_bind=False, course_avg=[])

    if codes is not None:
        df = df[df['course_no'].isin(codes)]
    if len(df) == 0:
        return render_template('exam_index.html', overview=None, summary=[], rows=[],
                               by_class=[], dist=[], terms=all_terms(),
                               term=term, need_bind=False, course_avg=[])

    # 下拉选项要在筛选之前取，否则筛完就没得选了
    class_options = sorted(df['class_name'].dropna().unique().tolist())
    course_options = sorted(set(zip(df['course_no'], df['course_name'])))

    # 明细筛选：学号/姓名、班级、课程
    sno = (request.args.get('sno') or '').strip()
    cls = (request.args.get('cls') or '').strip()
    cno = (request.args.get('cno') or '').strip()
    if sno:
        mask = df['student_no'].astype(str).str.contains(sno, regex=False) | \
               df['name'].astype(str).str.contains(sno, regex=False)
        df = df[mask]
    if cls:
        df = df[df['class_name'] == cls]
    if cno:
        df = df[df['course_no'] == cno]

    if len(df) == 0:
        return render_template('exam_index.html', overview=None, summary=[], rows=[],
                               by_class=[], dist=[], terms=all_terms(), term=term,
                               need_bind=False, course_avg=[], class_options=class_options,
                               course_options=course_options,
                               sno=sno, cls=cls, cno=cno)

    overview = analysis.overview(df)
    by_course = analysis.by_course(df).to_dict('records')

    # 接口字段对齐模板：by_course 里叫 avg，模板沿用 exam_summary 的 avg_score
    summary = [{'course_no': r['course_no'], 'course_name': r['course_name'],
                'cnt': int(r['cnt']), 'avg_score': float(r['avg']),
                'pass_rate': float(r['pass_rate']), 'max_score': float(r['max_score']),
                'min_score': float(r['min_score'])}
               for r in by_course]

    by_class = analysis.by_class(df).to_dict('records')
    dist = analysis.distribution(df).to_dict('records')
    box = analysis.boxplot_by_course(df)
    rows = df.to_dict('records')

    # 图表：课程均分条 + 分数分布条，宽度按最大值归一化成百分比
    course_avg = [{'course_no': s['course_no'], 'course_name': s['course_name'],
                   'avg': s['avg_score'], 'pass_rate': s['pass_rate']} for s in summary]
    max_avg = max((c['avg'] for c in course_avg), default=100) or 100
    for c in course_avg:
        c['bar'] = round(c['avg'] / max_avg * 100, 1)

    max_cnt = max((d['count'] for d in dist), default=1) or 1
    for d in dist:
        d['bar'] = round(d['count'] / max_cnt * 100, 1)

    return render_template('exam_index.html', overview=overview, summary=summary,
                           rows=rows, by_class=by_class, dist=dist, course_avg=course_avg,
                           box=box, terms=all_terms(), term=term, need_bind=False,
                           class_options=class_options, course_options=course_options,
                           sno=sno, cls=cls, cno=cno)


# ==================== 跨学期趋势 ====================

TREND_W, TREND_H = 720, 280
TREND_L, TREND_R, TREND_T, TREND_B = 70, 40, 30, 50


@exam_bp.route('/trend')
@login_required
def trend():
    """按学期纵向对比：均分、及格率折线 + 各课程每学期均分"""
    user = current_user()
    if user['role'] not in (1, 2):
        flash('没有访问成绩分析模块的权限', 'warn')
        return redirect(url_for('home'))

    codes = teacher_codes(user)
    if codes == []:
        return render_template('exam_trend.html', need_bind=True, terms=[],
                               points=[], course_rows=[], term_rows=[])

    try:
        df = analysis.load_detail(None)
        # term=None：把全部学期的明细一次读进来，再自己分组
    except AppError:
        return render_template('exam_trend.html', need_bind=False, terms=[],
                               points=[], course_rows=[], term_rows=[])

    if codes is not None:
        df = df[df['course_no'].isin(codes)]
    if len(df) == 0:
        return render_template('exam_trend.html', need_bind=False, terms=[],
                               points=[], course_rows=[], term_rows=[])

    grouped = df.groupby('term', as_index=False).agg(
        cnt=('score', 'count'),
        avg=('score', 'mean'),
        students=('student_no', 'nunique'),
        courses=('course_no', 'nunique'),
        pass_rate=('score', lambda s: (s >= 60).mean() * 100),
    ).sort_values('term')
    # sort_values('term')：学期字符串按字典序排，2025-2026-1 会自然排在 -2 前面

    term_rows = []
    prev_avg = None
    for _, r in grouped.iterrows():
        avg = round(float(r['avg']), 2)
        term_rows.append({
            'term': r['term'], 'cnt': int(r['cnt']), 'avg': avg,
            'students': int(r['students']), 'courses': int(r['courses']),
            'pass_rate': round(float(r['pass_rate']), 2),
            'delta': None if prev_avg is None else round(avg - prev_avg, 2),
            # delta：和上一个学期均分的差，第一个学期没有可比对象
        })
        prev_avg = avg

    terms = [t['term'] for t in term_rows]
    plot_w = TREND_W - TREND_L - TREND_R
    plot_h = TREND_H - TREND_T - TREND_B
    n = len(terms)
    points = []
    for i, t in enumerate(term_rows):
        x = TREND_L + (plot_w / 2 if n == 1 else plot_w * i / (n - 1))
        # 只有一个学期时点画在正中，否则平均铺开
        points.append({
            'term': t['term'],
            'x': round(x, 1),
            'y_avg': round(TREND_T + (100 - t['avg']) / 100 * plot_h, 1),
            # 100 分在顶部、0 分在底部：分数越高 y 越小
            'y_pass': round(TREND_T + (100 - t['pass_rate']) / 100 * plot_h, 1),
            'avg': t['avg'], 'pass_rate': t['pass_rate'],
        })

    pivot = df.pivot_table(index=['course_no', 'course_name'], columns='term',
                           values='score', aggfunc='mean')
    # pivot_table：行=课程，列=学期，值=均分；缺的格子是 NaN
    course_rows = []
    for (cno, cname), row in pivot.iterrows():
        vals = {t: (round(float(row[t]), 2) if t in row and pd.notna(row[t]) else None)
                for t in terms}
        course_rows.append({'course_no': cno, 'course_name': cname, 'vals': vals})

    return render_template('exam_trend.html', need_bind=False, terms=terms,
                           points=points, term_rows=term_rows,
                           course_rows=course_rows,
                           chart={'w': TREND_W, 'h': TREND_H, 'l': TREND_L,
                                  'r': TREND_R, 't': TREND_T, 'b': TREND_B})


@exam_bp.route('/transcript/verify')
@login_required
def transcript_verify():
    """成绩单核验：输入学号 + 单据上的校验码，重新算一遍比对"""
    user = current_user()
    if user['role'] == 4:
        flash('没有访问成绩模块的权限', 'warn')
        return redirect(url_for('home'))

    sno = request.args.get('sno', '').strip()
    code = request.args.get('code', '').strip().upper()
    result = None
    if sno and code:
        try:
            detail = school_service.get_student_detail(sno)
            expect = transcript_pdf.verify_code(detail)
            result = {'ok': expect == code, 'expect': expect,
                      'name': detail['info']['name'], 'sno': sno, 'code': code}
        except AppError as e:
            result = {'ok': False, 'error': str(e), 'sno': sno, 'code': code}
    return render_template('exam_verify.html', result=result, sno=sno, code=code)


# ==================== 导入（管理员整批替换） ====================

@exam_bp.route('/upload', methods=['POST'])
@role_required(1)
def upload():
    file = request.files.get('file')
    if not file or not file.filename:
        flash('请选择要上传的成绩文件', 'warn')
        return redirect(url_for('exam.index'))

    ext = os.path.splitext(file.filename)[1].lower()
    if ext not in ('.csv', '.xlsx', '.xls'):
        flash('只支持 .csv / .xlsx / .xls', 'warn')
        return redirect(url_for('exam.index'))

    term = (request.form.get('term') or '').strip()
    if not TERM_RE.match(term):
        flash('学期格式应为 2025-2026-1 这种写法', 'warn')
        return redirect(url_for('exam.index'))

    save_dir = os.path.join(current_app.root_path, '..', 'data', 'uploads')
    os.makedirs(save_dir, exist_ok=True)
    save_name = f'{datetime.now():%Y%m%d%H%M%S}{ext}'
    save_path = os.path.abspath(os.path.join(save_dir, save_name))
    file.save(save_path)

    try:
        stats = loader.load(save_path, term)
        count = analysis.rebuild_summary()
    except AppError as e:
        flash(f'导入失败：{e}', 'warn')
        return redirect(url_for('exam.index'))
    except Exception as e:
        flash(f'导入失败：{e}', 'warn')
        return redirect(url_for('exam.index'))

    log(current_user(), '导入成绩', f'{file.filename} 学期 {term} 有效 {stats["kept"]} 条')
    flash(f'导入完成（学期 {term}）：读入 {stats["total"]} 行，有效 {stats["kept"]} 条，'
          f'丢弃 {stats["dropped"]} 条（其中重复 {stats["duplicates"]} 条），汇总 {count} 行', 'ok')
    return redirect(url_for('exam.index', term=term))


# ==================== 我的成绩（学生） ====================

@exam_bp.route('/me')
@login_required
def mine():
    user = current_user()
    if user['role'] != 3:
        return redirect(url_for('exam.index'))
    if not user['student_no']:
        flash('你的账号还没有绑定学号，请联系管理员', 'warn')
        return redirect(url_for('home'))
    try:
        detail = school_service.get_student_detail(user['student_no'])
    except AppError as e:
        flash(str(e), 'warn')
        return redirect(url_for('home'))

    # 个人学期走势：按 term 分组算均分与及格率，和上一个学期比涨跌
    buckets = {}
    for s in detail['scores']:
        t = s['term'] or '未标注'
        buckets.setdefault(t, []).append(s['score'])
    term_rows = []
    prev_avg = None
    for t in sorted(buckets):
        valid = [float(x) for x in buckets[t] if x is not None]
        avg = round(sum(valid) / len(valid), 2) if valid else 0.0
        rate = round(len([x for x in valid if x >= 60]) / len(valid) * 100, 2) if valid else 0.0
        term_rows.append({'term': t, 'cnt': len(buckets[t]), 'avg': avg,
                          'pass_rate': rate,
                          'delta': None if prev_avg is None else round(avg - prev_avg, 2)})
        prev_avg = avg

    return render_template('exam_mine.html', detail=detail, term_rows=term_rows)


@exam_bp.route('/transcript/<student_no>')
@login_required
def transcript(student_no):
    """成绩单 PDF：管理员/教师可导任意学生，学生只能导自己"""
    user = current_user()
    if user['role'] == 3 and student_no != user.get('student_no'):
        flash('你只能下载自己的成绩单', 'warn')
        return redirect(url_for('exam.mine'))
    if user['role'] == 4:
        flash('没有访问成绩模块的权限', 'warn')
        return redirect(url_for('home'))
    try:
        detail = school_service.get_student_detail(student_no)
    except AppError as e:
        flash(str(e), 'warn')
        return redirect(url_for('home'))

    code = transcript_pdf.verify_code(detail)
    verify_url = request.url_root.rstrip('/') + url_for(
        'exam.transcript_verify', sno=student_no, code=code)
    pdf = transcript_pdf.build_transcript_pdf(detail, code=code, verify_url=verify_url)
    log(user, '导出成绩单', f'学号={student_no}')
    name = f'成绩单_{detail["info"]["name"]}_{student_no}.pdf'
    return send_file(io.BytesIO(pdf), mimetype='application/pdf',
                     as_attachment=True, download_name=name)


@exam_bp.route('/transcripts/class/<int:class_id>')
@role_required(1)
def transcripts_class(class_id):
    """一个班的成绩单打包成 ZIP：每人一份 PDF + 一份名单 CSV"""
    try:
        cls, students = school_service.students_of_class(class_id)
    except AppError as e:
        flash(str(e), 'warn')
        return redirect(url_for('school.students'))
    if not students:
        flash('这个班还没有学生，无法导出', 'warn')
        return redirect(url_for('school.students', class_id=class_id))

    import zipfile
    buf = io.BytesIO()
    csv_lines = ['学号,姓名,有效成绩,平均分,及格门数']
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as zf:
        for st in students:
            detail = school_service.get_student_detail(st['student_no'])
            code = transcript_pdf.verify_code(detail)
            verify_url = request.url_root.rstrip('/') + url_for(
                'exam.transcript_verify', sno=st['student_no'], code=code)
            pdf = transcript_pdf.build_transcript_pdf(detail, code=code, verify_url=verify_url)
            zf.writestr(f"{st['student_no']}_{st['name']}.pdf", pdf)
            sm = detail['summary']
            csv_lines.append(','.join([st['student_no'], st['name'],
                                       str(sm['valid_count']), str(sm['avg']),
                                       str(sm['pass_count'])]))

        zf.writestr('名单汇总.csv', '\ufeff' + '\n'.join(csv_lines))
        # BOM 让 Excel 打开 CSV 不乱码
        zf.writestr('说明.txt', f"{cls['label']} 共 {len(students)} 人的成绩单，"
                                "由校园管理系统生成。")

    log(current_user(), '批量导出成绩单', f"{cls['label']} 共 {len(students)} 人")
    buf.seek(0)
    fname = f"成绩单_{cls['label']}.zip".replace('/', '-')
    return send_file(buf, mimetype='application/zip',
                     as_attachment=True, download_name=fname)


# ==================== 成绩录入 ====================

@exam_bp.route('/scores/<student_no>', methods=['GET', 'POST'])
@role_required(1, 2)
def scores(student_no):
    user = current_user()
    codes = teacher_codes(user)
    if codes == []:
        flash('你还没有绑定教师身份，先到个人中心绑定', 'warn')
        return redirect(url_for('me.index'))

    try:
        detail = school_service.get_student_detail(student_no)
    except AppError as e:
        flash(str(e), 'warn')
        return redirect(url_for('exam.index'))

    courses = school_service.list_courses()
    if codes is not None:
        # 教师的下拉和“已有成绩”列表都只看自己的课
        courses = [c for c in courses if c['course_no'] in codes]
        scores = [s for s in detail['scores'] if s['course_no'] in codes]
        detail = {'info': detail['info'], 'scores': scores,
                  'summary': _summary(scores)}

    if request.method == 'POST':
        # 批量录入：表单带 batch=1 时走这条分支，一门课一行
        if request.form.get('batch') == '1':
            return _submit_batch(user, courses, student_no)

        course_id = request.form.get('course_id', type=int)
        chosen = next((c for c in courses if c['id'] == course_id), None)
        if not chosen:
            flash('只能录入自己课程的成绩', 'warn')
            return redirect(url_for('exam.scores', student_no=student_no))

        items = [(
            course_id,
            request.form.get('term', '').strip(),
            request.form.get('exam_type', type=int) or 1,
            request.form.get('score', type=float),
            request.form.get('exam_date', '').strip() or None,
        )]
        try:
            school_service.save_scores(student_no, items)
        except AppError as e:
            flash(str(e), 'warn')
            return redirect(url_for('exam.scores', student_no=student_no))
        log(user, '录入成绩',
            f'{student_no} 课程 {chosen["course_no"]} 分数 {items[0][3]}')
        notify_score(student_no, chosen, items[0])
        flash('成绩已录入', 'ok')
        return redirect(url_for('exam.scores', student_no=student_no))

    return render_template('exam_scores.html', detail=detail, courses=courses,
                           terms=school_service.list_terms(),
                           default_term=DEFAULT_TERM)


def notify_score(student_no, course, item, include_term=True):
    """成绩落库后给学生账号发一条通知（账号不存在就跳过）"""
    from core.db import query_one

    uid_row = query_one("SELECT id FROM app_user WHERE student_no = %s AND status = 1",
                        [student_no], database='portal_db')
    if not uid_row:
        return
    _, term, exam_type, score, _ = item
    label = {1: '期末', 2: '补考', 3: '重修'}.get(int(exam_type), '考试')
    text = '缺考' if score is None else f'{score} 分'
    detail = f"{course['course_no']} {course['name']}（{label}）：{text}"
    if include_term:
        detail = f"{course['course_no']} {course['name']}（{term} {label}）：{text}"
    notices.notify(uid_row['id'], '成绩已录入', detail + '。可在“我的成绩”查看。',
                   '/exam/me')


def _submit_batch(user, courses, student_no):
    """批量录入：一次提交多门课，跳过该学期/类型下已存在的组合"""
    term = request.form.get('batch_term', '').strip()
    exam_type = request.form.get('batch_exam_type', type=int) or 1
    exam_date = request.form.get('batch_exam_date', '').strip() or None

    if not TERM_RE.match(term):
        flash('学期格式应为 2025-2026-1 这种写法', 'warn')
        return redirect(url_for('exam.scores', student_no=student_no))
    if exam_type not in (1, 2, 3):
        flash('考试类型不合法', 'warn')
        return redirect(url_for('exam.scores', student_no=student_no))

    keys = school_service.score_keys(student_no)
    items, skipped = [], []
    for c in courses:
        raw = (request.form.get(f'score_{c["id"]}') or '').strip()
        if not raw:
            # 留空表示这门课这次不录
            continue
        try:
            value = float(raw)
        except ValueError:
            flash(f'{c["course_no"]} 的分数不是数字', 'warn')
            return redirect(url_for('exam.scores', student_no=student_no))
        if value < 0 or value > 100:
            flash(f'{c["course_no"]} 的分数 {raw} 超出 0~100', 'warn')
            return redirect(url_for('exam.scores', student_no=student_no))
        if (c['id'], term, exam_type) in keys:
            skipped.append(c['course_no'])
            continue
        items.append((c['id'], term, exam_type, value, exam_date))

    if not items:
        flash(f'没有需要新增的成绩（{len(skipped)} 门在该学期/类型下已存在）', 'warn')
        return redirect(url_for('exam.scores', student_no=student_no))

    try:
        school_service.save_scores(student_no, items)
    except AppError as e:
        flash(str(e), 'warn')
        return redirect(url_for('exam.scores', student_no=student_no))

    log(user, '批量录入成绩',
        f'{student_no} {term} 类型{exam_type} 新增{len(items)}门 跳过{len(skipped)}门')
    for item in items:
        notify_score(student_no, next(c for c in courses if c['id'] == item[0]),
                     item, include_term=False)
    msg = f'已批量录入 {len(items)} 门'
    if skipped:
        msg += f'，跳过已有成绩的 {len(skipped)} 门（{"、".join(skipped)}）'
    flash(msg, 'ok')
    return redirect(url_for('exam.scores', student_no=student_no))


# ==================== 报表 ====================

@exam_bp.route('/report')
@role_required(1, 2)
def text_report():
    user = current_user()
    term = current_term()
    codes = teacher_codes(user)
    if codes == []:
        flash('你还没有绑定教师身份，先到个人中心绑定', 'warn')
        return redirect(url_for('me.index'))

    rows = filter_by_codes(report.detail_table(term), codes)
    try:
        text = report.build_text(term, rows=rows)
    except AppError as e:
        flash(str(e), 'warn')
        return redirect(url_for('exam.index', term=term))
    return render_template('exam_report.html', text=text, term=term)


@exam_bp.route('/export')
@role_required(1, 2)
def export():
    user = current_user()
    term = current_term()
    codes = teacher_codes(user)
    if codes == []:
        flash('你还没有绑定教师身份，先到个人中心绑定', 'warn')
        return redirect(url_for('me.index'))

    rows = filter_by_codes(report.detail_table(term), codes)
    summary = filter_by_codes(report.summary_table(term), codes)

    out_dir = os.path.join(current_app.root_path, '..', 'data', 'exports')
    os.makedirs(out_dir, exist_ok=True)
    name = f'成绩分析_{term}_{datetime.now():%Y%m%d%H%M%S}.xlsx'
    path = os.path.abspath(os.path.join(out_dir, name))
    try:
        report.export_excel(path, term, rows=rows, summary=summary)
    except AppError as e:
        flash(str(e), 'warn')
        return redirect(url_for('exam.index', term=term))
    log(user, '导出成绩 Excel', name)
    return send_file(path, as_attachment=True, download_name=name)
