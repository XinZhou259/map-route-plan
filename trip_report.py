# -*- coding: utf-8 -*-
"""
把生成结果导出成一份可打印的 Word 文档，排版和页面"总览"一致，每天一页：
标题（第几天 + 从哪到哪）→ 路线图 → 每站名称和从上一站过来的车程。

只读已经生成好的图片和 DayResult，不调用任何外部服务。
"""
import io

from docx import Document
from docx.shared import Inches, Pt
from PIL import Image

import core
import trip_maps

IMAGE_WIDTH_IN = 6.8
MARGIN_IN = 0.6
COLUMN_WIDTHS_IN = (0.4, 3.9, 1.5, 1.2)   # 序号 / 地点 / 车程 / 距离，合计不超过图片宽度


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

    table = doc.add_table(rows=1, cols=4)
    table.style = "Light Grid Accent 1"
    for cell, text in zip(table.rows[0].cells, ("#", "地点", "从上一站车程", "距离")):
        cell.text = text
    for s in r.stops:
        row = table.add_row().cells
        row[0].text = str(s["order"])
        row[1].text = s["name"]
        if "leg_duration_s" in s:
            row[2].text = "约 " + core.format_duration(s["leg_duration_s"])
            row[3].text = core.format_distance(s.get("leg_distance_m", 0))
        else:
            row[2].text = "出发"
    total = table.add_row().cells
    total[1].text = "全天合计"
    total[2].text = "约 " + core.format_duration(r.duration_s)
    total[3].text = core.format_distance(r.distance_m)

    # 列宽要同时写在表格网格（LibreOffice/WPS 看这个）和每个单元格上（Word 看这个）
    table.autofit = False
    for column, width in zip(table.columns, COLUMN_WIDTHS_IN):
        column.width = Inches(width)
    for row in table.rows:
        for cell, width in zip(row.cells, COLUMN_WIDTHS_IN):
            cell.width = Inches(width)


def _map_only(image_path):
    """图片底部画了编号对照表，Word 里下面有表格，裁掉避免重复、也让一天正好排进一页"""
    with Image.open(image_path) as img:
        if img.height > trip_maps.MAP_HEIGHT:
            img = img.crop((0, 0, img.width, trip_maps.MAP_HEIGHT))
        out = io.BytesIO()
        img.save(out, format="PNG")
    out.seek(0)
    return out
