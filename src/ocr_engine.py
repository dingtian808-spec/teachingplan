# -*- coding: utf-8 -*-
"""
课表OCR识别引擎。
使用Tesseract OCR识别课表图片，提取课程排课信息。
"""

import json
import os
import re
from pathlib import Path
from typing import Dict, List, Optional, Tuple


def configure_tesseract(settings: Dict) -> Optional[str]:
    """
    配置Tesseract OCR。

    Returns:
        tesseract.exe路径，找不到返回None
    """
    ocr_config = settings.get("ocr", {})
    custom_path = ocr_config.get("tesseract_path", "")
    tessdata_dir = ocr_config.get("tessdata_dir", "")

    # 设置 TESSDATA_PREFIX
    if tessdata_dir and os.path.exists(tessdata_dir):
        os.environ["TESSDATA_PREFIX"] = tessdata_dir

    # 配置tesseract可执行文件路径
    if custom_path:
        if os.path.exists(custom_path):
            import pytesseract
            pytesseract.pytesseract.tesseract_cmd = custom_path
            return custom_path

    # 自动查找
    import pytesseract
    try:
        pytesseract.get_tesseract_version()
        return "tesseract"
    except Exception:
        pass

    return None


def preprocess_image(image_path: str) -> str:
    """预处理图片提高OCR识别率"""
    from PIL import Image, ImageFilter, ImageEnhance

    img = Image.open(image_path)

    # 缩放（最大宽度2000px）
    if img.width > 2000:
        ratio = 2000 / img.width
        img = img.resize((2000, int(img.height * ratio)), Image.LANCZOS)

    # 灰度
    if img.mode != "L":
        img = img.convert("L")

    # 增强对比度
    enhancer = ImageEnhance.Contrast(img)
    img = enhancer.enhance(2.0)

    # 二值化
    img = img.point(lambda x: 0 if x < 150 else 255, '1')
    img = img.convert('L')

    temp_path = "output/schedule_preprocessed.png"
    Path(temp_path).parent.mkdir(parents=True, exist_ok=True)
    img.save(temp_path)
    return temp_path


def ocr_with_tesseract(image_path: str, tesseract_path: str,
                       lang: str = "chi_sim+eng") -> Tuple[str, List[Dict]]:
    """使用Tesseract OCR识别图片，返回完整文本和位置信息"""
    import pytesseract
    from PIL import Image

    if tesseract_path and tesseract_path != "tesseract":
        pytesseract.pytesseract.tesseract_cmd = tesseract_path

    img = Image.open(image_path)

    # PSM 6: 假设统一的文本块（适合表格）
    full_text = pytesseract.image_to_string(img, lang=lang, config='--psm 6')

    # 带位置信息的识别
    try:
        data = pytesseract.image_to_data(img, lang=lang,
                                         output_type=pytesseract.Output.DICT,
                                         config='--psm 6')
    except Exception:
        data = {}

    words = []
    if data:
        for i in range(len(data.get("text", []))):
            text = data["text"][i].strip()
            conf = int(data["conf"][i])
            if text and conf > 30:
                words.append({
                    "text": text,
                    "x": data["left"][i],
                    "y": data["top"][i],
                    "w": data["width"][i],
                    "h": data["height"][i],
                    "conf": conf,
                })

    return full_text, words


def parse_schedule(full_text: str, words: List[Dict]) -> List[Dict]:
    """
    解析课表OCR结果。

    利用word位置信息来重建表格列结构：
    - 横向：周一～周五（5列）
    - 纵向：12节, 34节, 56节, 78节（4行）
    - 每个格子内有：课程名 + 教室 + 班级名(人数)
    """
    lines = [l.strip() for l in full_text.split("\n") if l.strip()]

    # 打印OCR原文
    print("\n" + "=" * 60)
    print("  OCR 识别原文")
    print("=" * 60)
    for i, line in enumerate(lines):
        print(f"  {i:2d}: {line}")
    print("=" * 60 + "\n")

    # 如果没有位置信息，用简单的文本解析
    if not words:
        print("无位置信息，尝试简单文本解析...")
        return _parse_text_only(full_text)

    # === 基于位置信息的解析 ===
    # Step 1: 找到每列的x范围
    # 查找"星期一"等标记词来确定列边界
    day_markers = []
    for w in words:
        txt = w["text"]
        if "星期" in txt:
            day_markers.append(w)

    if len(day_markers) >= 5:
        # 按x排序得到列顺序
        day_markers.sort(key=lambda w: w["x"])
        col_boundaries = []
        for i, marker in enumerate(day_markers):
            x_center = marker["x"] + marker["w"] / 2
            if i < len(day_markers) - 1:
                next_center = day_markers[i + 1]["x"] + day_markers[i + 1]["w"] / 2
                x_right = (x_center + next_center) / 2
            else:
                x_right = 9999
            x_left = x_center - 150 if i == 0 else col_boundaries[-1][1]
            col_boundaries.append((x_left, x_right))
            print(f"  列{i+1}(周{marker['text'][-1]}): x={x_left:.0f}-{x_right:.0f}")
    else:
        print("未检测到星期标记，无法确定列")
        return _parse_text_only(full_text)

    # Step 2: 找到每行的y范围
    # 查找节次标记（"12", "34", "5-6", "78", "9-10"等）
    period_markers = []
    for w in words:
        txt = w["text"].strip()
        # 匹配 "12", "34", "56", "78", "5-6", "9-10" 等
        if re.match(r'^\d{1,2}[-~]?\d{0,2}$', txt) and len(txt) <= 4:
            # 排除不是节次标记的数字
            digits_only = re.sub(r'[-~]', '', txt)
            if digits_only.isdigit() and 10 <= int(digits_only) <= 1010:
                period_markers.append(w)

    # 按y排序
    period_markers.sort(key=lambda w: w["y"])
    row_boundaries = []
    for i, marker in enumerate(period_markers):
        y_center = marker["y"] + marker["h"] / 2
        if i < len(period_markers) - 1:
            next_center = period_markers[i + 1]["y"] + period_markers[i + 1]["h"] / 2
            y_bottom = (y_center + next_center) / 2
        else:
            y_bottom = 9999
        y_top = y_center - 30 if i == 0 else row_boundaries[-1][1]
        row_boundaries.append((y_top, y_bottom))
        print(f"  行{i+1}({marker['text']}节): y={y_top:.0f}-{y_bottom:.0f}")

    if not row_boundaries:
        print("未检测到节次标记")
        return _parse_text_only(full_text)

    # Step 3: 为每个格子区域收集文本，查找课程和班级
    entries = []
    # 班级名可能被Tesseract拆分为 中文部分 + 数字部分
    # 如 "铁物" + "3242(53)" 或完整 "铁物3242(53)"
    class_digits_pattern = re.compile(r'(\d{4,6})\s*[\(（]?(\d+)[\)）]?')
    class_full_pattern = re.compile(r'([一-鿿]{1,3})(\d{4,6})')
    course_pattern = re.compile(r'([一-鿿]{3,}[^*\n\r]{1,})')

    # 先收集所有课程名
    # 从OCR完整文本中提取（比位置重组更可靠）
    all_course_names = set()
    for line in lines:
        # 课程名通常在包含"*"标记的行中
        if '*' in line:
            # 通过多个空格分割列
            columns = re.split(r'\s{2,}', line)
            for col_text in columns:
                col_text = col_text.strip().rstrip('*').rstrip('+')
                # 取纯中文部分
                if len(col_text) >= 6 and all('一' <= c <= '鿿' for c in col_text):
                    all_course_names.add(col_text)
                    print(f"    课程名候选: {col_text}")

    if not all_course_names:
        # 回退：尝试位置重组
        for col_idx, (x_left, x_right) in enumerate(col_boundaries):
            course_chinese = []
            for w in words:
                if x_left <= w["x"] <= x_right and w["y"] < row_boundaries[0][0]:
                    txt = w["text"].strip().rstrip('*').rstrip('+')
                    chinese_only = "".join(c for c in txt if '一' <= c <= '鿿')
                    if chinese_only:
                        course_chinese.append((w["x"], chinese_only))
            if course_chinese:
                course_chinese.sort()
                full_name = "".join(t for _, t in course_chinese)
                if len(full_name) >= 6:
                    all_course_names.add(full_name)

    if not all_course_names:
        print("    警告：未能检测到课程名，请手动输入")

    for col_idx, (x_left, x_right) in enumerate(col_boundaries):
        day_of_week = col_idx + 1  # 1=周一 ... 5=周五

        for row_idx, (y_top, y_bottom) in enumerate(row_boundaries):
            # 收集该格子内的所有words
            cell_words = [
                w for w in words
                if x_left <= w["x"] <= x_right
                and y_top <= w["y"] <= y_bottom
            ]
            if not cell_words:
                continue

            cell_text = " ".join(w["text"] for w in cell_words)

            # 查找班级名的数字部分（如 "3242(53)" 或 "3242"）
            digit_match = class_digits_pattern.search(cell_text)
            if not digit_match:
                # 也尝试完整模式
                full_match = class_full_pattern.search(cell_text)
                if not full_match:
                    continue
                class_name = full_match.group(1) + full_match.group(2)
            else:
                class_num = digit_match.group(1)
                # 找数字词的x位置
                digit_x = None
                digit_y = None
                for w in cell_words:
                    if class_num in w["text"]:
                        digit_x = w["x"]
                        digit_y = w["y"]
                        break

                # 找同y附近的中文词（在数字左边或上方）
                prefix = ""
                if digit_x:
                    # 先在同y区域找
                    for w in cell_words:
                        txt = w["text"]
                        if txt and all('一' <= c <= '鿿' for c in txt):
                            if w["x"] < digit_x and abs(digit_x - (w["x"] + w["w"])) < 60:
                                prefix = txt
                                break

                # 如果在同区域没找到，扩大搜索范围（同一列上方区域）
                if not prefix and digit_x and digit_y:
                    for w in words:
                        if x_left <= w["x"] <= x_right and abs(w["y"] - digit_y) < 20:
                            txt = w["text"]
                            if txt and all('一' <= c <= '鿿' for c in txt) and len(txt) <= 4:
                                if w["x"] < digit_x:
                                    prefix = txt
                                    break

                class_name = prefix + class_num

            # 验证班级名（应该有中文前缀和数字）
            if not re.match(r'[一-鿿]+\d{4,}', class_name):
                continue

            # 查找课程名：使用从完整文本中提取的课程名列表
            course_name = ""
            for cn in sorted(all_course_names, key=len, reverse=True):
                # 检查cell_text或cell内组装的文本
                if cn[:4] in cell_text or any(cn[:4] in w["text"] for w in cell_words):
                    course_name = cn
                    break
            if not course_name and all_course_names:
                course_name = list(all_course_names)[0]

            # 确定节次
            period_map = {0: "12", 1: "34", 2: "56", 3: "78", 4: "910"}
            period_str = period_map.get(row_idx, "")

            # 过滤误识别
            if not course_name or "实训" in course_name:
                continue

            entry = {
                "course_name": course_name,
                "class_name": class_name,
                "day_of_week": day_of_week,
                "periods": period_str,
                "weeks": "1-20",
                "teacher": "",
            }
            entries.append(entry)

    # 去重
    seen = set()
    unique = []
    for e in entries:
        key = (e["class_name"], e["day_of_week"], e["periods"])
        if key not in seen and e["course_name"]:
            seen.add(key)
            unique.append(e)

    unique.sort(key=lambda e: (e["class_name"], e["day_of_week"], e["periods"]))
    return unique


def _parse_text_only(full_text: str) -> List[Dict]:
    """纯文本解析（无位置信息时的回退方案）"""
    lines = [l.strip() for l in full_text.split("\n") if l.strip()]
    entries = []
    class_pattern = re.compile(r'([一-鿿]+)(\d{4,6})')
    period_pattern = re.compile(r'(\d{1,2})[/\-~](\d{1,2})|^\s*(\d{2})\s*$')

    current_period = ""
    for line in lines:
        pm = period_pattern.search(line)
        if pm:
            if pm.group(3):
                current_period = pm.group(3)
            elif pm.group(1) and pm.group(2):
                current_period = pm.group(1) + pm.group(2)

        for cm in class_pattern.finditer(line):
            class_name = cm.group(1) + cm.group(2)
            entry = {
                "course_name": "",
                "class_name": class_name,
                "day_of_week": 0,
                "periods": current_period,
                "weeks": "1-20",
                "teacher": "",
                "raw_line": line,
            }
            entries.append(entry)

    return entries


# ============================================================
# 主流程
# ============================================================

def ocr_schedule_image(image_path: str,
                       settings: Optional[Dict] = None,
                       output_json: Optional[str] = None) -> List[Dict]:
    """OCR识别课表图片的完整流程"""
    if settings is None:
        settings = {}

    ocr_config = settings.get("ocr", {})
    lang = ocr_config.get("lang", "chi_sim+eng")

    # 配置Tesseract
    tesseract_path = configure_tesseract(settings)
    if tesseract_path is None:
        print("⚠ Tesseract OCR 未找到!")
        print("  请在 config/settings.yaml 设置 ocr.tesseract_path")
        return []

    print(f"Tesseract: {tesseract_path}")
    print(f"语言: {lang}")

    # 预处理
    print("预处理图片...")
    preprocessed = preprocess_image(image_path)

    # OCR识别
    print("OCR识别中...")
    full_text, words = ocr_with_tesseract(preprocessed, tesseract_path, lang)

    # 解析
    print("解析课表结构...")
    entries = parse_schedule(full_text, words)

    # 保存
    if output_json is None:
        output_json = "output/schedule_ocr.json"

    result = {
        "source": image_path,
        "ocr_text": full_text,
        "entries": entries,
    }
    output_path = Path(output_json)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)

    print(f"\nOCR结果已保存: {output_path}")
    print(f"识别到 {len(entries)} 个排课条目")

    if entries:
        print("\n请核对以下识别结果：")
        for i, e in enumerate(entries):
            print(f"  {i+1}. {e['class_name']} "
                  f"周{e['day_of_week']} "
                  f"第{e['periods']}节 "
                  f"{e['course_name']}")

    return entries


def load_schedule_from_yaml(yaml_path: str = "config/schedule.yaml") -> List[Dict]:
    """从YAML加载课表"""
    import yaml
    with open(yaml_path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f).get("courses", [])


def get_schedule(use_ocr: bool = False,
                 image_path: Optional[str] = None,
                 yaml_path: str = "config/schedule.yaml",
                 settings: Optional[Dict] = None) -> List[Dict]:
    """获取排课数据的主入口"""
    if use_ocr and image_path:
        print("使用OCR识别课表图片...")
        entries = ocr_schedule_image(image_path, settings=settings)

        if entries:
            print(f"\n✓ OCR识别到 {len(entries)} 个排课条目")
            resp = input("是否使用OCR结果生成文档？(y/n，默认n): ").strip().lower()
            if resp == 'y':
                return entries

        # OCR结果不理想时，提供半自动填写模式
        print("\n切换到半自动模式：根据OCR识别的内容辅助填写课表。")
        schedule = interactive_schedule_builder(ocr_json="output/schedule_ocr.json")
        if schedule:
            # 保存为YAML
            _save_schedule_yaml(schedule, yaml_path)
            return schedule

        print("回退到YAML模式")

    print(f"从YAML加载课表: {yaml_path}")
    return load_schedule_from_yaml(yaml_path)


def interactive_schedule_builder(ocr_json: str = "output/schedule_ocr.json") -> List[Dict]:
    """
    交互式课表填写工具。
    读取OCR结果，展示识别到的班级和课程信息，让用户确认/修改。
    """
    import json

    # 读取OCR结果
    try:
        with open(ocr_json, "r", encoding="utf-8") as f:
            ocr_data = json.load(f)
    except FileNotFoundError:
        print("  未找到OCR结果文件")
        return []

    ocr_text = ocr_data.get("ocr_text", "")
    lines = [l.strip() for l in ocr_text.split("\n") if l.strip()]

    # 提取OCR中发现的信息
    class_pattern = re.compile(r'([一-鿿]+)(\d{4,6})')
    course_pattern = re.compile(r'([一-鿿]{4,}[^(*]{1,})')

    # 提取课程名候选
    course_candidates = set()
    for line in lines:
        matches = course_pattern.findall(line)
        for m in matches:
            name = m.strip().rstrip('*').rstrip('+')
            name = re.split(r'[\s（）()]+', name)[0]
            if len(name) >= 4 and not any(k in name for k in ['星期', '实训室', '教室', '节']):
                course_candidates.add(name)

    # 提取班级名
    class_candidates = []
    for line in lines:
        matches = class_pattern.findall(line)
        for m in matches:
            full_name = m[0] + m[1]
            if full_name not in class_candidates:
                class_candidates.append(full_name)

    print(f"\n  识别到的课程名候选: {course_candidates}")
    print(f"  识别到的班级名: {class_candidates}")
    print(f"\n  请根据课表图片手动确认排课信息。")
    print(f"  格式：课程名,班级名,星期(1-5),节次(如12/34/56/78)")
    print(f"  输入示例：特殊条件铁路货运组织,铁物3241,1,56")
    print(f"  输入空行结束。")

    schedule = []
    while True:
        line = input("  > ").strip()
        if not line:
            break

        parts = [p.strip() for p in line.split(",")]
        if len(parts) >= 3:
            entry = {
                "course_name": parts[0],
                "class_name": parts[1],
                "day_of_week": int(parts[2]),
                "periods": parts[3] if len(parts) > 3 else "",
                "weeks": parts[4] if len(parts) > 4 else "1-20",
                "teacher": parts[5] if len(parts) > 5 else "",
            }
            schedule.append(entry)
            print(f"    ✓ 已添加: {entry['class_name']} 周{entry['day_of_week']} 第{entry['periods']}节")

    return schedule


def _save_schedule_yaml(schedule: List[Dict], yaml_path: str):
    """保存排课数据为YAML"""
    import yaml
    data = {"courses": schedule}

    path = Path(yaml_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        yaml.dump(data, f, allow_unicode=True, default_flow_style=False)
    print(f"  课表已保存至: {yaml_path}")


if __name__ == "__main__":
    import yaml
    with open("config/settings.yaml", "r", encoding="utf-8") as f:
        settings = yaml.safe_load(f)

    entries = ocr_schedule_image("课表.jpg", settings=settings)
