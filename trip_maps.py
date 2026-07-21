# -*- coding: utf-8 -*-
"""
批量生成层：Itinerary -> 每天一张路线图。页面（app.py）和命令行（generate_maps.py）共用这一层。

单天失败（地名查不到、路线算不出来）不会中断整趟行程，错误记在对应的 DayResult 上，
其余天照常出图。
"""
import os
from dataclasses import dataclass, field

import core


@dataclass
class DayResult:
    index: int
    label: str
    stops: list = field(default_factory=list)      # [{"name":, "order":, "lat":, "lon":}]
    image_path: str = ""
    distance_m: float = 0.0
    duration_s: float = 0.0
    error: str = ""

    @property
    def ok(self):
        return not self.error


class PlaceCache:
    """同一个地名在多天里反复出现（酒店、机场），缓存一下省接口调用"""

    def __init__(self, viewbox=None):
        self.viewbox = viewbox
        self._cache = {}

    def get(self, name):
        if name not in self._cache:
            lat, lon, display = core.geocode(name, viewbox=self.viewbox)
            self._cache[name] = {"lat": lat, "lon": lon, "display_name": display}
        return self._cache[name]


def short_name(name):
    """搜索词里的地区提示（", Hawaii" 之类）不用画到图上"""
    return name.split(",")[0].strip() or name


def generate_day_maps(itinerary, out_dir, optimize=False, viewbox=None,
                      cache=None, progress_cb=None):
    """
    optimize=False 时严格按文档里的先后顺序画（行程通常已经是人工排好的）；
    True 则固定当天首尾、重排中间点，按驾车时间最短优化。
    """
    os.makedirs(out_dir, exist_ok=True)
    cache = cache or PlaceCache(viewbox=viewbox)
    results = []
    total = len(itinerary.days)

    for i, day in enumerate(itinerary.days, start=1):
        if progress_cb:
            progress_cb(i, total, day.label)
        results.append(_generate_one_day(i, day, out_dir, optimize, cache))

    return results


def _generate_one_day(index, day, out_dir, optimize, cache):
    result = DayResult(index=index, label=day.label)
    if len(day.stops) < 2:
        result.error = "这一天不足 2 个地点，画不出路线"
        return result

    try:
        coords = []
        for name in day.stops:
            p = cache.get(name)
            coords.append((p["lat"], p["lon"]))

        names = list(day.stops)
        if optimize:
            names, coords = _optimize(names, coords)

        route_points, dist_m, dur_s = core.get_route_geometry(coords)
    except core.RouteError as e:
        result.error = str(e)
        return result
    except Exception as e:  # 网络抖动、接口异常等，单天失败不影响其它天
        result.error = f"{type(e).__name__}: {e}"
        return result

    result.stops = [
        {"lat": coords[i][0], "lon": coords[i][1], "name": short_name(names[i]), "order": i + 1}
        for i in range(len(coords))
    ]
    result.image_path = os.path.join(out_dir, f"day{index}.png")
    result.distance_m = dist_m
    result.duration_s = dur_s
    core.render_map(result.stops, route_points, result.image_path, title=day.label)
    return result


def _optimize(names, coords):
    """首尾固定、重排中间点；首尾是同一地点时按环线处理"""
    is_loop = len(coords) > 2 and names[0] == names[-1]
    if is_loop:
        uniq_names, uniq_coords = names[:-1], coords[:-1]
        mode, start_idx, end_idx = "loop", 0, None
    else:
        uniq_names, uniq_coords = names, coords
        mode, start_idx, end_idx = "fixed_both", 0, len(coords) - 1

    durations, _ = core.build_duration_matrix(uniq_coords)
    order, _ = core.solve_order(durations, len(uniq_coords), mode=mode,
                                start_idx=start_idx, end_idx=end_idx)
    return [uniq_names[i] for i in order], [uniq_coords[i] for i in order]


def summarize(results):
    ok = [r for r in results if r.ok]
    return {
        "days": len(results),
        "ok": len(ok),
        "failed": len(results) - len(ok),
        "total_distance_m": sum(r.distance_m for r in ok),
        "total_duration_s": sum(r.duration_s for r in ok),
    }
