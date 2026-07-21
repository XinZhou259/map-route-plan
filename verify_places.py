# -*- coding: utf-8 -*-
"""逐个测试大岛行程里每个地名能否被免费地图引擎正确识别，提前发现命名问题"""
import time

import core
from big_island_itinerary import DAYS, VIEWBOX

seen = {}
failed = []

all_names = []
for day in DAYS:
    for name in day["stops"]:
        if name not in seen:
            all_names.append(name)
            seen[name] = None

for i, name in enumerate(all_names):
    if i > 0:
        time.sleep(1.1)
    try:
        lat, lon, display = core.geocode(name, viewbox=VIEWBOX)
        seen[name] = (lat, lon, display)
        print(f"OK  {name}\n    -> {display} ({lat:.4f}, {lon:.4f})")
    except core.RouteError as e:
        failed.append(name)
        print(f"FAIL {name}\n    -> {e}")

print("\n\n===== 汇总 =====")
print(f"总数: {len(all_names)}, 失败: {len(failed)}")
if failed:
    print("失败列表:")
    for f in failed:
        print(" -", f)
