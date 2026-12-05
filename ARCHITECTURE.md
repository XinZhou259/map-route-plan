# 架构说明

## 分层与数据流

```
行程文档 (.docx/.txt/.md)
        │  docx_parser.parse_document()      规则解析
        ▼
   Itinerary  ──────────────────────────────  唯一的中间契约（纯数据，无 API 依赖）
        │  itinerary.to_text / from_text      页面上可编辑的纯文本形态
        │  itinerary.apply_defaults           补每天起终点 + 拼地区提示
        ▼
  trip_maps.generate_day_maps()               逐天编排：地理编码 → (可选)排序 → 路线 → 出图
        │        core.*                       所有外部服务调用集中在这一层
        ▼
   output/day1.png ... dayN.png  +  DayResult（距离/时长/顺序/每段车程/错误）
        │  trip_report.build_docx()           可打印的 Word：每天一页（标题、路线图、逐站车程）
```

上层入口有两个，走的是同一条链路：`app.py`（Streamlit 页面）和 `generate_maps.py`（命令行）。

## 模块表

| 模块 | 职责 | 依赖 | 被谁依赖 |
| --- | --- | --- | --- |
| `itinerary.py` | 数据模型 `Itinerary`/`DayPlan`、文本序列化、`apply_defaults` | 无 | `docx_parser`、`trip_maps`、`app`、`generate_maps` |
| `docx_parser.py` | 文档 → `Itinerary` 的规则解析 | `itinerary`、python-docx | `app`、`generate_maps` |
| `core.py` | 地理编码、距离矩阵、顺序求解、路线几何、画图 | Google API / OSRM / Pillow / staticmap | `trip_maps` |
| `trip_maps.py` | 逐天编排、地名缓存、失败隔离、汇总 | `core`、`itinerary` | `app`、`generate_maps` |
| `trip_report.py` | 结果导出成可打印 Word（每天一页） | `trip_maps`、`core.format_*`、python-docx、Pillow | `app` |
| `app.py` | Streamlit 页面 | 上面全部 | — |
| `generate_maps.py` | 命令行入口 | 上面全部 | — |

改动影响范围（blast radius）按这张表判断，不用重新读源码确认谁依赖谁。

## core.py 的关键设计

- **地点搜索用 Google Places API (New)，路线和距离矩阵用 OSRM 公共服务**：路线部分不追求实时路况，
  免费的够用；地点搜索对识别率敏感，用 Google。
- **底图用 Google Static Maps，标注自己画**：先用 `staticmap` 库纯计算出合适的 zoom/中心点（不下载瓦片），
  再据此请求底图，这样才能精确算出每个地点的像素坐标，画自定义编号圆圈和地名。
- **免费档 size 上限 640×640**：用 `scale=2` 出图，最终像素是请求尺寸的两倍。
- **路线折线要编码进 URL**：`_encode_polyline` 是标准 Google 折线编码；点太多会撑爆 URL，
  `_simplify_route_for_path` 用 Douglas-Peucker 逐步简化直到长度达标（上限 `MAX_PATH_ENCODED_LEN`）。
- **挨得近的标注会自动错开**：`_cluster_by_pixel_distance` 把像素距离小于阈值的点并查集分组，
  组内沿小圆环摆放并画引线——环线起点=终点这种完全重合的情况靠它才不会糊成一团。
- **顺序求解**：地点数 ≤ `EXACT_SOLVE_LIMIT`(9) 用全排列取最优，超过退化为最近邻 + 2-opt。
  模式有 `fixed_both` / `loop` / `free`。

## 解析规则（docx_parser）

规则解析必然有识别不准的时候，定位是"给页面提供一份初稿"，最终以用户在页面上确认的文本为准。

1. **天标题**：`Day 3` / `DAY3` / `Day: 3` / `D3.` / `第3天` / `第三天`。第一条天标题之前的内容，
   首行当行程标题，其余进 `unparsed`。
2. **一行内多个地点**：按 `→ -> => 、 ；` 等分隔符切开。
3. **前缀剥离**：反复剥掉项目符号、`09:30` / `14:30-16:00` 时间、`上午/下午/傍晚`、`1.` / `(2)` 序号。
4. **括号备注**：`（...）`、`(...)` 内容整段去掉。
5. **噪声行**：`备注/注意/提示/Tips/预算/天气...` 开头的行、纯数字行，直接丢进 `unparsed`。
6. **取名策略**：
   - 整行没有中文 → 整行就是地名（英文行程文档）。
   - 中英混排 → 只取里面最长的英文专名（"落地 Kona International Airport，取车" → `Kona International Airport`）。
     英文地名里的半角逗号算名字的一部分（`Hilo Farmers Market, Hawaii` 不会被拆开）。
   - 纯中文 → 长度 ≤ `MAX_CJK_PLACE_LEN`(24) 且不以句号结尾时整行当地名，否则算叙述文字丢进 `unparsed`。
7. 相邻重复地点会被合并（`Itinerary.cleaned`），否则画不出路线。

## 页面交互要点（app.py）

- 行程文本框用 `key="itinerary_text"`。**页面下方的按钮不能直接改已渲染的输入框**，
  改动先写进 `st.session_state["pending_text"]`，下一轮 run 在控件创建前写回——这是 Streamlit 的既定限制。
- 生成结果存在 `st.session_state["results"]`，切 tab / 下载都不会触发重新生成。
- 「每天起终点」是显式的编辑动作（点按钮把酒店补进文本框），不是生成时的隐式转换——
  抵达/离开那天（机场进出）补得不对时用户能当场看见并改掉。
- 地区提示是搜索用的修饰词，不属于行程本身，只在生成时通过 `apply_defaults(region_hint=...)` 拼接。

## 错误处理

单天失败（地名查不到、OSRM 报错、网络抖动）不会中断整趟行程：错误记在该天的 `DayResult.error` 上，
其余天照常出图，页面和命令行都会把失败的天单独标出来。

## 测试

`tests/` 全部离线，不调用任何外部服务：

| 文件 | 覆盖 |
| --- | --- |
| `test_docx_parser.py` | 天标题识别、前缀剥离、分隔符、中英混排取名、噪声过滤、示例 docx/txt 端到端解析 |
| `test_itinerary.py` | 清理规则、文本序列化往返、补起终点、地区提示拼接 |
| `test_trip_maps.py` | 编排逻辑（外部调用全部 monkeypatch）：顺序、失败隔离、地名缓存、环线判定、汇总 |
| `test_core.py` | 纯计算部分：折线编码、RDP 简化、标注聚簇、顺序求解、格式化、缺字检测 |
| `test_trip_report.py` | Word 导出：标题/路线/逐站车程、裁掉图片底部对照表、失败的天 |
| `test_app_smoke.py` | Streamlit `AppTest` 冒烟：渲染、按钮状态、补起终点写回（不点生成） |

联网部分（Google/OSRM/真实出图）靠手动跑一次 `generate_maps.py samples/big_island_7days.docx` 验证（示例文档只在本地，不入库）。

## 扩展点

- **换地图/地理编码服务**：只改 `core.py`，保持 `geocode` / `geocode_all` / `build_duration_matrix` /
  `get_route_geometry` / `render_map` 的签名，上层不用动（`free-stack-osm-nominatim` 分支就是这么做的）。
- **支持新的文档格式**：在 `docx_parser.parse_document` 里加分支，产出行文本即可复用全部解析规则。
- **换成 LLM 解析**：实现一个同样返回 `Itinerary` 的函数替换 `parse_document` 即可，其余层无感知。
