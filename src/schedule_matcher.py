# -*- coding: utf-8 -*-
"""
课表与校历匹配引擎。
"""

from collections import defaultdict
from typing import Dict, List

from calendar_engine import CalendarEngine
from utils import format_class_time, get_weekday_cn


def load_schedule(yaml_path: str) -> List[Dict]:
    import yaml
    with open(yaml_path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f).get("courses", [])


def group_by_course(schedule_entries: List[Dict]) -> Dict[str, List[Dict]]:
    groups = defaultdict(list)
    for entry in schedule_entries:
        groups[entry["course_name"]].append(entry)
    return dict(groups)


def parse_week_range(weeks_str: str) -> List[int]:
    weeks = []
    for part in str(weeks_str).split(","):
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


def get_weekday_cn_from_num(day_num: int) -> str:
    mapping = {1: "一", 2: "二", 3: "三", 4: "四", 5: "五", 6: "六", 7: "日"}
    return mapping.get(day_num, "一")


def match_course_to_calendar(
    course_name: str,
    class_entries: List[Dict],
    calendar: CalendarEngine,
) -> List[Dict]:
    """
    核心逻辑：
    1. 对每个平行班，列出所有上课日期（按时序排列）
    2. 第1次课放序号1, 第2次放序号2, ...
    3. 同一序号内按日期排序
    4. 周次不同的班级分别标注
    """
    # Step 1: 为每个班生成按时序排列的上课记录
    # {class_name: [(date, week_num, periods), ...]}  按日期排序
    class_sessions = defaultdict(list)

    for entry in class_entries:
        class_name = entry["class_name"]
        day_of_week = entry.get("day_of_week", 1)  # 默认周一
        periods = str(entry.get("periods", "12"))   # 默认1-2节
        week_nums = parse_week_range(entry.get("weeks", "1-20"))
        weekday_cn = get_weekday_cn_from_num(day_of_week)

        for week_num in week_nums:
            date_obj = calendar.get_date(week_num, weekday_cn)
            if date_obj is None:
                continue
            if calendar.is_holiday(date_obj):
                continue

            class_sessions[class_name].append({
                "date": date_obj,
                "week": week_num,
                "periods": periods,
                "text": format_class_time(class_name, date_obj, periods),
            })

    # 按时序排序每个班的记录
    for cn in class_sessions:
        class_sessions[cn].sort(key=lambda s: s["date"])

    # Step 2: 交错合并 —— 序号N = 每个班的第N次课
    # 找出最大的上课次数
    max_sessions = max(len(v) for v in class_sessions.values()) if class_sessions else 0
    class_names = sorted(class_sessions.keys())

    rows = []
    for seq_idx in range(max_sessions):
        row_sessions = []
        weeks_set = set()

        for cn in class_names:
            sessions = class_sessions[cn]
            if seq_idx < len(sessions):
                s = sessions[seq_idx]
                row_sessions.append(s)
                weeks_set.add(s["week"])

        if not row_sessions:
            continue

        # 按日期排序
        row_sessions.sort(key=lambda s: s["date"])

        # 构建上课时间文本
        date_lines = [s["text"] for s in row_sessions]

        # 周次：同一周显示数字，不同周显示范围 "X-Y"
        weeks_list = sorted(weeks_set)
        if len(weeks_list) == 1:
            week_str = str(weeks_list[0])
        elif len(weeks_list) == 2 and weeks_list[1] - weeks_list[0] <= 1:
            week_str = f"{weeks_list[0]}/{weeks_list[1]}"
        else:
            week_str = f"{weeks_list[0]}-{weeks_list[-1]}"

        rows.append({
            "seq": seq_idx + 1,
            "week": week_str,
            "date_text": "\n".join(date_lines),
            "hours": 2,
            "content": "",
            "homework": "",
        })

    return rows


def generate_all_course_plans(
    schedule_path: str,
    calendar_engine: CalendarEngine,
) -> Dict[str, List[Dict]]:
    entries = load_schedule(schedule_path)
    course_groups = group_by_course(entries)

    plans = {}
    for course_name, class_entries in course_groups.items():
        rows = match_course_to_calendar(course_name, class_entries, calendar_engine)
        plans[course_name] = rows

    return plans


if __name__ == "__main__":
    import json
    with open("output/calendar.json", "r", encoding="utf-8") as f:
        cal_data = json.load(f)
    engine = CalendarEngine(cal_data)
    plans = generate_all_course_plans("config/schedule.yaml", engine)

    for course_name, rows in plans.items():
        print(f"\n{'='*60}")
        print(f"课程: {course_name} ({len(rows)}次课)")
        print(f"{'='*60}")
        for row in rows[:5]:
            dates = row["date_text"].replace("\n", " | ")
            print(f"  序号{row['seq']:2d}  周{row['week']:<15} {dates[:150]}")
        if len(rows) > 5:
            print(f"  ... ({len(rows)-5} more)")
