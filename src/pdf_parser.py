# -*- coding: utf-8 -*-
"""
校历PDF解析器。
从校历PDF中提取日期信息和节假日安排。
"""

import datetime
import json
import re
from pathlib import Path
from typing import Dict, List, Optional

import pdfplumber


def parse_calendar_pdf(pdf_path: str) -> Dict:
    """
    解析校历PDF，返回日历数据和节假日配置。

    策略：
    1. 提取周一行的日期数字来确定每月对应的周范围
    2. 从备注文本中提取节假日和调休信息
    3. 通过已知起始日期（周一行的第一个数字）数学推算完整日历

    Args:
        pdf_path: PDF文件路径

    Returns:
        dict: {
            "calendar": {weeks data},
            "holidays": {holidays config},
            "notes": [text lines from notes section]
        }
    """
    with pdfplumber.open(pdf_path) as pdf:
        page = pdf.pages[0]
        words = page.extract_words(
            x_tolerance=3, y_tolerance=3,
            keep_blank_chars=False, use_text_flow=False,
        )

    # 提取所有文本，按页组织
    full_text = page.extract_text()

    # 按行分组
    rows = _group_by_rows(words)

    # 提取周一行的日期序列
    monday_dates = _extract_monday_row(rows)

    # 提取备注文本
    notes = _extract_notes(full_text)

    # 解析备注中的节假日信息
    holidays_config = _parse_holidays_from_notes(notes, monday_dates)

    return {
        "monday_dates": monday_dates,
        "notes": notes,
        "holidays_config": holidays_config,
    }


def _group_by_rows(words: list, y_tolerance: float = 8) -> List[List[dict]]:
    """按y坐标将words分组为行"""
    if not words:
        return []

    sorted_words = sorted(words, key=lambda w: (round(w["top"], 0), w["x0"]))
    rows = []
    current_row = []
    current_y = None

    for word in sorted_words:
        y_key = round(word["top"], 0)
        text = word.get("text", "").strip()
        if not text:
            continue

        if current_y is None:
            current_y = y_key
            current_row = [word]
        elif abs(y_key - current_y) <= y_tolerance:
            current_row.append(word)
        else:
            if current_row:
                current_row.sort(key=lambda w: w["x0"])
                rows.append(current_row)
            current_y = y_key
            current_row = [word]

    if current_row:
        current_row.sort(key=lambda w: w["x0"])
        rows.append(current_row)

    return rows


def _extract_monday_row(rows: List[List[dict]]) -> List[int]:
    """
    从所有行中提取周一（第一数据行）的日期序列。
    周一行的特征：行首包含"一"字，且后续有多个1-31之间的数字。

    返回：20个日期数字列表（或该行有多少列就多少）
    """
    for row in rows:
        texts = [w.get("text", "").strip() for w in row]
        row_text = "".join(texts)

        # 检查是否包含"一"（星期一）
        if "一" not in row_text:
            continue

        # 提取1-31的数字
        date_pattern = re.compile(r'^\d{1,2}$')
        dates = []
        for w in row:
            text = w.get("text", "").strip()
            if date_pattern.match(text):
                num = int(text)
                if 1 <= num <= 31:
                    dates.append(num)

        if len(dates) >= 15:  # 至少要有15个周的数字
            # 去重相邻重复（容差内同一个数字出现两次）
            deduped = []
            for d in dates:
                if not deduped or d != deduped[-1]:
                    deduped.append(d)
            return deduped

    return []


def _extract_notes(text: str) -> List[str]:
    """从PDF完整文本中提取备注部分"""
    if not text:
        return []

    notes = []
    note_start = False
    for line in text.split("\n"):
        line = line.strip()
        if not line:
            continue

        # 备注开始的标志
        if "备注" in line or "注：" in line:
            note_start = True
            continue

        if note_start:
            # 只取有实质内容的行
            if re.search(r'\d', line) and len(line) > 5:
                notes.append(line)

    return notes


def _parse_holidays_from_notes(notes: List[str],
                               monday_dates: List[int]) -> Dict:
    """
    从备注文本中解析节假日信息。

    已知的2025-2026第二学期校历备注：
    1. 2月28日-3月1日学生报到，3月2日正式上课
    2. 4月5日(清明节)，4月4日-6日放假
    3. 4月23日-4月24日田径运动会
    4. 5月1日(劳动节)，5月1日-5日放假调休，5月9日(星期六)执行第9周星期二的教学安排
    5. 6月19日(端午节)，6月19日-21日放假
    6. 7月18日学生放假
    """
    holidays = []
    adjustments = []

    # 解析放假日期范围
    # 匹配模式：X月X日-X月X日放假 或 X月X日
    date_range_pattern = re.compile(
        r'(\d{1,2})月(\d{1,2})日?[～\-至]?[—]?(\d{1,2})?月?(\d{1,2})?日?[放假休]'
    )

    # 匹配调休：X月X日.*执行.*第?\d+周.*星期([一二三四五六日])
    adj_pattern = re.compile(
        r'(\d{1,2})月(\d{1,2})日.*执行.*第?\d+周.*星期([一二三四五六日])'
    )

    # 匹配运动会等非假日停课
    sports_pattern = re.compile(
        r'(\d{1,2})月(\d{1,2})日[～\-]?(\d{1,2})月(\d{1,2})日.*运动会'
    )

    for note in notes:
        # 先尝试提取运动会
        sm = sports_pattern.search(note)
        if sm:
            # 运动会期间停课
            start_m, start_d = int(sm.group(1)), int(sm.group(2))
            end_m, end_d = int(sm.group(3)), int(sm.group(4))
            holidays.append({
                "name": "田径运动会",
                "dates": _build_date_range(2026, start_m, start_d, end_m, end_d),
            })
            continue

        # 提取调休信息
        am = adj_pattern.search(note)
        if am:
            adj_month, adj_day, cn_day = int(am.group(1)), int(am.group(2)), am.group(3)
            adj_date = f"2026-{adj_month:02d}-{adj_day:02d}"
            # 需要知道它替代了哪个日期（暂存，后续手动修正）
            adjustments.append({
                "actual": adj_date,
                "description": note,
            })
            continue

        # 提取放假日期
        dm = date_range_pattern.search(note)
        if dm:
            # 尝试提取完整日期范围
            # 模式如 "4月4日-6日放假" 或 "5月1日-5日放假调休"
            pass

    return {
        "holidays": holidays,
        "adjustments": adjustments,
    }


def _build_date_range(year: int, start_month: int, start_day: int,
                      end_month: int, end_day: int) -> List[str]:
    """构建日期范围列表"""
    start = datetime.date(year, start_month, start_day)
    end = datetime.date(year, end_month, end_day)
    dates = []
    current = start
    while current <= end:
        dates.append(current.isoformat())
        current += datetime.timedelta(days=1)
    return dates


def build_calendar_from_mondays(monday_dates: List[int],
                                year: int = 2026) -> Dict:
    """
    根据周一日期列表构建完整日历。

    算法：
    1. 第一个周一的日期确定月份
    2. 每次日期数字跳变（如30→6）时，月份+1
    3. 用month推断每个日期的完整日期
    4. 每周的其他天通过周一+偏移计算

    Args:
        monday_dates: 从PDF提取的周一日期数字列表
        year: 学年年份

    Returns:
        dict: {"weeks": {周次: {day_name: "YYYY-MM-DD"}}, "start_date": ..., "total_weeks": ...}
    """
    if not monday_dates:
        return {}

    # 推断月份
    months = _infer_months(monday_dates)

    weeks = {}
    for i, (day_num, month) in enumerate(zip(monday_dates, months)):
        week_num = i + 1
        monday = datetime.date(year, month, day_num)
        week_dates = {}

        day_names = ["monday", "tuesday", "wednesday", "thursday",
                     "friday", "saturday", "sunday"]
        day_names_cn = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]

        for offset, name in enumerate(day_names):
            d = monday + datetime.timedelta(days=offset)
            week_dates[name] = d.isoformat()
            week_dates[day_names_cn[offset]] = d.isoformat()

        weeks[str(week_num)] = week_dates

    return {
        "weeks": weeks,
        "start_date": datetime.date(year, months[0], monday_dates[0]).isoformat(),
        "total_weeks": len(monday_dates),
    }


def _infer_months(dates: List[int]) -> List[int]:
    """
    根据日期数字序列推断每个日期所属的月份。
    当数字突然变小时，说明进入了新的月份。
    """
    if not dates:
        return []

    # 假设第一个日期对应3月（2026年春季学期）
    months = []
    current_month = 3

    for i, day in enumerate(dates):
        if i > 0 and day < dates[i - 1] and dates[i - 1] > 20:
            current_month += 1

        months.append(current_month)

    return months


def save_calendar_cache(calendar: Dict, path: str = "output/calendar.json"):
    """缓存日历数据为JSON"""
    output_path = Path(path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(calendar, f, ensure_ascii=False, indent=2)
    print(f"日历缓存已保存至: {output_path}")


def load_calendar_cache(path: str = "output/calendar.json") -> Dict:
    """加载缓存的日历数据"""
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


# ============================================================
# 主入口：直接构建日历（推荐方式，比解析PDF更可靠）
# ============================================================

def build_calendar_direct(start_date: datetime.date,
                          total_weeks: int = 20) -> Dict:
    """
    直接根据学期起始日期构建完整日历（不依赖PDF解析）。

    这是推荐的方式，因为：
    1. 不需要复杂的PDF坐标解析
    2. 日期计算数学上确定
    3. PDF仅用来验证和提取节假日

    Args:
        start_date: 学期第1周周一日期
        total_weeks: 总教学周数

    Returns:
        dict: weeks mapping
    """
    weeks = {}
    day_names = ["monday", "tuesday", "wednesday", "thursday",
                 "friday", "saturday", "sunday"]

    for week_num in range(1, total_weeks + 1):
        monday = start_date + datetime.timedelta(weeks=week_num - 1)
        week_dates = {}
        for offset, name in enumerate(day_names):
            d = monday + datetime.timedelta(days=offset)
            week_dates[name] = d.isoformat()
        weeks[str(week_num)] = week_dates

    return {
        "weeks": weeks,
        "start_date": start_date.isoformat(),
        "total_weeks": total_weeks,
    }


if __name__ == "__main__":
    import yaml

    # 方式1：从PDF解析
    print("=== 从PDF解析周一日期 ===")
    result = parse_calendar_pdf("2025-2026学年第二学期校历.pdf")
    print(f"周一日期: {result['monday_dates']}")
    print(f"备注: {result['notes']}")

    if result["monday_dates"]:
        cal = build_calendar_from_mondays(result["monday_dates"])
        print(f"\n学期开始: {cal['start_date']}")
        print(f"总周数: {cal['total_weeks']}")

    # 方式2：直接构建
    print("\n=== 直接构建日历 ===")
    with open("config/settings.yaml", "r", encoding="utf-8") as f:
        settings = yaml.safe_load(f)

    start = datetime.date.fromisoformat(settings["semester"]["start_date"])
    total = settings["semester"]["total_weeks"]
    cal2 = build_calendar_direct(start, total)

    # 验证：第1周周一
    w1 = cal2["weeks"]["1"]
    print(f"第1周 周一: {w1['monday']} (应为: {start.isoformat()})")

    # 第6周周一 (清明节那周)
    w6 = cal2["weeks"]["6"]
    print(f"第6周 周一: {w6['monday']}")

    # 第19周周一
    w19 = cal2["weeks"]["19"]
    print(f"第19周 周一: {w19['monday']}")
