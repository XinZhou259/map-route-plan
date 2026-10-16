# -*- coding: utf-8 -*-
"""
多天自驾行程路线图生成器（Streamlit 页面）
运行方式：.venv\\Scripts\\python.exe -m streamlit run app.py，或者双击 run_app.bat
"""
import io
import os
import re
import zipfile
import traceback

import temp_setup

temp_setup.configure_temp_dir()

import streamlit as st

import core
import docx_parser
import itinerary as itin
import trip_maps
import trip_report

OUT_DIR = "output"

st.set_page_config(page_title="行程路线图生成器", layout="wide")
st.title("行程路线图生成器")
st.caption("上传行程文档（Word/txt），自动拆成每天的地点，一次生成整趟行程每天的驾车路线图。"
           "地点搜索和地图底图用 Google，路线规划用免费的 OSRM。")

st.session_state.setdefault("itinerary_text", "")
st.session_state.setdefault("unparsed", [])
st.session_state.setdefault("results", None)
st.session_state.setdefault("loaded_file", "")

# 页面下方的按钮不能直接改已经渲染过的输入框，改动先存进 pending_text，
# 下一轮 run 在输入框创建之前写回去
if "pending_text" in st.session_state:
    st.session_state["itinerary_text"] = st.session_state.pop("pending_text")


def _infer_lodging(lines):
    """从文档顶部的住宿/酒店说明里尽量猜出酒店名。"""
    for raw in lines or []:
        line = (raw or "").strip()
        if not line:
            continue
        if not (line.startswith("住宿") or line.startswith("酒店")):
            continue
        parts = re.split(r"[:：]", line, maxsplit=1)
        if len(parts) == 2:
            value = parts[1].strip()
            if value:
                return value
    return ""

with st.sidebar:
    st.header("设置")
    region_hint = st.text_input(
        "地区提示", placeholder="例如：Hawaii",
        help="会自动拼在每个地点后面参与搜索，避免同名地点被定位到别的城市/州。强烈建议填。")
    optimize = st.checkbox(
        "自动优化每天中间点顺序", value=False,
        help="默认按文档里的先后顺序画图。勾选后会固定当天首尾、重排中间点，按驾车时间最短优化。")
    st.divider()
    st.caption("需要在项目根目录的 .env 里配置 GOOGLE_MAPS_API_KEY。")

uploaded = st.file_uploader("① 上传行程文档", type=["docx", "txt", "md"],
                            help="没有文档也可以，直接在下面的框里手写")

if uploaded is not None:
    file_id = f"{uploaded.name}:{uploaded.size}"
    if file_id != st.session_state["loaded_file"]:
        try:
            parsed = docx_parser.parse_document(uploaded, filename=uploaded.name)
            st.session_state["itinerary_text"] = itin.to_text(parsed)
            st.session_state["unparsed"] = parsed.unparsed
            st.session_state["default_lodging"] = _infer_lodging(parsed.unparsed)
            st.session_state["loaded_file"] = file_id
            st.session_state["results"] = None
            st.success(f"已解析出 {len(parsed.days)} 天行程，请在下面核对/修改后再生成。")
        except Exception as e:
            st.error(f"文档解析失败：{type(e).__name__}: {e}")

st.subheader("② 核对行程")
st.caption("`# ` 开头的行是当天的标题，其余每行一个地点，顺序就是画图顺序。解析不准的地方直接在这里改。")
itinerary_text = st.text_area(
    "行程内容", key="itinerary_text", height=380, label_visibility="collapsed",
    placeholder="# Day 1 抵达\nKona International Airport\nWyndham Kona\n\n# Day 2 科纳镇\nHulihe'e Palace\nMokuaikaua Church")

# 行程文档一般不会重复写"从酒店出发、回酒店"，这里一键补上；补完直接写回上面的框，
# 抵达/离开那天（机场进出）如果补得不对，用户能当场看见并改掉
helper_cols = st.columns([2, 2, 1])
fill_start = helper_cols[0].text_input("每天起点（可选）", placeholder="例如：Wyndham Kona")
fill_end = helper_cols[1].text_input("每天终点（可选）", placeholder="例如：Wyndham Kona")
helper_cols[2].write("")
if helper_cols[2].button("补到每天首尾", disabled=not (fill_start or fill_end)):
    filled = itin.apply_defaults(itin.from_text(itinerary_text), start=fill_start, end=fill_end)
    st.session_state["pending_text"] = itin.to_text(filled)
    st.rerun()

if st.session_state["unparsed"]:
    with st.expander(f"文档里没识别成地点的内容（{len(st.session_state['unparsed'])} 行），需要的话自己补进上面"):
        st.text("\n".join(st.session_state["unparsed"]))

parsed_itinerary = itin.from_text(itinerary_text)
if parsed_itinerary.days:
    st.caption("将生成：" + "、".join(f"{d.label}（{len(d.stops)} 个地点）" for d in parsed_itinerary.days))

if st.button("③ 生成全部路线图", type="primary", disabled=not parsed_itinerary.days):
    lodging = (fill_start or st.session_state.get("default_lodging", "")).strip()
    final = itin.apply_defaults(
        parsed_itinerary,
        start=fill_start or lodging,
        end=fill_end or lodging,
        region_hint=region_hint,
    )
    progress = st.progress(0.0, text="准备中...")

    def on_progress(done, total, label):
        progress.progress((done - 1) / total, text=f"正在生成 {label}（{done}/{total}）...")

    try:
        # 同一个页面会话里反复生成（改了几个地点再点一次）时，查过的地点不再花接口额度
        cache = st.session_state.setdefault("place_cache", trip_maps.PlaceCache())
        results = trip_maps.generate_day_maps(final, OUT_DIR, optimize=optimize,
                                              cache=cache, progress_cb=on_progress)
    except core.RouteError as e:
        progress.empty()
        st.error(f"生成失败：{e}")
        with st.expander("查看完整 traceback"):
            st.code(traceback.format_exc())
        st.stop()
    except Exception as e:
        progress.empty()
        st.error(f"生成阶段出错：{type(e).__name__}: {e}")
        with st.expander("查看完整 traceback"):
            st.code(traceback.format_exc())
        st.stop()
    progress.empty()
    st.session_state["results"] = results

results = st.session_state["results"]
if results:
    try:
        ok_results = [r for r in results if r.ok]
        if ok_results:
            # Word 文件只在结果变了时生成一次，切 tab 等重跑不再重新拼
            if st.session_state.get("report_of") is not results:
                doc_name = st.session_state["loaded_file"].split(":")[0]
                title = os.path.splitext(doc_name)[0] or "行程路线图"
                st.session_state["report_docx"] = trip_report.build_docx(results, title=title)
                st.session_state["report_of"] = results

            buffer = io.BytesIO()
            with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zf:
                for r in ok_results:
                    zf.write(r.image_path, os.path.basename(r.image_path))
            dl_cols = st.columns(2)
            dl_cols[0].download_button(
                "下载可打印的 Word 文件（图 + 每段车程）", st.session_state["report_docx"],
                file_name="trip_maps.docx", type="primary",
                mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document")
            dl_cols[1].download_button("打包下载全部图片 (ZIP)", buffer.getvalue(),
                                       file_name="trip_maps.zip", mime="application/zip")

        tabs = st.tabs(["总览"] + [f"Day {r.index}" for r in results])

        with tabs[0]:
            cols = st.columns(2)
            for i, r in enumerate(results):
                with cols[i % 2]:
                    st.markdown(f"**{r.label}**")
                    if r.ok:
                        st.image(r.image_path)
                        st.caption(f"{core.format_distance(r.distance_m)} · "
                                   f"{core.format_duration(r.duration_s)}")
                        if r.note:
                            st.warning(r.note)
                    else:
                        st.warning(r.error)

        for tab, r in zip(tabs[1:], results):
            with tab:
                st.markdown(f"**{r.label}**")
                if not r.ok:
                    st.error(r.error)
                    continue
                left, right = st.columns([3, 1])
                with left:
                    st.image(r.image_path)
                with right:
                    st.metric("距离", core.format_distance(r.distance_m))
                    st.metric("时长", core.format_duration(r.duration_s))
                    if r.note:
                        st.warning(r.note)
                    st.write("**访问顺序和每段车程：**")
                    lines = [f"**{r.stops[0]['order']}. {r.stops[0]['name']}**"]
                    for s in r.stops[1:]:
                        lines.append(f"&nbsp;&nbsp;↓ 约 {core.format_duration(s.get('leg_duration_s', 0))}"
                                     f" · {core.format_distance(s.get('leg_distance_m', 0))}")
                        lines.append(f"**{s['order']}. {s['name']}**")
                    st.markdown("  \n".join(lines))
                    with open(r.image_path, "rb") as f:
                        st.download_button("下载这张图 (PNG)", f, file_name=f"day{r.index}.png",
                                           mime="image/png", key=f"dl{r.index}")
    except Exception as e:
        st.error(f"结果展示阶段出错：{type(e).__name__}: {e}")
        with st.expander("查看完整 traceback"):
            st.code(traceback.format_exc())
