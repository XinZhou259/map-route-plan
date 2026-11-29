# -*- coding: utf-8 -*-
"""
自驾路线规划核心逻辑：
- Google Places API (New) 负责地点搜索 / 地理编码
- OSRM 公共免费服务负责距离矩阵计算 + 实际驾车路线（这部分不追求实时路况，免费的够用）
- 顺序优化用暴力全排列（地点数较少时最优），过多时退化为最近邻近似
- Google Static Maps API 出底图，配合 Pillow 在图上画路线、编号、地点名称
"""
import functools
import itertools
import math
import os
import re
import time
from urllib.parse import quote_plus
from io import BytesIO

import requests
from dotenv import load_dotenv
from PIL import Image, ImageDraw, ImageFont
from staticmap import StaticMap, Line, CircleMarker
from staticmap.staticmap import _lon_to_x, _lat_to_y

load_dotenv()

GOOGLE_MAPS_API_KEY = os.environ.get("GOOGLE_MAPS_API_KEY", "")

# 默认沿用系统代理（HTTP(S)_PROXY）；只有代理环境变量指向一个不可用的代理时，
# 才在 .env 里设 IGNORE_SYSTEM_PROXY=1 改成直连
def _ignore_system_proxy():
    return os.environ.get("IGNORE_SYSTEM_PROXY", "").strip().lower() in ("1", "true", "yes")


def _make_session():
    session = requests.Session()
    session.trust_env = not _ignore_system_proxy()
    return session


IGNORE_SYSTEM_PROXY = _ignore_system_proxy()
HTTP = _make_session()

PLACES_SEARCH_URL = "https://places.googleapis.com/v1/places:searchText"
STATIC_MAP_URL = "https://maps.googleapis.com/maps/api/staticmap"
OSRM_TABLE_URL = "https://router.project-osrm.org/table/v1/driving/{}"
OSRM_ROUTE_URL = "https://router.project-osrm.org/route/v1/driving/{}"

EXACT_SOLVE_LIMIT = 9  # 9! = 362880，暴力搜索仍然很快；超过这个数量改用最近邻近似


class RouteError(Exception):
    pass


def _require_api_key():
    if not GOOGLE_MAPS_API_KEY:
        raise RouteError("没有找到 GOOGLE_MAPS_API_KEY，请检查项目根目录下的 .env 文件")


def _request_error(service, exc):
    response = getattr(exc, "response", None)
    if response is not None:
        body = (response.text or "").strip().replace("\n", " ")
        if len(body) > 300:
            body = body[:300] + "..."
        detail = f"HTTP {response.status_code}"
        if body:
            detail = f"{detail}: {body}"
        return RouteError(f"{service} 请求失败：{detail}")
    if IGNORE_SYSTEM_PROXY:
        hint = "当前设置了 IGNORE_SYSTEM_PROXY，已绕过系统代理直连；如果网络必须走代理，去掉这个设置。"
    else:
        hint = "如果系统代理环境变量指向一个不可用的代理，可以在 .env 里设 IGNORE_SYSTEM_PROXY=1 改为直连。"
    return RouteError(f"{service} 请求失败：{exc}. {hint}")


def geocode(query, viewbox=None, restrict=False):
    """viewbox: (min_lon, min_lat, max_lon, max_lat)，搜索结果偏向这个区域；
    restrict=True 时只接受区域内的结果（同名地点很多时偏向不够用）"""
    _require_api_key()
    headers = {
        "Content-Type": "application/json",
        "X-Goog-Api-Key": GOOGLE_MAPS_API_KEY,
        "X-Goog-FieldMask": "places.displayName,places.location,places.formattedAddress",
    }
    tried = []
    for candidate in _query_variants(query):
        body = {"textQuery": candidate}
        if viewbox:
            min_lon, min_lat, max_lon, max_lat = viewbox
            body["locationRestriction" if restrict else "locationBias"] = {
                "rectangle": {
                    "low": {"latitude": min_lat, "longitude": min_lon},
                    "high": {"latitude": max_lat, "longitude": max_lon},
                }
            }
        try:
            resp = HTTP.post(PLACES_SEARCH_URL, json=body, headers=headers, timeout=15)
            resp.raise_for_status()
        except requests.RequestException as e:
            raise _request_error("Google Maps Search", e) from e
        data = resp.json()
        places = data.get("places") or []
        if places:
            p = places[0]
            loc = p["location"]
            display = p.get("formattedAddress") or p.get("displayName", {}).get("text", candidate)
            return loc["latitude"], loc["longitude"], display
        tried.append(candidate)

    tried_text = "；".join(tried)
    raise RouteError(f"找不到地点：{query}（已尝试：{tried_text}）")


def _query_variants(query):
    raw = (query or "").strip()
    if not raw:
        return [raw]

    variants = [raw]
    if "," in raw:
        variants.append(raw.split(",", 1)[0].strip())
    if "，" in raw:
        variants.append(raw.split("，", 1)[0].strip())

    # 去掉括号里的补充说明，保留更像地点名的主干
    stripped = re.sub(r"[\(\（][^\(\)（）]*[\)\）]", " ", raw).strip()
    if stripped and stripped != raw:
        variants.append(stripped)

    seen = set()
    out = []
    for item in variants:
        item = re.sub(r"\s+", " ", item).strip(" ,;；")
        if item and item not in seen:
            seen.add(item)
            out.append(item)
    return out


def geocode_all(names, viewbox=None, delay=0.0, progress_cb=None):
    """依次查询每个地名。Google Places 没有 Nominatim 那种 1 请求/秒的限制，delay 默认关闭"""
    results = []
    for i, name in enumerate(names):
        if delay and i > 0:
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
    try:
        resp = HTTP.get(url, params={"annotations": "duration,distance"}, timeout=30)
        resp.raise_for_status()
    except requests.RequestException as e:
        raise _request_error("OSRM 距离矩阵", e) from e
    data = resp.json()
    if data.get("code") != "Ok":
        raise RouteError(f"OSRM 距离矩阵查询失败：{data.get('message')}")
    return data["durations"], data["distances"]


def _path_cost(matrix, order):
    return sum(_edge_cost(matrix[order[i]][order[i + 1]]) for i in range(len(order) - 1))


UNREACHABLE_COST = 1e9  # 有限的大数而不是 inf：否则一条不可达边会让所有排列都等于 inf，选不出解


def _edge_cost(value):
    """OSRM 表里的空值（驾车不可达）按极大代价处理。"""
    if isinstance(value, (int, float)):
        return float(value)
    return UNREACHABLE_COST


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
            nxt = min(remaining, key=lambda i: _edge_cost(matrix[cur][i]))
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
            nxt = min(remaining, key=lambda i: _edge_cost(matrix[cur][i]))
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
    """coords_in_order: [(lat, lon), ...] 已排好顺序
    -> (polyline点列表, 总距离米, 总时长秒, 每段 [(距离米, 时长秒), ...])"""
    coord_str = ";".join(f"{lon},{lat}" for lat, lon in coords_in_order)
    url = OSRM_ROUTE_URL.format(coord_str)
    try:
        resp = HTTP.get(url, params={"overview": "full", "geometries": "geojson"}, timeout=30)
        resp.raise_for_status()
    except requests.RequestException as e:
        raise _request_error("OSRM 路线", e) from e
    data = resp.json()
    if data.get("code") != "Ok":
        raise RouteError(f"OSRM 路线查询失败：{data.get('message')}")
    route = data["routes"][0]
    geometry = route["geometry"]["coordinates"]
    points = [(lat, lon) for lon, lat in geometry]
    legs = [(float(leg.get("distance") or 0.0), float(leg.get("duration") or 0.0))
            for leg in route.get("legs", [])]
    return points, float(route["distance"] or 0.0), float(route["duration"] or 0.0), legs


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


def _encode_value(value):
    """Google 折线编码算法里单个数值的编码"""
    value = value << 1
    if value < 0:
        value = ~value
    chunks = []
    while value >= 0x20:
        chunks.append(chr((0x20 | (value & 0x1f)) + 63))
        value >>= 5
    chunks.append(chr(value + 63))
    return "".join(chunks)


def _encode_polyline(points, precision=1e5):
    """标准 Google Encoded Polyline 算法。points: [(lat, lon), ...]"""
    result = []
    prev_lat, prev_lon = 0, 0
    for lat, lon in points:
        lat_i = round(lat * precision)
        lon_i = round(lon * precision)
        result.append(_encode_value(lat_i - prev_lat))
        result.append(_encode_value(lon_i - prev_lon))
        prev_lat, prev_lon = lat_i, lon_i
    return "".join(result)


def _point_line_distance(p, a, b):
    """p 到线段 a-b 的（近似平面）距离，供 Douglas-Peucker 简化用，坐标精度下够用"""
    (x1, y1), (x2, y2) = a, b
    x0, y0 = p
    if (x1, y1) == (x2, y2):
        return ((x0 - x1) ** 2 + (y0 - y1) ** 2) ** 0.5
    num = abs((y2 - y1) * x0 - (x2 - x1) * y0 + x2 * y1 - y2 * x1)
    den = ((y2 - y1) ** 2 + (x2 - x1) ** 2) ** 0.5
    return num / den


def _rdp_simplify(points, epsilon):
    """Douglas-Peucker 折线简化，去掉视觉上冗余（近似共线）的点，保留转弯形状。
    用显式栈实现，避免路线点数很多时递归深度爆栈。"""
    if len(points) < 3:
        return points
    keep = [True] * len(points)
    stack = [(0, len(points) - 1)]
    while stack:
        start, end = stack.pop()
        if end <= start + 1:
            continue
        a, b = points[start], points[end]
        max_dist, index = -1.0, None
        for i in range(start + 1, end):
            if not keep[i]:
                continue
            d = _point_line_distance(points[i], a, b)
            if d > max_dist:
                max_dist, index = d, i
        if max_dist > epsilon:
            stack.append((start, index))
            stack.append((index, end))
        else:
            for i in range(start + 1, end):
                keep[i] = False
    return [p for p, k in zip(points, keep) if k]


MAX_PATH_ENCODED_LEN = 13000  # 按 URL 转义后的长度算（Google URL 总长上限 16384，留出余量给其他参数）


def _simplify_route_for_path(route_points):
    """按需简化路线点，确保编码后的 path 参数不会把整个请求 URL 撑爆"""
    # 折线编码里的 ? @ [ \ ] ^ ` { | } 发请求时会被转义成 %XX（3 倍长），所以长度要按转义后的算，
    # 否则长路线（比如 Hana 公路）会因 URL 超长被 Google 拒绝（HTTP 400）
    points = route_points
    encoded = _encode_polyline(points)
    epsilon = 0.00002  # 约 2 米，先从很轻的简化开始，尽量保留原始形状
    while len(quote_plus(encoded)) > MAX_PATH_ENCODED_LEN and epsilon < 0.05:
        points = _rdp_simplify(points, epsilon)
        encoded = _encode_polyline(points)
        epsilon *= 2
    return encoded


def _fetch_google_static_map(css_width, css_height, scale, zoom, lon_center, lat_center, route_points):
    params = {
        "center": f"{lat_center},{lon_center}",
        "zoom": zoom,
        "size": f"{css_width}x{css_height}",
        "scale": scale,
        "maptype": "roadmap",
        "language": "en",
        "key": GOOGLE_MAPS_API_KEY,
    }
    if route_points:
        params["path"] = f"color:0x1a73e8ff|weight:5|enc:{_simplify_route_for_path(route_points)}"

    try:
        resp = HTTP.get(STATIC_MAP_URL, params=params, timeout=30)
        resp.raise_for_status()
    except requests.RequestException as e:
        raise _request_error("Google Static Maps", e) from e
    return Image.open(BytesIO(resp.content)).convert("RGB")


# 图上的字要能显示中文和西文带音标的字母：按 macOS / Windows / Linux 常见字体依次尝试，
# 每段文字挑第一个能把它全部显示出来的字体（缺字会画成"方块里一个叉"）。
# 比如 Hiragino 没有夏威夷语的 ʻ，Pillow 自带的兜底字体连中文和 ñ 都没有。
_FONT_CANDIDATES = [
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
    "/System/Library/Fonts/STHeiti Medium.ttc",
    "/System/Library/Fonts/PingFang.ttc",
    "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
    "/Library/Fonts/Arial Unicode.ttf",
    "msyh.ttc",
    "seguisym.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
]
_BOLD_FONT_CANDIDATES = [
    "/System/Library/Fonts/STHeiti Medium.ttc",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    "msyhbd.ttc",
    "arialbd.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
]

_MISSING_GLYPH_PROBE = "\U0010fffd"  # 私用区码位，正常字体都没有：画出来就是这个字体的缺字方块


@functools.lru_cache(maxsize=None)
def _try_font(path, size):
    try:
        return ImageFont.truetype(path, size)
    except OSError:
        return None


def _missing_chars(font, text):
    missing = bytes(font.getmask(_MISSING_GLYPH_PROBE))
    return [ch for ch in set(text) if not ch.isspace() and bytes(font.getmask(ch)) == missing]


def _font_for(text, size, bold=False):
    """挑一个能完整显示 text 的字体；都显示不全时取缺字最少的"""
    candidates = (_BOLD_FONT_CANDIDATES + _FONT_CANDIDATES) if bold else _FONT_CANDIDATES
    fonts = [f for f in (_try_font(p, size) for p in candidates) if f is not None]
    fonts.append(ImageFont.load_default(size))
    for font in fonts:
        if not _missing_chars(font, text):
            return font
    return min(fonts, key=lambda f: len(_missing_chars(f, text)))


def render_map(stops, route_points, out_path, width=1200, height=900, title=None):
    """
    stops: [{"lat":, "lon":, "name":, "order": 1..n}, ...]（已按顺序排好）
    route_points: OSRM 返回的 polyline，用于画实际驾车路线

    底图用 Google Static Maps API；缩放级别/中心点自己算好后再请求，这样才能
    精确算出每个地点在图上的像素坐标，用来画自定义的编号圆圈和地点名称。
    """
    _require_api_key()

    # Google Static Maps 免费档 size 参数上限是 640x640，用 scale=2 出图（视觉上
    # 相当于渲染分辨率翻倍），css_width/height 是"请求参数里的尺寸"，乘 scale 后
    # 才是最终图片的实际像素尺寸。
    scale = 2
    css_width, css_height = width // scale, height // scale
    if css_width > 640 or css_height > 640:
        raise RouteError(f"width/height 太大，Google Static Maps 最多支持 {640 * scale}x{640 * scale}")

    # 用 staticmap 库纯计算出合适的 zoom/中心点（不会真的去下载 OSM 瓦片），
    # 复用它现成的"根据点位+线路算最佳缩放级别"逻辑
    calc = StaticMap(css_width, css_height, padding_x=60, padding_y=60)
    if route_points:
        calc.add_line(Line([(lon, lat) for lat, lon in route_points], "#1a73e8", 5))
    for s in stops:
        calc.add_marker(CircleMarker((s["lon"], s["lat"]), "#000000", 1))

    zoom = calc._calculate_zoom()
    extent = calc.determine_extent(zoom=zoom)
    lon_center = (extent[0] + extent[2]) / 2
    lat_center = (extent[1] + extent[3]) / 2
    calc.zoom = zoom
    calc.x_center = _lon_to_x(lon_center, zoom)
    calc.y_center = _lat_to_y(lat_center, zoom)

    image = _fetch_google_static_map(css_width, css_height, scale, zoom, lon_center, lat_center, route_points)
    draw = ImageDraw.Draw(image)

    num_font = _font_for("0123456789", 20, bold=True)

    marker_d = 32  # 圆圈直径
    marker_r = marker_d / 2

    def to_px(lon, lat):
        # calc._x_to_px/_y_to_px 是按 css_width/css_height 算的，乘 scale 换算到最终图片像素
        return (calc._x_to_px(_lon_to_x(lon, zoom)) * scale,
                calc._y_to_px(_lat_to_y(lat, zoom)) * scale)

    n = len(stops)
    true_px = [to_px(s["lon"], s["lat"]) for s in stops]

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
            name_font = _font_for(name, 17)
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
        draw.text((20, 15), title, fill="black", font=_font_for(title, 22))

    # 图片底部加编号对照表（图上圆圈只放数字，具体地名列在这里，方便打印后对照），
    # 每一站后面附上从上一站过来的车程
    legend_lines = []
    for s in stops:
        line = f"{s['order']}. {s['name']}"
        if "leg_duration_s" in s:
            line += (f"   （从上一站车程约 {format_duration(s['leg_duration_s'])}"
                     f" · {format_distance(s.get('leg_distance_m', 0))}）")
        legend_lines.append(line)
    legend_h = 30 + 30 * len(legend_lines)
    final = Image.new("RGB", (width, height + legend_h), "white")
    final.paste(image, (0, 0))
    ldraw = ImageDraw.Draw(final)
    y = height + 15
    for line in legend_lines:
        ldraw.text((20, y), line, fill="black", font=_font_for(line, 22))
        y += 30

    final.save(out_path)
    return out_path


def format_duration(seconds):
    minutes = round(seconds / 60)
    h, m_ = divmod(minutes, 60)
    return f"{h}小时{m_}分钟" if h else f"{m_}分钟"


def format_distance(meters):
    km = meters / 1000
    return f"{km:.1f} 公里"
