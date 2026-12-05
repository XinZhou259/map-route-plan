# -*- coding: utf-8 -*-
import os

import pytest

import docx_parser

SAMPLE_DIR = os.path.join(os.path.dirname(__file__), "..", "samples")


@pytest.mark.parametrize("line", [
    "Day 1 (7/27 周一) 抵达大岛",
    "DAY 2",
    "day3 科纳镇",
    "Day: 4",
    "D5. 火山公园",
    "第3天 希洛",
    "第三天",
])
def test_识别天标题(line):
    assert docx_parser._is_day_heading(line)


@pytest.mark.parametrize("line", [
    "Hilo Farmers Market",
    "住宿：Wyndham Kona",
    "3D 影院",
    "",
])
def test_不误判成天标题(line):
    assert not docx_parser._is_day_heading(line)


@pytest.mark.parametrize("line,expected", [
    ("- 09:30 Hulihe'e Palace", ["Hulihe'e Palace"]),
    ("1. Hilo Farmers Market", ["Hilo Farmers Market"]),
    ("• 14:30-16:00 Rainbow Falls", ["Rainbow Falls"]),
    ("上午 Puna Chocolate Company", ["Puna Chocolate Company"]),
    ("下午：Puuhonua o Honaunau", ["Puuhonua o Honaunau"]),
    ("地点：Waimea", ["Waimea"]),
])
def test_剥掉序号时间时段前缀(line, expected):
    assert docx_parser.extract_places(line) == expected


def test_箭头和顿号分隔的一行多个地点():
    line = "Anaehoomalu Bay → Puako Petroglyph Preserve、Hapuna Beach"
    assert docx_parser.extract_places(line) == [
        "Anaehoomalu Bay", "Puako Petroglyph Preserve", "Hapuna Beach"]


def test_中英混排只取英文专名():
    assert docx_parser.extract_places("落地 Kona International Airport，取车") == [
        "Kona International Airport"]
    assert docx_parser.extract_places("KTA Super Stores Kailua-Kona 采购") == [
        "KTA Super Stores Kailua-Kona"]


def test_英文地名里的逗号地址不被拆开():
    assert docx_parser.extract_places("去 Hilo Farmers Market, Hawaii 逛逛") == [
        "Hilo Farmers Market, Hawaii"]


def test_去掉括号备注():
    assert docx_parser.extract_places("Hulihe'e Palace（宫殿博物馆，门票另付）") == ["Hulihe'e Palace"]


def test_纯中文短地名保留():
    assert docx_parser.extract_places("- 阳明山国家公园") == ["阳明山国家公园"]


@pytest.mark.parametrize("line", [
    "吃三明治",
    "午餐：三明治",
    "拍照打卡",
    "休息一下",
])
def test_活动性文字不当成地点(line):
    assert docx_parser.extract_places(line) == []


def test_行动词后面跟着真地点仍保留():
    assert docx_parser.extract_places("吃完去 Hilo Farmers Market") == [
        "Hilo Farmers Market"]


def test_导航搜索词只取该段():
    lines = [
        "Day 2",
        "- 早餐 Alii Drive",
        "导航搜索词",
        "- Hulihe'e Palace",
        "Mokuaikaua Church",
        "KTA Super Stores Kailua-Kona",
        "备注：注意防晒",
    ]
    result = docx_parser.parse_lines(lines)
    assert [d.label for d in result.days] == ["Day 2"]
    assert result.days[0].stops == [
        "Hulihe'e Palace", "Mokuaikaua Church", "KTA Super Stores Kailua-Kona"]
    assert all("早餐" not in u for u in result.unparsed)


def test_导航清单遇到时间安排就收尾():
    lines = [
        "Day 2",
        "导航搜索词 / Google Maps Search：",
        "• KTA Super Stores - Kailua-Kona (Palani Rd店，超市首选)",
        "• Anaehoomalu Bay / A-Bay (下午海滩)",
        "方案 A（原方案）：Hale Cocoa 咖啡巧克力农场 + 避难所",
        "08:30 步行前往 Journey Cafe 吃早餐。",
        "采购面包、鸡蛋",
        "地址：78-6772 Makenawai Street, Kailua-Kona, HI 96740",
    ]
    result = docx_parser.parse_lines(lines)
    assert result.days[0].stops == ["KTA Super Stores - Kailua-Kona", "Anaehoomalu Bay / A-Bay"]


def test_中文叙述里优先取括号中的英文原名():
    assert docx_parser.extract_places(
        "22:00 左右 抵达科纳国际机场 (Kona International Airport - KOA)。") == [
        "Kona International Airport - KOA"]
    assert docx_parser.extract_places(
        "参观胡里海王宫 (Hulihe'e Palace) 与莫库阿伊卡瓦教堂 (Mokuaikaua Church)。") == [
        "Hulihe'e Palace", "Mokuaikaua Church"]


def test_冒号结尾的小标题不当成地点():
    assert docx_parser.extract_places("行程 / Itinerary：") == []


def test_中英混排里的噪声英文词不当成地点():
    assert docx_parser.extract_places("前往机场 Budget 租车柜台提车。") == []


def test_解析带导航清单的夏威夷docx():
    path = os.path.join(SAMPLE_DIR, "夏威夷大岛_7天6晚_修改版_Day5双方案.docx")
    if not os.path.exists(path):
        pytest.skip("samples/ 里的行程文档只放本地，不入库")
    result = docx_parser.parse_document(path)
    assert len(result.days) == 7
    assert result.days[0].stops == ["Kona International Airport - KOA"]
    assert result.days[1].stops[-1] == "Puako Petroglyph Archaeological Preserve"
    assert len(result.days[1].stops) == 7
    assert result.days[6].stops[-1] == "Kona International Airport"


@pytest.mark.parametrize("line", [
    "备注：来回车程较长，早点出发",
    "Tips: bring sunscreen and water",
    "提示：岛上加油站少",
    "2026",
    "岛上加油站比较少，建议每次经过大镇子的时候都顺手把油加满再继续往前开。",
])
def test_说明性文字不当成地点(line):
    assert docx_parser.extract_places(line) == []


def test_网页搜索占位词不当成地点():
    assert docx_parser.extract_places("Google Maps Search") == []
    assert docx_parser.extract_places("Google Maps Search: Kona") == []


def test_解析纯文本行():
    lines = [
        "夏威夷大岛行程",
        "住宿：Wyndham Kona",
        "Day 1 抵达",
        "- Kona International Airport",
        "- Wyndham Kona",
        "Day 2 出海",
        "备注：注意防晒",
        "- Kealakekua Bay",
    ]
    result = docx_parser.parse_lines(lines)
    assert result.title == "夏威夷大岛行程"
    assert [d.label for d in result.days] == ["Day 1 抵达", "Day 2 出海"]
    assert result.days[0].stops == ["Kona International Airport", "Wyndham Kona"]
    assert result.days[1].stops == ["Kealakekua Bay"]
    # 没识别成地点的内容不丢，留给页面展示
    assert any("Wyndham Kona" in u for u in result.unparsed)
    assert any("防晒" in u for u in result.unparsed)


def test_没有天标题时不产出任何一天():
    assert docx_parser.parse_lines(["随便写点什么", "Kona"]).days == []


def test_解析示例docx():
    path = os.path.join(SAMPLE_DIR, "big_island_7days.docx")
    if not os.path.exists(path):
        pytest.skip("samples/ 里的行程文档只放本地，不入库")
    result = docx_parser.parse_document(path)
    assert len(result.days) == 7
    assert result.days[0].stops == ["Kona International Airport"]
    assert result.days[5].stops[-1] == "Punaluu Bay"
    assert all(day.stops for day in result.days)


def test_解析txt文件(tmp_path):
    path = tmp_path / "trip.txt"
    path.write_text("Day 1\n- Kona International Airport\n- Wyndham Kona\n", encoding="utf-8")
    result = docx_parser.parse_document(str(path))
    assert result.days[0].stops == ["Kona International Airport", "Wyndham Kona"]
