# -*- coding: utf-8 -*-
"""
日历引擎：提供周次+星期→具体日期的查询接口。
"""

import datetime
from typing import Dict, Optional

import yaml


# 星期名称 → Python weekday (0=Monday)
DAY_NAME_TO_WEEKDAY = {
    "monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3,
    "friday": 4, "saturday": 5, "sunday": 6,
}

# Python weekday → 中文
WEEKDAY_CN = {0: "一", 1: "二", 2: "三", 3: "四", 4: "五", 5: "六", 6: "日"}


class CalendarEngine:
    """校历查询引擎"""

    def __init__(self, calendar_data: Dict, holidays_config: Optional[Dict] = None):
        """
        Args:
            calendar_data: pdf_parser解析出的日历数据
            holidays_config: 节假日和调休配置
        """
        self.weeks = calendar_data["weeks"]
        self.start_date = datetime.date.fromisoformat(calendar_data["start_date"])
        self.total_weeks = calendar_data["total_weeks"]

        # 解析节假日
        self.holiday_dates = set()
        self.adjustments = {}  # {实际补课日期: 代替的原始日期}

        if holidays_config:
            for holiday in holidays_config.get("holidays", []):
                for date_str in holiday.get("dates", []):
                    self.holiday_dates.add(datetime.date.fromisoformat(date_str))

            for adj in holidays_config.get("adjustments", []):
                actual = datetime.date.fromisoformat(adj["actual"])
                substitutes = datetime.date.fromisoformat(adj["substitutes"])
                self.adjustments[actual] = substitutes

    def get_date(self, week_num: int, weekday_cn: str) -> Optional[datetime.date]:
        """
        根据周次和中文星期获取日期。

        Args:
            week_num: 周次（1-based）
            weekday_cn: 中文星期（"一"～"日"）

        Returns:
            对应日期，如果该周不存在或该天无课则返回None
        """
        week_str = str(week_num)
        if week_str not in self.weeks:
            return None

        week_data = self.weeks[week_str]
        day_names = ["monday", "tuesday", "wednesday", "thursday",
                     "friday", "saturday", "sunday"]

        # 中文星期→英文名
        cn_to_en = {
            "一": "monday", "二": "tuesday", "三": "wednesday",
            "四": "thursday", "五": "friday", "六": "saturday", "日": "sunday",
        }
        en_name = cn_to_en.get(weekday_cn)
        if not en_name or en_name not in week_data:
            return None

        return datetime.date.fromisoformat(week_data[en_name])

    def is_holiday(self, date_obj: datetime.date) -> bool:
        """检查日期是否为节假日"""
        return date_obj in self.holiday_dates

    def is_adjustment_day(self, date_obj: datetime.date) -> Optional[datetime.date]:
        """如果是调休补课日，返回被替代的原始日期；否则返回None"""
        return self.adjustments.get(date_obj)

    def get_week_info(self, week_num: int) -> Dict:
        """获取某周的全部日期信息"""
        week_str = str(week_num)
        if week_str not in self.weeks:
            return {}
        return {
            "week_num": week_num,
            **self.weeks[week_str],
        }

    @classmethod
    def from_cache(cls, calendar_json_path: str,
                   holidays_yaml_path: str) -> "CalendarEngine":
        """从缓存文件创建引擎"""
        import json
        with open(calendar_json_path, "r", encoding="utf-8") as f:
            calendar_data = json.load(f)

        holidays_config = None
        try:
            with open(holidays_yaml_path, "r", encoding="utf-8") as f:
                holidays_config = yaml.safe_load(f)
        except FileNotFoundError:
            pass

        return cls(calendar_data, holidays_config)
