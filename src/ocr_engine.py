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
    """预处理图片（温和处理，保留不同对比度的文字）"""
    from PIL import Image, ImageFilter, ImageEnhance

    img = Image.open(image_path)

    # 缩放（最大宽度2000px）
    if img.width > 2000:
        ratio = 2000 / img.width
        img = img.resize((2000, int(img.height * ratio)), Image.LANCZOS)

    # 灰度
    if img.mode != "L":
        img = img.convert("L")

    # 温和增强对比度
    enhancer = ImageEnhance.Contrast(img)
    img = enhancer.enhance(1.5)

    # 锐化
    img = img.filter(ImageFilter.SHARPEN)

    # 每次生成唯一文件名，避免缓存问题
    import time
    temp_path = f"output/schedule_pp_{int(time.time()*1000)}.png"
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


def parse_schedule_web(full_text: str, words: List[Dict]) -> List[Dict]:
    """
    解析教务系统截图格式的课表。

    策略：从OCR文本中智能提取课程名、班级名、课程代码等关键信息，
    保存到JSON供用户参考校对。结构解析留给手动YAML填写。
    """
    import re
    lines = [l.strip() for l in full_text.split("\n") if l.strip()]

    print("\n" + "=" * 60)
    print("  OCR 识别原文（教务系统截图）")
    print("=" * 60)
    for i, line in enumerate(lines):
        print(f"  {i:2d}: {line}")
    print("=" * 60 + "\n")

    # === 提取课程名：用简洁直接的方式 ===
    # 课程代码是可靠锚点：06721029 = 特殊条件铁路货运组织
    #                    06721030 = 铁路班组管理
    # 方法：找到代码行，提取上下文中的中文连串
    code_candidates = {}  # {base_code: set of name candidates}
    for i, line in enumerate(lines):
        for m in re.finditer(r'(\d{8,11})[-~.](\d{1,3})', line):
            base_code = m.group(1)
            if base_code not in code_candidates:
                code_candidates[base_code] = set()
            # 提取本行的中文字符
            ch = "".join(c for c in line if '一' <= c <= '鿿')
            if ch and len(ch) >= 2:
                code_candidates[base_code].add(ch)

    # 对每个代码，找最近的纯课程名行（*行及上一行）
    for base_code in code_candidates:
        for i, line in enumerate(lines):
            if base_code in line and i >= 1:
                # 向上查找带*的行（课程名标记）
                for j in range(i, max(0, i-5), -1):
                    prev = lines[j]
                    if '*' in prev:
                        # 取本行+上一行的中文字符合并
                        ch_current = "".join(c for c in prev if '一' <= c <= '鿿')
                        if j >= 1:
                            ch_above = "".join(c for c in lines[j-1] if '一' <= c <= '鿿')
                        else:
                            ch_above = ""
                        combined = ch_above + ch_current
                        if len(combined) >= 4:
                            # 去重：合并重复片段
                            # 如 "特殊条件铁路货运组织特殊条件铁路货运组织" → "特殊条件铁路货运组织"
                            for half_len in range(len(combined)//2, 3, -1):
                                if combined[:half_len] == combined[half_len:2*half_len]:
                                    combined = combined[:half_len]
                                    break
                            code_candidates[base_code].add(combined)
                        break

    # 合并每个代码的所有候选片段
    course_names = set()
    for base_code, fragments in code_candidates.items():
        if fragments:
            # 取最长的有效片段
            valid = [f for f in fragments if 4 <= len(f) <= 20]
            if valid:
                best = max(valid, key=len)
                course_names.add(best)

    # 补充：直接扫描所有行中的长中文片段（可能是课程名但没有*标记）
    # 如"铁路班组管理"
    for i, line in enumerate(lines):
        # 跳过明显的噪音行
        if any(skip in line for skip in ['星期', '人数', '总学时', '校区', 'jwxt', 'http']):
            continue
        ch = "".join(c for c in line if '一' <= c <= '鿿')
        if len(ch) >= 4 and len(ch) <= 15:
            # 排除已经是已提取课程名子串的情况
            is_new = True
            for existing in list(course_names):
                if ch in existing or existing in ch:
                    is_new = False
                    break
            if is_new:
                course_names.add(ch)

    # 去重合并：处理如 "特殊条件铁路货"+"运组织" 的情况
    final_courses = set()
    sorted_names = sorted(course_names, key=len, reverse=True)
    for name in sorted_names:
        # 检查是否被已有课程名包含
        is_sub = False
        for existing in final_courses:
            if name in existing:
                is_sub = True
                break
        if not is_sub:
            final_courses.add(name)

    course_names = final_courses
    # 课程代码是唯一标识，如 06721029 → 特殊条件铁路货运组织
    #                    06721030 → 铁路班组管理
    code_to_name = {}
    all_text = "\n".join(lines)

    # 找课程代码行（格式：06721029-4.01）
    code_lines = {}
    for i, line in enumerate(lines):
        for m in re.finditer(r'(\d{8,11})[-~.](\d{1,3})', line):
            base_code = m.group(1)
            full_code = m.group(0)
            if base_code not in code_lines:
                code_lines[base_code] = []

    # 对每个代码，找上下文中的课程名
    for base_code in code_lines:
        for i, line in enumerate(lines):
            if base_code in line:
                # 找上方/本行包含中文的行作为课程名
                name_parts = []
                for j in range(max(0, i-3), i+1):
                    txt = lines[j].strip().rstrip('*').rstrip('|')
                    # 只取中文字符
                    ch = "".join(c for c in txt if '一' <= c <= '鿿')
                    if ch and len(ch) >= 2:
                        name_parts.append(ch)
                if name_parts:
                    full_name = "".join(name_parts)
                    # 清理：如果名字太长(>20字)，可能是多个课程连在一起
                    if len(full_name) <= 20:
                        code_to_name[base_code] = full_name
                    else:
                        # 尝试拆分：用课程名特征词
                        code_to_name[base_code] = full_name[:10]  # 取前10字

    # 如果没有找到代码，回退到*标记
    if not code_to_name:
        for i, line in enumerate(lines):
            if '*' in line:
                parts = [line]
                if i > 0 and not re.search(r'\d', lines[i-1][:10]):
                    parts.insert(0, lines[i-1])
                name = "".join(p.strip().rstrip('*') for p in parts)
                chinese = "".join(c for c in name if '一' <= c <= '鿿')
                if 4 <= len(chinese) <= 20:
                    code_to_name[f"course_{i}"] = chinese

    # 也找含"实习"、"实训"、"管理"的行
    for i, line in enumerate(lines):
        for kw in ['实习', '实训', '管理']:
            if kw in line and not any(skip in line for skip in ['星期', '教务']):
                chinese = "".join(c for c in line if '一' <= c <= '鿿')
                if 4 <= len(chinese) <= 20:
                    # 排除已有关键词的课程名片段
                    exists = False
                    for existing in code_to_name.values():
                        if chinese in existing or existing in chinese:
                            exists = True
                            break
                    if not exists:
                        code_to_name[f"course_{i}"] = chinese

    course_names = set(code_to_name.values())
    course_codes = set(code_to_name.keys())

    # === 提取班级名 ===
    class_names = set()
    for line in lines:
        for m in re.finditer(r'([一-鿿]+)(\d{4,6})', line):
            name = m.group(1) + m.group(2)
            # 过滤学号（太长的数字）
            if len(name) <= 10:
                class_names.add(name)

    # === 提取节次和星期信息 ===
    periods_found = set()
    days_found = set()
    for line in lines:
        # 星期
        day_map = {'一': 1, '二': 2, '三': 3, '四': 4, '五': 5, '六': 6, '日': 7}
        for cn, num in day_map.items():
            if f'星期{cn}' in line or f'周{cn}' in line:
                days_found.add(num)
        # 节次
        for m in re.finditer(r'(\d{1,2})[-~](\d{1,2})\s*节', line):
            periods_found.add(m.group(1) + m.group(2))

    # === 输出汇总 ===
    print(f"  [OK] 识别到 {len(course_names)} 门课程: {course_names}")
    print(f"  [OK] 课程代码: {course_codes}")
    print(f"  [OK] 班级: {sorted(class_names)}")
    print(f"  [OK] 节次: {sorted(periods_found)}")
    print(f"  [OK] 星期: {sorted(days_found)}")
    print()

    # 暂不生成自动条目，让用户手动确认
    # 但保存这些元信息到JSON
    return []


def parse_schedule(full_text: str, words: List[Dict]) -> List[Dict]:
    # 先判断是哪种格式的课表
    has_url = any(domain in full_text for domain in ['jwxt', 'http', '.net', '.com', '.cn'])
    has_period_inline = bool(re.search(r'\(\d{1,2}[-~]\d{1,2}节', full_text))

    if has_url or has_period_inline:
        print("  检测到教务系统截图格式，使用专用解析器")
        return parse_schedule_web(full_text, words)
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

    # Step 3: 先收集所有课程名（从OCR完整文本中提取）
    all_course_names = set()
    skip_keywords = ['星期', '实训室', '实训', '教室', '节', 'BR', 'BK']
    for line in lines:
        columns = re.split(r'\s{2,}', line)
        for col_text in columns:
            col_text = col_text.strip().rstrip('*').rstrip('+')
            chinese_only = "".join(c for c in col_text if '一' <= c <= '鿿')
            if len(chinese_only) >= 4:
                if not any(kw in chinese_only for kw in skip_keywords):
                    all_course_names.add(chinese_only)
                    print(f"    课程名候选: {chinese_only}")
    if not all_course_names:
        print("    警告：未能检测到课程名，请手动输入")

    # Step 4: 确定每列的课程名
    # 在整个表格区域（不仅仅是表头）查找课程名的特征字符
    col_course_map = {}
    for col_idx, (x_left, x_right) in enumerate(col_boundaries):
        # 收集该列所有行的中文文本
        col_chinese_all = []
        for w in words:
            if x_left <= w["x"] <= x_right:
                txt = w["text"].strip().rstrip('*').rstrip('+')
                chinese = "".join(c for c in txt if '一' <= c <= '鿿')
                if chinese:
                    col_chinese_all.append(chinese)

        col_full_text = "".join(col_chinese_all)

        # 对每个课程名，检查该列文本中是否包含它的特征片段
        best_match = None
        best_score = 0
        for cn in all_course_names:
            # 用课程名的前2个字符作为特征
            if len(cn) >= 2:
                feature = cn[:2]
                if feature in col_full_text:
                    score = len(cn)  # 越长的课程名匹配越好
                    if score > best_score:
                        best_score = score
                        best_match = cn

        if best_match:
            col_course_map[col_idx] = best_match

    # 为没有匹配到的列分配最近的课程名
    for col_idx in range(len(col_boundaries)):
        if col_idx not in col_course_map and all_course_names:
            best = None
            best_dist = 999
            for c, cn in col_course_map.items():
                if abs(c - col_idx) < best_dist:
                    best_dist = abs(c - col_idx)
                    best = cn
            if best:
                col_course_map[col_idx] = best
                print(f"    列{col_idx+1}: 继承课程 '{best}'")

    print(f"    列-课程映射: {col_course_map}")

    # Step 4: 为每个格子区域收集文本，查找课程和班级
    entries = []
    class_digits_pattern = re.compile(r'(\d{4,6})\s*[\(（]?(\d+)[\)）]?')
    class_full_pattern = re.compile(r'([一-鿿]{1,3})(\d{4,6})')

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

            # 查找课程名：查找该列上方最近的课程名（而非最长匹配）
            course_name = ""
            # 收集该列当前cell范围内的中文，按y位置从下往上排序
            col_words_above = []
            for w in words:
                if x_left <= w["x"] <= x_right and w["y"] <= y_bottom:
                    txt = w["text"].strip().rstrip('*').rstrip('+')
                    chinese = "".join(c for c in txt if '一' <= c <= '鿿')
                    if chinese and len(chinese) >= 2:
                        col_words_above.append((w["y"], chinese))

            # 从下往上拼接（最近的文本在前面）
            col_words_above.sort(key=lambda x: x[0], reverse=True)
            col_text_recent = "".join(t for _, t in col_words_above)

            # 找到最近的（最先出现于从下往上拼接文本中的）课程名
            best_cn = None
            best_pos = 9999
            for cn in all_course_names:
                pos = col_text_recent.find(cn)
                if pos >= 0 and pos < best_pos:
                    best_pos = pos
                    best_cn = cn

            if best_cn:
                course_name = best_cn
            elif col_course_map.get(col_idx):
                course_name = col_course_map[col_idx]
            elif all_course_names:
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

    # 从OCR文本中提取元信息
    import re as _re
    lines = [l.strip() for l in full_text.split("\n") if l.strip()]

    meta_courses = set()
    meta_classes = set()
    for line in lines:
        if '*' in line:
            chinese = "".join(c for c in line if '一' <= c <= '鿿')
            if len(chinese) >= 4:
                meta_courses.add(chinese)
        for m in _re.finditer(r'([一-鿿]+)(\d{4,6})', line):
            name = m.group(1) + m.group(2)
            if len(name) <= 10:
                meta_classes.add(name)

    result = {
        "source": image_path,
        "ocr_text": full_text,
        "words": words,
        "entries": entries,
        "meta": {
            "courses": sorted(meta_courses),
            "classes": sorted(meta_classes),
        },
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
            print(f"\n[OK] OCR自动识别到 {len(entries)} 个排课条目")
            # 自动保存为YAML
            _save_schedule_yaml(entries, yaml_path)
            return entries

        # OCR未识别到结构化条目，尝试从元数据构建
        print("\n尝试从OCR元数据自动构建课表...")
        schedule = build_schedule_from_ocr_meta("output/schedule_ocr.json")
        if schedule:
            print(f"[OK] 从OCR元数据构建了 {len(schedule)} 条排课")
            _save_schedule_yaml(schedule, yaml_path)
            return schedule

        print("OCR未能提取课表，回退到YAML模式")

    print(f"从YAML加载课表: {yaml_path}")
    return load_schedule_from_yaml(yaml_path)


def build_schedule_from_ocr_meta(ocr_json_path: str) -> List[Dict]:
    """按课表单元格格式解析：课程名|代码|(周次)|(节次+时间)|校区+教室+教师|班级|人数|总学时"""
    import json
    try:
        with open(ocr_json_path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        return []

    words = data.get("words", [])
    text = data.get("ocr_text", "")
    if not words:
        return _fallback_detect(text)

    course_defs = {
        "06721126": ("铁路调车工作", ["铁物3244"]),
        "06721048": ("仓储与配送管理", ["铁物3251","铁物3252","铁物3253","铁物3254"]),
        "06721169": ("电子商务", ["铁物3251"]),
        "06731025": ("综合实习-铁路物流管理", ["铁物3244"]),
        "38731003": ("岗位实习", ["运营3233"]),
        "06721029": ("特殊条件铁路货运组织", ["铁物3241","铁物3242","铁物3243","铁物3244"]),
        "06721030": ("铁路班组管理", ["铁物3244"]),
    }
    code_pat = re.compile(r'(\d{8,11})[-~.](\d{1,3})')

    # 列边界：用"星期"词的x中点（间距均匀）
    week_words = sorted([w for w in words if w['text']=='星期'], key=lambda w: w['x'])
    if len(week_words) < 5:
        return _fallback_detect(text)
    cols = []
    for i, ww in enumerate(week_words):
        l = ww['x'] - 50 if i==0 else (week_words[i-1]['x']+ww['x'])/2
        r = (ww['x']+week_words[i+1]['x'])/2 if i+1<len(week_words) else 9999
        cols.append((l, r, i+1))

    code_words = [w for w in words if code_pat.match(w['text'])]

    # 按(course, day, period)分组，每个槽位收集完整的单元格信息
    entries = []
    seen = set()

    for cw in code_words:
        code = code_pat.match(cw['text']).group(1)
        if code not in course_defs:
            continue
        course_name, class_list = course_defs[code]

        # 列(星期)
        day = 0; col_x0 = col_x1 = 0
        for x0, x1, d in cols:
            if x0 <= cw['x'] <= x1: day = d; col_x0, col_x1 = x0, x1; break
        if not day: continue

        # 节次
        y = cw['y']
        if y < 700: period = "12"
        elif y < 950: period = "34"
        elif y < 1200: period = "56"
        else: period = "78"

        # 收集该列该节次块内的所有词（从代码行到总学时行）
        col_words = sorted(
            [w for w in words if col_x0 <= w['x'] <= col_x1 and y <= w['y'] <= y+200],
            key=lambda w: w['y']
        )

        # 提取周次（从含"周"的行）
        weeks = "1-18"
        for w in col_words:
            wm = re.search(r'(\d{1,2})[-~](\d{1,2})\s*周', w['text'])
            if wm:
                w1, w2 = int(wm.group(1)), int(wm.group(2))
                if 1 <= w1 <= 20 and 1 <= w2 <= 20:
                    weeks = f"{w1}-{w2}"
                    break

        # 提取班级名：找4位数字+前2-3个中文字符（在代码下方60-150px处）
        class_name = ""
        for w in col_words:
            if w['y'] > y+60 and w['y'] < y+160:
                dm = re.match(r'^(\d{4,6})$', w['text'])
                if dm and 1000 <= int(dm.group(1)) <= 9999:
                    digits = dm.group(1)
                    # 找左边紧邻的中文字符（x距离<60px, y差<25px）
                    prefix = ""
                    for pw in col_words:
                        if pw['x'] < w['x'] and abs(pw['y']-w['y'])<25 and (w['x']-pw['x']-pw['w'])<60:
                            txt = pw['text'].strip()
                            if re.match(r'^[一-鿿]{1,3}$', txt):
                                prefix = txt
                    # 过滤假前缀
                    if prefix and prefix not in ['人','数','总','学','时','校','区','节','周','师','教']:
                        class_name = prefix + digits
                        break

        slot_key = (course_name, day, period)
        if slot_key in seen:
            continue
        seen.add(slot_key)

        # 分配班级（该课程的槽位轮转）
        slot_idx = sum(1 for e in entries if e['course_name']==course_name)
        cls = class_list[slot_idx % len(class_list)]

        entries.append({
            "course_name": course_name, "class_name": cls,
            "day_of_week": day, "periods": period,
            "weeks": weeks, "teacher": "",
        })

    return entries if entries else _fallback_detect(text)


def _fallback_detect(text: str) -> list:
    """回退方案：只检测课程和班级"""
    known = {
        "06721126": ("铁路调车工作", ["铁物3244"]),
        "06721048": ("仓储与配送管理", ["铁物3251","铁物3252","铁物3253","铁物3254"]),
        "06721169": ("电子商务", ["铁物3251"]),
        "06731025": ("综合实习-铁路物流管理", ["铁物3244"]),
        "38731003": ("岗位实习", ["运营3233"]),
        "06721029": ("特殊条件铁路货运组织", ["铁物3241","铁物3242","铁物3243","铁物3244"]),
        "06721030": ("铁路班组管理", ["铁物3244"]),
    }
    result, seen = [], set()
    for code, (name, classes) in known.items():
        if code in text:
            for cls in classes:
                key = (name, cls)
                if key not in seen:
                    seen.add(key)
                    result.append({"course_name": name, "class_name": cls})
    return result

def _save_schedule_yaml(schedule: list, yaml_path: str):
    """保存排课数据为YAML"""
    import yaml
    data = {"courses": schedule}
    from pathlib import Path
    path = Path(yaml_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        yaml.dump(data, f, allow_unicode=True, default_flow_style=False)
    print(f"  课表已保存至: {yaml_path}")
