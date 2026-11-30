# -*- coding: utf-8 -*-
"""main.py —— 统一入口：选一个系统打开"""

import tkinter as tk
from school import ui as school_ui
from library import ui as library_ui
from exam import ui as exam_ui


def main():
    root = tk.Tk()
    root.title('综合实践 · 三个系统')
    root.geometry('440x300')

    box = tk.Frame(root, padx=40, pady=24)
    box.pack()

    tk.Label(box, text='Python + MySQL 综合实践', font=('Microsoft YaHei', 12)).pack(pady=(0, 14))

    tk.Button(box, text='学生信息管理', width=24, height=2,
            command=lambda: school_ui.SchoolWindow(tk.Toplevel(root))).pack(pady=5)
    # lambda 里延迟创建窗口：点一次开一个独立顶层窗口，不影响主菜单
    tk.Button(box, text='图书借阅管理', width=24, height=2,
            command=lambda: library_ui.LibraryWindow(tk.Toplevel(root))).pack(pady=5)
    tk.Button(box, text='考试成绩分析', width=24, height=2,
            command=lambda: exam_ui.ExamWindow(tk.Toplevel(root))).pack(pady=5)

    root.mainloop()


if __name__ == '__main__':
    main()
