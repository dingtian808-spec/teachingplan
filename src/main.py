# -*- coding: utf-8 -*-
"""授课计划自动生成 - 主入口"""

import datetime
import json
import os
import sys
from pathlib import Path
from typing import Dict, List, Optional

import yaml


def _get_data_dir() -> Path:
    """获取资源文件目录（config等只读文件）"""
    if getattr(sys, 'frozen', False):
        # PyInstaller 打包后，资源在 _MEIPASS 中
        return Path(sys._MEIPASS)
    else:
        return Path(__file__).parent.parent


def _get_output_dir() -> Path:
    """获取输出目录（exe旁边，用户可访问）"""
    if getattr(sys, 'frozen', False):
        return Path(sys.executable).parent
    else:
        return Path(__file__).parent.parent


# 项目目录
DATA_DIR = _get_data_dir()
OUTPUT_DIR = _get_output_dir()
os.chdir(str(OUTPUT_DIR))  # 确保工作目录正确

# 在开发模式下添加 src 到路径
if not getattr(sys, 'frozen', False):
    sys.path.insert(0, str(DATA_DIR / "src"))

from pdf_parser import build_calendar_direct, save_calendar_cache, load_calendar_cache
from calendar_engine import CalendarEngine
from ocr_engine import load_schedule_from_yaml
from docx_parser import get_schedule_from_docx
from schedule_matcher import generate_all_course_plans, group_by_course, course_display_name, course_key
from doc_generator import generate_all_documents, generate_progress_table


def _read_config(filename: str) -> Dict:
    """读取配置文件：优先用exe旁边的（用户可自定义），否则用打包内置的"""
    # 先找 exe/output 旁边的（用户可修改）
    user_path = OUTPUT_DIR / "config" / filename
    if user_path.exists():
        with open(user_path, "r", encoding="utf-8") as f:
            return yaml.safe_load(f)
    # 回退到打包内置的
    builtin_path = DATA_DIR / "config" / filename
    if builtin_path.exists():
        with open(builtin_path, "r", encoding="utf-8") as f:
            return yaml.safe_load(f)
    return {}


def load_settings() -> Dict:
    return _read_config("settings.yaml")


def load_holidays() -> Dict:
    cfg = _read_config("holidays.yaml")
    if not cfg:
        return {"holidays": [], "adjustments": []}
    return cfg


def build_calendar_engine(force_rebuild: bool = False) -> CalendarEngine:
    cache_file = OUTPUT_DIR / "output" / "calendar.json"

    if cache_file.exists() and not force_rebuild:
        print(f"从缓存加载日历: {cache_file}")
        calendar_data = load_calendar_cache(str(cache_file))
    else:
        print("构建日历...")
        settings = load_settings()
        start_date = datetime.date.fromisoformat(settings["semester"]["start_date"])
        total_weeks = settings["semester"]["total_weeks"]
        calendar_data = build_calendar_direct(start_date, total_weeks)
        save_calendar_cache(calendar_data, str(cache_file))

    holidays_config = load_holidays()
    return CalendarEngine(calendar_data, holidays_config)


def get_course_list(schedule_entries: List[Dict]) -> Dict[str, List[str]]:
    """返回 {显示名称: [班级列表]}，同名不同学时量显示为不同课程"""
    groups = group_by_course(schedule_entries)
    return {
        course_display_name(key): sorted(set(e["class_name"] for e in entries))
        for key, entries in groups.items()
    }


def run_pipeline(docx_path: Optional[str] = None,
                 calendar_pdf: Optional[str] = None,
                 force_rebuild_calendar: bool = False,
                 selected_courses: Optional[List[str]] = None,
                 course_hours: Optional[Dict[str, int]] = None):
    """执行完整流程"""
    print("=" * 60)
    print("  授课计划自动生成工具")
    print("=" * 60)

    output_dir = OUTPUT_DIR / "output"
    schedule_yaml = str(OUTPUT_DIR / "config" / "schedule.yaml")

    # Step 1
    print("\n[1/4] 加载校历...")
    if calendar_pdf:
        print(f"  校历文件: {calendar_pdf}")
    calendar = build_calendar_engine(force_rebuild=force_rebuild_calendar)
    print(f"  学期起始: {calendar.start_date}")
    print(f"  教学周数: {calendar.total_weeks}")
    print(f"  节假日数: {len(calendar.holiday_dates)}")

    # Step 2
    print("\n[2/4] 加载课表数据...")
    if docx_path:
        print(f"  从Word文档解析课表: {docx_path}")
        schedule_entries = get_schedule_from_docx(docx_path, schedule_yaml)
    else:
        schedule_entries = load_schedule_from_yaml(schedule_yaml)

    if not schedule_entries:
        print("  ✗ 未找到课表数据！")
        return

    course_groups = group_by_course(schedule_entries)
    # selected_courses 是显示名称列表（如"铁路行车组织（68学时）"）
    if selected_courses:
        course_groups = {
            k: v for k, v in course_groups.items()
            if course_display_name(k) in selected_courses
        }
        schedule_entries = [
            e for e in schedule_entries
            if course_display_name(course_key(e["course_name"], e.get("total_hours", 0))) in selected_courses
        ]

    if not course_groups:
        print("  ✗ 没有选中的课程！")
        return

    print(f"  课程数: {len(course_groups)}")
    for ck, entries in course_groups.items():
        classes = set(e["class_name"] for e in entries)
        print(f"    - {course_display_name(ck)}: {len(classes)}个班 ({', '.join(sorted(classes))})")

    # Step 3
    print("\n[3/4] 匹配课表与校历日期...")
    all_plans = generate_all_course_plans(schedule_yaml, calendar)
    if selected_courses:
        all_plans = {
            k: v for k, v in all_plans.items()
            if course_display_name(k) in selected_courses
        }

    # course_hours 现在只用于非docx模式（手动YAML），docx模式由总学时自动决定
    if course_hours:
        for ck, rows in all_plans.items():
            display = course_display_name(ck)
            max_seq = course_hours.get(display, 68) // 2
            if len(rows) > max_seq:
                print(f"  {display}: 截断 {len(rows)} → {max_seq} 次课")
                all_plans[ck] = rows[:max_seq]

    for ck, rows in all_plans.items():
        print(f"  {course_display_name(ck)}: {len(rows)}次课")

    # Step 4
    print("\n[4/4] 生成Word文档...")
    settings = load_settings()
    semester_info = settings.get("semester", {})
    output_path = Path(output_dir)
    output_path.mkdir(parents=True, exist_ok=True)
    files = []

    for ck, rows in all_plans.items():
        display_name = course_display_name(ck)
        if ck in course_groups:
            class_names = sorted(set(e["class_name"] for e in course_groups[ck]))
        else:
            class_names = []

        from doc_generator import _abbreviate_classes
        class_list_short = _abbreviate_classes(class_names) if class_names else display_name
        class_list = "、".join(class_names) if class_names else display_name

        filepath = generate_progress_table(
            course_name=display_name,
            class_list=class_list,
            class_list_short=class_list_short,
            progress_rows=rows,
            output_dir=str(output_dir),
            semester_info=semester_info,
        )
        files.append(filepath)

    print(f"\n{'='*60}")
    print(f"  完成！共生成 {len(files)} 个文件")
    print(f"  输出目录: {output_path.resolve()}")
    for f in files:
        print(f"    - {Path(f).name}")
    print(f"{'='*60}")


def main():
    import argparse

    parser = argparse.ArgumentParser(description="授课计划自动生成工具")
    parser.add_argument("--docx", default=None, help="课表Word文档(.docx)路径")
    parser.add_argument("--calendar", default=None, help="校历PDF路径")
    parser.add_argument("--rebuild-calendar", action="store_true")
    parser.add_argument("--no-gui", action="store_true")

    args = parser.parse_args()

    calendar_pdf = args.calendar
    docx_path = args.docx
    selected_courses = None
    course_hours = None

    # ---- GUI模式 ----
    if not args.no_gui:
        try:
            from gui import select_files, select_courses

            cal, docx = select_files(initial_dir=str(OUTPUT_DIR))
            if cal is None or docx is None:
                print("用户取消，退出。")
                input("按回车键关闭...")
                return
            calendar_pdf = cal
            docx_path = docx

            # 解析课表文档获取课程列表
            schedule_yaml = str(OUTPUT_DIR / "config" / "schedule.yaml")
            try:
                print("正在解析课表Word文档...")
                schedule_entries = get_schedule_from_docx(docx_path, schedule_yaml)
                if not schedule_entries:
                    print("未从文档中解析到课表数据！")
                    input("按回车键关闭...")
                    return
                course_info = get_course_list(schedule_entries)
                course_names = sorted(course_info.keys())
            except Exception as e:
                print(f"加载课表失败: {e}")
                import traceback; traceback.print_exc()
                input("按回车键关闭...")
                return

            if not course_names:
                print("未找到任何课程！")
                input("按回车键关闭...")
                return

            # 课程选择界面
            selected = select_courses(course_names, course_info)
            if not selected:
                print("未选择课程，退出。")
                input("按回车键关闭...")
                return

            selected_courses = [s["course_name"] for s in selected]
            course_hours = {s["course_name"]: s["hours"] for s in selected}
            print(f"\n选中课程:")
            for s in selected:
                print(f"  - {s['course_name']} ({s['hours']}课时, {s['hours']//2}次课)")

        except Exception as e:
            print(f"运行出错: {e}")
            import traceback; traceback.print_exc()
            input("按回车键关闭...")
            return

    # ---- 执行生成 ----
    run_pipeline(
        docx_path=docx_path,
        calendar_pdf=calendar_pdf,
        force_rebuild_calendar=args.rebuild_calendar,
        selected_courses=selected_courses,
        course_hours=course_hours,
    )

    if not args.no_gui:
        input("\n按回车键关闭...")


if __name__ == "__main__":
    main()
