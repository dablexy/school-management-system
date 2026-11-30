# -*- coding: utf-8 -*-
"""exam/transcript.py —— 生成学生成绩单 PDF（reportlab + 系统中文字体）

只负责把 service 层给的 detail 字典排版成 A4 成绩单，不查库、不判断权限。
"""

import datetime
import hashlib
import io
import os

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (Paragraph, SimpleDocTemplate, Spacer, Table,
                                TableStyle)

# Windows 自带字体的候选顺序：微软雅黑 → 黑体 → 宋体
FONT_CANDIDATES = [
    ('MSYH', os.path.join(os.environ.get('WINDIR', r'C:\Windows'), 'Fonts', 'msyh.ttc')),
    ('SimHei', os.path.join(os.environ.get('WINDIR', r'C:\Windows'), 'Fonts', 'simhei.ttf')),
    ('SimSun', os.path.join(os.environ.get('WINDIR', r'C:\Windows'), 'Fonts', 'simsun.ttc')),
]

_font_name = None


def ensure_font():
    """注册一个能用中文的字体，成功后缓存，避免每次请求重复注册"""
    global _font_name
    if _font_name:
        return _font_name
    for name, path in FONT_CANDIDATES:
        if not os.path.exists(path):
            continue
        try:
            pdfmetrics.registerFont(TTFont(name, path, subfontIndex=0))
            # ttc 是字体集合，subfontIndex=0 取第一个子字体
            _font_name = name
            return name
        except Exception:
            continue
            # 这个字体不可用就试下一个，最终兜底 Helvetica（中文会缺字）
    _font_name = 'Helvetica'
    return _font_name


def verify_code(detail):
    """成绩单校验码：学号 + 姓名 + 每条成绩拼起来取 MD5 前 10 位，改任何一条都会变"""
    info = detail.get('info') or {}
    scores = detail.get('scores') or []
    raw = '|'.join([str(info.get('student_no') or ''), str(info.get('name') or '')] +
                   [f"{s.get('term')}:{s.get('course_no')}:{s.get('score')}" for s in scores])
    return hashlib.md5(raw.encode('utf-8')).hexdigest()[:10].upper()


def _qr_buffer(url):
    """生成二维码 PNG 的字节流；qrcode 没装或生成失败就返回 None（PDF 少个二维码，不影响导出）"""
    if not url:
        return None
    try:
        import qrcode
        img = qrcode.make(url)
        b = io.BytesIO()
        img.save(b, format='PNG')
        b.seek(0)
        return b
    except Exception:
        return None


def build_transcript_pdf(detail, code=None, verify_url=None):
    """把学生详情排成成绩单，返回 PDF 二进制"""
    font = ensure_font()
    code = code or verify_code(detail)
    buf = io.BytesIO()

    doc = SimpleDocTemplate(buf, pagesize=A4,
                            leftMargin=18 * mm, rightMargin=18 * mm,
                            topMargin=16 * mm, bottomMargin=16 * mm,
                            title='学生成绩单')

    base = getSampleStyleSheet()
    # 样式里的中文文本一律指定中文字体，否则 reportlab 默认字体会缺字
    style_title = ParagraphStyle('title', parent=base['Title'], fontName=font,
                                 fontSize=20, leading=26, alignment=TA_CENTER,
                                 spaceAfter=6)
    style_sub = ParagraphStyle('sub', parent=base['Normal'], fontName=font,
                               fontSize=9, leading=14, textColor=colors.grey,
                               alignment=TA_CENTER)
    style_normal = ParagraphStyle('normal', parent=base['Normal'], fontName=font,
                                  fontSize=10.5, leading=18)
    style_h2 = ParagraphStyle('h2', parent=base['Heading2'], fontName=font,
                              fontSize=12, leading=20, spaceBefore=8, spaceAfter=4)

    info = detail.get('info') or {}
    scores = detail.get('scores') or []
    summary = detail.get('summary') or {}

    story = []
    story.append(Paragraph('成都东软学院 · 学生成绩单', style_title))
    story.append(Paragraph('校园管理系统自动生成，仅供校内使用', style_sub))
    story.append(Spacer(1, 8 * mm))

    info_rows = [
        ['姓名', info.get('name') or '—', '学号', info.get('student_no') or '—'],
        ['班级', info.get('class_name') or '—', '专业', info.get('major') or '—'],
        ['性别', '男' if info.get('gender') == 1 else ('女' if info.get('gender') == 2 else '—'),
         '入学日期', str(info.get('enroll_date') or '—')],
    ]
    info_table = Table(info_rows, colWidths=[24 * mm, 62 * mm, 24 * mm, 62 * mm])
    info_table.setStyle(TableStyle([
        ('FONTNAME', (0, 0), (-1, -1), font),
        ('FONTSIZE', (0, 0), (-1, -1), 10),
        ('BACKGROUND', (0, 0), (0, -1), colors.Color(0.95, 0.96, 0.98)),
        ('BACKGROUND', (2, 0), (2, -1), colors.Color(0.95, 0.96, 0.98)),
        ('GRID', (0, 0), (-1, -1), 0.4, colors.Color(0.78, 0.82, 0.87)),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, -1), 6),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
    ]))
    story.append(info_table)

    story.append(Paragraph('课程成绩明细', style_h2))
    header = ['学期', '课程号', '课程名', '学分', '考试类型', '成绩']
    data = [header]
    type_map = {1: '期末', 2: '补考', 3: '重修'}
    for s in scores:
        data.append([str(s.get('term') or '—'), s.get('course_no') or '—',
                     s.get('course_name') or '—',
                     str(s.get('credit') if s.get('credit') is not None else '—'),
                     type_map.get(s.get('exam_type'), '—'),
                     '缺考' if s.get('score') is None else str(s.get('score'))])
    if len(data) == 1:
        data.append(['—', '—', '暂无成绩记录', '—', '—', '—'])

    score_table = Table(data, colWidths=[28 * mm, 24 * mm, 62 * mm, 18 * mm, 24 * mm, 22 * mm])
    score_table.setStyle(TableStyle([
        ('FONTNAME', (0, 0), (-1, -1), font),
        ('FONTSIZE', (0, 0), (-1, -1), 9.5),
        ('BACKGROUND', (0, 0), (-1, 0), colors.Color(0.16, 0.39, 0.75)),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('GRID', (0, 0), (-1, -1), 0.4, colors.Color(0.78, 0.82, 0.87)),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1),
         [colors.white, colors.Color(0.97, 0.98, 1)]),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, -1), 5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
    ]))
    story.append(score_table)

    story.append(Spacer(1, 6 * mm))
    story.append(Paragraph(
        f"汇总：共 {summary.get('count', 0)} 条记录，有效成绩 "
        f"{summary.get('valid_count', 0)} 条，平均分 {summary.get('avg', 0)}，"
        f"及格 {summary.get('pass_count', 0)} 门。", style_normal))
    story.append(Paragraph(
        '注：缺考记为“缺考”，不计入平均分与及格门数统计。', style_normal))

    story.append(Spacer(1, 12 * mm))
    story.append(Paragraph(
        '打印时间：' + datetime.datetime.now().strftime('%Y-%m-%d %H:%M'),
        style_normal))
    story.append(Paragraph(f'校验码：{code}　（登录系统后在“成绩单核验”页面输入学号与该码即可验证真伪）',
                           style_normal))

    qr_buf = _qr_buffer(verify_url)
    if qr_buf:
        from reportlab.platypus import Image as RLImage
        qr = RLImage(qr_buf, width=26 * mm, height=26 * mm)
        qr_table = Table([[Paragraph('扫码核验：手机扫右侧二维码即可打开核验页面，'
                                     '学号与校验码已自动填好。', style_normal), qr]],
                         colWidths=[120 * mm, 40 * mm])
        qr_table.setStyle(TableStyle([
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('ALIGN', (1, 0), (1, 0), 'RIGHT'),
            ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ]))
        story.append(qr_table)

    story.append(Paragraph('学生签字：__________________　　教务盖章：__________________',
                           style_normal))

    def watermark(canvas, doc):
        """每页画一条斜向浅灰水印，防止截图后随意传播"""
        canvas.saveState()
        canvas.setFont(font, 38)
        canvas.setFillColor(colors.Color(0.84, 0.87, 0.92))
        canvas.translate(A4[0] / 2, A4[1] / 2)
        canvas.rotate(35)
        canvas.drawCentredString(0, 0, '校园管理系统 · 仅供校内使用')
        canvas.restoreState()

    doc.build(story, onFirstPage=watermark, onLaterPages=watermark)
    return buf.getvalue()
