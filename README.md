# 上海保租房地图

高德地图 + 全市 16 区保租房数据的互动地图，**前后端分离**。

按行政区组织：**地铁线路全市可见，房源按区显示**。

![预览](preview.png)

---

## 快速开始

```powershell
cd D:\study\a
python run.py
```

浏览器打开 **http://127.0.0.1:8000**

也可直接：
```powershell
python -m uvicorn backend.app:app --reload --port 8000
```

局域网访问加 `--host 0.0.0.0`。

---

## 加一个新区的数据（最常做的事）

```powershell
# 1. 为还没数据的区生成模板
python scripts/new_district.py pudong

# 2. 编辑 data/pudong.json，把"示例项目"换成真实数据（删掉示例那条）

# 3. 校验格式
python scripts/check_data.py pudong

# 4. 刷新页面即可，服务自动重载，不用重启
```

**不需要改任何代码**。区名、中心点、adcode、该区经过的地铁线都已经在骨架里，
文件一放进去，下拉框里的 `浦东新区（0）` 就会变成实际数量。

---

## 项目结构

```
D:\study\a
├── backend/
│   ├── app.py            FastAPI 应用：API 路由 + 前端静态托管
│   ├── store.py          区数据层：扫描 data/*.json、规整、索引、热重载
│   ├── districts.py      **行政区划骨架**：16 区的 slug/名称/adcode/中心点/地铁线
│   └── metro.py          地铁数据层：线路加载、点线距离、沿线房源计算
├── frontend/
│   └── index.html        单页前端（高德 JS API + 原生 JS）
├── data/
│   ├── baoshan.json      宝山区 66 个项目（一个区一个文件）
│   ├── meta/
│   │   └── districts.json  16 区行政边界（各 1000+ 点，用于精确判定）
│   └── metro/            地铁线路数据
│       ├── index.json    线路索引
│       └── 1.json … 18.json  全市 18 条线
├── scripts/
│   ├── new_district.py   生成新区数据模板
│   ├── check_data.py     校验区数据格式（边界/坐标/重名）
│   ├── fetch_districts.py         抓取 16 区行政边界
│   ├── infer_district_lines.py    用边界反推各区经过哪些地铁线
│   ├── build_metro.py    抓取并生成地铁数据
│   └── check_metro.py    校验地铁数据质量
├── run.py                一键启动
├── preview.png           界面预览
├── 调研结论.md            保租房数据源调研
└── 地铁功能调研.md         地铁功能技术调研
```

---

## 核心设计：线路与房源的范围不同

这是本项目最重要的一条：

| 内容 | 范围 | 原因 |
|---|---|---|
| **地铁线路** | **全市 18 条，始终全部可见** | 在宝山看房时，需要参考邻区线路延伸到哪里 |
| **房源图标** | **只显示所选行政区** | 避免全市 66+ 个项目混在一起看不清 |

前端表现：线路面板把**本区经过的线路排在前面并加粗**，邻区线路折叠在"其他线路"
里可展开。选邻区线路照样能画线、能看站点——只是房源仍然只有本区的。

`/api/metro/lines?district=baoshan` 返回**全部 18 条**，其中 5 条带 `in_district: true`。

---

## 行政区划骨架

`backend/districts.py` 登记了上海全部 16 个区，**没有数据的区也会显示**，
前端给出"This区还没有数据"的占位提示和放置路径。

各区的 `metro` 线路清单**不是手写的**，而是用行政边界精确算出来的：

```powershell
python scripts/infer_district_lines.py   # 站点落在区内 → 该区有这条线
```

例如宝山算出 5 条（1/3/7/15/18）、浦东 13 条、崇明 0 条，都可复现校验。
改了线路数据后重跑一次，把结果粘回 `districts.py` 即可。

> 早期试过"区中心点 + 距离阈值"的近似做法，会把邻区线路误判进来
> （宝山错误地出现 6/8/10 号线），换成行政边界后完全准确。

---

## 地铁线路数据

线路数据是**离线生成、本地缓存**的（高德接口有 QPS 限制，不适合前端实时调用）：

```powershell
python scripts/build_metro.py                    # 默认宝山 5 条线（1/3/7/15/18）
python scripts/build_metro.py --lines 2,9        # 指定线路
python scripts/build_metro.py --all              # 全市所有已开通线路
python scripts/build_metro.py --lines 1 --stations-only   # 只补站点，不重抓折线
python scripts/check_metro.py                    # 校验数据质量
```

数据来源（详见 [地铁功能调研.md](地铁功能调研.md)）：

| 数据 | 来源 | 坐标系 |
|---|---|---|
| 折线 | 高德 `v3/bus/linename` | GCJ-02（原生可用） |
| 站点、颜色 | OpenStreetMap（ODbL） | WGS-84 → 转 GCJ-02 |

当前 18 条线质量（`check_metro.py` 实测，**全部合格**）：

| 线路 | 站点 | 折线点 | 站线偏差 | 线路 | 站点 | 折线点 | 站线偏差 |
|---|---|---|---|---|---|---|---|
| 1 号线 | 28 | 72 | 8m / 89m | 10 号线 | 34 | 98 | 7m / 50m |
| 2 号线 | 31 | 136 | 10m / 35m | 11 号线 | 37 | 196 | 7m / 80m |
| 3 号线 | 29 | 111 | 4m / 52m | 12 号线 | 32 | 113 | 12m / 34m |
| 4 号线 | 27 | 107 | 6m / 26m | 13 号线 | 31 | 107 | 6m / 65m |
| 5 号线 | 15 | 52 | 13m / 75m | 14 号线 | 29 | 90 | 9m / 33m |
| 6 号线 | 28 | 76 | 9m / 75m | 15 号线 | 30 | 94 | 10m / 47m |
| 7 号线 | 33 | 148 | 6m / 44m | 16 号线 | 13 | 71 | 5m / 23m |
| 8 号线 | 30 | 100 | 7m / 32m | 17 号线 | 14 | 88 | 7m / 67m |
| 9 号线 | 34 | 137 | 7m / 59m | 18 号线 | 29 | 86 | 12m / 30m |

> 站点到折线最大偏差 < 300m 即合格，实测**全部通过**（最大 89m）。
> 浦江线和磁浮高德无数据，暂未收录。

---

## API

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/health` | 健康检查（含区数/有数据的区数/线路数） |
| GET | `/api/districts` | **全部 16 区** + 各区统计 + 覆盖率汇总（缺数据的区也返回） |
| GET | `/api/districts/{slug}` | 单个区概况（含 `has_file` 是否有数据文件） |
| GET | `/api/projects` | 项目列表，支持 `district` `filter` `q` `sort` `page` `page_size` |
| GET | `/api/projects/{name}` | 单个项目详情，**含区内排队排名** |
| GET | `/api/stats` | 统计：户型分布、中位数、Top10 |
| GET | `/api/metro/lines` | 线路列表，**始终返回全市 18 条**；传 `district` 时标记 `in_district` |
| GET | `/api/metro/lines/{line}` | 单条线路：折线 + 支线 + 有序站点 |
| GET | `/api/metro/nearby` | **沿线房源**：`line` `district` `radius` |
| GET | `/api/metro/station-stats` | 按站点聚合房源数 |
| POST | `/api/reload` | 手动重载（一般不需要） |

`/api/districts` 返回示例（注意缺数据的区也在）：

```json
{
  "districts": [
    {"slug":"baoshan","name":"宝山区","short":"宝山","adcode":"310113",
     "project_count":66,"hot_count":36,"queue_total":10940,
     "has_data":true,"center":[121.489,31.405],
     "metro":["1","3","7","15","18"]},
    {"slug":"pudong","name":"浦东新区","short":"浦东","adcode":"310115",
     "project_count":0,"has_data":false,"center":[121.544,31.221],
     "metro":["2","4","6","7","8","9","10","11","12","13","14","16","18"]}
  ],
  "summary": {
    "total_districts": 16, "with_data": 1, "project_count": 66,
    "without_data": ["黄浦区","徐汇区","…"]
  }
}
```

`/api/projects` 参数示例：

```
?district=baoshan&filter=hot&sort=queue&page_size=1000
?district=baoshan&filter=r1          有一居室
?district=baoshan&filter=cold        暂无排队
?q=青藤                               按名称/地址搜索
?sort=distance&lat=31.37&lng=121.40  按距离某点排序
```

`/api/metro/nearby` 返回示例：

```json
{
  "line": "7", "line_name": "7号线", "radius": 800, "total": 13,
  "projects": [
    {"name": "四季都会", "address": "四季都会",
     "distance_to_line": 434, "nearest_station": "富锦路", "distance_to_station": 456}
  ]
}
```

交互式文档：**http://127.0.0.1:8000/docs**

### 前后端分开部署

前端里改一行：

```js
// frontend/index.html
const API_BASE = 'http://your-backend:8000';
```

后端已开 CORS（`allow_origins=["*"]`），前端可用任意静态服务器托管。
默认 `API_BASE = ''` 即同源，由后端直接托管前端。

---

## 功能

| 功能 | 说明 |
|---|---|
| 房屋图标 | 每个项目一个 28px 房屋图标（橙色=热门，蓝色=排队少） |
| 点击放大 | 点击图标放大到 1.75 倍 + 脉冲光圈，弹出小区概览 |
| 小区概览 | 户型排队横条、区内排名、地铁距离、周边配套 |
| **地铁线路** | 右上角面板选线路 → 官方色高亮折线 + 站点标注 |
| **沿线房源** | 选中线路后，半径内房源高亮、线外淡化；可调 500m/800m/1.5km |
| 区县切换 | 顶部下拉，URL 同步 `?d=baoshan`，可直接分享 |
| 搜索 | 按小区名或地址搜 |
| 筛选 | 全部 / 有排队 / 暂无排队 / 有一居室 / 有二居室（后端筛选） |
| 列表联动 | 左侧列表带图标，点击飞向该小区 |

---

## 数据说明

`data/baoshan.json` 来源与加工流程：

1. **项目清单**：宝山保租房官网前端调用的公开接口
   `POST https://www.bsgzf.com.cn/api/oms/projects/getSupplyProject`
   （匿名可访问，返回项目名 / 户型 / 排队人数 / 可租套数）
2. **坐标补全**：
   - 先走高德**地理编码** `v3/geocode/geo`（命中 58 个）
   - 未命中的走**POI 检索** `v3/place/text`（补齐 8 个，同时拿到真实门牌地址）
   - 最终 **66/66 全覆盖，零遗漏**
3. 坐标系：**GCJ-02**（高德原生，无需转换）

### 区数据文件格式

一个区一个文件，文件名即 slug（`baoshan.json` → `?d=baoshan`）：

```json
{
  "district": "宝山区",
  "generated": "2026-12-09 14:50",
  "total": 66,
  "projects": [
    {
      "name": "四季都会青藤里",
      "lng": 121.418432,
      "lat": 31.393518,
      "address": "四季都会·青藤里",
      "types": [
        { "type": "一居室", "queue": 100, "available": 0 },
        { "type": "二居室", "queue": 93,  "available": 0 }
      ],
      "nearby": {
        "metro":    { "name": "富锦路(地铁站)", "distance": 608 },
        "bus":      { "name": "杨北路杨宗支路(公交站)", "distance": 501 },
        "shop":     { "name": "百世邻里超市 (杨北路店)", "distance": 181 },
        "hospital": { "name": "杨行镇社区卫生服务中心杨北卫生服务站", "distance": 788 },
        "school":   { "name": "上海市宝山区和家欣苑幼儿园分园", "distance": 1148 }
      },
      "source": "geocode"
    }
  ]
}
```

`backend/store.py` 会做容错规整：
- 缺 `lng`/`lat` 的项目跳过（无法上图）
- 地址里重复的 `上海市`/区名前缀自动去掉
- `type` 兼容 `houseTypeName`、`queue` 兼容 `queueCount`（不同区接口字段名可能不一致）
- 单个文件坏掉不影响其它区

`nearby` 由高德**周边检索** `v3/place/around` 补全（各取最近一个）：
地铁 55/66、公交 53/66、超市 57/66、医院 63/66、学校 60/66。

> **刷新数据**：宝山接口匿名可调，可写脚本定期重跑。
> 注意 `getSupplyProject` 是"供应项目"列表，返回的是**排队热度**，
> 不等于可入住房源；`available`（kezuCount）多数为 0。

---

## 高德 Key 配置

`frontend/index.html` 顶部两处：

```html
<script>window._AMapSecurityConfig = { securityJsCode: "..." };</script>
<script src="https://webapi.amap.com/maps?v=2.0&key=...&plugin=..."></script>
```

当前项目用两把 Key：

| 用途 | 平台 | 位置 |
|---|---|---|
| 地图渲染 | Web端(JS API) | `frontend/index.html` |
| 地理编码/POI | Web服务 | 数据生成脚本（后端） |

⚠️ **安全密钥（securityJsCode）不能暴露在公网前端**。
本地开发可直连；**正式部署必须走代理服务器转发**，
否则有被盗用和配额耗尽的风险。

⚠️ 这两个 key 请不要提交到公开仓库。

---

## 踩过的坑

**1. `amap://styles/darkblue` 会导致地图全黑**

高德 JS API 2.0 用 WebGL 矢量渲染，`darkblue` 样式在该渲染器下不生效，
canvas 输出纯黑（实测：地图区 1104 色，55.7% 纯黑）。
改用 `amap://styles/normal` 后正常（9248 色，绿地/水面/道路齐全）。

**2. JS API Key 与 Web 服务 Key 不通用**

用 JS API 的 Key 调 `restapi.amap.com` 会返回：
```json
{"info":"USERKEY_PLAT_NOMATCH","infocode":"10009"}
```

**3. 瓦片坐标要对**

测试时用了 `x=1078&y=354&z=10`（太平洋），返回 179 字节纯色占位图，
一度误判瓦片服务不可用。宝山的正确瓦片坐标是 z=13 时 `x=6858&y=3343`。

**4. 前端不能直接双击打开**

`file://` 下 `fetch` 会被 CORS 拦截。现在统一走 `python run.py`，
由后端托管前端；分开部署时改 `API_BASE` 并在后端开 CORS（已默认开启）。

**5. `AMap.MarkerCluster` 在这套环境下标记渲染不出来**

症状：构造成功、无报错、`markers.length` 为 66，但 `.pin` 和 `.amap-marker`
在 DOM 里都是 0，`marker.getMap()` 返回 false，`amap-markers` 容器 `children: 0`。

直接 `marker.setMap(map)` 则一切正常（实测能渲染）。

**最终方案**：弃用 `MarkerCluster`，直接 `setMap` 挂载，
图标清晰可点。缩放到全市时点位会重叠，后续如需要再自己实现聚合逻辑。

**6. `setZoom` 是异步动画，`setZoomAndCenter` 才是同步的**

`map.setZoom(16)` 后立刻读 `getZoom()` 会得到中间值（如 12.63 / 14.42），
因为 `animateEnable: true` 时它是缓动动画。
`map.setZoomAndCenter(16, [lng, lat])` 能精确到位。

> 验证这类动画效果时，读取前要等足够长时间（≥3s），否则会误判为"没生效"。

**7. 高德 POI 检索拿不全地铁站**

`v3/place/text?keywords=地铁站&types=150500` 声称 `count=537`，
但分页翻到第 5 页就不再增加，**实际只拿到 125 个**；
各线站点数也严重偏少（7 号线给 8 个，实际 30+）。
所以站点改从 OSM 取，**不要用高德 POI 做站点数据源**。

**8. OSM 是 WGS-84，必须转 GCJ-02**

两者在上海偏差约 **480 米**，不转换站点会明显偏离线路。
转换后实测站点到折线偏差中位仅 8 米。

**9. Overpass 不稳定，要重试 + 多镜像**

偶发返回 502 或空响应（`Expecting value: line 1 column 1`）。
`build_metro.py` 里做了 10 次重试 + 3 个镜像轮换；
若某条线只拿到折线没拿到站点，用 `--stations-only` 补，不用重抓高德。

**10. uvicorn `--reload` 改完代码别急着请求**

改了 `backend/*.py` 后 reload 需要几秒，立刻请求会拿到**旧的 404**。
另外端口可能残留 TIME_WAIT，导致重启失败——直接换端口即可。

---

## 后续扩展

**加一个新区的数据**（无需改代码）：

1. 复用宝山的取数脚本，换掉接口地址（各区平台接口不同，见 `调研结论.md`）；
2. 按上面的格式生成 `data/{slug}.json`；
3. 丢进 `data/` 目录——后端自动发现，下拉框自动多一项。

已验证：放入 `pudong.json` 后无需重启，`/api/districts` 立刻返回两个区，
前端下拉、URL（`?d=pudong`）、地图视野中心全部正确联动。
验证完已删除演示数据（`make_demo_district.py` 可重新生成）。

已知各区平台情况（详见 [调研结论.md](调研结论.md)）：
宝山可用 / 浦东需前端渲染 / 静安青浦闵行松江等站点不通 / 随申办仅小程序内可用。

**加新地铁线路**：`python scripts/build_metro.py --lines 2,9`，
前端面板会自动多出对应线路（读 `data/metro/` 目录，无需改代码）。

### 还能做的

- **点位聚合**：全市铺开后图标会重叠，需自己实现聚合（`AMap.MarkerCluster` 在此环境不可用）
- **多线对比**：当前线路是单选，如需对比两条线可改成多选（数据层已支持，只需改前端）
- **按站点筛选**：`/api/metro/station-stats` 已提供站点聚合，可做"点站点看周边房源"
- **数据抓取自动化**：宝山接口可匿名调用，可加定时任务 + 增量更新
- **缓存**：`/api/projects` 与 `/api/metro/*` 数据变化不频繁，可加 `Cache-Control`
- **鉴权**：若要公开部署，`/api/reload` 应加保护
