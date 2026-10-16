# CLAUDE.md

给接手这个项目的 AI agent 的约定。项目全貌见 [README.md](README.md)，分层和模块依赖见
[ARCHITECTURE.md](ARCHITECTURE.md)（判断改动影响范围时直接查那张模块表，不用重新读源码确认依赖）。

## 这个项目是什么

把任意一份多天行程文档变成每天一张驾车路线图的工具。**通用工具，不是给某一趟旅行写的脚本**——
`samples/` 下的夏威夷大岛行程只是示例和测试数据。

## 硬性约定

- **不要把具体某趟行程写死进代码**。目的地、酒店、地点列表一律来自用户上传的文档或页面输入。
  新增示例行程放 `samples/`。
- **外部服务调用只出现在 `core.py`**。上层（`app.py` / `trip_maps.py` / `generate_maps.py`）不直接
  发请求，这样换地图服务只需要动一个文件。
- **`docx_parser` 只依赖 `itinerary`**，不许反向依赖 `core` 或 Streamlit——它要能脱离网络和页面单测。
- **解析规则改动必须配套测试**：`tests/test_docx_parser.py` 里按规则分类写，改哪条规则加/改哪条用例。
- **API key 只从 `.env` 读**（`GOOGLE_MAPS_API_KEY`），不要硬编码、不要提交。
- 一律 UTF-8。`.bat` 文件全篇纯 ASCII（中文会让 cmd.exe 批处理解析错位）。

## 常用命令

```bash
.venv\Scripts\python.exe -m pytest tests -q    # 全量（离线，几秒）
python -m pytest tests/test_docx_parser.py -q  # 只测解析
.venv\Scripts\python.exe -m streamlit run app.py  # 起页面（或双击 run_app.bat）
.venv\Scripts\python.exe generate_maps.py samples/big_island_7days.docx --region Hawaii   # 联网端到端验证
```

## 测试范围怎么定

按 blast radius 走，别习惯性跑全量（本项目没有 CI）：

| 改动 | 该跑什么 |
| --- | --- |
| 只改一条解析规则/一个正则 | `tests/test_docx_parser.py` 里对应的那几个用例（`-k`） |
| 改 `docx_parser.py` 内部实现，没动 `Itinerary` 结构 | `tests/test_docx_parser.py` |
| 改 `itinerary.py`（结构或函数签名） | `test_itinerary.py` + `test_docx_parser.py` + `test_trip_maps.py` + `test_app_smoke.py`（所有人都依赖它） |
| 改 `core.py` 的纯计算部分 | `test_core.py` |
| 改 `core.py` 的对外函数签名 | `test_core.py` + `test_trip_maps.py`，并手动联网跑一次 `generate_maps.py` |
| 只改 `app.py` 布局/文案 | `test_app_smoke.py` |
| 改 Word 导出（`trip_report.py`） | `test_trip_report.py`，版式手动导出一次用 Word 打开看 |
| 改出图逻辑（`render_map`） | 单测覆盖不到视觉效果，**手动跑一次 `generate_maps.py` 看图** |

联网的那次手动验证只在真的动了 `core.py` 或出图逻辑时做，日常改解析/页面不需要（会花 API 额度）。

## 分支

- `main`：Google Places + Google Static Maps（要 key，识别率高）。**默认在这里开发。**
- `free-stack-osm-nominatim`：Nominatim + OSM 瓦片（不要 key，慢且识别率一般）。
  两个分支只有 `core.py` 不同，对外签名一致。

free 分支目前还停在旧版（单次生成的页面，没有文档解析和多天 tab）。往那边同步时：
把 `app.py` / `itinerary.py` / `docx_parser.py` / `trip_maps.py` / `tests/` cherry-pick 过去即可，
唯一要注意的是 `tests/test_core.py` 测的是 Google 版特有的折线编码和简化函数（`_encode_polyline` /
`_rdp_simplify`），free 分支没有这些函数，需要替换成对应的 OSM 版用例。
