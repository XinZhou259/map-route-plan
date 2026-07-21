# -*- coding: utf-8 -*-
"""
自驾路线规划工具（免费开源方案：OpenStreetMap + OSRM）
运行方式：streamlit run app.py
"""
from io import BytesIO

import streamlit as st

import core

st.set_page_config(page_title="自驾路线规划工具", layout="wide")
st.title("自驾路线规划工具")
st.caption("给出起点 / 终点 / 途经点，自动排出最优驾车顺序，并画出路线图。数据来自 OpenStreetMap + OSRM 免费开源服务。")

MODE_LABELS = {
    "固定起点和终点，只优化中间顺序": "fixed_both",
    "固定起点，最后绕回起点（环线）": "loop",
    "都不固定，自动选最优起终点": "free",
}

with st.sidebar:
    st.header("设置")
    mode_label = st.radio("起终点模式", list(MODE_LABELS.keys()))
    mode = MODE_LABELS[mode_label]

    start_name = ""
    end_name = ""
    if mode in ("fixed_both", "loop"):
        start_name = st.text_input("起点", placeholder="例如：Wyndham Kona, Hawaii")
    if mode == "fixed_both":
        end_name = st.text_input("终点", placeholder="例如：Kona International Airport, Hawaii")

    region_hint = st.text_input(
        "地区提示（可选）", placeholder="例如：Hawaii",
        help="会自动加在每个地点搜索词后面，帮助免费地图引擎更准确地定位（它没有 Google 地图那么智能）"
    )

    optimize = st.checkbox(
        "自动优化中间点顺序", value=True,
        help="不勾选的话，会按你填写的先后顺序原样画图，不重新排序——适合你已经规划好顺序，只想看实际路线的情况"
    )

waypoints_text = st.text_area(
    "途经点（每行一个地点名字）", height=200,
    placeholder="Hulihe'e Palace, Hawaii\nAnaehoomalu Bay, Hawaii\nPuako Petroglyph Archaeological Preserve, Hawaii"
)

if st.button("生成路线图", type="primary"):
    waypoint_names = [line.strip() for line in waypoints_text.splitlines() if line.strip()]

    if mode in ("fixed_both", "loop") and not start_name.strip():
        st.error("请填写起点")
        st.stop()
    if mode == "fixed_both" and not end_name.strip():
        st.error("请填写终点")
        st.stop()
    if not waypoint_names and mode != "free":
        st.error("请至少填一个途经点")
        st.stop()
    if mode == "free" and len(waypoint_names) < 2:
        st.error("「都不固定」模式下，请至少填 2 个地点")
        st.stop()

    def with_hint(name):
        return f"{name}, {region_hint}" if region_hint.strip() else name

    all_names = []
    if mode in ("fixed_both", "loop"):
        all_names.append(with_hint(start_name.strip()))
    all_names.extend(with_hint(n) for n in waypoint_names)
    if mode == "fixed_both":
        all_names.append(with_hint(end_name.strip()))

    try:
        progress = st.progress(0.0, text="正在查询地点坐标...")

        def on_geocode_progress(done, total, name):
            progress.progress(done / total, text=f"正在查询地点坐标... ({done}/{total}) {name}")

        places = core.geocode_all(all_names, progress_cb=on_geocode_progress)
        progress.empty()
    except core.RouteError as e:
        progress.empty()
        st.error(f"地点搜索失败：{e}\n\n试试换成更常见/更简短的名字，或者去掉品牌前缀（如 'Club'、连锁店名等），也可以在「地区提示」里填上州名/城市名帮助定位。")
        st.stop()

    coords = [(p["lat"], p["lon"]) for p in places]
    n = len(coords)
    start_idx = 0 if mode in ("fixed_both", "loop") else None
    end_idx = n - 1 if mode == "fixed_both" else None

    if optimize:
        with st.spinner("正在计算最优顺序..."):
            durations, _ = core.build_duration_matrix(coords)
            order, _ = core.solve_order(durations, n, mode=mode, start_idx=start_idx, end_idx=end_idx)
    else:
        order = list(range(n))
        if mode == "loop":
            order.append(0)

    ordered_coords = [coords[i] for i in order]

    with st.spinner("正在获取实际驾车路线..."):
        try:
            route_points, dist_m, dur_s = core.get_route_geometry(ordered_coords)
        except core.RouteError as e:
            st.error(f"路线查询失败：{e}")
            st.stop()

    stops = []
    for rank, idx in enumerate(order, start=1):
        stops.append({
            "lat": coords[idx][0], "lon": coords[idx][1],
            "name": places[idx]["name"].split(",")[0], "order": rank,
        })

    out_path = "output/latest_route.png"
    core.render_map(stops, route_points, out_path)

    col1, col2 = st.columns([3, 1])
    with col1:
        st.image(out_path)
    with col2:
        st.metric("总距离", core.format_distance(dist_m))
        st.metric("总时长", core.format_duration(dur_s))
        st.write("**访问顺序：**")
        for s in stops:
            st.write(f"{s['order']}. {s['name']}")
        with open(out_path, "rb") as f:
            st.download_button("下载地图图片 (PNG)", f, file_name="route_map.png", mime="image/png")
