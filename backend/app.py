"""上海保租房地图 · 后端 API

启动：
    python -m uvicorn backend.app:app --reload --port 8000

接口一览（全部只读）：
    GET  /api/health                      健康检查
    GET  /api/districts                   区列表 + 各区统计
    GET  /api/projects                    项目列表（支持区/筛选/排序/分页）
    GET  /api/projects/{name}             单个项目详情（含排队排名）
    GET  /api/stats                       全局统计
    GET  /api/metro/lines                 地铁线路列表
    GET  /api/metro/lines/{line}          单条线路（折线 + 站点）
    GET  /api/metro/nearby                沿线房源（按线路 + 半径）
    GET  /api/metro/station-stats         按站点聚合房源数
    POST /api/reload                      手动重载 data/ 下的 json
    GET  /                                前端页面（由本服务托管）
"""

from __future__ import annotations

from pathlib import Path
from typing import Literal, Optional

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .metro import DEFAULT_RADIUS, metro_store, projects_near_line, station_stats
from .store import HOT_THRESHOLD, store

ROOT = Path(__file__).resolve().parent.parent
FRONTEND_DIR = ROOT / "frontend"

app = FastAPI(
    title="上海保租房地图 API",
    description="各区的保障性租赁住房项目数据，数据源为 data/*.json",
    version="1.0.0",
)

# 前后端分离部署时前端可能在别的端口/域名
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)

SortKey = Literal["queue", "name", "distance"]
FilterKey = Literal["all", "hot", "cold", "r1", "r2"]


@app.on_event("startup")
def _startup() -> None:
    store.reload(force=True)
    metro_store.reload(force=True)


# ---------------------------------------------------------------- 健康/重载

@app.get("/api/health", tags=["系统"])
def health() -> dict:
    districts = store.districts()
    loaded = [d for d in districts if d.projects]
    return {
        "ok": True,
        "districts": len(districts),
        "districts_with_data": len(loaded),
        "projects": sum(len(d.projects) for d in loaded),
        "hot_threshold": HOT_THRESHOLD,
        "metro_lines": metro_store.count(),
    }


@app.post("/api/reload", tags=["系统"])
def reload_data() -> dict:
    """手动重载；也可依赖自动检测（每次请求都会检查文件 mtime）。"""
    store.reload(force=True)
    metro_store.reload(force=True)
    return health()


# ---------------------------------------------------------------- 地铁

@app.get("/api/metro/lines", tags=["地铁"])
def metro_lines(
    district: Optional[str] = Query(None, description="标出该区涉及哪些线路（不过滤）"),
) -> dict:
    """地铁线路列表。

    线路**不受行政区限制**，始终返回全市所有线路；
    传 district 时额外标记 `in_district`，供前端把本区线路排在前面/加粗，
    但邻区线路依然可见可点。
    """
    metro_store.reload()
    all_lines = metro_store.lines()
    local: set[str] = set()
    if district:
        local = {ln.line for ln in metro_store.lines_for_district(district)}

    items = []
    for ln in all_lines:
        b = ln.brief()
        b["in_district"] = (ln.line in local) if district else None
        items.append(b)

    return {"lines": items, "total": len(items), "in_district": len(local)}


@app.get("/api/metro/lines/{line}", tags=["地铁"])
def metro_line_detail(line: str) -> dict:
    """单条线路：折线 + 有序站点，前端直接用于画线。"""
    metro_store.reload()
    ln = metro_store.get(line)
    if ln is None:
        raise HTTPException(status_code=404, detail=f"未知线路：{line}")
    return ln.to_public()


@app.get("/api/metro/nearby", tags=["地铁"])
def metro_nearby(
    line: str = Query(..., description="线路编号，如 1"),
    district: Optional[str] = Query(None, description="限定区 slug"),
    radius: int = Query(DEFAULT_RADIUS, ge=100, le=5000, description="半径（米）"),
) -> dict:
    """沿线房源：返回线路半径内的项目，附最近站点与距离。"""
    metro_store.reload()
    store.reload()

    ln = metro_store.get(line)
    if ln is None:
        raise HTTPException(status_code=404, detail=f"未知线路：{line}")

    if district:
        d = store.get_district(district)
        if d is None:
            raise HTTPException(status_code=404, detail=f"未知的区：{district}")
        pool = d.projects
    else:
        pool = store.all_projects()

    items = projects_near_line(pool, ln, radius)
    return {
        "line": line,
        "line_name": ln.name,
        "radius": radius,
        "total": len(items),
        "projects": items,
    }


@app.get("/api/metro/station-stats", tags=["地铁"])
def metro_station_stats(
    line: str = Query(..., description="线路编号"),
    district: Optional[str] = Query(None, description="限定区 slug"),
    radius: int = Query(DEFAULT_RADIUS, ge=100, le=5000, description="半径（米）"),
) -> dict:
    """按站点聚合：每个站点半径内有多少保租房项目。"""
    metro_store.reload()
    store.reload()

    ln = metro_store.get(line)
    if ln is None:
        raise HTTPException(status_code=404, detail=f"未知线路：{line}")

    if district:
        d = store.get_district(district)
        if d is None:
            raise HTTPException(status_code=404, detail=f"未知的区：{district}")
        pool = d.projects
    else:
        pool = store.all_projects()

    stats = station_stats(pool, ln, radius)
    return {
        "line": line,
        "line_name": ln.name,
        "radius": radius,
        "stations": stats,
        "stations_with_projects": sum(1 for s in stats if s["project_count"] > 0),
    }


# ---------------------------------------------------------------- 区

@app.get("/api/districts", tags=["区"])
def list_districts() -> dict:
    """全部 16 个区（含暂无数据的），带数据状态，便于前端做覆盖率展示。"""
    store.reload()
    items = [d.summary() for d in store.districts()]
    with_data = [x for x in items if x["project_count"] > 0]
    return {
        "districts": items,
        "summary": {
            "total_districts": len(items),
            "with_data": len(with_data),
            "without_data": [x["name"] for x in items if x["project_count"] == 0],
            "project_count": sum(x["project_count"] for x in with_data),
        },
    }


@app.get("/api/districts/{slug}", tags=["区"])
def district_detail(slug: str) -> dict:
    """单个区的概况（含数据截止时间与覆盖率信息）。"""
    store.reload()
    d = store.get_district(slug)
    if d is None:
        raise HTTPException(status_code=404, detail=f"未知的区：{slug}")
    info = d.summary()
    info["has_file"] = slug in {x.slug for x in store.loaded_districts()}
    return info


# ---------------------------------------------------------------- 项目

def _match(p, flt: FilterKey) -> bool:
    if flt == "hot":
        return p.is_hot
    if flt == "cold":
        return not p.is_hot
    if flt == "r1":
        return any("一居" in t or "一室" in t for t in p.room_types)
    if flt == "r2":
        return any("二居" in t or "二室" in t for t in p.room_types)
    return True


@app.get("/api/projects", tags=["项目"])
def list_projects(
    district: Optional[str] = Query(None, description="区 slug，如 baoshan；不传则返回所有区"),
    filter: FilterKey = Query("all", description="all/hot/cold/r1/r2"),
    q: Optional[str] = Query(None, description="按项目名或地址搜索"),
    sort: SortKey = Query("queue", description="queue/name/distance"),
    lat: Optional[float] = Query(None, description="排序中心点纬度（sort=distance 时用）"),
    lng: Optional[float] = Query(None, description="排序中心点经度"),
    page: int = Query(1, ge=1),
    page_size: int = Query(200, ge=1, le=1000),
) -> dict:
    store.reload()

    if district:
        d = store.get_district(district)
        if d is None:
            raise HTTPException(status_code=404, detail=f"未知的区：{district}")
        pool = list(d.projects)
    else:
        pool = store.all_projects()

    items = [p for p in pool if _match(p, filter)]

    if q:
        kw = q.strip().lower()
        items = [
            p for p in items
            if kw in p.name.lower() or kw in p.address.lower()
        ]

    if sort == "name":
        items.sort(key=lambda p: p.name)
    elif sort == "distance" and lat is not None and lng is not None:
        items.sort(key=lambda p: (p.lng - lng) ** 2 + (p.lat - lat) ** 2)
    else:
        items.sort(key=lambda p: (-p.queue_total, p.name))

    total = len(items)
    start = (page - 1) * page_size
    page_items = items[start:start + page_size]

    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "district": district,
        "filter": filter,
        "sort": sort,
        "projects": [p.to_public() for p in page_items],
    }


@app.get("/api/projects/{name}", tags=["项目"])
def get_project(name: str, district: Optional[str] = None) -> dict:
    store.reload()
    p = store.find_project(name, district)
    if p is None:
        raise HTTPException(status_code=404, detail=f"未找到项目：{name}")
    rank, count = store.queue_rank(p)
    data = p.to_public()
    data["queue_rank"] = rank
    data["rank_total"] = count
    return data


# ---------------------------------------------------------------- 统计

@app.get("/api/stats", tags=["统计"])
def stats(district: Optional[str] = None) -> dict:
    store.reload()
    if district:
        d = store.get_district(district)
        if d is None:
            raise HTTPException(status_code=404, detail=f"未知的区：{district}")
        projects = d.projects
    else:
        projects = store.all_projects()

    by_type: dict[str, dict[str, int]] = {}
    for p in projects:
        for t in p.types:
            key = t["type"]
            slot = by_type.setdefault(key, {"projects": 0, "queue": 0})
            slot["projects"] += 1
            slot["queue"] += int(t.get("queue") or 0)

    queue_totals = sorted((p.queue_total for p in projects), reverse=True)
    top = sorted(projects, key=lambda p: -p.queue_total)[:10]

    return {
        "project_count": len(projects),
        "hot_count": sum(1 for p in projects if p.is_hot),
        "queue_total": sum(queue_totals),
        "queue_median": queue_totals[len(queue_totals) // 2] if queue_totals else 0,
        "by_room_type": by_type,
        "top10": [
            {
                "name": p.name,
                "district": p.district,
                "queue_total": p.queue_total,
            }
            for p in top
        ],
    }


# ---------------------------------------------------------------- 前端

if FRONTEND_DIR.exists():
    app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")

    @app.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(FRONTEND_DIR / "index.html")

    @app.get("/{path:path}", include_in_schema=False)
    def spa_fallback(path: str):
        """静态资源找不到就回退首页，避免前端刷新 404。"""
        if path.startswith("api/"):
            return JSONResponse({"detail": "Not Found"}, status_code=404)
        target = FRONTEND_DIR / path
        if target.is_file():
            return FileResponse(target)
        return FileResponse(FRONTEND_DIR / "index.html")
