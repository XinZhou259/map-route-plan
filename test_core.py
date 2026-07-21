# -*- coding: utf-8 -*-
import core

VIEWBOX = (-156.3, 18.85, -154.7, 20.35)  # 大岛大致范围

names = [
    "Wyndham Kona, Hawaii",
    "Ka Lae South Point, Hawaii",
    "Papakolea Green Sand Beach, Hawaii",
]

print("正在查询地点坐标...")
places = core.geocode_all(names, viewbox=VIEWBOX)
for p in places:
    print(p["name"], "->", p["lat"], p["lon"], "|", p["display_name"])

coords = [(p["lat"], p["lon"]) for p in places]
print("\n正在计算距离矩阵...")
durations, distances = core.build_duration_matrix(coords)
print(durations)

order, cost = core.solve_order(durations, len(coords), mode="loop", start_idx=0)
print("\n最优顺序:", order, "总耗时(秒):", cost)

ordered_coords = [coords[i] for i in order]
print("\n正在获取实际驾车路线...")
route_points, dist_m, dur_s = core.get_route_geometry(ordered_coords)
print("总距离:", core.format_distance(dist_m), "总时长:", core.format_duration(dur_s))

stops = []
for rank, idx in enumerate(order, start=1):
    stops.append({"lat": coords[idx][0], "lon": coords[idx][1],
                  "name": places[idx]["name"], "order": rank})

out = core.render_map(stops, route_points, "test_output.png", title="测试路线图")
print("\n地图已保存到:", out)
