# -*- coding: utf-8 -*-
"""
批量生成层：Itinerary -> 每天一张路线图。页面（app.py）和命令行（generate_maps.py）共用这一层。

单天失败（地名查不到、路线算不出来）不会中断整趟行程，错误记在对应的 DayResult 上，
其余天照常出图。
"""
import os
import statistics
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
    legs: list = field(default_factory=list)       # 第 i 段 = stops[i] -> stops[i+1]：{"distance_m", "duration_s"}
    error: str = ""
    note: str = ""

    @property
    def ok(self):
        return not self.error


MAP_WIDTH, MAP_HEIGHT = 1200, 900   # 路线图本身的像素尺寸，下面另拼编号对照表（trip_report 按这个高度裁掉对照表）

OUTLIER_KM = 300          # 离整趟行程中心超过这个距离的地点，怀疑是搜到了同名的别处
NEAR_BOX_DEG = 1.5        # 重新搜索时偏向的范围（行程中心 ± 这么多度）


class PlaceCache:
    """同一个地名在多天里反复出现（酒店、机场），缓存一下省接口调用。
    页面会把它放进 session 跨多次生成复用：查到的结果一直留着，查不到的只在本次生成内记住
    （可能只是网络抖动），下次生成会重试。"""

    def __init__(self, viewbox=None):
        self.viewbox = viewbox
        self._cache = {}
        self._errors = {}

    def forget_errors(self):
        self._errors.clear()

    def get(self, name):
        if name in self._errors:
            raise self._errors[name]
        if name not in self._cache:
            try:
                lat, lon, display = core.geocode(name, viewbox=self.viewbox)
            except core.RouteError as e:
                self._errors[name] = e
                raise
            self._cache[name] = {"lat": lat, "lon": lon, "display_name": display}
        return self._cache[name]

    def fix_outliers(self, names):
        """同名地点（"Rainbow Falls" 夏威夷和华盛顿州都有）可能被搜到别处：先把全部地点查一遍，
        离行程中心太远的在中心附近重搜，结果更近才替换（真在远处的唯一地点不受影响）"""
        found = {}
        for name in dict.fromkeys(names):
            try:
                found[name] = self.get(name)
            except core.RouteError:
                pass
        if len(found) < 3:
            return
        lat_c = statistics.median(p["lat"] for p in found.values())
        lon_c = statistics.median(p["lon"] for p in found.values())
        box = (lon_c - NEAR_BOX_DEG, lat_c - NEAR_BOX_DEG, lon_c + NEAR_BOX_DEG, lat_c + NEAR_BOX_DEG)

        for name, p in found.items():
            old_m = _haversine_distance(p["lat"], p["lon"], lat_c, lon_c)
            if old_m <= OUTLIER_KM * 1000:
                continue
            try:
                lat, lon, display = core.geocode(name, viewbox=box, restrict=True)
            except core.RouteError:
                continue
            if _haversine_distance(lat, lon, lat_c, lon_c) < old_m:
                self._cache[name] = {"lat": lat, "lon": lon, "display_name": display}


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
    cache.forget_errors()
    cache.fix_outliers([name for day in itinerary.days for name in day.stops])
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
        for pos, name in enumerate(day.stops, start=1):
            try:
                p = cache.get(name)
            except core.RouteError as e:
                result.error = f"{day.label} 第{pos}个地点「{name}」：{e}"
                return result
            coords.append((p["lat"], p["lon"]))

        names = list(day.stops)
        if optimize:
            names, coords = _optimize(names, coords)

        try:
            route_points, dist_m, dur_s, legs = core.get_route_geometry(coords)
        except core.RouteError as e:
            if _is_no_route_error(str(e)):
                route_points = coords
                legs = []
                for a, b in zip(coords, coords[1:]):
                    leg_m = _haversine_distance(a[0], a[1], b[0], b[1])
                    legs.append((leg_m, _estimate_drive_duration(leg_m)))
                dist_m = sum(m for m, _ in legs)
                dur_s = sum(s for _, s in legs)
                result.note = "OSRM 没有可驾车路线，已改用直线段绘图和估算距离/时长"
            else:
                raise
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
    result.legs = [{"distance_m": m, "duration_s": s} for m, s in legs]
    for stop, leg in zip(result.stops[1:], result.legs):
        stop["leg_distance_m"] = leg["distance_m"]
        stop["leg_duration_s"] = leg["duration_s"]
    result.image_path = os.path.join(out_dir, f"day{index}.png")
    result.distance_m = dist_m
    result.duration_s = dur_s
    core.render_map(result.stops, route_points, result.image_path,
                    width=MAP_WIDTH, height=MAP_HEIGHT, title=day.label)
    return result


def _is_no_route_error(message):
    lowered = (message or "").lower()
    return "noroute" in lowered or "impossible route between points" in lowered


def _estimate_drive_duration(distance_m, kmh=40.0):
    """直线降级时的粗略时长估算，默认按 40 km/h。"""
    if distance_m <= 0:
        return 0.0
    return distance_m / (kmh * 1000 / 3600)


def _haversine_distance(lat1, lon1, lat2, lon2):
    from math import asin, cos, radians, sin, sqrt

    r = 6371000.0
    dlat = radians(lat2 - lat1)
    dlon = radians(lon2 - lon1)
    a = sin(dlat / 2) ** 2 + cos(radians(lat1)) * cos(radians(lat2)) * sin(dlon / 2) ** 2
    return 2 * r * asin(sqrt(a))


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
