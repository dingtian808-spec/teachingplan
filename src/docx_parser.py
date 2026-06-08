# -*- coding: utf-8 -*-
"""
课表Word文档(.docx)解析器。
从教务系统导出的教师课表Word文档中提取排课信息。

单元格格式（换行分隔）：
  专科
  课程名称*
  课程代码-序号
  (周次) (节次+时间) 校区 教室 教师(工号)
  班级
  人数:XX/YY
  总学时:XX
"""

import re
from pathlib import Path
from typing import Dict, List, Optional

from docx import Document


def parse_docx_schedule(docx_path: str) -> List[Dict]:
    """
    解析课表Word文档，返回排课条目列表。

    每条记录格式：
    {
        "course_name": "特殊条件铁路货运组织",
        "class_name": "铁物3241",
        "day_of_week": 1,       # 1=周一, 7=周日
        "periods": "12",        # "12", "34", "56", "78"
        "weeks": "1-18",        # 周次范围字符串
    }
    """
    doc = Document(docx_path)

    if not doc.tables:
        raise ValueError("Word文档中未找到表格！请确认是教务系统导出的课表。")

    table = doc.tables[0]
    rows = table.rows

    # 解析表头行，确认星期列映射
    # Row 0: Col0/1是角标(合并), Col2=星期一, ..., Col8=星期日
    header_row = rows[0]
    day_mapping = {}  # col_index → day_of_week (1-7)
    for ci, cell in enumerate(header_row.cells):
        text = cell.text.strip()
        day_names = {"星期一": 1, "星期二": 2, "星期三": 3, "星期四": 4,
                     "星期五": 5, "星期六": 6, "星期日": 7}
        for name, dow in day_names.items():
            if name in text:
                day_mapping[ci] = dow
                break

    if not day_mapping:
        raise ValueError("未找到星期表头，无法解析课表结构。")

    # 正则模式
    code_pat = re.compile(r'(\d{8,11})')          # 课程代码
    weeks_pat = re.compile(r'\(([\d,~\-]+)周?\)')   # 周次
    periods_pat = re.compile(r'(\d+-\d+)节')       # 节次
    total_hours_pat = re.compile(r'总学时\s*[:：]\s*(\d+)')  # 总学时

    entries = []
    seen = set()

    for ri in range(1, len(rows)):
        row = rows[ri]
        for ci in sorted(day_mapping.keys()):
            if ci >= len(row.cells):
                continue
            day = day_mapping[ci]
            text = row.cells[ci].text.strip()
            if not text:
                continue

            lines = text.split('\n')
            # 需要至少6行：类型/课程名/代码/时间地点/班级/人数/总学时
            if len(lines) < 5:
                continue

            # Line 0: 层次 (专科/本科)
            # Line 1: 课程名称*
            course_name = lines[1].strip().rstrip('*').strip()
            if not course_name:
                continue

            # Line 2: 课程代码-序号
            code_match = code_pat.search(lines[2])
            course_code = code_match.group(1) if code_match else ""

            # Line 3: (周次) (节次+时间) 校区 教室 教师(工号)
            info_line = lines[3].strip()

            weeks_match = weeks_pat.search(info_line)
            weeks = "1-18"  # default
            if weeks_match:
                raw_weeks = weeks_match.group(1)
                # 标准化: "1~17,19" → "1-17,19", "1~18" → "1-18"
                weeks = raw_weeks.replace('~', '-')

            periods_match = periods_pat.search(info_line)
            periods = "12"  # default
            if periods_match:
                # "1-2" → "12", "5-6" → "56", etc.
                periods = periods_match.group(1).replace('-', '')

            # Line 4: 班级（直接取整行，兼容合班、订单班等任意格式）
            class_name = lines[4].strip()
            # 过滤掉明显不是班级名的行（如空行、含"人数"/"总学时"等）
            if not class_name or any(kw in class_name for kw in ['人数', '总学时', '校区', '教师']):
                continue

            # Line 6: 总学时（可选，用于验证）
            total_hours = 0
            if len(lines) >= 7:
                th_match = total_hours_pat.search(lines[6])
                if th_match:
                    total_hours = int(th_match.group(1))

            # 去重：同一课程+班级+星期+节次的记录合并（垂直合并的单元格会产生重复行）
            dedup_key = (course_name, class_name, day, periods)
            if dedup_key in seen:
                continue
            seen.add(dedup_key)

            entries.append({
                "course_name": course_name,
                "class_name": class_name,
                "day_of_week": day,
                "periods": periods,
                "weeks": weeks,
                "total_hours": total_hours,
            })

    return entries


def _save_schedule_yaml(schedule: list, yaml_path: str):
    """将排课数据保存为YAML文件"""
    import yaml
    data = {"courses": schedule}
    Path(yaml_path).parent.mkdir(parents=True, exist_ok=True)
    with open(yaml_path, "w", encoding="utf-8") as f:
        yaml.dump(data, f, allow_unicode=True, default_flow_style=False)


def get_schedule_from_docx(docx_path: str,
                           yaml_path: str = "config/schedule.yaml") -> List[Dict]:
    """
    从docx课表文档加载排课数据，自动缓存到YAML。
    """
    entries = parse_docx_schedule(docx_path)
    if entries:
        _save_schedule_yaml(entries, yaml_path)
    return entries


if __name__ == "__main__":
    import sys
    path = sys.argv[1] if len(sys.argv) > 1 else "我的课表.docx"
    entries = parse_docx_schedule(path)
    print(f"解析到 {len(entries)} 条排课记录：")
    for e in entries:
        print(f"  {e['course_name']} | {e['class_name']} | "
              f"周{e['day_of_week']} | {e['periods']}节 | 第{e['weeks']}周")
