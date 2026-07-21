# -*- coding: utf-8 -*-
"""
免费开源方案的自驾路线规划核心逻辑：
- Nominatim（OpenStreetMap）负责地点搜索 / 地理编码
- OSRM 公共服务负责距离矩阵计算 + 实际驾车路线
- 顺序优化用暴力全排列（地点数较少时最优），过多时退化为最近邻近似
- 用 staticmap + Pillow 把结果画成一张可保存/打印的 PNG 地图
"""
import itertools
import time

import requests
from PIL import ImageDraw, ImageFont
from staticmap import StaticMap, Line, CircleMarker
from staticmap.staticmap import _lon_to_x, _lat_to_y

NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
OSRM_TABLE_URL = "https://router.project-osrm.org/table/v1/driving/{}"
OSRM_ROUTE_URL = "https://router.project-osrm.org/route/v1/driving/{}"
USER_AGENT = "personal-trip-route-mapper/1.0 (+xin.zhou259@gmail.com)"

EXACT_SOLVE_LIMIT = 9  # 9! = 362880，暴力搜索仍然很快；超过这个数量改用最近邻近似


class RouteError(Exception):
    pass


def _nominatim_search(query, viewbox):
    params = {"q": query, "format": "json", "limit": 1}
    if viewbox:
        params["viewbox"] = ",".join(str(v) for v in viewbox)
        params["bounded"] = 1
    resp = requests.get(NOMINATIM_URL, params=params,
                         headers={"User-Agent": USER_AGENT}, timeout=15)
    resp.raise_for_status()
    return resp.json()


def _query_variants(query):
    """Nominatim 对超长/带修饰词的地名很不敏感，生成几个逐步简化的候选查询"""
    variants = [query]
    parts = [p.strip() for p in query.split(",")]
    for i in range(len(parts) - 1, 0, -1):
        variants.append(", ".join(parts[:i]))
    first = parts[0]
    for prefix in ("Club ", "The ", "Hotel "):
        if first.startswith(prefix):
            variants.append(first[len(prefix):])
    return list(dict.fromkeys(variants))  # 去重且保持顺序


def geocode(query, viewbox=None):
    """viewbox: (min_lon, min_lat, max_lon, max_lat)，用来把搜索结果限定在某个区域内"""
    last_query = query
    for candidate in _query_variants(query):
        last_query = candidate
        data = _nominatim_search(candidate, viewbox)
        if data:
            d = data[0]
            return float(d["lat"]), float(d["lon"]), d.get("display_name", candidate)
        time.sleep(1.1)  # 每次重试之间也要遵守 1 请求/秒的限制
    raise RouteError(f"找不到地点：{query}（最后尝试的搜索词：{last_query}）")


def geocode_all(names, viewbox=None, delay=1.1, progress_cb=None):
    """依次查询每个地名，遵守 Nominatim 每秒最多 1 次请求的使用政策"""
    results = []
    for i, name in enumerate(names):
        if i > 0:
            time.sleep(delay)
        lat, lon, display = geocode(name, viewbox=viewbox)
        results.append({"name": name, "lat": lat, "lon": lon, "display_name": display})
        if progress_cb:
            progress_cb(i + 1, len(names), name)
    return results


def build_duration_matrix(coords):
    """coords: [(lat, lon), ...] -> (duration_matrix_秒, distance_matrix_米)"""
    coord_str = ";".join(f"{lon},{lat}" for lat, lon in coords)
    url = OSRM_TABLE_URL.format(coord_str)
    resp = requests.get(url, params={"annotations": "duration,distance"}, timeout=30)
    resp.raise_for_status()
    data = resp.json()
    if data.get("code") != "Ok":
        raise RouteError(f"OSRM 距离矩阵查询失败：{data.get('message')}")
    return data["durations"], data["distances"]


def _path_cost(matrix, order):
    return sum(matrix[order[i]][order[i + 1]] for i in range(len(order) - 1))


def _solve_exact(matrix, n, mode, start_idx, end_idx):
    all_idx = list(range(n))
    best_order, best_cost = None, float("inf")

    if mode == "fixed_both":
        middle = [i for i in all_idx if i not in (start_idx, end_idx)]
        for perm in itertools.permutations(middle):
            order = [start_idx] + list(perm) + [end_idx]
            cost = _path_cost(matrix, order)
            if cost < best_cost:
                best_cost, best_order = cost, order

    elif mode == "loop":
        middle = [i for i in all_idx if i != start_idx]
        for perm in itertools.permutations(middle):
            order = [start_idx] + list(perm) + [start_idx]
            cost = _path_cost(matrix, order)
            if cost < best_cost:
                best_cost, best_order = cost, order

    elif mode == "free":
        for perm in itertools.permutations(all_idx):
            cost = _path_cost(matrix, perm)
            if cost < best_cost:
                best_cost, best_order = cost, list(perm)
    else:
        raise ValueError(f"未知模式：{mode}")

    return best_order, best_cost


def _solve_nearest_neighbor(matrix, n, mode, start_idx, end_idx):
    """地点数量较多时的近似解：最近邻 + 简单 2-opt 改进"""
    all_idx = list(range(n))

    if mode == "fixed_both":
        remaining = [i for i in all_idx if i not in (start_idx, end_idx)]
        order = [start_idx]
        cur = start_idx
        while remaining:
            nxt = min(remaining, key=lambda i: matrix[cur][i])
            order.append(nxt)
            remaining.remove(nxt)
            cur = nxt
        order.append(end_idx)
    else:
        start = start_idx if start_idx is not None else all_idx[0]
        remaining = [i for i in all_idx if i != start]
        order = [start]
        cur = start
        while remaining:
            nxt = min(remaining, key=lambda i: matrix[cur][i])
            order.append(nxt)
            remaining.remove(nxt)
            cur = nxt
        if mode == "loop":
            order.append(start)

    order = _two_opt(matrix, order, fixed_start=True,
                      fixed_end=(mode in ("fixed_both", "loop")))
    return order, _path_cost(matrix, order)


def _two_opt(matrix, order, fixed_start, fixed_end):
    improved = True
    lo = 1 if fixed_start else 0
    hi = len(order) - 1 if fixed_end else len(order)
    while improved:
        improved = False
        for i in range(lo, hi - 1):
            for j in range(i + 1, hi):
                new_order = order[:i] + order[i:j + 1][::-1] + order[j + 1:]
                if _path_cost(matrix, new_order) < _path_cost(matrix, order):
                    order = new_order
                    improved = True
    return order


def solve_order(matrix, n, mode, start_idx=None, end_idx=None):
    """
    mode:
      "fixed_both" - 起点终点都固定，只优化中间点顺序
      "loop"       - 起点固定，最后绕回起点（环线），优化中间点顺序
      "free"       - 完全不固定，自动选择整体路程最短的起终点和顺序
    """
    if n <= EXACT_SOLVE_LIMIT:
        return _solve_exact(matrix, n, mode, start_idx, end_idx)
    return _solve_nearest_neighbor(matrix, n, mode, start_idx, end_idx)


def get_route_geometry(coords_in_order):
    """coords_in_order: [(lat, lon), ...] 已排好顺序 -> (polyline点列表, 总距离米, 总时长秒)"""
    coord_str = ";".join(f"{lon},{lat}" for lat, lon in coords_in_order)
    url = OSRM_ROUTE_URL.format(coord_str)
    resp = requests.get(url, params={"overview": "full", "geometries": "geojson"}, timeout=30)
    resp.raise_for_status()
    data = resp.json()
    if data.get("code") != "Ok":
        raise RouteError(f"OSRM 路线查询失败：{data.get('message')}")
    route = data["routes"][0]
    geometry = route["geometry"]["coordinates"]
    points = [(lat, lon) for lon, lat in geometry]
    return points, route["distance"], route["duration"]


def _cluster_by_pixel_distance(points, radius):
    """points 里距离小于 radius（像素）的点归为同一簇（并查集），用于让重叠/挨得很近的
    标注点自动错开摆放，避免圆圈互相盖住、数字糊在一起。"""
    n = len(points)
    parent = list(range(n))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[ra] = rb

    for i in range(n):
        for j in range(i + 1, n):
            dx = points[i][0] - points[j][0]
            dy = points[i][1] - points[j][1]
            if (dx * dx + dy * dy) ** 0.5 < radius:
                union(i, j)

    clusters = {}
    for i in range(n):
        clusters.setdefault(find(i), []).append(i)
    return list(clusters.values())


def render_map(stops, route_points, out_path, width=1200, height=900, title=None):
    """
    stops: [{"lat":, "lon":, "name":, "order": 1..n}, ...]（已按顺序排好）
    route_points: OSRM 返回的 polyline，用于画实际驾车路线
    """
    import math

    m = StaticMap(width, height, padding_x=60, padding_y=60,
                  url_template="https://a.tile.openstreetmap.org/{z}/{x}/{y}.png")

    if route_points:
        line_coords = [(lon, lat) for lat, lon in route_points]
        m.add_line(Line(line_coords, "#1a73e8", 5))

    n = len(stops)
    # 加极小的标记点（1px，几乎看不见）让 StaticMap 把这些坐标也纳入取景范围计算，
    # 实际可见的圆圈和数字我们自己在下面画，方便精确控制重叠时的错位。
    for s in stops:
        m.add_marker(CircleMarker((s["lon"], s["lat"]), "#999999", 1))

    image = m.render()
    draw = ImageDraw.Draw(image)

    try:
        num_font = ImageFont.truetype("arialbd.ttf", 20)
        label_font = ImageFont.truetype("msyh.ttc", 20)
        name_font = ImageFont.truetype("msyh.ttc", 16)
    except OSError:
        num_font = ImageFont.load_default()
        label_font = num_font
        name_font = num_font

    marker_d = 32  # 圆圈直径，与之前保持一致
    marker_r = marker_d / 2

    true_px = [
        (m._x_to_px(_lon_to_x(s["lon"], m.zoom)), m._y_to_px(_lat_to_y(s["lat"], m.zoom)))
        for s in stops
    ]

    # 把挨得很近（含完全重合，比如环线起点=终点）的点分组，组内沿一个小圆环错开摆放
    clusters = _cluster_by_pixel_distance(true_px, radius=marker_d + 6)

    draw_pos = [None] * n
    for idxs in clusters:
        if len(idxs) == 1:
            draw_pos[idxs[0]] = true_px[idxs[0]]
            continue
        cx = sum(true_px[i][0] for i in idxs) / len(idxs)
        cy = sum(true_px[i][1] for i in idxs) / len(idxs)
        gap = 6
        spread_r = max(marker_d, len(idxs) * (marker_d + gap) / (2 * math.pi))
        for k, i in enumerate(idxs):
            angle = 2 * math.pi * k / len(idxs) - math.pi / 2
            draw_pos[i] = (cx + spread_r * math.cos(angle), cy + spread_r * math.sin(angle))

    # 先画从真实位置指向错位标记的细引线（画在圆圈下面）
    for i, s in enumerate(stops):
        tx, ty = true_px[i]
        dx_p, dy_p = draw_pos[i]
        if (dx_p - tx) ** 2 + (dy_p - ty) ** 2 > 9:
            draw.line([(tx, ty), (dx_p, dy_p)], fill="#666666", width=1)
            draw.ellipse([tx - 2, ty - 2, tx + 2, ty + 2], fill="#666666")

    for i, s in enumerate(stops):
        px, py = draw_pos[i]
        is_endpoint = s["order"] in (1, n)
        color = "#d93025" if is_endpoint else "#f9ab00"
        draw.ellipse([px - marker_r, py - marker_r, px + marker_r, py + marker_r], fill=color)

        text = str(s["order"])
        bbox = draw.textbbox((0, 0), text, font=num_font)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
        draw.text((px - tw / 2, py - th / 2 - bbox[1]), text, fill="white", font=num_font)

    # 地点名称标在编号旁边，方向沿着"簇中心 -> 该点"的方向外扩，减少多点扎堆时名称互相压字；
    # 文字加白色描边，保证压在地图底图任何颜色上都看得清
    for idxs in clusters:
        cx = sum(draw_pos[i][0] for i in idxs) / len(idxs)
        cy = sum(draw_pos[i][1] for i in idxs) / len(idxs)
        for i in idxs:
            px, py = draw_pos[i]
            ux, uy = px - cx, py - cy
            dist = (ux ** 2 + uy ** 2) ** 0.5
            if dist < 1:
                ux, uy = 1.0, 0.0
            else:
                ux, uy = ux / dist, uy / dist

            name = stops[i]["name"]
            bbox = draw.textbbox((0, 0), name, font=name_font)
            tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
            anchor_x = px + ux * (marker_r + 8)
            anchor_y = py + uy * (marker_r + 8)
            tx = anchor_x if ux >= 0 else anchor_x - tw
            ty = anchor_y - th / 2 - bbox[1]
            tx = min(max(tx, 4), width - tw - 4)
            ty = min(max(ty, 4), height - th - 4)
            draw.text((tx, ty), name, fill="black", font=name_font,
                       stroke_width=3, stroke_fill="white")

    if title:
        draw.text((20, 15), title, fill="black", font=label_font)

    # 图片底部加编号对照表（图上圆圈只放数字，具体地名列在这里，方便打印后对照）
    legend_lines = [f"{s['order']}. {s['name']}" for s in stops]
    legend_h = 30 + 26 * len(legend_lines)
    from PIL import Image as PILImage
    final = PILImage.new("RGB", (width, height + legend_h), "white")
    final.paste(image, (0, 0))
    ldraw = ImageDraw.Draw(final)
    y = height + 15
    for line in legend_lines:
        ldraw.text((20, y), line, fill="black", font=label_font)
        y += 26

    final.save(out_path)
    return out_path


def format_duration(seconds):
    minutes = round(seconds / 60)
    h, m_ = divmod(minutes, 60)
    return f"{h}小时{m_}分钟" if h else f"{m_}分钟"


def format_distance(meters):
    km = meters / 1000
    return f"{km:.1f} 公里"
