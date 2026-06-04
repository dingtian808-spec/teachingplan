# -*- coding: utf-8 -*-
"""
课表与校历匹配引擎。
将课表中的排课数据与校历日期进行匹配，生成教学进度表。
"""

import datetime
from collections import defaultdict
from typing import Dict, List, Optional

from calendar_engine import CalendarEngine
from utils import format_class_time, get_weekday_cn


def load_schedule(yaml_path: str) -> List[Dict]:
    """加载课表YAML配置"""
    import yaml
    with open(yaml_path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)
    return data.get("courses", [])


def group_by_course(schedule_entries: List[Dict]) -> Dict[str, List[Dict]]:
    """
    将排课条目按课程名分组。

    Args:
        schedule_entries: 排课列表，每个包含 course_name, class_name, day_of_week, periods, weeks

    Returns:
        {课程名: [排课条目列表]}
    """
    groups = defaultdict(list)
    for entry in schedule_entries:
        groups[entry["course_name"]].append(entry)
    return dict(groups)


def parse_week_range(weeks_str: str) -> List[int]:
    """
    解析周次范围字符串，如 "1-20" -> [1,2,...,20], "5,7,9" -> [5,7,9]
    """
    weeks = []
    parts = str(weeks_str).split(",")
    for part in parts:
        part = part.strip()
        if "-" in part:
            start, end = part.split("-")
            weeks.extend(range(int(start), int(end) + 1))
        else:
            try:
                weeks.append(int(part))
            except ValueError:
                pass
    return sorted(set(weeks))


def match_course_to_calendar(
    course_name: str,
    class_entries: List[Dict],
    calendar: CalendarEngine,
) -> List[Dict]:
    """
    将一门课的所有排课条目与校历匹配，生成进度表行。

    对于每个排课条目中指定的每个周次：
    - 查询该周该星期几对应的日期
    - 如果是节假日，跳过
    - 如果是调休日，特殊标注
    - 格式化为上课时间文本

    Args:
        course_name: 课程名
        class_entries: 该课程的所有排课（可能多个平行班）
        calendar: 校历引擎

    Returns:
        进度表行列表，每行包含：
        - seq: 序号
        - week: 周次
        - date_text: 上课时间（多行文本）
        - hours: 学时
        - content: ""（留空）
        - homework: ""（留空）
    """
    # 按周次整理：{周次: [(班级名, 日期, 节次), ...]}
    week_sessions = defaultdict(list)

    for entry in class_entries:
        class_name = entry["class_name"]
        day_of_week = entry["day_of_week"]  # 1=周一...7=周日
        periods = str(entry["periods"])
        week_nums = parse_week_range(entry.get("weeks", "1-20"))

        weekday_cn = get_weekday_cn_from_num(day_of_week)

        for week_num in week_nums:
            # 查询日历
            date_obj = calendar.get_date(week_num, weekday_cn)
            if date_obj is None:
                continue

            # 跳过节假日
            if calendar.is_holiday(date_obj):
                continue

            # 检查调休
            adj = calendar.is_adjustment_day(date_obj)
            if adj:
                # 调休补课日：正常上课
                pass

            week_sessions[week_num].append({
                "class_name": class_name,
                "date": date_obj,
                "periods": periods,
            })

    # 组装进度表行
    rows = []
    seq = 0
    for week_num in sorted(week_sessions.keys()):
        sessions = week_sessions[week_num]

        # 按班级分组，同一个班可能有多次（理论+实践）
        # 按班级名和节次排序
        sessions.sort(key=lambda s: (s["class_name"], s["periods"]))

        # 构建多行上课时间文本
        date_lines = []
        for s in sessions:
            line = format_class_time(s["class_name"], s["date"], s["periods"])
            date_lines.append(line)

        seq += 1
        rows.append({
            "seq": seq,
            "week": week_num,
            "date_text": "\n".join(date_lines),
            "hours": 2,  # 每次课固定2学时
            "content": "",
            "homework": "",
        })

    return rows


def get_weekday_cn_from_num(day_num: int) -> str:
    """数字星期→中文，1=周一→一"""
    mapping = {1: "一", 2: "二", 3: "三", 4: "四", 5: "五", 6: "六", 7: "日"}
    return mapping.get(day_num, "一")


def generate_all_course_plans(
    schedule_path: str,
    calendar_engine: CalendarEngine,
) -> Dict[str, List[Dict]]:
    """
    为所有课程生成进度表。

    Returns:
        {课程名: [进度表行列表]}
    """
    entries = load_schedule(schedule_path)
    course_groups = group_by_course(entries)

    plans = {}
    for course_name, class_entries in course_groups.items():
        rows = match_course_to_calendar(course_name, class_entries, calendar_engine)
        plans[course_name] = rows

    return plans


if __name__ == "__main__":
    import json

    # 加载日历
    with open("output/calendar.json", "r", encoding="utf-8") as f:
        cal_data = json.load(f)

    engine = CalendarEngine(cal_data)

    # 加载课表并匹配
    plans = generate_all_course_plans("config/schedule.yaml", engine)

    for course_name, rows in plans.items():
        print(f"\n{'='*60}")
        print(f"课程: {course_name}")
        print(f"{'='*60}")
        print(f"{'序号':<6} {'周次':<6} {'学时':<6} 上课时间")
        print("-" * 60)
        for row in rows:
            date_lines = row["date_text"].split("\n")
            print(f"{row['seq']:<6} {row['week']:<6} {row['hours']:<6} {date_lines[0]}")
            for line in date_lines[1:]:
                print(f"{'':<18} {line}")
