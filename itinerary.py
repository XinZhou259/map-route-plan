# -*- coding: utf-8 -*-
"""
行程数据模型：与地图/API 无关的纯数据结构，是文档解析层和地图生成层之间的唯一契约。

Itinerary
  └─ days: [DayPlan]
       ├─ label: 这一天的标题（画在图片左上角）
       └─ stops: [地点名字]，已按访问顺序排好
"""
from dataclasses import dataclass, field


@dataclass
class DayPlan:
    label: str
    stops: list = field(default_factory=list)

    def cleaned(self):
        """去掉空白项和相邻重复项（同一地点连着出现两次画不出路线）"""
        result = []
        for s in self.stops:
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

    def cleaned(self):
        days = [d.cleaned() for d in self.days]
        return Itinerary(title=self.title.strip(),
                         days=[d for d in days if d.stops],
                         unparsed=list(self.unparsed))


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
        stops = list(day.stops)
        if start and stops[0] != start:
            stops.insert(0, start)
        if end and stops[-1] != end:
            stops.append(end)
        days.append(DayPlan(label=day.label, stops=[with_hint(s) for s in stops]))

    return Itinerary(title=itinerary.title, days=days, unparsed=list(itinerary.unparsed))


def to_text(itinerary):
    """序列化成人可读、可编辑的纯文本（页面上的确认编辑框、以及保存草稿都用这个格式）"""
    blocks = []
    for day in itinerary.days:
        lines = [f"# {day.label}"] + list(day.stops)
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
        current.stops.append(line)
    return Itinerary(days=days).cleaned()
