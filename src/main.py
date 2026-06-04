# -*- coding: utf-8 -*-
"""授课计划自动生成 - 主入口"""

import datetime
import json
import os
import sys
from pathlib import Path
from typing import Dict, List, Optional

import yaml

# 项目根目录 = src/ 的上级
PROJECT_ROOT = Path(__file__).parent.parent
os.chdir(str(PROJECT_ROOT))  # 确保工作目录正确

sys.path.insert(0, str(PROJECT_ROOT / "src"))

from pdf_parser import build_calendar_direct, save_calendar_cache, load_calendar_cache
from calendar_engine import CalendarEngine
from ocr_engine import get_schedule, load_schedule_from_yaml, ocr_schedule_image
from schedule_matcher import generate_all_course_plans, group_by_course
from doc_generator import generate_all_documents, generate_progress_table


def load_settings() -> Dict:
    with open(PROJECT_ROOT / "config" / "settings.yaml", "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def load_holidays() -> Dict:
    try:
        with open(PROJECT_ROOT / "config" / "holidays.yaml", "r", encoding="utf-8") as f:
            return yaml.safe_load(f)
    except FileNotFoundError:
        return {"holidays": [], "adjustments": []}


def build_calendar_engine(force_rebuild: bool = False) -> CalendarEngine:
    cache_file = PROJECT_ROOT / "output" / "calendar.json"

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
    groups = group_by_course(schedule_entries)
    return {
        name: sorted(set(e["class_name"] for e in entries))
        for name, entries in groups.items()
    }


def run_pipeline(use_ocr: bool = False,
                 image_path: Optional[str] = None,
                 calendar_pdf: Optional[str] = None,
                 force_rebuild_calendar: bool = False,
                 selected_courses: Optional[List[str]] = None,
                 course_hours: Optional[Dict[str, int]] = None):
    """执行完整流程"""
    print("=" * 60)
    print("  授课计划自动生成工具")
    print("=" * 60)

    output_dir = PROJECT_ROOT / "output"
    schedule_yaml = str(PROJECT_ROOT / "config" / "schedule.yaml")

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
    schedule_entries = get_schedule(
        use_ocr=use_ocr,
        image_path=image_path,
        yaml_path=schedule_yaml,
        settings=load_settings(),
    )
    if not schedule_entries:
        print("  ✗ 未找到课表数据！")
        return

    course_groups = group_by_course(schedule_entries)
    if selected_courses:
        course_groups = {k: v for k, v in course_groups.items() if k in selected_courses}
        schedule_entries = [e for e in schedule_entries if e["course_name"] in selected_courses]

    if not course_groups:
        print("  ✗ 没有选中的课程！")
        return

    print(f"  课程数: {len(course_groups)}")
    for name, entries in course_groups.items():
        classes = set(e["class_name"] for e in entries)
        print(f"    - {name}: {len(classes)}个班 ({', '.join(sorted(classes))})")

    # Step 3
    print("\n[3/4] 匹配课表与校历日期...")
    all_plans = generate_all_course_plans(schedule_yaml, calendar)
    if selected_courses:
        all_plans = {k: v for k, v in all_plans.items() if k in selected_courses}

    if course_hours:
        for name, rows in all_plans.items():
            max_seq = course_hours.get(name, 68) // 2
            if len(rows) > max_seq:
                print(f"  {name}: 截断 {len(rows)} → {max_seq} 次课 (按{course_hours[name]}课时)")
                all_plans[name] = rows[:max_seq]

    for name, rows in all_plans.items():
        print(f"  {name}: {len(rows)}次课")

    # Step 4
    print("\n[4/4] 生成Word文档...")
    settings = load_settings()
    semester_info = settings.get("semester", {})
    output_path = Path(output_dir)
    output_path.mkdir(parents=True, exist_ok=True)
    files = []

    for course_name, rows in all_plans.items():
        if course_name in course_groups:
            class_names = sorted(set(e["class_name"] for e in course_groups[course_name]))
        else:
            class_names = []

        from doc_generator import _abbreviate_classes
        class_list_short = _abbreviate_classes(class_names) if class_names else course_name
        class_list = "、".join(class_names) if class_names else course_name

        filepath = generate_progress_table(
            course_name=course_name,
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
    parser.add_argument("--ocr", action="store_true")
    parser.add_argument("--image", default=None)
    parser.add_argument("--calendar", default=None)
    parser.add_argument("--rebuild-calendar", action="store_true")
    parser.add_argument("--no-gui", action="store_true")

    args = parser.parse_args()

    calendar_pdf = args.calendar
    image_path = args.image
    use_ocr = args.ocr
    selected_courses = None
    course_hours = None

    # ---- GUI模式 ----
    if not args.no_gui:
        try:
            from gui import select_files, select_courses

            cal, img, ocr = select_files(initial_dir=str(PROJECT_ROOT))
            if cal is None or img is None:
                print("用户取消，退出。")
                input("按回车键关闭...")
                return
            calendar_pdf = cal
            image_path = img
            use_ocr = ocr

            # 加载课表获取课程列表
            schedule_yaml = str(PROJECT_ROOT / "config" / "schedule.yaml")
            try:
                if use_ocr:
                    # OCR模式：直接识别并生成课表
                    print("正在OCR识别课表图片...")
                    from ocr_engine import ocr_schedule_image, build_schedule_from_ocr_meta
                    ocr_schedule_image(image_path, settings=load_settings())
                    schedule_entries = build_schedule_from_ocr_meta(
                        str(PROJECT_ROOT / "output" / "schedule_ocr.json"))
                    if schedule_entries:
                        # OCR识别成功，替换YAML（每张课表不同）
                        from ocr_engine import _save_schedule_yaml
                        _save_schedule_yaml(schedule_entries, schedule_yaml)
                        course_info = get_course_list(schedule_entries)
                        course_names = sorted(course_info.keys())
                    else:
                        print("OCR未能识别课表结构，回退到YAML...")
                        entries = load_schedule_from_yaml(schedule_yaml)
                        course_info = get_course_list(entries) if entries else {}
                        course_names = sorted(course_info.keys())
                    # OCR完成后不再需要再次OCR
                    use_ocr = False
                else:
                    entries = load_schedule_from_yaml(schedule_yaml)
                    if not entries:
                        print("未找到课表数据！")
                        input("按回车键关闭...")
                        return
                    course_info = get_course_list(entries)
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

            # 总是弹出课程选择界面（即使只有1门课，也需要输入课时量）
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
        use_ocr=use_ocr,
        image_path=image_path,
        calendar_pdf=calendar_pdf,
        force_rebuild_calendar=args.rebuild_calendar,
        selected_courses=selected_courses,
        course_hours=course_hours,
    )

    if not args.no_gui:
        input("\n按回车键关闭...")


if __name__ == "__main__":
    main()
