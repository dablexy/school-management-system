# -*- coding: utf-8 -*-
"""exam/ui.py —— 成绩分析界面：导入、汇总、分段、导出"""

import tkinter as tk
from tkinter import ttk, messagebox, filedialog
# filedialog 用来弹“选择文件”/“保存文件”对话框
from exam import loader, analysis, report
from core.errors import AppError


class ExamWindow:

    def __init__(self, master):
        self.master = master
        master.title('考试成绩分析系统')
        master.geometry('1060x620')

        self.term_var = tk.StringVar(value='2025-2026-1')
        # 默认填一个常见学期，省得每次手打

        self._build_toolbar()

        self.notebook = ttk.Notebook(master)
        self.notebook.pack(fill='both', expand=True, padx=8, pady=8)
        self.tab_detail = ttk.Frame(self.notebook)
        self.tab_sum = ttk.Frame(self.notebook)
        self.tab_dist = ttk.Frame(self.notebook)
        self.notebook.add(self.tab_detail, text='成绩明细')
        self.notebook.add(self.tab_sum, text='课程汇总')
        self.notebook.add(self.tab_dist, text='分数分布')

        self._build_detail_tab()
        self._build_sum_tab()
        self._build_dist_tab()
        self.refresh_all()

    # ---------- 工具栏 ----------

    def _build_toolbar(self):
        bar = ttk.Frame(self.master, padding=8)
        bar.pack(fill='x')

        ttk.Label(bar, text='学期').pack(side='left')
        ttk.Entry(bar, textvariable=self.term_var, width=14).pack(side='left', padx=(4, 10))

        ttk.Button(bar, text='导入成绩文件', command=self.on_import).pack(side='left', padx=4)
        ttk.Button(bar, text='重算汇总', command=self.on_rebuild).pack(side='left', padx=4)
        ttk.Button(bar, text='导出 Excel', command=self.on_export).pack(side='left', padx=4)
        ttk.Button(bar, text='刷新', command=self.refresh_all).pack(side='left', padx=4)

        self.ov_lbl = ttk.Label(bar, text='', foreground='#2c6fbb')
        self.ov_lbl.pack(side='left', padx=12)

    # ---------- 明细页 ----------

    def _build_detail_tab(self):
        cols = ('student_no', 'name', 'class_name', 'course_no',
                'course_name', 'credit', 'score', 'term')
        self.tree_detail = ttk.Treeview(self.tab_detail, columns=cols,
                                        show='headings', height=20)
        heads = {'student_no': ('学号', 130), 'name': ('姓名', 90),
                 'class_name': ('班级', 120), 'course_no': ('课程号', 90),
                 'course_name': ('课程名称', 160), 'credit': ('学分', 60),
                 'score': ('分数', 70), 'term': ('学期', 110)}
        for c in cols:
            self.tree_detail.heading(c, text=heads[c][0])
            self.tree_detail.column(c, width=heads[c][1], anchor='center')
        self.tree_detail.pack(fill='both', expand=True)

    # ---------- 汇总页 ----------

    def _build_sum_tab(self):
        cols = ('term', 'course_no', 'course_name', 'cnt',
                'avg_score', 'pass_rate', 'max_score', 'min_score')
        self.tree_sum = ttk.Treeview(self.tab_sum, columns=cols,
                                     show='headings', height=20)
        heads = {'term': ('学期', 110), 'course_no': ('课程号', 90),
                 'course_name': ('课程名称', 170), 'cnt': ('人数', 70),
                 'avg_score': ('均分', 80), 'pass_rate': ('及格率%', 90),
                 'max_score': ('最高', 70), 'min_score': ('最低', 70)}
        for c in cols:
            self.tree_sum.heading(c, text=heads[c][0])
            self.tree_sum.column(c, width=heads[c][1], anchor='center')
        self.tree_sum.pack(fill='both', expand=True)

    # ---------- 分布页 ----------

    def _build_dist_tab(self):
        cols = ('segment', 'count')
        self.tree_dist = ttk.Treeview(self.tab_dist, columns=cols,
                                      show='headings', height=10)
        self.tree_dist.heading('segment', text='分数段')
        self.tree_dist.heading('count', text='人数')
        self.tree_dist.column('segment', width=140, anchor='center')
        self.tree_dist.column('count', width=100, anchor='center')
        self.tree_dist.pack(fill='both', expand=True)

    # ---------- 刷新 ----------

    def _current_term(self):
        return self.term_var.get().strip() or None

    def refresh_all(self):
        term = self._current_term()
        try:
            rows = report.detail_table(term)
            sum_rows = report.summary_table(term)
        except AppError as e:
            self.ov_lbl.config(text=f'读取失败：{e}')
            return

        for item in self.tree_detail.get_children():
            self.tree_detail.delete(item)
        for row in rows:
            self.tree_detail.insert('', 'end', values=(
                row['student_no'], row['name'], row['class_name'] or '',
                row['course_no'], row['course_name'], row['credit'],
                row['score'], row['term']))

        for item in self.tree_sum.get_children():
            self.tree_sum.delete(item)
        for row in sum_rows:
            self.tree_sum.insert('', 'end', values=(
                row['term'], row['course_no'], row['course_name'], row['cnt'],
                row['avg_score'], row['pass_rate'],
                row['max_score'], row['min_score']))

        for item in self.tree_dist.get_children():
            self.tree_dist.delete(item)
        if rows:
            df = analysis.load_detail(term)
            dist = analysis.distribution(df)
            for _, r in dist.iterrows():
                self.tree_dist.insert('', 'end', values=(r['segment'], int(r['count'])))
            ov = analysis.overview(df)
            self.ov_lbl.config(
                text=f'记录 {ov["records"]}   学生 {ov["students"]}   均分 {ov["avg"]}   及格率 {ov["pass_rate"]}%')
        else:
            self.ov_lbl.config(text='当前学期没有数据')

    # ---------- 三个动作 ----------

    def on_import(self):
        path = filedialog.askopenfilename(
            title='选择成绩文件',
            filetypes=[('表格文件', '*.csv *.xlsx *.xls'), ('所有文件', '*.*')])
            # askopenfilename 弹选择框，返回路径；点取消返回空字符串
        if not path:
            return
        try:
            stats = loader.load(path, self._current_term())
            analysis.rebuild_summary()
            # 导入后立刻重算汇总，避免汇总与明细不一致
        except AppError as e:
            messagebox.showerror('导入失败', str(e))
            return

        messagebox.showinfo(
            '导入完成',
            f'读入 {stats["total"]} 行，有效 {stats["kept"]} 条，'
            f'丢弃 {stats["dropped"]} 条（其中重复 {stats["duplicates"]} 条）')
        self.refresh_all()

    def on_rebuild(self):
        try:
            n = analysis.rebuild_summary()
        except AppError as e:
            messagebox.showerror('重算失败', str(e))
            return
        messagebox.showinfo('完成', f'汇总表已重算，共 {n} 行')
        self.refresh_all()

    def on_export(self):
        path = filedialog.asksaveasfilename(
            title='导出成绩报表',
            defaultextension='.xlsx',
            # 用户没写后缀时自动补 .xlsx
            filetypes=[('Excel 文件', '*.xlsx')])
        if not path:
            return
        try:
            report.export_excel(path, self._current_term())
        except AppError as e:
            messagebox.showerror('导出失败', str(e))
            return
        messagebox.showinfo('完成', f'已导出到 {path}')


def run():
    root = tk.Tk()
    ExamWindow(root)
    root.mainloop()

if __name__ == '__main__':
    run()
