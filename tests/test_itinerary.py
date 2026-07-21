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
