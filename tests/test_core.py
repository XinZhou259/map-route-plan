# -*- coding: utf-8 -*-
"""core 里纯计算部分的测试（不联网、不调用任何外部接口）"""
import core


def test_编码折线():
    # Google Encoded Polyline 官方示例
    points = [(38.5, -120.2), (40.7, -120.95), (43.252, -126.453)]
    assert core._encode_polyline(points) == "_p~iF~ps|U_ulLnnqC_mqNvxq`@"


def test_折线简化去掉共线的点():
    points = [(0, 0), (0, 1), (0, 2), (1, 3), (0, 4)]
    simplified = core._rdp_simplify(points, epsilon=0.5)
    assert simplified[0] == (0, 0) and simplified[-1] == (0, 4)
    assert (0, 1) not in simplified   # 近似共线，被去掉
    assert (1, 3) in simplified       # 拐点，保留


def test_挨得近的点归为一簇():
    points = [(0, 0), (5, 5), (200, 200)]
    clusters = core._cluster_by_pixel_distance(points, radius=20)
    assert sorted(len(c) for c in clusters) == [1, 2]


def test_固定首尾时只重排中间点():
    # 0 -> 2 -> 1 -> 3 比按原顺序更短
    matrix = [
        [0, 10, 1, 10],
        [10, 0, 1, 1],
        [1, 1, 0, 10],
        [10, 1, 10, 0],
    ]
    order, cost = core.solve_order(matrix, 4, mode="fixed_both", start_idx=0, end_idx=3)
    assert order[0] == 0 and order[-1] == 3
    assert order == [0, 2, 1, 3]
    assert cost == 3


def test_环线回到起点():
    matrix = [
        [0, 1, 2],
        [1, 0, 1],
        [2, 1, 0],
    ]
    order, _ = core.solve_order(matrix, 3, mode="loop", start_idx=0)
    assert order[0] == 0 and order[-1] == 0
    assert len(order) == 4


def test_地点较多时走近似解():
    n = core.EXACT_SOLVE_LIMIT + 2
    matrix = [[abs(i - j) for j in range(n)] for i in range(n)]
    order, _ = core.solve_order(matrix, n, mode="fixed_both", start_idx=0, end_idx=n - 1)
    assert order == list(range(n))


def test_格式化时长和距离():
    assert core.format_duration(90) == "2分钟"
    assert core.format_duration(3900) == "1小时5分钟"
    assert core.format_distance(12340) == "12.3 公里"


def test_优化时遇到空值不会炸():
    matrix = [
        [0, 1, None],
        [1, 0, 1],
        [None, 1, 0],
    ]
    order, cost = core.solve_order(matrix, 3, mode="fixed_both", start_idx=0, end_idx=2)
    assert order == [0, 1, 2]
    assert cost == 2


def test_有点完全不可达时仍然给出顺序():
    matrix = [
        [0, 1, None, 2],
        [1, 0, None, 1],
        [None, None, 0, None],
        [2, 1, None, 0],
    ]
    order, _ = core.solve_order(matrix, 4, mode="loop", start_idx=0)
    assert order[0] == 0 and order[-1] == 0
    assert sorted(order[1:-1]) == [1, 2, 3]


def test_默认沿用系统代理(monkeypatch):
    monkeypatch.delenv("IGNORE_SYSTEM_PROXY", raising=False)
    assert core._make_session().trust_env


def test_设了IGNORE_SYSTEM_PROXY才绕过系统代理(monkeypatch):
    monkeypatch.setenv("IGNORE_SYSTEM_PROXY", "1")
    assert not core._make_session().trust_env


def test_识别字体里缺的字():
    from PIL import ImageFont
    fallback = ImageFont.load_default(20)   # Pillow 自带字体：只有基本拉丁字母
    assert core._missing_chars(fallback, "Hilo Market") == []
    assert sorted(core._missing_chars(fallback, "Señora 中")) == sorted(["ñ", "中"])


def test_候选字体都没有时退回自带字体(monkeypatch):
    monkeypatch.setattr(core, "_FONT_CANDIDATES", ["/no/such/font.ttf"])
    assert core._font_for("Hilo", 20) is not None


def test_simplify_route_for_path_keeps_escaped_length_within_budget():
    import random
    from urllib.parse import quote_plus
    random.seed(1)
    lat, lon, pts = 20.9, -156.3, []
    for _ in range(9000):
        lat += random.uniform(-3e-4, 3e-4)
        lon += random.uniform(0, 3e-4)
        pts.append((lat, lon))
    encoded = core._simplify_route_for_path(pts)
    assert len(quote_plus(encoded)) <= core.MAX_PATH_ENCODED_LEN
