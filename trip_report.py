# -*- coding: utf-8 -*-
"""
把生成结果导出成一份可打印的 Word 文档，排版和页面"总览"一致，每天一页：
标题（第几天 + 从哪到哪）→ 路线图 → 按行驶顺序一站一行，站与站之间标车程。

只读已经生成好的图片和 DayResult，不调用任何外部服务。
"""
import io

from docx import Document
from docx.shared import Inches, Pt, RGBColor
from PIL import Image

import core
import trip_maps

IMAGE_WIDTH_IN = 6.8
MARGIN_IN = 0.6
LEG_COLOR = RGBColor(0x55, 0x55, 0x55)


def route_line(stops):
    """"A → B → C"：从哪到哪，经过哪些地方"""
    return " → ".join(s["name"] for s in stops)


def build_docx(results, title="行程路线图"):
    """results: [trip_maps.DayResult] -> .docx 文件内容（bytes）"""
    doc = Document()
    for section in doc.sections:
        section.left_margin = section.right_margin = Inches(MARGIN_IN)
        section.top_margin = section.bottom_margin = Inches(MARGIN_IN)
    doc.styles["Normal"].font.size = Pt(10.5)

    doc.add_heading(title, 0)
    summary = trip_maps.summarize(results)
    doc.add_paragraph(f"共 {summary['days']} 天，成功出图 {summary['ok']} 天 · "
                      f"总驾车 {core.format_distance(summary['total_distance_m'])} · "
                      f"约 {core.format_duration(summary['total_duration_s'])}")

    for i, r in enumerate(results):
        if i > 0:
            doc.add_page_break()
        _add_day(doc, r)

    buffer = io.BytesIO()
    doc.save(buffer)
    return buffer.getvalue()


def _add_day(doc, r):
    doc.add_heading(r.label, 1)
    if not r.ok:
        doc.add_paragraph(f"这一天没有生成成功：{r.error}")
        return

    route = doc.add_paragraph()
    route.add_run("路线：").bold = True
    route.add_run(route_line(r.stops))

    doc.add_picture(_map_only(r.image_path), width=Inches(IMAGE_WIDTH_IN))
    if r.note:
        doc.add_paragraph(f"注意：{r.note}")

    # 和页面上每天 tab 里的写法一致：按实际行驶顺序一站一行，两站之间一行"↓ 车程 · 距离"
    for s in r.stops:
        if "leg_duration_s" in s:
            leg = _compact(doc.add_paragraph())
            leg.paragraph_format.left_indent = Inches(0.25)
            run = leg.add_run(f"↓ 约 {core.format_duration(s['leg_duration_s'])}"
                              f" · {core.format_distance(s.get('leg_distance_m', 0))}")
            run.font.color.rgb = LEG_COLOR
        _compact(doc.add_paragraph()).add_run(f"{s['order']}. {s['name']}").bold = True

    total = doc.add_paragraph()
    total.paragraph_format.space_before = Pt(6)
    total.add_run(f"全天合计：约 {core.format_duration(r.duration_s)}"
                  f" · {core.format_distance(r.distance_m)}")


def _compact(paragraph):
    paragraph.paragraph_format.space_before = Pt(0)
    paragraph.paragraph_format.space_after = Pt(0)
    return paragraph


def _map_only(image_path):
    """图片底部画了编号对照表，Word 里下面另有逐站列表，裁掉避免重复、也让一天正好排进一页"""
    with Image.open(image_path) as img:
        if img.height > trip_maps.MAP_HEIGHT:
            img = img.crop((0, 0, img.width, trip_maps.MAP_HEIGHT))
        out = io.BytesIO()
        img.save(out, format="PNG")
    out.seek(0)
    return out
