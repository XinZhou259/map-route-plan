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

# 这些开头的行是说明性文字，不是地点
NOISE_PREFIXES = ("备注", "注意", "提示", "小贴士", "预算", "花费", "费用", "天气", "打包",
                  "note", "notes", "tips", "tip", "budget", "reminder")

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
    for raw in lines:
        line = (raw or "").strip()
        if not line:
            continue

        if _is_day_heading(line):
            current = DayPlan(label=line, stops=[])
            itinerary.days.append(current)
            continue

        if current is None:
            # 第一天标题之前的内容：首行当作行程标题，其余留给页面参考
            if not itinerary.title:
                itinerary.title = line
            else:
                itinerary.unparsed.append(line)
            continue

        places = extract_places(line)
        if places:
            current.stops.extend(places)
        else:
            itinerary.unparsed.append(f"{current.label}｜{line}")

    return itinerary.cleaned()


def _is_day_heading(line):
    return any(p.match(line) for p in DAY_PATTERNS)


def extract_places(line):
    """把一行文字拆成 0..n 个地点名"""
    places = []
    for fragment in FRAGMENT_SEP.split(line):
        place = _extract_place(fragment)
        if place:
            places.append(place)
    return places


def _extract_place(fragment):
    text = _strip_prefixes(fragment)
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
    candidates = [c for c in LATIN_PHRASE.findall(text) if _looks_like_name(c)]
    if candidates:
        return max(candidates, key=len).strip(" ,.-")
    if len(text) <= MAX_CJK_PLACE_LEN and not text.endswith("。"):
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
    return not re.search(r"[A-Za-z一-鿿]", text)


def _has_cjk(text):
    return bool(CJK.search(text))


def _looks_like_name(candidate):
    candidate = candidate.strip(" ,.-")
    return len(candidate) >= 3 and candidate[0].isupper()
