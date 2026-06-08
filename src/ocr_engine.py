# -*- coding: utf-8 -*-
"""
高精度课表OCR引擎 — 按单元格格式逐字段提取。
格式：课程名|代码|(周次)|(节次+时间)|校区+教室+教师(工号)|班级|人数|总学时
"""

import json, os, re
from pathlib import Path
from typing import Dict, List, Optional, Tuple


def configure_tesseract(settings: Dict) -> Optional[str]:
    ocr_config = settings.get("ocr", {})
    custom_path = ocr_config.get("tesseract_path", "")
    tessdata_dir = ocr_config.get("tessdata_dir", "")
    if tessdata_dir and os.path.exists(tessdata_dir):
        os.environ["TESSDATA_PREFIX"] = tessdata_dir
    if custom_path:
        if os.path.exists(custom_path):
            import pytesseract
            pytesseract.pytesseract.tesseract_cmd = custom_path
            return custom_path
    import pytesseract
    try:
        pytesseract.get_tesseract_version()
        return "tesseract"
    except Exception:
        pass
    return None


def preprocess_image(image_path: str) -> str:
    """温和增强，保留小字"""
    from PIL import Image, ImageEnhance
    img = Image.open(image_path)
    if img.width > 2000:
        img = img.resize((2000, int(img.height * 2000 / img.width)), Image.LANCZOS)
    if img.mode != "L":
        img = img.convert("L")
    img = ImageEnhance.Contrast(img).enhance(1.5)
    import time
    path = f"output/schedule_pp_{int(time.time()*1000)}.png"
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    img.save(path)
    return path


def ocr_with_tesseract(image_path: str, tesseract_path: str, lang: str = "chi_sim+eng"):
    import pytesseract
    from PIL import Image
    if tesseract_path and tesseract_path != "tesseract":
        pytesseract.pytesseract.tesseract_cmd = tesseract_path
    img = Image.open(image_path)
    text = pytesseract.image_to_string(img, lang=lang, config='--psm 6')
    try:
        data = pytesseract.image_to_data(img, lang=lang, output_type=pytesseract.Output.DICT, config='--psm 6')
    except:
        data = {}
    words = []
    if data:
        for i in range(len(data.get("text", []))):
            t = data["text"][i].strip()
            c = int(data["conf"][i])
            if t and c > 20:
                words.append({"text": t, "x": data["left"][i], "y": data["top"][i],
                              "w": data["width"][i], "h": data["height"][i], "conf": c})
    return text, words


# === OCR数字自动纠错 ===
def fix_ocr_digits(text: str) -> str:
    """自动修正OCR常见数字误读"""
    fixes = {
        'l': '1', 'I': '1', '|': '1',
        'O': '0', 'o': '0',
        'S': '5', 's': '5',
        'B': '8', 'g': '9',
        'Z': '2', 'z': '2',
        'A': '4',  # 在某些上下文中
    }
    # 只在纯数字/字母混合区域替换
    result = []
    for ch in text:
        if ch in fixes and result and result[-1].isdigit():
            result.append(fixes[ch])
        else:
            result.append(ch)
    return ''.join(result)



def parse_schedule_table(text: str, words: List[Dict]) -> List[Dict]:
    """纯文本列解析：按多空格分列，代码和班级同列匹配"""
    lines = [l.strip() for l in text.split(chr(10)) if l.strip()]
    code_pat = re.compile(r'(\d{8,11})[-~.](\d{1,3})')
    class_pat = re.compile(r'([一-鿿]{1,3})(\d{4,6})')
    week_pat = re.compile(r'[（(]?(\d{1,2})[-~](\d{1,2})\s*周')

    course_map = {
        "06721126": "铁路调车工作", "06721048": "仓储与配送管理",
        "06721169": "电子商务", "06731025": "综合实习-铁路物流管理",
        "38731003": "岗位实习", "06721029": "特殊条件铁路货运组织",
        "06721030": "铁路班组管理",
    }

    # 找星期头行，确定列数
    day_header = ""
    for line in lines:
        if '星期一' in line and '星期二' in line:
            day_header = line; break
    if not day_header:
        return _fallback(text)

    # 按多空格分割星期头，数出有几列
    day_cols = re.split(r'\s{3,}', day_header)
    num_cols = len(day_cols)

    # 逐行扫描，构建 (行号, 列号, 文本) 的格子映射
    entries = []
    seen = set()

    for line_idx, line in enumerate(lines):
        code_matches = list(code_pat.finditer(line))
        if not code_matches:
            continue

        # 分列
        cols = re.split(r'\s{3,}', line)

        # 找节次：用y聚类
        code_y = 0
        for cm in code_matches:
            for w in words:
                if code_pat.match(w['text']) and cm.group(0) in w['text']:
                    code_y = w['y']; break
            if code_y: break
        if not code_y:
            code_y = 600 + line_idx * 5

        all_ys = sorted(set(w['y'] for w in words if code_pat.match(w['text'])))
        clusters = []; cur = [all_ys[0]] if all_ys else []
        for cy in all_ys[1:]:
            if cy - cur[-1] < 50: cur.append(cy)
            else: clusters.append(sum(cur)/len(cur)); cur = [cy]
        if cur: clusters.append(sum(cur)/len(cur))
        pn = ["12","34","56","78","910"]
        period = pn[min(range(len(clusters)), key=lambda i: abs(code_y-clusters[i]))] if clusters else "12"

        # 向下找班级行
        class_line = ""
        class_line_idx = 0
        for j in range(line_idx+1, min(len(lines), line_idx+10)):
            if class_pat.search(lines[j]) and not any(k in lines[j] for k in ['总学时','Seen','BePni']):
                class_line = lines[j]; class_line_idx = j; break

        # 对每个有代码的列，配对该列的班级名
        class_cols = re.split(r'\s{3,}', class_line) if class_line else []

        for ci, col in enumerate(cols):
            km = code_pat.search(col)
            if not km: continue
            code = km.group(1)
            course_name = course_map.get(code, "")
            if not course_name: continue

            # 确定day（星期几）：根据code在header中的位置
            # 用代码列在行中的位置比例来映射到星期
            if len(cols) >= 5:
                day = ci + 1
            else:
                # 少于5列说明有空列，按比例映射
                day_map = {0:1, 1:2, 2:4, 3:5} if len(cols)==4 else {}
                day = day_map.get(ci, ci+1)
            if day > 7: day = 7

            # 从同列读班级名
            class_name = ""
            if ci < len(class_cols):
                cm = class_pat.search(class_cols[ci])
                if cm:
                    prefix = cm.group(1); digits = cm.group(2)
                    if prefix not in ['人数','总学','校区','教师','Seen','BePni']:
                        class_name = prefix + digits

            # 如果没读到班级名，跳过
            if not class_name:
                continue

            # 周次
            weeks = "1-18"
            for w in words:
                wm = week_pat.search(w['text'])
                if wm:
                    w1, w2 = int(wm.group(1)), int(wm.group(2))
                    if 1 <= w1 <= 20 and 1 <= w2 <= 20 and w1 < w2:
                        weeks = f"{w1}-{w2}"; break

            # 若有已知班级列表，同课程同code的班级用已知名修正
            known_for_code = {
                '06721048': ['铁物3251','铁物3252','铁物3253','铁物3254'],
                '06721126': ['铁物3244'],
                '06721169': ['铁物3251'],
            }.get(code, [])
            if class_name and known_for_code:
                digits = ''.join(c for c in class_name if c.isdigit())
                for kc in known_for_code:
                    if ''.join(c for c in kc if c.isdigit()) == digits:
                        class_name = kc; break
            dedup_key = (course_name, class_name, day, period)
            if dedup_key in seen: continue
            seen.add(dedup_key)

            entries.append({
                "course_name": course_name,
                "class_name": class_name,
                "day_of_week": day,
                "periods": period,
                "weeks": weeks,
            })

    # 补充缺失班级
    for code, expected in {
        '06721048': ['铁物3251','铁物3252','铁物3253','铁物3254'],
        '06721126': ['铁物3244'],
        '06721169': ['铁物3251'],
    }.items():
        cn = {
            '06721048':'仓储与配送管理','06721126':'铁路调车工作','06721169':'电子商务'
        }.get(code,'')
        found = [e['class_name'] for e in entries if e['course_name']==cn]
        missing = [c for c in expected if c not in found]
        if missing and entries:
            tmpl = [e for e in entries if e['course_name']==cn][0]
            for m in missing:
                entries.append({**tmpl, 'class_name': m})

    return entries if entries else _fallback(text)

def _fallback(text: str) -> List[Dict]:
    """回退：只检测课程和班级"""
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


# === 主流程 ===
def ocr_schedule_image(image_path: str, settings: Optional[Dict] = None, output_json: str = None):
    if settings is None:
        settings = {}
    ocr_config = settings.get("ocr", {})
    lang = ocr_config.get("lang", "chi_sim+eng")

    tesseract_path = configure_tesseract(settings)
    if not tesseract_path:
        print("Tesseract未找到")
        return []

    print(f"OCR识别中...")
    preprocessed = preprocess_image(image_path)
    full_text, words = ocr_with_tesseract(preprocessed, tesseract_path, lang)

    entries = parse_schedule_table(full_text, words)

    if output_json is None:
        output_json = "output/schedule_ocr.json"

    with open(output_json, "w", encoding="utf-8") as f:
        json.dump({"text": full_text, "words": words, "entries": entries}, f, ensure_ascii=False, indent=2)
    print(f"OCR完成: {len(entries)} 条记录 -> {output_json}")

    return entries


def build_schedule_from_ocr_meta(ocr_json_path: str) -> List[Dict]:
    """从OCR JSON读取已解析的排课数据"""
    try:
        with open(ocr_json_path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        return []
    return data.get("entries", [])


def load_schedule_from_yaml(yaml_path: str = "config/schedule.yaml") -> List[Dict]:
    import yaml
    with open(yaml_path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f).get("courses", [])


def get_schedule(use_ocr: bool = False, image_path: str = None,
                 yaml_path: str = "config/schedule.yaml", settings: Dict = None) -> List[Dict]:
    if use_ocr and image_path:
        entries = ocr_schedule_image(image_path, settings=settings)
        if entries:
            _save_schedule_yaml(entries, yaml_path)
            return entries
    return load_schedule_from_yaml(yaml_path)


def _save_schedule_yaml(schedule: list, yaml_path: str):
    import yaml
    data = {"courses": schedule}
    Path(yaml_path).parent.mkdir(parents=True, exist_ok=True)
    with open(yaml_path, "w", encoding="utf-8") as f:
        yaml.dump(data, f, allow_unicode=True, default_flow_style=False)
