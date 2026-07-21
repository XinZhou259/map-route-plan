# -*- coding: utf-8 -*-
"""夏威夷大岛 7 天 6 晚行程 —— 按 docx 原文顺序整理，不重新排序（保留原本设计的路线逻辑）"""

HOTEL = "Wyndham Kona, Hawaii"
AIRPORT = "Kona International Airport, Hawaii"

# 大岛（Hawaii Island）大致范围，用来防止同名地点被误配到其他州/其他岛
VIEWBOX = (-156.3, 18.85, -154.7, 20.35)

DAYS = [
    {
        "label": "Day 1 (7/27 周一) 抵达大岛",
        "stops": [AIRPORT, HOTEL],
    },
    {
        "label": "Day 2 (7/28 周二) 科纳镇步行日",
        "stops": [
            HOTEL,
            "Alii Drive, Kailua-Kona, Hawaii",  # 代表 Journey Cafe 早餐点（该小店在OSM地图上查不到，用同街道近似位置）
            "Hulihe'e Palace, Hawaii",
            "Mokuaikaua Church, Hawaii",
            "King Kamehameha Beach Hawaii",  # 代表 Kamakahonu Beach（同一片海滩，紧邻酒店）
            "Anaehoomalu Bay, Hawaii",
            "Puako Petroglyph Archaeological Preserve, Hawaii",
            "KTA Super Stores Kailua-Kona, Hawaii",
            HOTEL,
        ],
    },
    {
        "label": "Day 3 (7/29 周三) 希洛大集市+阿卡卡瀑布+黑沙滩",
        "stops": [
            HOTEL,
            "Hilo Farmers Market, Hawaii",
            "Liliuokalani Gardens, Hilo, Hawaii",
            "Richardson Beach Park, Hawaii",
            "Rainbow Falls, Hilo, Hawaii",
            "Akaka Falls State Park, Hawaii",
            HOTEL,
        ],
    },
    {
        "label": "Day 4 (7/30 周四) 绿沙滩与南角",
        "stops": [
            HOTEL,
            "Ka Lae South Point, Hawaii",
            "Papakolea Green Sand Beach, Hawaii",
            HOTEL,
        ],
    },
    {
        "label": "Day 5 (7/31 周五) 咖啡农场与避难所",
        "stops": [
            HOTEL,
            "Puna Chocolate Company, Kailua-Kona, Hawaii",
            "Puuhonua o Honaunau, Hawaii",
            HOTEL,
        ],
    },
    {
        "label": "Day 6 (8/1 周六) 火山国家公园+普纳鲁吾黑沙滩",
        "stops": [
            HOTEL,
            "Kilauea Visitor Center, Hawaii",
            "Thurston Lava Tube, Hawaii",
            "Kilauea Iki Trail, Hawaii",
            "Punaluu Bay, Hawaii",
            HOTEL,
        ],
    },
    {
        "label": "Day 7 (8/2 周日) 哈普纳海滩+威美亚+机场还车",
        "stops": [
            HOTEL,
            "Hapuna Beach State Park, Hawaii",
            "Puukohola Heiau National Historic Site, Hawaii",
            "Waimea, Hawaii",
            AIRPORT,
        ],
    },
]
