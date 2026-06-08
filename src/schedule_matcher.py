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


def course_key(course_name: str, total_hours: int = 0) -> tuple:
    """生成课程唯一标识：(课程名, 总学时)，用于区分同名不同学时量的课程"""
    return (course_name, total_hours)


def course_display_name(key: tuple) -> str:
    """课程标识 → 显示名称"""
    name, hours = key
    return f"{name}（{hours}学时）" if hours else name


def course_filename_name(key: tuple) -> str:
    """课程标识 → 文件名安全名称"""
    name, hours = key
    if hours:
        return f"{name}（{hours}学时）"
    return name


def group_by_course(schedule_entries: List[Dict]) -> Dict[tuple, List[Dict]]:
    """按 (课程名, 总学时) 分组，同名不同学时量视为不同课程"""
    groups = defaultdict(list)
    for entry in schedule_entries:
        key = course_key(entry["course_name"], entry.get("total_hours", 0))
        groups[key].append(entry)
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
    course_key: tuple,
    class_entries: List[Dict],
    calendar: CalendarEngine,
) -> List[Dict]:
    course_name = course_display_name(course_key)
    """
    核心逻辑：
    1. 总学时÷2 = 每个班应上次数（目标值）
    2. 每班按（星期几, 节次）在所有20周中收集可用日期
    3. 假日跳过，补课日加入
    4. 不足目标值时顺延到后续周次，超出时截断
    5. 同一序号内按班级名称排序
    """
    # 总学时 → 目标次数
    total_hours = max(e.get("total_hours", 0) for e in class_entries) if class_entries else 0
    target_sessions = total_hours // 2 if total_hours > 0 else 0

    if target_sessions == 0:
        return []

    # Step 1: 为每个班按时序收集上课日期
    # 规则：①原始周次范围内(跳过假日) ②补课日自动加入 ③不够目标时从末尾周次向后顺延
    class_sessions = defaultdict(list)
    total_weeks = calendar.total_weeks

    for entry in class_entries:
        class_name = entry["class_name"]
        day_of_week = entry.get("day_of_week", 1)
        periods = str(entry.get("periods", "12"))
        weekday_cn = get_weekday_cn_from_num(day_of_week)

        # 解析原始周次列表（保持课表中设定的中断周次不排课）
        original_weeks = parse_week_range(entry.get("weeks", "1-20"))
        max_original_week = max(original_weeks) if original_weeks else 0

        def _add_session(wn, dt):
            """添加一次课（按日期+节次去重，允许同天不同节次）"""
            for s in class_sessions[class_name]:
                if s["date"] == dt and s["periods"] == periods:
                    return  # 已存在
            class_sessions[class_name].append({
                "date": dt, "week": wn,
                "periods": periods,
                "text": format_class_time(class_name, dt, periods),
            })

        # ① 原始周次范围内的课（跳过假日）
        for week_num in original_weeks:
            date_obj = calendar.get_date(week_num, weekday_cn)
            if date_obj is None:
                continue
            if calendar.is_holiday(date_obj):
                continue
            _add_session(week_num, date_obj)

        # ② 补课（调休）：被假期占用的工作日，在补课日补上
        for actual_date, substitutes_date in calendar.adjustments.items():
            if calendar.is_holiday(actual_date):
                continue
            subs_day_num = substitutes_date.weekday() + 1
            if subs_day_num != day_of_week:
                continue
            # 被替代的周次必须在原始范围内
            subs_week = (substitutes_date - calendar.start_date).days // 7 + 1
            if subs_week not in original_weeks:
                continue
            _add_session(subs_week, actual_date)

    # ③ 不够目标时，从每个entry的原始最大周次向后顺延（不填入中间断开的周）
    for cn in list(class_sessions.keys()):
        class_sessions[cn].sort(key=lambda s: s["date"])
        short = target_sessions - len(class_sessions[cn])
        if short <= 0:
            continue
        # 找到该班所有entry的最大原始周次
        cn_entries = [e for e in class_entries if e["class_name"] == cn]
        cn_orig_max = 0
        for e in cn_entries:
            ow = parse_week_range(e.get("weeks", "1-20"))
            if ow:
                cn_orig_max = max(cn_orig_max, max(ow))

        # 从最大周次+1开始往后找可用日期
        extend_week = cn_orig_max + 1
        while short > 0 and extend_week <= total_weeks:
            # 检查该班的各weekday是否有可用日期
            for e in cn_entries:
                if short <= 0:
                    break
                dow = e.get("day_of_week", 1)
                wcn = get_weekday_cn_from_num(dow)
                dt = calendar.get_date(extend_week, wcn)
                if dt is None or calendar.is_holiday(dt):
                    continue
                # 按日期+节次去重（同天不同节次是两门不同的课）
                periods = str(e.get("periods", "12"))
                already = any(s["date"] == dt and s["periods"] == periods
                             for s in class_sessions[cn])
                if not already:
                    class_sessions[cn].append({
                        "date": dt, "week": extend_week,
                        "periods": periods,
                        "text": format_class_time(cn, dt, periods),
                    })
                    short -= 1
            extend_week += 1

        if short > 0:
            print(f"  [{course_name}] {cn}顺延后仍缺{short}次(学期周次不足)")

    # Step 2: 每个班按时序排序，取前 target_sessions 次（顺延或截断）
    for cn in class_sessions:
        class_sessions[cn].sort(key=lambda s: s["date"])
        if len(class_sessions[cn]) > target_sessions:
            class_sessions[cn] = class_sessions[cn][:target_sessions]
        elif len(class_sessions[cn]) < target_sessions:
            short = target_sessions - len(class_sessions[cn])
            print(f"  [{course_name}] {cn}仅有{len(class_sessions[cn])}次可用日期,"
                  f" 距目标{target_sessions}缺{short}次(学期周次不足)")

    # Step 3: 交错合并 —— 序号N = 每个班的第N次课
    max_sessions = target_sessions
    class_names = sorted(class_sessions.keys())

    rows = []
    for seq_idx in range(max_sessions):
        row_sessions = []

        for cn in class_names:
            sessions = class_sessions[cn]
            if seq_idx < len(sessions):
                s = sessions[seq_idx]
                row_sessions.append(s)

        if not row_sessions:
            continue

        # 按班级名称排序
        row_sessions.sort(key=lambda s: s["text"])

        # 构建上课时间文本（按班级顺序）
        date_lines = [s["text"] for s in row_sessions]

        # 周次列：按班级顺序，全相同时合并为一个数字，否则用/隔开
        week_items = [str(s["week"]) for s in row_sessions]
        if len(set(week_items)) == 1:
            week_str = week_items[0]
        else:
            week_str = "/".join(week_items)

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
) -> Dict[tuple, List[Dict]]:
    entries = load_schedule(schedule_path)
    course_groups = group_by_course(entries)

    plans = {}
    for ck, class_entries in course_groups.items():
        rows = match_course_to_calendar(ck, class_entries, calendar_engine)
        plans[ck] = rows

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
