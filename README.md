# Trip Route Mapper · 行程路线图生成器

把一份多天的旅行行程文档（Word / txt / Markdown）变成**每天一张驾车路线图**：自动识别每天去哪些地方、
算出实际驾车路线、把编号和地名画在地图上，页面上分天查看，可单张或打包下载。

工具本身与目的地无关——换成任何城市/国家的行程文档都能用。

## 能做什么

- **上传行程文档自动拆解**：按 `Day 3` / `第3天` 这类标题切分每天，逐行抽出地点名（会剥掉序号、时间、
  上午/下午前缀，去掉括号备注，中英混排时优先取英文专名）。
- **解析结果可当场编辑**：解析出的行程以纯文本呈现在页面上，确认/修改后再生成，不会拿着识别错的地名去画图。
- **一次生成整趟行程**：7 天就出 7 张图，页面上「总览」看全部、每天一个 tab 看大图，支持 ZIP 打包下载。
- **可打印的 Word 文件**：所有天导出到一个 .docx，每天一页——标题、路线图、每站名称和从上一站过来的车程/距离。
- **顺序两种模式**：默认严格按文档里的先后顺序画（行程通常已经人工排好）；也可以勾选自动优化——固定当天
  首尾、重排中间点，按驾车时间最短。
- **命令行批量出图**：不想开页面时用 `generate_maps.py`。

## 快速开始

```bash
uv pip install -r requirements.txt
```

在项目根目录建 `.env`：

```
GOOGLE_MAPS_API_KEY=你的key
```

需要在 Google Cloud 控制台开启 **Places API (New)** 和 **Maps Static API**。

请求默认走系统代理（`HTTPS_PROXY` 等环境变量）。如果这些变量指向一个不可用的代理，在 `.env` 里加一行
`IGNORE_SYSTEM_PROXY=1` 改为直连。

启动页面：Windows **双击 `run_app.bat`**，macOS **双击 `run_app.command`**（或 `.venv\Scripts\python.exe -m streamlit run app.py` / `.venv/bin/python -m streamlit run app.py`），浏览器会自动打开。macOS 首次双击若被拦截，右键 → 打开。

命令行方式：

```bash
.venv\Scripts\python.exe generate_maps.py "行程.docx" --region Hawaii --start "Wyndham Kona" --end "Wyndham Kona"
```

| 参数 | 说明 |
| --- | --- |
| `-o, --out-dir` | 图片输出目录，默认 `output` |
| `--region` | 地区提示，拼在每个地点后参与搜索，避免同名地点定位到别处，**强烈建议填** |
| `--start` / `--end` | 每天默认起终点（比如酒店），当天首/末地点不是它时自动补上 |
| `--optimize` | 固定每天首尾、重排中间点（默认按文档原顺序） |

## 行程文档写成什么样最好认

行程文档放在本地的 `samples/` 目录（不提交到仓库）。要点：

- 每天用一行标题开头：`Day 1 ...`、`第1天 ...`、`D1. ...`
- 想省篇幅可以每天写一行 `导航搜索词：A → B → C`，有这行时只从这行取地点
- 地点一行一个，可以带序号、时间、上午/下午前缀；一行里多个地点用 `→` 或 `、` 分隔
- 括号里的备注、`备注:`/`提示:`/`Tips:` 开头的说明会被自动忽略
- 中文行程里保留英文地名，定位最准（`上午 Akaka Falls State Park`）

没识别成地点的行不会被丢掉，会在页面上列出来，可以自己补进行程。

## 两个分支：付费版 vs 免费版

| | `main`（默认） | `free-stack-osm-nominatim` |
| --- | --- | --- |
| 地点搜索 / 地理编码 | Google Places API (New) | Nominatim（OpenStreetMap） |
| 地图底图 | Google Maps Static API | OpenStreetMap 瓦片 |
| 路线 & 距离矩阵 | OSRM（免费公共服务） | OSRM（免费公共服务） |
| 是否要 API key | 要，按量计费 | 完全不要 |
| 地点识别率 | 高，小店/新地点也能搜到 | 一般，冷门地点常搜不到 |
| 速率限制 | 基本没有 | Nominatim 限 1 请求/秒，多天行程明显更慢 |

两个分支只有 `core.py` 不同，对外函数签名一致，上层（页面、解析、批量生成）完全共用。
默认用 `main`；不想花钱或者只是试试，切到 free 分支。

> 注意：新功能（文档解析、多天页面）目前只在 `main` 上，free 分支还是旧版单次生成的页面。

## 项目结构

见 [ARCHITECTURE.md](ARCHITECTURE.md)。给 AI agent 接手的约定见 [CLAUDE.md](CLAUDE.md)。

## 测试

```bash
.venv\Scripts\python.exe -m pytest tests -q
```

全部离线运行，不会调用 Google / OSRM。
