# -*- coding: utf-8 -*-
"""页面冒烟测试：只验证 UI 能正常渲染和交互，不点"生成"（那一步要联网调接口）"""
import os

import pytest
from streamlit.testing.v1 import AppTest

APP = os.path.join(os.path.dirname(__file__), "..", "app.py")

ITINERARY = "# Day 1 抵达\nKona International Airport\nWyndham Kona\n\n# Day 2 出海\nKealakekua Bay"


@pytest.fixture
def app():
    at = AppTest.from_file(APP, default_timeout=30)
    at.run()
    return at


def test_页面正常渲染(app):
    assert not app.exception
    assert "行程路线图生成器" in app.title[0].value


def test_行程内容会汇总成每天几个地点(app):
    app.text_area[0].set_value(ITINERARY).run()
    assert not app.exception
    assert any("Day 1 抵达（2 个地点）" in c.value for c in app.caption)


def test_没有行程时生成按钮不可点(app):
    generate = [b for b in app.button if "生成" in b.label][0]
    assert generate.disabled


def input_by_label(app, label):
    return [t for t in app.text_input if t.label.startswith(label)][0]


def test_补起终点按钮把酒店写回行程框(app):
    app.text_area[0].set_value(ITINERARY)
    input_by_label(app, "每天起点").set_value("Wyndham Kona")
    input_by_label(app, "每天终点").set_value("Wyndham Kona").run()   # 按钮可用状态要在下一轮 run 才更新
    [b for b in app.button if "补到每天首尾" in b.label][0].click().run()

    assert not app.exception
    lines = app.text_area[0].value.strip().splitlines()
    assert lines[1] == "Kona International Airport"       # Day 1 从机场出发，首部不补酒店
    assert lines[lines.index("# Day 2 出海") + 1] == "Wyndham Kona"  # Day 2 首部补上了
    assert lines[-1] == "Wyndham Kona"                      # Day 2 末尾补上了
