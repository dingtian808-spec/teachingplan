# 授课计划自动生成工具

根据校历PDF和个人课表自动生成教学进度计划表（Word .docx）。

## 功能

- 解析校历PDF，自动构建学期日期映射表
- 从课表YAML配置中读取排课信息
- 自动匹配排课与校历日期，处理节假日和调休
- 为每门课程生成独立的 .docx 教学进度计划表

## 快速开始

### 1. 安装依赖

```bash
pip install -r requirements.txt
```

### 2. 配置课表

编辑 `config/schedule.yaml`，填写排课信息：

```yaml
courses:
  - course_name: "特殊条件铁路货运组织"
    class_name: "铁物3241"
    day_of_week: 1        # 周一=1, 周二=2, ..., 周日=7
    periods: "56"         # 节次（如"56"=5-6节,"12"=1-2节）
    weeks: "1-20"         # 周次范围
    teacher: "丁天"

  - course_name: "特殊条件铁路货运组织"
    class_name: "铁物3242"
    day_of_week: 1
    periods: "12"
    weeks: "1-20"
    teacher: "丁天"
```

### 3. 配置节假日（可选）

编辑 `config/holidays.yaml`，配置节假日和调休日期。

### 4. 运行

```bash
python src/main.py
```

生成的 .docx 文件在 `output/` 目录下。

## 项目结构

```
├── config/
│   ├── settings.yaml      # 学期基本设置（起始日期、周数等）
│   ├── holidays.yaml       # 节假日和调休配置
│   └── schedule.yaml       # 课表排课数据
├── src/
│   ├── main.py             # 主入口
│   ├── pdf_parser.py       # 校历PDF解析
│   ├── calendar_engine.py  # 日历查询引擎
│   ├── ocr_engine.py       # OCR识别（可选）
│   ├── schedule_matcher.py # 课表与校历匹配
│   ├── doc_generator.py    # .docx文档生成
│   └── utils.py            # 工具函数
├── output/                 # 生成的文件
└── requirements.txt
```

## 生成的表格格式

| 序号 | 周次 | 上课时间 | 学时 | 主要教学内容 | 作业 |
|------|------|----------|------|--------------|------|
| 1 | 1 | 铁物3241: 3月2日(一) 56<br>铁物3242: 3月2日(一) 12<br>铁物3243: 3月3日(二) 12<br>铁物3244: 3月2日(一) 78 | 2 | | |
| 2 | 2 | ... | 2 | | |

## OCR支持（可选）

如需从课表图片自动识别排课，需安装Tesseract OCR：
- Windows: https://github.com/UB-Mannheim/tesseract/wiki
- 安装时勾选中文简体语言包
- 然后运行：`python src/main.py --ocr --image 课表.jpg`
