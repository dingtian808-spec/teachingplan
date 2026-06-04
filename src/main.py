# -*- coding: utf-8 -*-
"""
授课计划自动生成 - 主入口。
从校历PDF和课表数据生成教学进度计划表.docx。
"""

import datetime
import json
import sys
from pathlib import Path
from typing import Dict, List, Optional

import yaml

# 添加src到路径
sys.path.insert(0, str(Path(__file__).parent))

from pdf_parser import build_calendar_direct, save_calendar_cache, load_calendar_cache
from calendar_engine import CalendarEngine
from ocr_engine import get_schedule
from schedule_matcher import generate_all_course_plans, group_by_course
from doc_generator import generate_all_documents


def load_settings(config_dir: str = "config") -> Dict:
    """加载全局配置"""
    settings_path = Path(config_dir) / "settings.yaml"
    with open(settings_path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def load_holidays(config_dir: str = "config") -> Dict:
    """加载节假日配置"""
    holidays_path = Path(config_dir) / "holidays.yaml"
    try:
        with open(holidays_path, "r", encoding="utf-8") as f:
            return yaml.safe_load(f)
    except FileNotFoundError:
        return {"holidays": [], "adjustments": []}


def build_calendar_engine(config_dir: str = "config",
                          cache_path: str = "output/calendar.json",
                          force_rebuild: bool = False) -> CalendarEngine:
    """
    构建日历引擎。优先从缓存加载，可强制重建。

    Returns:
        CalendarEngine实例
    """
    cache_file = Path(cache_path)

    if cache_file.exists() and not force_rebuild:
        print(f"从缓存加载日历: {cache_path}")
        calendar_data = load_calendar_cache(str(cache_file))
    else:
        print("构建日历...")
        settings = load_settings(config_dir)
        start_date = datetime.date.fromisoformat(settings["semester"]["start_date"])
        total_weeks = settings["semester"]["total_weeks"]

        calendar_data = build_calendar_direct(start_date, total_weeks)
        save_calendar_cache(calendar_data, str(cache_file))

    # 加载节假日
    holidays_config = load_holidays(config_dir)

    return CalendarEngine(calendar_data, holidays_config)


def run_pipeline(config_dir: str = "config",
                 output_dir: str = "output",
                 use_ocr: bool = False,
                 image_path: Optional[str] = None,
                 schedule_yaml: str = "config/schedule.yaml",
                 force_rebuild_calendar: bool = False):
    """
    执行完整流程。

    Args:
        config_dir: 配置目录
        output_dir: 输出目录
        use_ocr: 是否使用OCR识别课表
        image_path: 课表图片路径（OCR模式）
        schedule_yaml: 课表YAML路径（手动模式）
        force_rebuild_calendar: 强制重建日历
    """
    print("=" * 60)
    print("  授课计划自动生成工具")
    print("=" * 60)

    # Step 1: 构建日历引擎
    print("\n[1/4] 加载校历...")
    calendar = build_calendar_engine(
        config_dir=config_dir,
        cache_path=f"{output_dir}/calendar.json",
        force_rebuild=force_rebuild_calendar,
    )
    print(f"  学期起始: {calendar.start_date}")
    print(f"  教学周数: {calendar.total_weeks}")
    print(f"  节假日数: {len(calendar.holiday_dates)}")

    # Step 2: 加载课表数据
    print("\n[2/4] 加载课表数据...")
    schedule_entries = get_schedule(
        use_ocr=use_ocr,
        image_path=image_path,
        yaml_path=schedule_yaml,
        settings=load_settings(config_dir),
    )

    if not schedule_entries:
        print("  ✗ 未找到课表数据！请检查 config/schedule.yaml")
        return

    course_groups = group_by_course(schedule_entries)
    print(f"  课程数: {len(course_groups)}")
    for name, entries in course_groups.items():
        classes = set(e["class_name"] for e in entries)
        print(f"    - {name}: {len(classes)}个班 ({', '.join(sorted(classes))})")

    # Step 3: 匹配日期
    print("\n[3/4] 匹配课表与校历日期...")
    all_plans = generate_all_course_plans(schedule_yaml, calendar)

    for name, rows in all_plans.items():
        print(f"  {name}: {len(rows)}次课")

    # Step 4: 生成.docx
    print("\n[4/4] 生成Word文档...")
    settings = load_settings(config_dir)
    semester_info = settings.get("semester", {})

    files = generate_all_documents(
        all_plans=all_plans,
        schedule_entries=schedule_entries,
        output_dir=output_dir,
        semester_info=semester_info,
    )

    print(f"\n{'='*60}")
    print(f"  完成！共生成 {len(files)} 个文件")
    print(f"  输出目录: {Path(output_dir).resolve()}")
    print(f"{'='*60}")


def main():
    """CLI入口"""
    import argparse

    parser = argparse.ArgumentParser(
        description="授课计划自动生成工具",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例：
  # 从YAML配置生成（推荐）
  python src/main.py

  # 强制重建日历缓存
  python src/main.py --rebuild-calendar

  # 使用OCR识别课表图片
  python src/main.py --ocr --image 课表.jpg

  # 指定自定义目录
  python src/main.py --config config --output output
        """
    )
    parser.add_argument("--config", default="config", help="配置目录（默认: config）")
    parser.add_argument("--output", default="output", help="输出目录（默认: output）")
    parser.add_argument("--schedule", default="config/schedule.yaml",
                       help="课表YAML路径（默认: config/schedule.yaml）")
    parser.add_argument("--ocr", action="store_true", help="使用OCR识别课表图片")
    parser.add_argument("--image", default="课表.jpg", help="课表图片路径（OCR模式）")
    parser.add_argument("--rebuild-calendar", action="store_true",
                       help="强制重建日历缓存")

    args = parser.parse_args()

    run_pipeline(
        config_dir=args.config,
        output_dir=args.output,
        use_ocr=args.ocr,
        image_path=args.image,
        schedule_yaml=args.schedule,
        force_rebuild_calendar=args.rebuild_calendar,
    )


if __name__ == "__main__":
    main()
