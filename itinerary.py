# -*- coding: utf-8 -*-
"""
行程数据模型：与地图/API 无关的纯数据结构，是文档解析层和地图生成层之间的唯一契约。

Itinerary
  └─ days: [DayPlan]
       ├─ label: 这一天的标题（画在图片左上角）
       └─ stops: [地点名字]，已按访问顺序排好
"""
from dataclasses import dataclass, field
import re


def _as_list(value):
    """把可能被手动改坏的数据统一成列表。"""
    if value is None:
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, tuple):
        return list(value)
    if isinstance(value, set):
        return list(value)
    return [value]


_INLINE_PLACE = re.compile(
    r"[A-Za-z0-9][A-Za-z0-9'’.\-]*(?:[ ,/&]+[A-Za-z0-9'’.\-]+)*"
)


def _strip_inline_note(text):
    """把手工粘进来的说明尾巴去掉，只保留像地点名的部分。"""
    text = (text or "").strip()
    if not text:
        return text

    # 纯中文地名或纯英文地名都直接保留；只有混入说明文字时才尝试修剪。
    has_ascii = bool(re.search(r"[A-Za-z]", text))
    has_cjk = bool(re.search(r"[\u4e00-\u9fff]", text))
    if not (has_ascii and has_cjk):
        return text

    for marker in ("这是", "说明", "备注", "信息", "内容", "补充", "参考"):
        idx = text.find(marker)
        if idx > 0:
            return text[:idx].strip(" \t,.;，。；、-—–")

    candidates = [m.group(0).strip(" \t,.;，。；、-—–") for m in _INLINE_PLACE.finditer(text)]
    if candidates:
        return max(candidates, key=len)

    return text


@dataclass
class DayPlan:
    label: str
    stops: list = field(default_factory=list)

    def __post_init__(self):
        self.label = "" if self.label is None else str(self.label)
        self.stops = _as_list(self.stops)

    def cleaned(self):
        """去掉空白项和相邻重复项（同一地点连着出现两次画不出路线）"""
        result = []
        for s in _as_list(self.stops):
            if s is None:
                continue
            s = s.strip()
            if not s:
                continue
            if result and result[-1] == s:
                continue
            result.append(s)
        return DayPlan(label=self.label.strip(), stops=result)


@dataclass
class Itinerary:
    title: str = ""
    days: list = field(default_factory=list)
    # 解析文档时没能识别成地点的行，交给页面展示，方便用户手动补
    unparsed: list = field(default_factory=list)

    def __post_init__(self):
        self.title = "" if self.title is None else str(self.title)
        self.days = _as_list(self.days)
        self.unparsed = _as_list(self.unparsed)

    def cleaned(self):
        days = [d.cleaned() for d in _as_list(self.days)]
        title = self.title.strip() if isinstance(self.title, str) else str(self.title or "").strip()
        return Itinerary(title=title,
                         days=[d for d in days if d.stops],
                         unparsed=list(_as_list(self.unparsed)))


def _is_airport(name):
    return "airport" in name.lower() or "机场" in name


def apply_defaults(itinerary, start=None, end=None, region_hint=""):
    """
    生成前的统一加工：
    - start/end：每天默认的起点/终点（比如酒店）。当天首/末地点不是它时自动补上，
      适合"每天从酒店出发、晚上回酒店"这种常见行程。
    - region_hint：拼在每个地点搜索词后面，避免同名地点被定位到别的城市/州。
    """
    start = (start or "").strip()
    end = (end or "").strip()
    hint = (region_hint or "").strip()

    def with_hint(name):
        if not hint or hint.lower() in name.lower():
            return name
        return f"{name}, {hint}"

    days = []
    for day in itinerary.cleaned().days:
        stops = list(_as_list(day.stops))
        # 抵达日从机场出发、离开日在机场结束，不应再补酒店
        if start and stops[0] != start and not _is_airport(stops[0]):
            stops.insert(0, start)
        departs = len(stops) > 1 and _is_airport(stops[-1])
        if end and stops[-1] != end and not departs:
            stops.append(end)
        days.append(DayPlan(label=day.label, stops=[with_hint(s) for s in stops]))

    return Itinerary(title=itinerary.title, days=days, unparsed=list(_as_list(itinerary.unparsed)))


def to_text(itinerary):
    """序列化成人可读、可编辑的纯文本（页面上的确认编辑框、以及保存草稿都用这个格式）"""
    blocks = []
    for day in _as_list(itinerary.days):
        lines = [f"# {day.label}"] + list(_as_list(day.stops))
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks)


def from_text(text):
    """to_text 的逆操作。`# ` 开头的行是当天标题，其余非空行按顺序当作地点。"""
    days = []
    current = None
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("#"):
            current = DayPlan(label=line.lstrip("#").strip(), stops=[])
            days.append(current)
            continue
        if current is None:
            current = DayPlan(label=f"Day {len(days) + 1}", stops=[])
            days.append(current)
        current.stops.append(_strip_inline_note(line))
    return Itinerary(days=days).cleaned()
