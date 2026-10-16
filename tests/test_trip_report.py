# -*- coding: utf-8 -*-
"""Word 导出：用本地假图片和 DayResult，不联网"""
import io

from docx import Document
from PIL import Image

import trip_maps
import trip_report


def fake_map(tmp_path, name="day1.png", legend_h=120):
    path = tmp_path / name
    Image.new("RGB", (trip_maps.MAP_WIDTH, trip_maps.MAP_HEIGHT + legend_h), "white").save(path)
    return str(path)


def ok_day(tmp_path):
    return trip_maps.DayResult(
        index=1, label="Day 1 (Fri, Dec 11): Arrival", image_path=fake_map(tmp_path),
        distance_m=30000, duration_s=2400,
        stops=[
            {"name": "Airport", "order": 1},
            {"name": "Walmart", "order": 2, "leg_distance_m": 5000, "leg_duration_s": 600},
            {"name": "Vidanta", "order": 3, "leg_distance_m": 25000, "leg_duration_s": 1800},
        ])


def read(data):
    return Document(io.BytesIO(data))


def test_每天标题_路线_图_每段车程(tmp_path):
    doc = read(trip_report.build_docx([ok_day(tmp_path)], title="Nuevo Vallarta"))
    texts = [p.text for p in doc.paragraphs]
    assert "Nuevo Vallarta" in texts
    assert "Day 1 (Fri, Dec 11): Arrival" in texts
    assert "路线：Airport → Walmart → Vidanta" in texts
    assert len(doc.inline_shapes) == 1

    after_route = texts[texts.index("路线：Airport → Walmart → Vidanta") + 1:]
    assert [t for t in after_route if t] == [   # 图片段落本身没有文字
        "1. Airport",
        "↓ 约 10分钟 · 5.0 公里",
        "2. Walmart",
        "↓ 约 30分钟 · 25.0 公里",
        "3. Vidanta",
        "全天合计：约 40分钟 · 30.0 公里",
    ]
    assert not doc.tables


def test_图片裁掉底部对照表(tmp_path):
    doc = read(trip_report.build_docx([ok_day(tmp_path)]))
    shape = doc.inline_shapes[0]
    assert abs(shape.height / shape.width - trip_maps.MAP_HEIGHT / trip_maps.MAP_WIDTH) < 0.01


def test_失败的天也占一页并写明原因(tmp_path):
    failed = trip_maps.DayResult(index=2, label="Day 2", error="找不到地点：Nowhere")
    doc = read(trip_report.build_docx([ok_day(tmp_path), failed]))
    texts = [p.text for p in doc.paragraphs]
    assert "Day 2" in texts
    assert "这一天没有生成成功：找不到地点：Nowhere" in texts
    assert texts[-1] == "这一天没有生成成功：找不到地点：Nowhere"
