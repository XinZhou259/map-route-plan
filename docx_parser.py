# -*- coding: utf-8 -*-
"""
把行程文档（.docx / .txt / .md）按规则解析成 Itinerary。

规则解析必然有识别不准的时候，所以定位是"给页面提供一份初稿"：
解析结果会在页面上以可编辑文本呈现，用户确认/改完再去生成地图。
没能识别成地点的行不会被丢掉，收进 Itinerary.unparsed 供页面展示。

识别规则（详见 ARCHITECTURE.md）：
- 天标题：`Day 3`、`第3天`、`D3` 开头的行
- 一行内的多个地点：用 → -> 、 ; 等分隔符切开
- 行首的序号 / 时间 / 上午下午等前缀会被剥掉，括号里的备注会被去掉
- 中文为主的行优先抽取里面的英文专名（境外行程文档几乎都会保留英文地名）
"""
import re

from itinerary import DayPlan, Itinerary

DAY_PATTERNS = [
    re.compile(r"^\s*day\s*[-:：.]?\s*(\d+)", re.IGNORECASE),
    re.compile(r"^\s*d\s*(\d+)\s*[-:：.、）)]", re.IGNORECASE),
    re.compile(r"^\s*第\s*([0-9０-９一二三四五六七八九十]+)\s*[天日]"),
]

FRAGMENT_SEP = re.compile(r"→|-->|->|—>|=>|⇒|➡|▶|、|；|;")

BULLET_PREFIX = re.compile(r"^[\s\-–—*•·▪◦●○➤‣>》]+")
TIME_PREFIX = re.compile(
    r"^\(?\d{1,2}\s*[:：]\s*\d{2}\s*(?:[-–—~～至到]\s*\d{1,2}\s*[:：]\s*\d{2})?\s*\)?\s*[-–—]?\s*"
)
PERIOD_PREFIX = re.compile(
    r"^(上午|下午|中午|傍晚|晚上|早上|早晨|夜里|清晨|全天|白天|morning|afternoon|evening|night|am|pm)"
    r"\s*[:：,，]?\s*", re.IGNORECASE)
NUM_PREFIX = re.compile(r"^\(?\d{1,2}\s*[\.、)）]\s*")

LABEL_PREFIX = re.compile(
    r"^(?:地点|景点|位置|目的地|途经|停靠|stop|place|location)\s*[:：]\s*(.+)$", re.IGNORECASE)

PAREN = re.compile(r"[（(][^（()）]*[)）]")

LATIN_PHRASE = re.compile(r"[A-Za-z][A-Za-z0-9'’.\-]*(?:[ ,]+[A-Za-z0-9'’.\-]+)*")
CJK = re.compile(r"[㐀-鿿぀-ヿ]")
CJK_LABEL = re.compile(r"^[^:：]*[㐀-鿿][^:：]*[:：]")  # "方案 A：..." / "地址：..."

# 这些开头的行是说明性文字，不是地点
NOISE_PREFIXES = ("备注", "注意", "提示", "小贴士", "预算", "花费", "费用", "天气", "打包",
                  "note", "notes", "tips", "tip", "budget", "reminder",
                  "google maps search")

# 这些更像活动/餐食/流程动作，不应该被当成地名
ACTIVITY_PREFIXES = (
    "吃", "喝", "买", "逛", "拍照", "散步", "休息", "午餐", "晚餐", "早餐",
    "早饭", "午饭", "加油", "取车", "还车", "入住", "退房", "集合", "出发",
    "返回", "回酒店", "上车", "下车", "登船", "上船", "下船",
)

SECTION_HEADERS = (
    "住宿", "酒店", "备注", "注意", "提示", "小贴士", "餐食", "行程", "安排",
    "费用", "预算", "导航搜索词",
)

MAX_CJK_PLACE_LEN = 24   # 中文地名很少超过这个长度，更长的按叙述性文字处理
MIN_PLACE_LEN = 2


def parse_document(source, filename=""):
    """source: 文件路径或 file-like 对象；filename 用于判断格式（上传时路径不可用）"""
    name = (filename or getattr(source, "name", "") or str(source)).lower()
    if name.endswith(".docx"):
        lines = extract_docx_lines(source)
    else:
        lines = _read_plain_text(source).splitlines()
    return parse_lines(lines)


def extract_docx_lines(source):
    """按文档中的实际先后顺序取出段落和表格里的文字"""
    from docx import Document
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    doc = Document(source)
    lines = []
    for child in doc.element.body.iterchildren():
        tag = child.tag.split("}")[-1]
        if tag == "p":
            lines.append(Paragraph(child, doc).text)
        elif tag == "tbl":
            for row in Table(child, doc).rows:
                for cell in row.cells:
                    lines.extend(cell.text.splitlines())
    return lines


def _read_plain_text(source):
    if hasattr(source, "read"):
        data = source.read()
        return data.decode("utf-8", errors="replace") if isinstance(data, bytes) else data
    with open(source, "r", encoding="utf-8", errors="replace") as f:
        return f.read()


def parse_lines(lines):
    """核心解析逻辑，输入是纯文本行，方便单测"""
    itinerary = Itinerary()
    current = None
    day_lines = []
    nav_lines = []
    nav_mode = False
    nav_found = False

    def flush_day():
        nonlocal current, day_lines, nav_lines, nav_mode, nav_found
        if current is None:
            return

        source_lines = nav_lines if nav_found else day_lines
        for source_line in source_lines:
            places = extract_places(source_line)
            if places:
                current.stops.extend(places)
            else:
                itinerary.unparsed.append(f"{current.label}｜{source_line}")

        current = None
        day_lines = []
        nav_lines = []
        nav_mode = False
        nav_found = False

    for raw in lines:
        line = (raw or "").strip()
        if not line:
            continue

        if _is_day_heading(line):
            flush_day()
            current = DayPlan(label=line, stops=[])
            itinerary.days.append(current)
            day_lines = []
            nav_lines = []
            nav_mode = False
            nav_found = False
            continue

        if current is None:
            # 第一天标题之前的内容：首行当作行程标题，其余留给页面参考
            if not itinerary.title:
                itinerary.title = line
            else:
                itinerary.unparsed.append(line)
            continue

        day_lines.append(line)

        if _is_nav_heading(line):
            nav_found = True
            nav_mode = True
            payload = _nav_payload(line)
            if payload:
                nav_lines.append(payload)
            continue

        if nav_mode:
            # 导航清单后面紧跟的就是叙述性的时间安排，遇到它就收尾，不能一路吞到下一天
            if _is_section_header(line) or _is_narrative(line):
                nav_mode = False
                continue
            nav_lines.append(line)

    flush_day()

    return itinerary.cleaned()


def _is_day_heading(line):
    return any(p.match(line) for p in DAY_PATTERNS)


def _is_nav_heading(line):
    return "导航搜索词" in line


def _is_section_header(line):
    stripped = line.strip()
    if not stripped:
        return False
    head = re.split(r"[:：\s]", stripped, maxsplit=1)[0]
    return any(head.startswith(prefix) for prefix in SECTION_HEADERS)


def _is_narrative(line):
    """带时间点、或括号外是长句的中文行：是当天的安排描述，不是导航清单里的地名"""
    text = BULLET_PREFIX.sub("", line).strip()
    if TIME_PREFIX.match(text):
        return True
    outside = PAREN.sub("", text)
    if CJK_LABEL.match(outside):
        return True
    cjk_count = len(CJK.findall(outside))
    return "。" in outside or cjk_count > MAX_CJK_PLACE_LEN


def _nav_payload(line):
    parts = re.split(r"[:：]", line, maxsplit=1)
    if len(parts) == 2:
        return parts[1].strip()
    return ""


def extract_places(line):
    """把一行文字拆成 0..n 个地点名"""
    places = []
    for fragment in FRAGMENT_SEP.split(line):
        paren_names = _paren_names(fragment)
        if paren_names:
            places.extend(paren_names)
            continue
        place = _extract_place(fragment)
        if place:
            places.append(place)
    return places


def _paren_names(fragment):
    """中文叙述里括号标注的英文原名（"参观胡里海王宫 (Hulihe'e Palace)"）就是最准的搜索词"""
    text = _strip_prefixes(fragment)
    if not _has_cjk(PAREN.sub("", text)):
        return []
    names = []
    for inner in PAREN.findall(text):
        inner = inner[1:-1]
        if _has_cjk(inner):
            continue
        name = inner.strip(" \t,.;-—–")
        if _looks_like_name(name) and not _is_noise(name):
            names.append(name)
    return names


def _extract_place(fragment):
    text = _strip_prefixes(fragment)
    if text.rstrip().endswith((":", "：")):
        return None
    text = PAREN.sub("", text)
    text = text.strip(" \t,.;，。；、-—–")
    if not text:
        return None

    m = LABEL_PREFIX.match(text)
    if m:
        text = m.group(1).strip(" \t,.;，。；、-—–")

    if _is_noise(text):
        return None

    if not _has_cjk(text):
        return text if len(text) >= MIN_PLACE_LEN else None

    # 中英混排（"早餐 Alii Drive"）：只取里面的英文专名，中文动词/说明不要带进搜索词；
    # 取不到英文再看整行是否像个中文地名
    candidates = [c for c in LATIN_PHRASE.findall(text)
                  if _looks_like_name(c) and not _is_noise(c)]
    if candidates:
        return max(candidates, key=len).strip(" ,.-")

    if _looks_like_activity(text):
        return None

    if len(text) <= MAX_CJK_PLACE_LEN and "。" not in fragment:
        return text
    return None


def _strip_prefixes(text):
    """反复剥掉行首的项目符号 / 时间 / 时段 / 序号，直到没得剥"""
    text = text.strip()
    for _ in range(4):
        before = text
        for pattern in (BULLET_PREFIX, TIME_PREFIX, PERIOD_PREFIX, NUM_PREFIX):
            text = pattern.sub("", text, count=1).strip()
        if text == before:
            break
    return text


def _is_noise(text):
    lowered = text.lower()
    if lowered.startswith(NOISE_PREFIXES):
        return True
    if "google maps search" in lowered:
        return True
    return not re.search(r"[A-Za-z一-鿿]", text)


def _looks_like_activity(text):
    stripped = text.strip()
    if not stripped:
        return False
    if stripped.startswith(ACTIVITY_PREFIXES):
        return True
    if len(stripped) <= 8:
        return any(keyword in stripped for keyword in (
            "午餐", "晚餐", "早餐", "早饭", "午饭", "拍照", "散步", "休息",
            "吃饭", "喝咖啡", "咖啡", "甜点", "点心", "三明治", "汉堡", "沙拉",
        ))
    return False


def _has_cjk(text):
    return bool(CJK.search(text))


def _looks_like_name(candidate):
    candidate = candidate.strip(" ,.-")
    return len(candidate) >= 3 and candidate[0].isupper()
