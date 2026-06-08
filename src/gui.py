# -*- coding: utf-8 -*-
"""
授课计划生成工具 - GUI界面。
步骤1：选择校历PDF和课表Word文档
步骤2：选择要生成的课程
"""

import os
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from pathlib import Path


def select_files(initial_dir: str = None):
    """步骤1：弹出文件选择界面。返回 (校历PDF路径, 课表docx路径)"""

    if initial_dir is None:
        initial_dir = os.getcwd()

    root = tk.Tk()
    root.title("授课计划自动生成工具")
    sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
    w, h = 650, 280
    root.geometry(f"{w}x{h}+{(sw-w)//2}+{(sh-h)//2}")
    root.resizable(True, True)
    root.minsize(500, 250)

    result = {"calendar": "", "docx": "", "confirmed": False}

    main = ttk.Frame(root, padding=15)
    main.pack(fill=tk.BOTH, expand=True)

    # ---- 标题 ----
    ttk.Label(main, text="步骤一：选择校历和课表文件",
              font=("微软雅黑", 14, "bold")).pack(anchor=tk.CENTER, pady=(0, 15))

    # ---- 校历PDF ----
    row1 = ttk.Frame(main)
    row1.pack(fill=tk.X, pady=3)
    ttk.Label(row1, text="校历PDF：", width=10, font=("微软雅黑", 10)).pack(side=tk.LEFT)
    cal_var = tk.StringVar()
    ttk.Entry(row1, textvariable=cal_var, font=("微软雅黑", 10)).pack(
        side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 5))
    ttk.Button(row1, text="浏览", width=6, command=lambda: _browse_file(
        "选择校历PDF", initial_dir, [("PDF文件", "*.pdf")], cal_var, result, "calendar"
    )).pack(side=tk.RIGHT)

    # ---- 课表文档 ----
    row2 = ttk.Frame(main)
    row2.pack(fill=tk.X, pady=3)
    ttk.Label(row2, text="课表文档：", width=10, font=("微软雅黑", 10)).pack(side=tk.LEFT)
    docx_var = tk.StringVar()
    ttk.Entry(row2, textvariable=docx_var, font=("微软雅黑", 10)).pack(
        side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 5))
    ttk.Button(row2, text="浏览", width=6, command=lambda: _browse_file(
        "选择课表Word文档", initial_dir,
        [("Word文档", "*.docx *.doc")], docx_var, result, "docx"
    )).pack(side=tk.RIGHT)

    # ---- 快速选择 ----
    pdf_files = sorted(Path(initial_dir).glob("*.pdf"))
    docx_files = sorted(Path(initial_dir).glob("*.docx")) + sorted(Path(initial_dir).glob("*.doc"))

    if pdf_files or docx_files:
        quick = ttk.Labelframe(main, text="快速选择（当前目录）", padding=8)
        quick.pack(fill=tk.X, pady=8)
        qrow = ttk.Frame(quick)
        qrow.pack(fill=tk.X)

        ttk.Label(qrow, text="PDF:", font=("微软雅黑", 9)).pack(side=tk.LEFT, padx=(0, 3))
        pdf_cb = ttk.Combobox(qrow, values=[str(f) for f in pdf_files],
                              width=28, state="readonly", font=("微软雅黑", 9))
        pdf_cb.pack(side=tk.LEFT, padx=(0, 20))
        if pdf_files:
            pdf_cb.set(str(pdf_files[0]))
            cal_var.set(str(pdf_files[0]))
            result["calendar"] = str(pdf_files[0])
        pdf_cb.bind("<<ComboboxSelected>>",
                    lambda e: _on_combo(pdf_cb, cal_var, result, "calendar"))

        ttk.Label(qrow, text="课表:", font=("微软雅黑", 9)).pack(side=tk.LEFT, padx=(0, 3))
        docx_cb = ttk.Combobox(qrow, values=[str(f) for f in docx_files],
                              width=28, state="readonly", font=("微软雅黑", 9))
        docx_cb.pack(side=tk.LEFT)
        if docx_files:
            docx_cb.set(str(docx_files[0]))
            docx_var.set(str(docx_files[0]))
            result["docx"] = str(docx_files[0])
        docx_cb.bind("<<ComboboxSelected>>",
                    lambda e: _on_combo(docx_cb, docx_var, result, "docx"))

    # ---- 按钮 ----
    btn_frame = ttk.Frame(main)
    btn_frame.pack(pady=10)

    def on_next():
        cal = cal_var.get().strip()
        docx = docx_var.get().strip()
        if not cal or not os.path.exists(cal):
            messagebox.showwarning("提示", "请先选择有效的校历PDF文件！")
            return
        if not docx or not os.path.exists(docx):
            messagebox.showwarning("提示", "请先选择有效的课表Word文档！")
            return
        result["calendar"] = cal
        result["docx"] = docx
        result["confirmed"] = True
        root.destroy()

    tk.Button(btn_frame, text="▶  下一步：选择课程", command=on_next,
              font=("微软雅黑", 12, "bold"), bg="#2980b9", fg="white",
              width=18, height=2, cursor="hand2", relief=tk.RAISED, bd=2
              ).pack(side=tk.LEFT, padx=8)
    tk.Button(btn_frame, text="取消", command=root.destroy,
              font=("微软雅黑", 11), width=8, height=2).pack(side=tk.LEFT, padx=8)

    root.bind("<Return>", lambda e: on_next())
    root.bind("<Escape>", lambda e: root.destroy())
    root.lift()
    root.focus_force()
    root.mainloop()

    if result["confirmed"]:
        return result["calendar"], result["docx"]
    return None, None


def select_courses(course_names, class_info=None):
    """
    步骤2：弹出课程选择界面。

    Args:
        course_names: 课程名列表（从课表中提取的唯一课程名）
        class_info: {课程名: [班级列表]} 可选的班级详情

    Returns:
        选中的课程名列表，如果取消则返回空列表
    """
    root = tk.Tk()
    root.title("选择课程 - 授课计划生成")
    sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
    h = 320 + len(course_names) * 80
    w = 860
    root.geometry(f"{w}x{h}+{(sw-w)//2}+{(sh-h)//2}")
    root.resizable(True, True)
    root.minsize(600, 300)

    result = {"selected": [], "confirmed": False}

    main = ttk.Frame(root, padding=15)
    main.pack(fill=tk.BOTH, expand=True)

    ttk.Label(main, text="步骤二：选择要生成的课程",
              font=("微软雅黑", 14, "bold")).pack(anchor=tk.CENTER, pady=(0, 5))

    info_text = f"从课表中识别到 {len(course_names)} 门课程" if course_names else "未识别到课程，请手动添加"
    ttk.Label(main, text=info_text + "，勾选或手动输入：",
              font=("微软雅黑", 9)).pack(anchor=tk.W, pady=(0, 5))

    # 手动添加课程
    add_frame = ttk.Frame(main)
    add_frame.pack(fill=tk.X, pady=3)
    ttk.Label(add_frame, text="添加课程：", font=("微软雅黑", 9)).pack(side=tk.LEFT)
    add_var = tk.StringVar()
    ttk.Entry(add_frame, textvariable=add_var, font=("微软雅黑", 10), width=25).pack(
        side=tk.LEFT, padx=5)

    def add_course():
        name = add_var.get().strip()
        if name and name not in vars_dict:
            var = tk.BooleanVar(value=True)
            vars_dict[name] = var
            item_frame = ttk.Frame(list_frame)
            item_frame.pack(fill=tk.X, pady=4)
            # 第一行：课程名
            row1 = ttk.Frame(item_frame)
            row1.pack(fill=tk.X)
            ttk.Checkbutton(row1, variable=var).pack(side=tk.LEFT)
            ttk.Label(row1, text=name, font=("微软雅黑", 10)).pack(side=tk.LEFT, padx=5)
            # 第二行：课时量
            row2 = ttk.Frame(item_frame)
            row2.pack(fill=tk.X)
            ttk.Label(row2, text="  ").pack(side=tk.LEFT)
            ttk.Label(row2, text="总课时：", font=("微软雅黑", 9)).pack(side=tk.LEFT, padx=(0, 2))
            hv = tk.StringVar(value="68")
            hours_vars[name] = hv
            ttk.Entry(row2, textvariable=hv, font=("微软雅黑", 9), width=6).pack(side=tk.LEFT)
            ttk.Label(row2, text="学时 （序号数 = 课时÷2）", font=("微软雅黑", 8)).pack(side=tk.LEFT)
            add_var.set("")

    ttk.Button(add_frame, text="添加", command=add_course, width=6).pack(side=tk.LEFT)

    # 滚动区域放课程列表
    canvas_frame = ttk.Frame(main)
    canvas_frame.pack(fill=tk.BOTH, expand=True)

    # 全选/取消全选
    check_frame = ttk.Frame(main)
    check_frame.pack(fill=tk.X, pady=5)

    vars_dict = {}  # {课程名: BooleanVar}

    def toggle_all():
        new_val = all(v.get() for v in vars_dict.values())
        for v in vars_dict.values():
            v.set(not new_val)

    ttk.Button(check_frame, text="全选 / 取消全选",
               command=toggle_all).pack(side=tk.LEFT)

    # 课程列表
    list_frame = ttk.Frame(canvas_frame)
    list_frame.pack(fill=tk.BOTH, expand=True)

    # 课时量输入存储
    hours_vars = {}  # {课程名: StringVar}

    import re

    for i, name in enumerate(course_names):
        var = tk.BooleanVar(value=True)  # 默认全选
        vars_dict[name] = var

        # 每门课程用两行：第一行课程名，第二行课时量
        item_frame = ttk.Frame(list_frame)
        item_frame.pack(fill=tk.X, pady=4)

        # 第一行：复选框 + 课程名 + 班级
        row1 = ttk.Frame(item_frame)
        row1.pack(fill=tk.X)
        cb = ttk.Checkbutton(row1, variable=var)
        cb.pack(side=tk.LEFT)

        label_text = name
        if class_info and name in class_info:
            classes = class_info[name]
            label_text = f"{name}  （{', '.join(classes)}）"
        ttk.Label(row1, text=label_text,
                  font=("微软雅黑", 10)).pack(side=tk.LEFT, padx=5)

        # 第二行：课时量输入（从课程名中提取学时量预填）
        row2 = ttk.Frame(item_frame)
        row2.pack(fill=tk.X)
        ttk.Label(row2, text="  ").pack(side=tk.LEFT)  # 缩进对齐复选框
        default_hours = "68"
        hm = re.search(r'（(\d+)学时）', name)
        if hm:
            default_hours = hm.group(1)
        ttk.Label(row2, text="总课时：", font=("微软雅黑", 9)).pack(side=tk.LEFT, padx=(0, 2))
        hv = tk.StringVar(value=default_hours)
        hours_vars[name] = hv
        ttk.Entry(row2, textvariable=hv, font=("微软雅黑", 9), width=6).pack(side=tk.LEFT)
        ttk.Label(row2, text="学时 （序号数 = 课时÷2）", font=("微软雅黑", 8)).pack(side=tk.LEFT)

    # 按钮
    btn_frame = ttk.Frame(main)
    btn_frame.pack(pady=10)

    def on_generate():
        selected = []
        for name, v in vars_dict.items():
            if v.get():
                hv = hours_vars.get(name)
                if hv is None:
                    hv = tk.StringVar(root, value="68")
                try:
                    hours = int(hv.get())
                except (ValueError, tk.TclError):
                    hours = 68
                selected.append({"course_name": name, "hours": hours})
        if not selected:
            messagebox.showwarning("提示", "请至少选择一门课程！")
            return
        result["selected"] = selected
        result["confirmed"] = True
        root.destroy()

    tk.Button(btn_frame, text="▶  开始生成", command=on_generate,
              font=("微软雅黑", 12, "bold"), bg="#27ae60", fg="white",
              width=14, height=2, cursor="hand2", relief=tk.RAISED, bd=2
              ).pack(side=tk.LEFT, padx=8)
    tk.Button(btn_frame, text="取消", command=root.destroy,
              font=("微软雅黑", 11), width=8, height=2).pack(side=tk.LEFT, padx=8)

    root.bind("<Return>", lambda e: on_generate())
    root.bind("<Escape>", lambda e: root.destroy())
    root.lift()
    root.focus_force()
    root.mainloop()

    if result["confirmed"]:
        return result["selected"]  # [{course_name, hours}, ...]
    return []


def _browse_file(title, initial_dir, filetypes, var, result_dict, key):
    """浏览文件并更新变量"""
    path = filedialog.askopenfilename(
        title=title, initialdir=initial_dir, filetypes=filetypes + [("所有文件", "*.*")])
    if path:
        var.set(path)
        result_dict[key] = path


def _on_combo(combo, var, result_dict, key):
    """下拉框选择后更新"""
    var.set(combo.get())
    result_dict[key] = combo.get()


if __name__ == "__main__":
    # 测试文件选择
    cal, docx = select_files()
    if cal and docx:
        print(f"校历: {cal}")
        print(f"课表: {docx}")
        # 模拟课程选择
        courses = select_courses(
            ["特殊条件铁路货运组织", "铁路班组管理"],
            {"特殊条件铁路货运组织": ["铁物3241", "铁物3242", "铁物3243", "铁物3244"]}
        )
        print(f"选中课程: {courses}")
    else:
        print("用户取消")
