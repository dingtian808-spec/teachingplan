# -*- coding: utf-8 -*-
"""
Word文档生成器。
使用python-docx生成授课计划进度表.docx文件。
"""

import datetime
from pathlib import Path
from typing import Dict, List, Optional

from docx import Document
from docx.shared import Pt, Cm, Inches, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml.ns import qn
from docx.oxml import OxmlElement


def _abbreviate_classes(class_names: List[str]) -> str:
    """
    将班级列表缩略表示。
    如 ["铁物3241", "铁物3242", "铁物3243", "铁物3244"] → "铁物3241-3244"
    """
    if not class_names:
        return ""
    if len(class_names) == 1:
        return class_names[0]

    # 取第一个和最后一个作为范围
    first = class_names[0]
    last = class_names[-1]

    # 尝试找到数字部分的公共前缀
    import re
    pattern = re.compile(r'^(.+?)(\d+)$')

    m1 = pattern.match(first)
    m2 = pattern.match(last)

    if m1 and m2 and m1.group(1) == m2.group(1):
        # 相同文本前缀，数字不同
        prefix = m1.group(1)
        num1 = m1.group(2)
        num2 = m2.group(2)
        return f"{prefix}{num1}-{num2}"

    return f"{first}-{last}"


def set_cell_border(cell, **kwargs):
    """设置单元格边框"""
    tc = cell._tc
    tcPr = tc.get_or_add_tcPr()
    tcBorders = OxmlElement('w:tcBorders')
    for edge in ('start', 'top', 'end', 'bottom', 'insideH', 'insideV'):
        edge_data = kwargs.get(edge)
        if edge_data:
            element = OxmlElement(f'w:{edge}')
            for attr in ['sz', 'val', 'color', 'space']:
                if attr in edge_data:
                    element.set(qn(f'w:{attr}'), str(edge_data[attr]))
            tcBorders.append(element)
    tcPr.append(tcBorders)


def set_cell_text(cell, text: str, font_name: str = "宋体",
                  font_size: int = 10, bold: bool = False,
                  alignment: int = WD_ALIGN_PARAGRAPH.LEFT):
    """设置单元格文本和格式"""
    # 清除现有段落
    for p in cell.paragraphs:
        p.clear()

    # 只使用第一个段落
    p = cell.paragraphs[0]
    p.alignment = alignment

    # 处理多行文本
    lines = text.split("\n")
    for i, line in enumerate(lines):
        if i == 0:
            run = p.add_run(line)
        else:
            # 添加换行符
            run = p.add_run("\n" + line)

        run.font.name = font_name
        run._element.rPr.rFonts.set(qn('w:eastAsia'), font_name)
        run.font.size = Pt(font_size)
        run.font.bold = bold


def generate_progress_table(
    course_name: str,
    class_list: str,
    progress_rows: List[Dict],
    output_dir: str = "output",
    semester_info: Optional[Dict] = None,
    class_list_short: Optional[str] = None,
) -> str:
    """
    生成教学进度计划表.docx文件。

    Args:
        course_name: 课程名称
        class_list: 班级列表（如 "铁物3241-3244"）
        progress_rows: 进度表行数据
        output_dir: 输出目录
        semester_info: 学期信息（学年、学期名）

    Returns:
        输出文件路径
    """
    doc = Document()

    # 设置默认字体
    style = doc.styles['Normal']
    font = style.font
    font.name = '宋体'
    font.size = Pt(11)
    style.element.rPr.rFonts.set(qn('w:eastAsia'), '宋体')

    # ===== 标题 =====
    title = doc.add_paragraph()
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = title.add_run("教学进度计划表")
    run.font.name = "黑体"
    run._element.rPr.rFonts.set(qn('w:eastAsia'), '黑体')
    run.font.size = Pt(16)
    run.font.bold = True

    # ===== 基本信息表 =====
    info_table = doc.add_table(rows=4, cols=4)
    info_table.style = 'Table Grid'
    info_table.alignment = WD_TABLE_ALIGNMENT.CENTER

    # 设置列宽
    col_widths = [Cm(2.5), Cm(5.5), Cm(2.5), Cm(5.5)]
    for row in info_table.rows:
        for i, width in enumerate(col_widths):
            row.cells[i].width = width

    # 基本信息行
    semester = semester_info or {}
    academic_year = semester.get("academic_year", "2025～2026")
    semester_name = semester.get("semester_name", "二")

    info_data = [
        ["课程名称", course_name, "授课班级", class_list],
        ["学年", f"{academic_year}学年 第{semester_name}学期", "任课教师", ""],
        ["教研室", "", "周学时", ""],
        ["总学时", "", "其中实践", ""],
    ]

    for r, row_data in enumerate(info_data):
        for c, text in enumerate(row_data):
            cell = info_table.cell(r, c)
            is_label = (c % 2 == 0)
            set_cell_text(cell, text,
                         font_name="宋体",
                         font_size=11,
                         bold=is_label,
                         alignment=WD_ALIGN_PARAGRAPH.CENTER if is_label else WD_ALIGN_PARAGRAPH.LEFT)

    doc.add_paragraph()  # 空行

    # ===== 进度表 =====
    headers = ["序号", "周次", "上课时间", "学时", "主要教学内容（含课内实践内容）", "作业"]

    num_rows = len(progress_rows)
    table = doc.add_table(rows=num_rows + 1, cols=6)
    table.style = 'Table Grid'
    table.alignment = WD_TABLE_ALIGNMENT.CENTER

    # 设置列宽
    progress_col_widths = [Cm(1.0), Cm(1.0), Cm(6.5), Cm(1.0), Cm(5.0), Cm(2.0)]
    for row in table.rows:
        for i, width in enumerate(progress_col_widths):
            row.cells[i].width = width

    # 表头
    for c, header in enumerate(headers):
        cell = table.cell(0, c)
        set_cell_text(cell, header,
                     font_name="黑体",
                     font_size=10,
                     bold=True,
                     alignment=WD_ALIGN_PARAGRAPH.CENTER)

    # 数据行
    for r, row_data in enumerate(progress_rows):
        row_cells = table.cell(r + 1, 0), table.cell(r + 1, 1), \
                    table.cell(r + 1, 2), table.cell(r + 1, 3), \
                    table.cell(r + 1, 4), table.cell(r + 1, 5)

        # 序号（居中）
        set_cell_text(row_cells[0], str(row_data["seq"]),
                     font_name="宋体", font_size=10,
                     alignment=WD_ALIGN_PARAGRAPH.CENTER)

        # 周次（居中）
        set_cell_text(row_cells[1], str(row_data["week"]),
                     font_name="宋体", font_size=10,
                     alignment=WD_ALIGN_PARAGRAPH.CENTER)

        # 上课时间（左对齐，多行）
        set_cell_text(row_cells[2], row_data["date_text"],
                     font_name="宋体", font_size=9,
                     alignment=WD_ALIGN_PARAGRAPH.LEFT)

        # 学时（居中）
        set_cell_text(row_cells[3], str(row_data["hours"]),
                     font_name="宋体", font_size=10,
                     alignment=WD_ALIGN_PARAGRAPH.CENTER)

        # 教学内容（留空）
        set_cell_text(row_cells[4], row_data.get("content", ""),
                     font_name="宋体", font_size=9,
                     alignment=WD_ALIGN_PARAGRAPH.LEFT)

        # 作业（留空）
        set_cell_text(row_cells[5], row_data.get("homework", ""),
                     font_name="宋体", font_size=9,
                     alignment=WD_ALIGN_PARAGRAPH.LEFT)

    # ===== 页脚 =====
    doc.add_paragraph()
    footer = doc.add_paragraph()
    footer.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    run = footer.add_run("丁天出品，欢迎交流")
    run.font.name = "宋体"
    run._element.rPr.rFonts.set(qn('w:eastAsia'), '宋体')
    run.font.size = Pt(9)
    run.font.color.rgb = RGBColor(128, 128, 128)

    # ===== 保存 =====
    output_path = Path(output_dir)
    output_path.mkdir(parents=True, exist_ok=True)

    # 文件名：授课计划--课程名（班级）.docx
    safe_name = course_name.replace("/", "-").replace("\\", "-")
    short_classes = class_list_short or class_list
    filename = f"授课计划--{safe_name}（{short_classes}）.docx"
    filepath = output_path / filename

    try:
        doc.save(str(filepath))
        print(f"已生成: {filepath}")
    except PermissionError:
        # 文件被占用（如WPS正打开），换个文件名
        import time
        alt_name = f"授课计划--{safe_name}（{short_classes}）_{int(time.time())}.docx"
        alt_path = output_path / alt_name
        doc.save(str(alt_path))
        print(f"已生成: {alt_path}")
        print(f"（原文件被占用，已使用备用名称）")
        filepath = alt_path

    return str(filepath)


def generate_all_documents(
    all_plans: Dict[str, List[Dict]],
    schedule_entries: List[Dict],
    output_dir: str = "output",
    semester_info: Optional[Dict] = None,
) -> List[str]:
    """
    为所有课程生成.docx文档。

    Args:
        all_plans: {课程名: [进度表行]}
        schedule_entries: 排课条目（用于获取班级信息）
        output_dir: 输出目录
        semester_info: 学期信息

    Returns:
        生成的文件路径列表
    """
    # 按课程整理班级列表
    from schedule_matcher import group_by_course
    course_groups = group_by_course(schedule_entries)

    generated_files = []
    for course_name, rows in all_plans.items():
        # 获取该课程的班级列表
        class_names = set()
        if course_name in course_groups:
            for entry in course_groups[course_name]:
                class_names.add(entry["class_name"])

        if not class_names:
            class_list = course_name
            class_list_short = course_name
        else:
            # 排序并格式化班级列表
            sorted_classes = sorted(class_names)
            class_list = "、".join(sorted_classes)

            # 生成缩略班级列表（如 铁物3241-3244）
            class_list_short = _abbreviate_classes(sorted_classes)

        filepath = generate_progress_table(
            course_name=course_name,
            class_list=class_list,          # 完整班级列表用于显示
            class_list_short=class_list_short,  # 缩略名用于文件名
            progress_rows=rows,
            output_dir=output_dir,
            semester_info=semester_info,
        )
        generated_files.append(filepath)

    return generated_files


if __name__ == "__main__":
    # 测试：生成样本课程文档
    test_rows = [
        {
            "seq": 1,
            "week": 1,
            "date_text": "铁物3241: 3月2日(一) 56\n铁物3242: 3月2日(一) 12\n铁物3243: 3月3日(二) 12\n铁物3244: 3月2日(一) 78",
            "hours": 2,
            "content": "",
            "homework": "",
        },
        {
            "seq": 2,
            "week": 1,
            "date_text": "铁物3241: 3月6日(五) 12\n铁物3242: 3月6日(五) 34\n铁物3243: 3月5日(四) 12\n铁物3244: 3月5日(四) 34",
            "hours": 2,
            "content": "",
            "homework": "",
        },
    ]

    generate_progress_table(
        course_name="特殊条件铁路货运组织",
        class_list="铁物3241-3244",
        progress_rows=test_rows,
    )
