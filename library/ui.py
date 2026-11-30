# -*- coding: utf-8 -*-
"""library/ui.py —— 图书借阅界面：三个标签页 + 借书/还书"""

# ==================== 区域 1：导入与常量 ====================

import tkinter as tk
from tkinter import ttk, messagebox
from library import service
from core.errors import AppError

STATUS_LABEL = {1: '在借', 2: '已还', 3: '逾期未还', 4: '丢失'}
TYPE_LABEL = {1: '学生', 2: '教师'}


# ==================== 区域 2：主窗口 ====================

class LibraryWindow:
    """图书借阅主窗口"""

    def __init__(self, master):
        self.master = master
        master.title('图书借阅管理系统')
        master.geometry('1080x640')

        self.book_page = 1
        self.book_total_pages = 1
        self.loan_page = 1
        self.loan_total_pages = 1

        self.book_kw = tk.StringVar()
        self.loan_reader_no = tk.StringVar()

        self.notebook = ttk.Notebook(master)
        # Notebook 就是标签页容器
        self.notebook.pack(fill='both', expand=True, padx=8, pady=8)

        self.tab_book = ttk.Frame(self.notebook)
        self.tab_loan = ttk.Frame(self.notebook)
        self.tab_overdue = ttk.Frame(self.notebook)
        self.notebook.add(self.tab_book, text='图书')
        self.notebook.add(self.tab_loan, text='借阅记录')
        self.notebook.add(self.tab_overdue, text='逾期清单')
        # add(容器, text=标签文字)：把三页挂上去

        self._build_book_tab()
        self._build_loan_tab()
        self._build_overdue_tab()
        self.refresh_books()
        self.refresh_loans()
        self.refresh_overdue()

    # ---------- 2.1 图书页 ----------

    def _build_book_tab(self):
        bar = ttk.Frame(self.tab_book, padding=8)
        bar.pack(fill='x')

        ttk.Label(bar, text='关键字').pack(side='left')
        ttk.Entry(bar, textvariable=self.book_kw, width=20).pack(side='left', padx=(4, 10))

        ttk.Label(bar, text='分类').pack(side='left')
        self.cat_box = ttk.Combobox(bar, state='readonly', width=14)
        self.cat_map = {'全部分类': None}
        for item in service.list_categories():
            self.cat_map[item['name']] = item['id']
        self.cat_box['values'] = list(self.cat_map.keys())
        self.cat_box.current(0)
        self.cat_box.pack(side='left', padx=(4, 10))

        self.only_avail = tk.IntVar(value=0)
        # IntVar 存 0/1，配合勾选框
        ttk.Checkbutton(bar, text='仅看有库存', variable=self.only_avail).pack(side='left', padx=6)
        # variable 绑定后，勾选状态就写进这个变量的值

        ttk.Button(bar, text='查询', command=self.on_search_books).pack(side='left', padx=6)
        ttk.Button(bar, text='借这本书', command=self.on_borrow).pack(side='left', padx=6)

        cols = ('id', 'isbn', 'title', 'author', 'category', 'total', 'available', 'price')
        self.tree_book = ttk.Treeview(self.tab_book, columns=cols, show='headings', height=15)
        heads = {'id': ('编号', 60), 'isbn': ('ISBN', 140), 'title': ('书名', 220),
                 'author': ('作者', 110), 'category': ('分类', 90),
                 'total': ('馆藏', 60), 'available': ('可借', 60), 'price': ('价格', 70)}
        for col in cols:
            self.tree_book.heading(col, text=heads[col][0])
            self.tree_book.column(col, width=heads[col][1], anchor='center')
        self.tree_book.pack(fill='both', expand=True, padx=8)

        pager = ttk.Frame(self.tab_book, padding=8)
        pager.pack(fill='x')
        ttk.Button(pager, text='上一页', command=self.prev_books).pack(side='left')
        ttk.Button(pager, text='下一页', command=self.next_books).pack(side='left', padx=4)
        self.book_lbl = ttk.Label(pager, text='')
        self.book_lbl.pack(side='left', padx=8)

    def refresh_books(self):
        category_id = self.cat_map.get(self.cat_box.get())
        only_avail = bool(self.only_avail.get())
        # IntVar 的 get() 返回 0/1，bool() 转成真假
        try:
            data = service.search_books(self.book_kw.get(), category_id,
                                        only_avail, self.book_page)
        except AppError as e:
            messagebox.showerror('查询失败', str(e))
            return
        self.book_page = data['page']
        self.book_total_pages = data['total_pages'] or 1
        for item in self.tree_book.get_children():
            self.tree_book.delete(item)
        for row in data['rows']:
            self.tree_book.insert('', 'end', values=(
                row['id'], row['isbn'], row['title'], row['author'] or '',
                row['category_name'], row['stock_total'],
                row['stock_available'], row['price']))
        self.book_lbl.config(
            text=f'共 {data["total"]} 种    第 {self.book_page}/{self.book_total_pages} 页')

    def on_search_books(self):
        self.book_page = 1
        self.refresh_books()

    def prev_books(self):
        if self.book_page > 1:
            self.book_page -= 1
            self.refresh_books()

    def next_books(self):
        if self.book_page < self.book_total_pages:
            self.book_page += 1
            self.refresh_books()

    # ---------- 2.2 借书对话框 ----------

    def on_borrow(self):
        selected = self.tree_book.selection()
        if not selected:
            messagebox.showinfo('提示', '请先在图书列表里选中一行')
            return
        values = self.tree_book.item(selected[0], 'values')
        # values 取到的是字符串元组，[0] 是编号
        book_id = int(values[0])
        book_title = values[2]
        if int(values[6]) <= 0:
            # values[6] 是可借数量
            messagebox.showwarning('提示', f'《{book_title}》当前没有可借库存')
            return

        dlg = tk.Toplevel(self.master)
        dlg.title(f'借书 - {book_title}')
        dlg.transient(self.master)
        dlg.grab_set()

        ttk.Label(dlg, text=f'图书：《{book_title}》').grid(
            row=0, column=0, columnspan=2, sticky='w', padx=10, pady=(10, 4))

        ttk.Label(dlg, text='读者').grid(row=1, column=0, sticky='w', padx=10, pady=4)
        reader_map = {}
        # 下拉显示文字 → 读者 id 与上限
        for r in service.search_readers():
            key = f"{r['reader_no']} {r['name']}（{TYPE_LABEL.get(r['reader_type'], r['reader_type'])}，上限 {r['max_borrow']} 本）"
            reader_map[key] = (r['id'], r['max_borrow'])
        reader_box = ttk.Combobox(dlg, values=list(reader_map.keys()),
                                  state='readonly', width=44)
        if reader_map:
            reader_box.current(0)
        reader_box.grid(row=1, column=1, padx=10, pady=4)

        ttk.Label(dlg, text='经办管理员').grid(row=2, column=0, sticky='w', padx=10, pady=4)
        admin_map = {'（自助借书，无经办人）': None}
        for a in service.list_admins():
            admin_map[f"{a['admin_no']} {a['name']}"] = a['id']
        admin_box = ttk.Combobox(dlg, values=list(admin_map.keys()),
                                 state='readonly', width=44)
        admin_box.current(0)
        admin_box.grid(row=2, column=1, padx=10, pady=4)

        def do_borrow():
            if not reader_box.get():
                messagebox.showwarning('提示', '请选择读者', parent=dlg)
                return
            reader_id, _ = reader_map[reader_box.get()]
            # 元组解包，上限这里用不到，用 _ 占位
            admin_id = admin_map[admin_box.get()]
            try:
                new_id = service.borrow(book_id, reader_id, admin_id)
            except AppError as e:
                messagebox.showerror('借书失败', str(e), parent=dlg)
                return
            messagebox.showinfo('成功', f'借书成功，借阅编号 {new_id}', parent=dlg)
            dlg.destroy()
            self.refresh_books()
            self.refresh_loans()
            self.refresh_overdue()

        ttk.Button(dlg, text='确认借出', command=do_borrow).grid(
            row=3, column=0, columnspan=2, pady=12)

    # ---------- 2.3 借阅记录页 ----------

    def _build_loan_tab(self):
        bar = ttk.Frame(self.tab_loan, padding=8)
        bar.pack(fill='x')

        ttk.Label(bar, text='读者号').pack(side='left')
        ttk.Entry(bar, textvariable=self.loan_reader_no, width=14).pack(side='left', padx=(4, 10))

        ttk.Label(bar, text='状态').pack(side='left')
        self.status_box = ttk.Combobox(
            bar, state='readonly', width=12,
            values=['全部状态', '在借', '已还', '逾期未还', '丢失'])
        self.status_box.current(0)
        self.status_box.pack(side='left', padx=(4, 10))

        ttk.Button(bar, text='查询', command=self.on_search_loans).pack(side='left', padx=4)
        ttk.Button(bar, text='还书', command=self.on_return).pack(side='left', padx=4)

        cols = ('id', 'title', 'reader', 'borrow_date', 'due_date',
                'return_date', 'status', 'fine')
        self.tree_loan = ttk.Treeview(self.tab_loan, columns=cols, show='headings', height=15)
        heads = {'id': ('借阅号', 70), 'title': ('书名', 200), 'reader': ('读者', 150),
                 'borrow_date': ('借出', 100), 'due_date': ('应还', 100),
                 'return_date': ('归还', 100), 'status': ('状态', 90), 'fine': ('罚金', 70)}
        for col in cols:
            self.tree_loan.heading(col, text=heads[col][0])
            self.tree_loan.column(col, width=heads[col][1], anchor='center')
        self.tree_loan.pack(fill='both', expand=True, padx=8)

        pager = ttk.Frame(self.tab_loan, padding=8)
        pager.pack(fill='x')
        ttk.Button(pager, text='上一页', command=self.prev_loans).pack(side='left')
        ttk.Button(pager, text='下一页', command=self.next_loans).pack(side='left', padx=4)
        self.loan_lbl = ttk.Label(pager, text='')
        self.loan_lbl.pack(side='left', padx=8)

    def _current_status(self):
        text = self.status_box.get()
        if text == '全部状态':
            return None
        for code, label in STATUS_LABEL.items():
            if label == text:
                return code
        return None

    def refresh_loans(self):
        status = self._current_status()
        reader_no = self.loan_reader_no.get().strip() or None
        try:
            data = service.search_borrows(reader_no, status, self.loan_page)
        except AppError as e:
            messagebox.showerror('查询失败', str(e))
            return
        self.loan_page = data['page']
        self.loan_total_pages = data['total_pages'] or 1
        for item in self.tree_loan.get_children():
            self.tree_loan.delete(item)
        for row in data['rows']:
            self.tree_loan.insert('', 'end', values=(
                row['id'], row['title'], f"{row['reader_no']} {row['reader_name']}",
                row['borrow_date'], row['due_date'],
                row['return_date'] or '', STATUS_LABEL.get(row['status'], row['status']),
                row['fine']))
        self.loan_lbl.config(
            text=f'共 {data["total"]} 条    第 {self.loan_page}/{self.loan_total_pages} 页')

    def on_search_loans(self):
        self.loan_page = 1
        self.refresh_loans()

    def prev_loans(self):
        if self.loan_page > 1:
            self.loan_page -= 1
            self.refresh_loans()

    def next_loans(self):
        if self.loan_page < self.loan_total_pages:
            self.loan_page += 1
            self.refresh_loans()

    def on_return(self):
        selected = self.tree_loan.selection()
        if not selected:
            messagebox.showinfo('提示', '请先在借阅记录里选中一行')
            return
        values = self.tree_loan.item(selected[0], 'values')
        borrow_id = int(values[0])
        if not messagebox.askyesno('确认', f'确认归还借阅号 {borrow_id} 的图书吗？'):
            return
        try:
            service.return_book(borrow_id)
        except AppError as e:
            messagebox.showerror('还书失败', str(e))
            return
        messagebox.showinfo('成功', f'借阅号 {borrow_id} 已归还')
        self.refresh_loans()
        self.refresh_books()
        self.refresh_overdue()

    # ---------- 2.4 逾期清单页 ----------

    def _build_overdue_tab(self):
        bar = ttk.Frame(self.tab_overdue, padding=8)
        bar.pack(fill='x')
        ttk.Button(bar, text='刷新', command=self.refresh_overdue).pack(side='left')
        ttk.Label(bar, text='逾期天数与罚金由视图 v_overdue 实时计算').pack(
            side='left', padx=10)

        cols = ('borrow_id', 'title', 'reader', 'due_date', 'days', 'fine')
        self.tree_od = ttk.Treeview(self.tab_overdue, columns=cols, show='headings', height=15)
        heads = {'borrow_id': ('借阅号', 80), 'title': ('书名', 220),
                 'reader': ('读者', 170), 'due_date': ('应还日期', 110),
                 'days': ('逾期天数', 90), 'fine': ('预估罚金', 90)}
        for col in cols:
            self.tree_od.heading(col, text=heads[col][0])
            self.tree_od.column(col, width=heads[col][1], anchor='center')
        self.tree_od.pack(fill='both', expand=True, padx=8, pady=(0, 8))

    def refresh_overdue(self):
        for item in self.tree_od.get_children():
            self.tree_od.delete(item)
        try:
            rows = service.overdue_list()
        except AppError as e:
            messagebox.showerror('查询失败', str(e))
            return
        for row in rows:
            self.tree_od.insert('', 'end', values=(
                row['borrow_id'], row['title'],
                f"{row['reader_no']} {row['reader_name']}",
                row['due_date'], row['overdue_days'], row['fine_est']))


# ==================== 区域 3：入口 ====================

def run():
    root = tk.Tk()
    LibraryWindow(root)
    root.mainloop()

if __name__ == '__main__':
    run()
