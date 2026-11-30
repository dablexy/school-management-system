# -*- coding: utf-8 -*-
"""school/ui.py —— 学生库界面层：只拿控件值调 service，只把结果画到表格"""

# ==================== 区域 1：导入与常量 ====================

import tkinter as tk
from tkinter import ttk, messagebox, simpledialog
# ttk 带主题控件，messagebox 弹提示，simpledialog 弹整数输入
from school import service
from core.errors import AppError

STATUS_TEXT = {1: '在读', 2: '毕业', 3: '退学'}
EXAM_TEXT = {1: '期末', 2: '补考', 3: '重修'}


# ==================== 区域 2：主窗口 ====================

class SchoolWindow:
    """主窗口：工具条 + 列表 + 分页条"""

    def __init__(self, master):
        self.master = master
        master.title('学生信息管理系统')
        master.geometry('980x560')
        self.page = 1
        self.total_pages = 1
        self._build_search()
        self._build_table()
        self._build_pager()
        self.refresh()
        # 部件建完再查一次，首屏才有数据

    # ---------- 2.1 顶部工具条 ----------

    def _build_search(self):
        bar = ttk.Frame(self.master, padding=8)
        bar.pack(fill='x')
        ttk.Label(bar, text='关键字').pack(side='left')

        self.kw_var = tk.StringVar()
        # 与输入框绑定的字符串变量
        entry = ttk.Entry(bar, textvariable=self.kw_var, width=18)
        entry.pack(side='left', padx=(4, 12))
        entry.bind('<Return>', lambda e: self.on_search())
        # 绑定回车键，e 是事件对象，此处不用

        ttk.Label(bar, text='班级').pack(side='left')
        self.class_box = ttk.Combobox(bar, state='readonly', width=20)
        # readonly 只能选不能手输
        self.class_map = {'全部班级': None}
        # 展示文字 → 班级 id；None 表示不限
        for item in service.list_classes():
            label = f"{item['grade']}-{item['major']}({item['name']})"
            self.class_map[label] = item['id']
        self.class_box['values'] = list(self.class_map.keys())
        self.class_box.current(0)
        self.class_box.pack(side='left', padx=(4, 12))

        ttk.Button(bar, text='查询', command=self.on_search).pack(side='left')
        # command 只写函数名，不加括号
        ttk.Button(bar, text='新增学生', command=self.on_add).pack(side='left', padx=4)
        ttk.Button(bar, text='改状态', command=self.on_change_status).pack(side='left', padx=4)
        ttk.Button(bar, text='删除', command=self.on_delete).pack(side='left', padx=4)

    # ---------- 2.2 列表 ----------

    def _build_table(self):
        wrap = ttk.Frame(self.master, padding=(8, 0))
        wrap.pack(fill='both', expand=True)
        # fill='both' + expand：窗口变大表格跟着变大
        cols = ('no', 'name', 'gender', 'class', 'full', 'status')
        self.tree = ttk.Treeview(wrap, columns=cols, show='headings', height=18)
        # show='headings' 隐藏左侧树形列
        headers = {'no': ('学号', 150), 'name': ('姓名', 90),
                   'gender': ('性别', 60), 'class': ('班级', 120),
                   'full': ('年级-专业', 190), 'status': ('状态', 70)}
        for col in cols:
            self.tree.heading(col, text=headers[col][0])
            # 设表头文字
            self.tree.column(col, width=headers[col][1], anchor='center')
            # 设列宽与居中
        scroll = ttk.Scrollbar(wrap, orient='vertical', command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        # 双向绑定，滚动条和表格不会脱节
        self.tree.pack(side='left', fill='both', expand=True)
        scroll.pack(side='right', fill='y')
        self.tree.bind('<Double-1>', self.on_detail)
        # 左键双击打开详情

    # ---------- 2.3 分页条 ----------

    def _build_pager(self):
        bar = ttk.Frame(self.master, padding=8)
        bar.pack(fill='x')
        ttk.Button(bar, text='上一页', command=self.on_prev).pack(side='left')
        ttk.Button(bar, text='下一页', command=self.on_next).pack(side='left', padx=4)
        self.page_lbl = ttk.Label(bar, text='')
        self.page_lbl.pack(side='left', padx=8)

    # ---------- 2.4 刷新与翻页 ----------

    def refresh(self):
        keyword = self.kw_var.get().strip()
        class_id = self.class_map.get(self.class_box.get())
        # 下拉框文字反查 id
        try:
            data = service.search_students(keyword, class_id, self.page)
        except AppError as e:
            messagebox.showerror('查询失败', str(e))
            return
        self.page = data['page']
        # 同步 service 纠正后的页码
        self.total_pages = data['total_pages'] or 1
        for item in self.tree.get_children():
            # 取当前所有行的内部 id
            self.tree.delete(item)
            # 逐行清空，避免旧数据留在表里
        for row in data['rows']:
            self.tree.insert('', 'end', values=(
                # 第一参数空串表示插在根层，'end' 追加末尾
                row['student_no'], row['name'], row['gender'] or '',
                # or '' 把 NULL 显示成空
                row['class_name'], row['class_full'],
                STATUS_TEXT.get(row['status'], row['status'])))
                # dict.get(键, 默认) 查不到中文就显示原值
        self.page_lbl.config(
            text=f'共 {data["total"]} 条    第 {self.page}/{self.total_pages} 页')

    def on_search(self):
        self.page = 1
        # 换条件必须回第一页
        self.refresh()

    def on_prev(self):
        if self.page > 1:
            self.page -= 1
            self.refresh()

    def on_next(self):
        if self.page < self.total_pages:
            self.page += 1
            self.refresh()

    # ---------- 2.5 详情 ----------

    def on_detail(self, event=None):
        selected = self.tree.selection()
        # 取选中行 id 元组
        if not selected:
            return
        student_no = self.tree.item(selected[0], 'values')[0]
        # item(行id, 'values') 取该行值元组，[0] 是学号
        try:
            detail = service.get_student_detail(student_no)
        except AppError as e:
            messagebox.showwarning('提示', str(e))
            return
        self._show_detail(detail)

    def _show_detail(self, detail):
        win = tk.Toplevel(self.master)
        # 独立子窗口
        win.title(f'学生详情 - {detail["info"]["student_no"]}')
        win.geometry('820x480')
        info = detail['info']
        summary = detail['summary']
        head = (f'{info["name"]}   学号 {info["student_no"]}   '
                f'班级 {info["grade"]}-{info["major"]}   '
                f'状态 {STATUS_TEXT.get(info["status"], info["status"])}')
        # 相邻字符串字面量会自动拼接
        ttk.Label(win, text=head, font=('Microsoft YaHei', 11)).pack(
            anchor='w', padx=12, pady=8)
            # font=(字体, 字号) 用元组指定

        cols = ('term', 'cno', 'cname', 'credit', 'teacher', 'type', 'score', 'date')
        tree = ttk.Treeview(win, columns=cols, show='headings', height=12)
        heads = {'term': ('学期', 110), 'cno': ('课程编号', 90),
                 'cname': ('课程名称', 150), 'credit': ('学分', 60),
                 'teacher': ('教师', 80), 'type': ('类型', 60),
                 'score': ('成绩', 60), 'date': ('考试日期', 100)}
        for col in cols:
            tree.heading(col, text=heads[col][0])
            tree.column(col, width=heads[col][1], anchor='center')
        tree.pack(fill='both', expand=True, padx=12)
        for row in detail['scores']:
            tree.insert('', 'end', values=(
                row['term'], row['course_no'], row['course_name'],
                row['credit'], row['teacher_name'] or '',
                EXAM_TEXT.get(row['exam_type'], row['exam_type']),
                '' if row['score'] is None else row['score'],
                # 成绩 NULL（缺考）显示空
                row['exam_date'] or ''))
        foot = (f'共 {summary["count"]} 条（有效 {summary["valid_count"]} 条）   '
                f'总分 {summary["total"]}   均分 {summary["avg"]}   '
                f'及格 {summary["pass_count"]} 门')
        ttk.Label(win, text=foot, foreground='#2c6fbb').pack(
            anchor='w', padx=12, pady=8)
            # foreground 是文字颜色

    # ---------- 2.6 增 / 改状态 / 删 ----------

    def on_add(self):
        dlg = tk.Toplevel(self.master)
        dlg.title('新增学生')
        dlg.transient(self.master)
        # 声明从属主窗口
        dlg.grab_set()
        # 模态：关掉前主窗口收不到点击

        var_no = tk.StringVar()
        var_name = tk.StringVar()
        var_birth = tk.StringVar()
        var_enroll = tk.StringVar()
        # 四个输入框各一个变量
        rows = [('学号（13 位）', var_no), ('姓名', var_name),
                ('出生日期（可空，YYYY-MM-DD）', var_birth),
                ('入学日期（YYYY-MM-DD）', var_enroll)]
        for i, (text, var) in enumerate(rows):
            # enumerate 同时给下标和元素
            ttk.Label(dlg, text=text).grid(row=i, column=0, sticky='w', padx=8, pady=4)
            # grid 按行列排，sticky='w' 贴左
            ttk.Entry(dlg, textvariable=var, width=26).grid(row=i, column=1, padx=8, pady=4)

        ttk.Label(dlg, text='性别').grid(row=4, column=0, sticky='w', padx=8, pady=4)
        gender_box = ttk.Combobox(dlg, values=['男', '女'], state='readonly', width=24)
        gender_box.current(0)
        gender_box.grid(row=4, column=1, padx=8, pady=4)

        ttk.Label(dlg, text='班级').grid(row=5, column=0, sticky='w', padx=8, pady=4)
        class_keys = [k for k in self.class_map if self.class_map[k] is not None]
        # 筛掉“全部班级”，新增必须选具体班级
        class_box = ttk.Combobox(dlg, values=class_keys, state='readonly', width=24)
        if class_keys:
            class_box.current(0)
        class_box.grid(row=5, column=1, padx=8, pady=4)

        def do_save():
            # 内部函数，能直接用到上面的变量和控件
            try:
                service.add_student(
                    var_no.get(), var_name.get(), gender_box.get(),
                    var_birth.get().strip() or None,
                    # 出生日期留空传 None
                    self.class_map[class_box.get()],
                    var_enroll.get())
            except AppError as e:
                messagebox.showerror('新增失败', str(e), parent=dlg)
                # parent 让弹框压在这个对话框上
                return
            messagebox.showinfo('成功', '新增成功', parent=dlg)
            dlg.destroy()
            # 销毁对话框
            self.refresh()

        ttk.Button(dlg, text='保存', command=do_save).grid(
            row=6, column=0, columnspan=2, pady=12)
            # columnspan=2 横跨两列

    def on_change_status(self):
        selected = self.tree.selection()
        if not selected:
            messagebox.showinfo('提示', '请先选中一行')
            return
        student_no = self.tree.item(selected[0], 'values')[0]
        status = simpledialog.askinteger(
            '修改状态', '输入新状态：1 在读 / 2 毕业 / 3 退学',
            parent=self.master, minvalue=1, maxvalue=3)
        # askinteger 只收整数，取消返回 None
        if status is None:
            return
        try:
            service.update_status(student_no, status)
        except AppError as e:
            messagebox.showerror('修改失败', str(e))
            return
        self.refresh()

    def on_delete(self):
        selected = self.tree.selection()
        if not selected:
            messagebox.showinfo('提示', '请先选中一行')
            return
        student_no = self.tree.item(selected[0], 'values')[0]
        if not messagebox.askyesno('确认', f'确定删除学号 {student_no} 的学生吗？'):
            # askyesno 返回 True/False
            return
        try:
            service.remove_student(student_no)
        except AppError as e:
            messagebox.showerror('删除失败', str(e))
            return
        self.page = 1
        self.refresh()


# ==================== 区域 3：入口 ====================

def run():
    """启动界面"""
    root = tk.Tk()
    # 根窗口，一个程序只能有一个
    SchoolWindow(root)
    root.mainloop()
    # 进入事件循环，关窗才返回

if __name__ == '__main__':
    run()
