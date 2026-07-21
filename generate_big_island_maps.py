# -*- coding: utf-8 -*-
"""
生成夏威夷大岛 7 天行程每天的驾车路线图（按行程原有顺序，不重新排序——
因为这份行程已经是人工规划好的顺序，包括 Day3/Day6 特意设计的去程返程路线）。
输出：output/day1.png ... output/day7.png
"""
import os
import time

import core
from big_island_itinerary import DAYS, VIEWBOX

OUT_DIR = "output"
os.makedirs(OUT_DIR, exist_ok=True)

place_cache = {}


def get_place(name):
    if name not in place_cache:
        lat, lon, display = core.geocode(name, viewbox=VIEWBOX)
        place_cache[name] = {"lat": lat, "lon": lon, "display_name": display}
        time.sleep(1.1)
    return place_cache[name]


for day_idx, day in enumerate(DAYS, start=1):
    print(f"\n===== {day['label']} =====")
    stops_raw = day["stops"]

    coords = []
    for name in stops_raw:
        p = get_place(name)
        coords.append((p["lat"], p["lon"]))
        print(f"  地点: {name} -> ({p['lat']:.4f}, {p['lon']:.4f})")

    print("  正在获取实际驾车路线...")
    route_points, dist_m, dur_s = core.get_route_geometry(coords)
    print(f"  总距离: {core.format_distance(dist_m)}  总时长: {core.format_duration(dur_s)}")

    # 同一天里可能重复经过同一地点（比如起点=终点=酒店），显示名去掉逗号后的详细地址部分
    display_names = []
    seen_count = {}
    for name in stops_raw:
        short = name.split(",")[0]
        seen_count[short] = seen_count.get(short, 0) + 1
        display_names.append(short)

    stops = [
        {"lat": coords[i][0], "lon": coords[i][1], "name": display_names[i], "order": i + 1}
        for i in range(len(coords))
    ]

    out_path = os.path.join(OUT_DIR, f"day{day_idx}.png")
    core.render_map(stops, route_points, out_path, title=day["label"])
    print(f"  已保存: {out_path}")

print("\n全部完成。")
