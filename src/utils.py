# -*- coding: utf-8 -*-
"""工具函数：中文星期转换、日期格式化等"""

import datetime

# 星期映射：Python weekday() (0=Monday) → 中文缩写
WEEKDAY_CN = {
    0: "一",
    1: "二",
    2: "三",
    3: "四",
    4: "五",
    5: "六",
    6: "日",
}

# 中文星期名 → Python weekday (0=Monday)
CN_TO_WEEKDAY = {
    "一": 0, "二": 1, "三": 2, "四": 3, "五": 4, "六": 5, "日": 6,
    "1": 0, "2": 1, "3": 2, "4": 3, "5": 4, "6": 5, "7": 6,
}


def get_weekday_cn(date: datetime.date) -> str:
    """返回日期的中文星期缩写，如 date(2026,3,2) → '一'"""
    return WEEKDAY_CN[date.weekday()]


def format_date_cn(date: datetime.date) -> str:
    """格式化日期为中文格式，如 date(2026,3,2) → '3月2日'"""
    return f"{date.month}月{date.day}日"


def format_class_time(class_name: str, date: datetime.date, periods: str) -> str:
    """格式化单条上课时间，如 '铁物3241: 3月2日(一) 56'"""
    return f"{class_name}: {format_date_cn(date)}({get_weekday_cn(date)}) {periods}"


def week_to_date_range(start_date: datetime.date, week_num: int) -> tuple:
    """
    根据学期起始日期和周次，返回该周的起止日期。
    学期从第1周周一开始。

    Args:
        start_date: 学期第1周的周一日期
        week_num: 周次（1-based）

    Returns:
        (周一日期, 周日日期)
    """
    delta = datetime.timedelta(days=7 * (week_num - 1))
    monday = start_date + delta
    sunday = monday + datetime.timedelta(days=6)
    return monday, sunday


def get_date_in_week(monday: datetime.date, weekday: int) -> datetime.date:
    """
    获取某周中指定星期几的日期。

    Args:
        monday: 该周的周一日期
        weekday: 0=Monday, 1=Tuesday, ..., 6=Sunday

    Returns:
        对应日期
    """
    return monday + datetime.timedelta(days=weekday)


def parse_periods(period_str: str) -> str:
    """
    标准化节次格式。
    输入可能是 "5-6"、"56"、"1-2"、"12" 等
    输出统一为 "56"（无连字符）或保留 "1-2" 格式。

    规则：如果两个数字相连（如56），保持原样；
    如果带连字符（如5-6），去掉连字符（如56）。
    """
    period_str = period_str.strip()
    if "-" in period_str:
        parts = period_str.split("-")
        if len(parts) == 2:
            return parts[0] + parts[1]
    return period_str
