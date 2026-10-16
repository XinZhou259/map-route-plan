# -*- coding: utf-8 -*-
"""trip_maps 的编排逻辑测试：所有外部调用（Google / OSRM / 出图）都打桩，不联网"""
import core
import itinerary as itin
import trip_maps

COORDS = {
    "Hotel": (19.60, -155.98),
    "A": (19.70, -155.90),
    "B": (19.50, -155.80),
    "Bad": None,
}


def make_itinerary(days):
    return itin.Itinerary(days=[itin.DayPlan(label=l, stops=s) for l, s in days])


def fake_core(monkeypatch, calls=None):
    def geocode(name, viewbox=None, restrict=False):
        if calls is not None:
            calls.append(name)
        coord = COORDS.get(name)
        if coord is None:
            raise core.RouteError(f"找不到地点：{name}")
        return coord[0], coord[1], name

    def get_route_geometry(coords):
        return ([(lat, lon) for lat, lon in coords], 1000.0 * len(coords), 60.0 * len(coords),
                [(1000.0, 60.0)] * (len(coords) - 1))

    def render_map(stops, route_points, out_path, **kwargs):
        with open(out_path, "w", encoding="utf-8") as f:
            f.write("fake png")
        return out_path

    monkeypatch.setattr(core, "geocode", geocode)
    monkeypatch.setattr(core, "get_route_geometry", get_route_geometry)
    monkeypatch.setattr(core, "render_map", render_map)


def test_每天各出一张图(monkeypatch, tmp_path):
    fake_core(monkeypatch)
    results = trip_maps.generate_day_maps(
        make_itinerary([("Day 1", ["Hotel", "A"]), ("Day 2", ["Hotel", "B", "Hotel"])]),
        str(tmp_path))

    assert [r.index for r in results] == [1, 2]
    assert all(r.ok for r in results)
    assert results[0].image_path.endswith("day1.png")
    assert results[1].image_path.endswith("day2.png")
    assert [s["name"] for s in results[1].stops] == ["Hotel", "B", "Hotel"]


def test_每段车程挂在到达的那一站上(monkeypatch, tmp_path):
    fake_core(monkeypatch)
    r = trip_maps.generate_day_maps(
        make_itinerary([("Day 1", ["Hotel", "A", "B"])]), str(tmp_path))[0]
    assert len(r.legs) == 2
    assert "leg_duration_s" not in r.stops[0]
    assert [s["leg_duration_s"] for s in r.stops[1:]] == [60.0, 60.0]


def test_默认按文档顺序不重排(monkeypatch, tmp_path):
    fake_core(monkeypatch)
    monkeypatch.setattr(core, "build_duration_matrix",
                        lambda coords: (_ for _ in ()).throw(AssertionError("不该调用")))
    results = trip_maps.generate_day_maps(
        make_itinerary([("Day 1", ["Hotel", "B", "A"])]), str(tmp_path))
    assert [s["name"] for s in results[0].stops] == ["Hotel", "B", "A"]


def test_地点不足两个记为失败但不影响其它天(monkeypatch, tmp_path):
    fake_core(monkeypatch)
    results = trip_maps.generate_day_maps(
        make_itinerary([("Day 1", ["Hotel"]), ("Day 2", ["Hotel", "A"])]), str(tmp_path))
    assert not results[0].ok and "2 个地点" in results[0].error
    assert results[1].ok


def test_单天地名查不到不中断整趟(monkeypatch, tmp_path):
    fake_core(monkeypatch)
    results = trip_maps.generate_day_maps(
        make_itinerary([("Day 1", ["Hotel", "Bad"]), ("Day 2", ["Hotel", "A"])]), str(tmp_path))
    assert not results[0].ok and "找不到地点" in results[0].error
    assert results[1].ok


def test_osrm_no_route时改用直线降级(monkeypatch, tmp_path):
    fake_core(monkeypatch)
    captured = {}

    def get_route_geometry(coords):
        raise core.RouteError('OSRM 路线请求失败：HTTP 400: {"message":"Impossible route between points","code":"NoRoute"}')

    def render_map(stops, route_points, out_path, **kwargs):
        captured["route_points"] = route_points
        with open(out_path, "w", encoding="utf-8") as f:
            f.write("fake png")
        return out_path

    monkeypatch.setattr(core, "get_route_geometry", get_route_geometry)
    monkeypatch.setattr(core, "render_map", render_map)

    results = trip_maps.generate_day_maps(
        make_itinerary([("Day 1", ["Hotel", "A", "B"])]), str(tmp_path))

    assert results[0].ok
    assert results[0].note
    assert captured["route_points"] == [COORDS["Hotel"], COORDS["A"], COORDS["B"]]
    assert len(results[0].legs) == 2
    assert results[0].distance_m == sum(l["distance_m"] for l in results[0].legs)


def test_重复地名只查一次(monkeypatch, tmp_path):
    calls = []
    fake_core(monkeypatch, calls)
    trip_maps.generate_day_maps(
        make_itinerary([("Day 1", ["Hotel", "A", "Hotel"]), ("Day 2", ["Hotel", "A"])]),
        str(tmp_path))
    assert calls == ["Hotel", "A"]


def test_优化模式下矩阵空值也能继续生成(monkeypatch, tmp_path):
    fake_core(monkeypatch)

    def build_duration_matrix(coords):
        return (
            [
                [0, 10, None],
                [10, 0, 5],
                [None, 5, 0],
            ],
            [
                [0, 100, None],
                [100, 0, 50],
                [None, 50, 0],
            ],
        )

    monkeypatch.setattr(core, "build_duration_matrix", build_duration_matrix)

    results = trip_maps.generate_day_maps(
        make_itinerary([("Day 1", ["Hotel", "A", "B"])]),
        str(tmp_path),
        optimize=True,
    )

    assert results[0].ok
    assert [s["name"] for s in results[0].stops] == ["Hotel", "A", "B"]


def test_优化模式下首尾相同按环线处理(monkeypatch):
    monkeypatch.setattr(core, "build_duration_matrix", lambda coords: ([[0] * len(coords)], None))
    captured = {}

    def solve_order(matrix, n, mode, start_idx=None, end_idx=None):
        captured.update(mode=mode, n=n, end_idx=end_idx)
        return list(range(n)) + [0], 0

    monkeypatch.setattr(core, "solve_order", solve_order)
    names, coords = trip_maps._optimize(["Hotel", "A", "B", "Hotel"],
                                        [COORDS["Hotel"], COORDS["A"], COORDS["B"], COORDS["Hotel"]])
    assert captured["mode"] == "loop"
    assert captured["n"] == 3          # 环线只把起点算一次
    assert names[0] == names[-1] == "Hotel"
    assert len(names) == len(coords) == 4


def test_优化模式下首尾不同则固定首尾(monkeypatch):
    monkeypatch.setattr(core, "build_duration_matrix", lambda coords: ([[0] * len(coords)], None))
    captured = {}

    def solve_order(matrix, n, mode, start_idx=None, end_idx=None):
        captured.update(mode=mode, n=n, end_idx=end_idx)
        return list(range(n)), 0

    monkeypatch.setattr(core, "solve_order", solve_order)
    trip_maps._optimize(["Hotel", "A", "B"], [COORDS["Hotel"], COORDS["A"], COORDS["B"]])
    assert captured["mode"] == "fixed_both"
    assert captured["end_idx"] == 2


def test_汇总只统计成功的天():
    results = [
        trip_maps.DayResult(index=1, label="Day 1", distance_m=1000, duration_s=600),
        trip_maps.DayResult(index=2, label="Day 2", distance_m=5000, duration_s=999, error="失败"),
    ]
    assert trip_maps.summarize(results) == {
        "days": 2, "ok": 1, "failed": 1, "total_distance_m": 1000, "total_duration_s": 600}


def test_搜到远处同名地点时在行程附近重搜(monkeypatch, tmp_path):
    fake_core(monkeypatch)
    calls = []

    def geocode(name, viewbox=None, restrict=False):
        calls.append((name, viewbox))
        if name == "Rainbow Falls":
            return (19.72, -155.11, name) if restrict else (48.5, -121.4, name)  # 只有限定区域才搜到夏威夷
        lat, lon = COORDS[name]
        return lat, lon, name

    monkeypatch.setattr(core, "geocode", geocode)
    r = trip_maps.generate_day_maps(
        make_itinerary([("Day 1", ["Hotel", "A", "Rainbow Falls", "B"])]), str(tmp_path))[0]
    assert r.stops[2]["lat"] == 19.72
    assert sum(1 for n, box in calls if box) == 1   # 只有离群的那个重搜


def test_远处的唯一地点重搜后不更近就保留原结果(monkeypatch):
    def geocode(name, viewbox=None, restrict=False):
        if name == "Far":
            return 40.0, -100.0, name
        lat, lon = COORDS[name]
        return lat, lon, name

    monkeypatch.setattr(core, "geocode", geocode)
    cache = trip_maps.PlaceCache()
    cache.fix_outliers(["Hotel", "A", "B", "Far"])
    assert cache.get("Far")["lat"] == 40.0


def test_查不到的地点只查一次(monkeypatch, tmp_path):
    calls = []
    fake_core(monkeypatch, calls)
    trip_maps.generate_day_maps(make_itinerary([("Day 1", ["Hotel", "Bad"])]), str(tmp_path))
    assert calls.count("Bad") == 1


def test_跨多次生成复用缓存但重试查不到的地点(monkeypatch, tmp_path):
    calls = []
    fake_core(monkeypatch, calls)
    cache = trip_maps.PlaceCache()
    plan = make_itinerary([("Day 1", ["Hotel", "A", "Bad"])])
    trip_maps.generate_day_maps(plan, str(tmp_path), cache=cache)
    trip_maps.generate_day_maps(plan, str(tmp_path), cache=cache)
    assert calls.count("Hotel") == 1   # 查到的不再花接口额度
    assert calls.count("Bad") == 2     # 查不到的下次生成重试（可能只是网络抖动）


def test_显示名去掉地区提示():
    assert trip_maps.short_name("Hilo Farmers Market, Hawaii") == "Hilo Farmers Market"
