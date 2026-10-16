# -*- coding: utf-8 -*-
import itinerary as itin


def make(days):
    return itin.Itinerary(days=[itin.DayPlan(label=l, stops=s) for l, s in days])


def test_清理空白项和相邻重复():
    result = make([("Day 1", ["  A  ", "", "A", "B"])]).cleaned()
    assert result.days[0].stops == ["A", "B"]


def test_清理后丢掉没有地点的天():
    assert make([("Day 1", []), ("Day 2", ["A"])]).cleaned().days[0].label == "Day 2"


def test_文本序列化往返():
    original = make([("Day 1 抵达", ["A", "B"]), ("Day 2", ["C"])])
    restored = itin.from_text(itin.to_text(original))
    assert [(d.label, d.stops) for d in restored.days] == [
        ("Day 1 抵达", ["A", "B"]), ("Day 2", ["C"])]


def test_文本里没有天标题时自动补一个():
    result = itin.from_text("A\nB")
    assert result.days[0].label == "Day 1"
    assert result.days[0].stops == ["A", "B"]


def test_补默认起终点():
    result = itin.apply_defaults(make([("Day 1", ["A", "B"])]), start="Hotel", end="Hotel")
    assert result.days[0].stops == ["Hotel", "A", "B", "Hotel"]


def test_机场旁边不补酒店():
    result = itin.apply_defaults(make([
        ("Day 1", ["Kona International Airport"]),
        ("Day 7", ["Beach", "Kona International Airport"]),
    ]), start="Hotel", end="Hotel")
    assert result.days[0].stops == ["Kona International Airport", "Hotel"]
    assert result.days[1].stops == ["Hotel", "Beach", "Kona International Airport"]


def test_已经是默认起终点时不重复补():
    result = itin.apply_defaults(make([("Day 1", ["Hotel", "A", "Hotel"])]),
                                 start="Hotel", end="Hotel")
    assert result.days[0].stops == ["Hotel", "A", "Hotel"]


def test_地区提示拼在地点后面():
    result = itin.apply_defaults(make([("Day 1", ["Waimea", "Hilo, Hawaii"])]),
                                 region_hint="Hawaii")
    # 已经含有提示词的不重复拼
    assert result.days[0].stops == ["Waimea, Hawaii", "Hilo, Hawaii"]


def test_默认起终点也会带上地区提示():
    result = itin.apply_defaults(make([("Day 1", ["A"])]), start="Hotel", region_hint="Hawaii")
    assert result.days[0].stops[0] == "Hotel, Hawaii"


def test_none_也会被当成空行程处理():
    result = itin.Itinerary(title=None, days=[itin.DayPlan(label="Day 3", stops=None)], unparsed=None).cleaned()
    assert result.title == ""
    assert result.days == []
    assert result.unparsed == []


def test_from_text_会去掉地点后面的说明尾巴():
    result = itin.from_text(
        "# Day 3\n"
        "Hilo Farmers Market\n"
        "Akaka Falls State Park这是day 3 的信息\n"
    )
    assert result.days[0].stops == ["Hilo Farmers Market", "Akaka Falls State Park"]


def test_构造时就会把_none_归一化():
    day = itin.DayPlan(label=None, stops=None)
    trip = itin.Itinerary(title=None, days=None, unparsed=None)
    assert day.label == ""
    assert day.stops == []
    assert trip.title == ""
    assert trip.days == []
    assert trip.unparsed == []
