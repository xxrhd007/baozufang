"""地铁数据层：加载 data/metro/*.json，并提供沿线房源计算。

数据由 scripts/build_metro.py 生成：
    data/metro/index.json      线路索引
    data/metro/{line}.json     单车线路（折线 GCJ-02 + 站点）

主要能力：
    - 线路列表 / 单线数据
    - 点线距离、最近站点
    - 沿线房源筛选（给定线路 + 半径）
"""

from __future__ import annotations

import json
import math
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

METRO_DIR = Path(__file__).resolve().parent.parent / "data" / "metro"

# 上海经纬度换算（米）
LNG_M = 95000.0
LAT_M = 111000.0

# 默认"沿线"半径（米）
DEFAULT_RADIUS = 800


@dataclass
class Station:
    name: str
    lng: float
    lat: float

    def to_public(self) -> dict[str, Any]:
        return {"name": self.name, "lng": self.lng, "lat": self.lat}


@dataclass
class MetroLine:
    line: str
    name: str
    color: str
    start: str
    end: str
    polyline: list[list[float]] = field(default_factory=list)
    stations: list[Station] = field(default_factory=list)
    updated: str = ""
    branches: list[list[list[float]]] = field(default_factory=list)

    def to_public(self) -> dict[str, Any]:
        return {
            "line": self.line,
            "name": self.name,
            "color": self.color,
            "from": self.start,
            "to": self.end,
            "polyline": self.polyline,
            "branches": self.branches,      # 支线（如 10 号线虹桥段）
            "stations": [s.to_public() for s in self.stations],
            "updated": self.updated,
        }

    def dist_to_line_m(self, p: tuple[float, float]) -> float:
        """点到线路的最短距离（含支线）。"""
        d = dist_to_polyline_m(p, self.polyline)
        for seg in self.branches:
            if len(seg) >= 2:
                d = min(d, dist_to_polyline_m(p, seg))
        return d

    def brief(self) -> dict[str, Any]:
        return {
            "line": self.line,
            "name": self.name,
            "color": self.color,
            "from": self.start,
            "to": self.end,
            "station_count": len(self.stations),
            "updated": self.updated,
        }


# ------------------------------------------------------------------ 几何

def _seg_dist_m(p: tuple[float, float], a: list[float], b: list[float]) -> tuple[float, float]:
    """点 p 到线段 ab 的(距离米, 投影参数t)。"""
    px, py = p[0] * LNG_M, p[1] * LAT_M
    ax, ay = a[0] * LNG_M, a[1] * LAT_M
    bx, by = b[0] * LNG_M, b[1] * LAT_M
    dx, dy = bx - ax, by - ay
    s2 = dx * dx + dy * dy
    if s2 == 0:
        return math.hypot(px - ax, py - ay), 0.0
    t = ((px - ax) * dx + (py - ay) * dy) / s2
    t = max(0.0, min(1.0, t))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy)), t


def dist_to_polyline_m(p: tuple[float, float], poly: list[list[float]]) -> float:
    if not poly:
        return float("inf")
    if len(poly) == 1:
        return math.hypot((p[0] - poly[0][0]) * LNG_M, (p[1] - poly[0][1]) * LAT_M)
    return min(_seg_dist_m(p, poly[i], poly[i + 1])[0] for i in range(len(poly) - 1))


def dist_m(a: tuple[float, float], b: tuple[float, float]) -> float:
    return math.hypot((a[0] - b[0]) * LNG_M, (a[1] - b[1]) * LAT_M)


def nearest_station(p: tuple[float, float], stations: list[Station]) -> tuple[Station | None, float]:
    """返回最近站点及其距离（米）。"""
    best: Station | None = None
    best_d = float("inf")
    for s in stations:
        d = dist_m(p, (s.lng, s.lat))
        if d < best_d:
            best_d, best = d, s
    return best, best_d


# ------------------------------------------------------------------ 仓库

class MetroStore:
    def __init__(self, metro_dir: Path = METRO_DIR) -> None:
        self.metro_dir = metro_dir
        self._lock = threading.RLock()
        self._lines: dict[str, MetroLine] = {}
        self._mtimes: dict[str, float] = {}

    def reload(self, force: bool = False) -> None:
        with self._lock:
            if not self.metro_dir.exists():
                self._lines = {}
                return
            seen: set[str] = set()
            for path in sorted(self.metro_dir.glob("*.json")):
                if path.name == "index.json":
                    continue
                slug = path.stem
                seen.add(slug)
                mtime = path.stat().st_mtime
                if not force and self._mtimes.get(slug) == mtime and slug in self._lines:
                    continue
                try:
                    self._lines[slug] = self._parse(path)
                    self._mtimes[slug] = mtime
                except Exception:  # noqa: BLE001
                    continue
            for slug in list(self._lines):
                if slug not in seen:
                    self._lines.pop(slug, None)
                    self._mtimes.pop(slug, None)

    def _parse(self, path: Path) -> MetroLine:
        d = json.loads(path.read_text(encoding="utf-8"))
        stations = [
            Station(
                name=str(s.get("name") or "").strip(),
                lng=float(s["lng"]),
                lat=float(s["lat"]),
            )
            for s in (d.get("stations") or [])
            if s.get("name") and "lng" in s and "lat" in s
        ]
        poly = [
            [float(pt[0]), float(pt[1])]
            for pt in (d.get("polyline") or [])
            if isinstance(pt, (list, tuple)) and len(pt) >= 2
        ]
        return MetroLine(
            line=str(d.get("line") or path.stem),
            name=str(d.get("name") or f"{path.stem}号线"),
            color=str(d.get("color") or "#3B82F6"),
            start=str(d.get("from") or ""),
            end=str(d.get("to") or ""),
            polyline=poly,
            stations=stations,
            updated=str(d.get("updated") or ""),
            branches=[
                [[float(pt[0]), float(pt[1])] for pt in seg if isinstance(pt, (list, tuple)) and len(pt) >= 2]
                for seg in (d.get("branches") or [])
                if isinstance(seg, list) and len(seg) >= 2
            ],
        )

    def lines(self) -> list[MetroLine]:
        with self._lock:
            return sorted(self._lines.values(), key=lambda x: _line_sort_key(x.line))

    def lines_for_district(self, district: str) -> list[MetroLine]:
        """按区分组用的线路清单。

        注意：**线路本身不受行政区限制**——地图上始终可以看全市所有线路，
        因为看某区的房子时，往往要参考邻区线路的延伸情况。
        这里返回的只是"本区涉及哪些线"，用于在面板里做标记/排序，
        不用于过滤。
        """
        from .districts import resolve

        admin = resolve(district)
        if admin is None:
            return self.lines()

        wanted = set(admin.metro)
        with self._lock:
            picked = [ln for ln in self._lines.values() if ln.line in wanted]
        return sorted(picked, key=lambda x: _line_sort_key(x.line))

    def get(self, line: str) -> MetroLine | None:
        with self._lock:
            return self._lines.get(line)

    def count(self) -> int:
        with self._lock:
            return len(self._lines)


def _line_sort_key(ref: str):
    """数字线路按数字排，其它排后面。"""
    return (0, int(ref)) if ref.isdigit() else (1, ref)


metro_store = MetroStore()


# ------------------------------------------------------------------ 沿线房源

def projects_near_line(
    projects: list[Any],
    line: MetroLine,
    radius: int = DEFAULT_RADIUS,
) -> list[dict[str, Any]]:
    """筛选线路半径内的项目，并附带线路/站点信息。

    projects: 需要具备 .name .lng .lat 属性的对象
    返回按"到线路距离"升序的列表
    """
    out: list[dict[str, Any]] = []
    for p in projects:
        pt = (p.lng, p.lat)
        d_line = line.dist_to_line_m(pt)      # 含支线
        if d_line > radius:
            continue
        st, d_st = nearest_station(pt, line.stations)
        out.append({
            "name": p.name,
            "lng": p.lng,
            "lat": p.lat,
            "address": getattr(p, "address", ""),
            "distance_to_line": round(d_line),
            "nearest_station": st.name if st else "",
            "distance_to_station": round(d_st),
        })
    out.sort(key=lambda x: x["distance_to_line"])
    return out


def station_stats(
    projects: list[Any],
    line: MetroLine,
    radius: int = DEFAULT_RADIUS,
) -> list[dict[str, Any]]:
    """按站点聚合：每个站点半径内有多少项目。"""
    stats = []
    for s in line.stations:
        cnt = 0
        names: list[str] = []
        for p in projects:
            if dist_m((p.lng, p.lat), (s.lng, s.lat)) <= radius:
                cnt += 1
                if len(names) < 5:
                    names.append(p.name)
        stats.append({
            "station": s.name,
            "lng": s.lng,
            "lat": s.lat,
            "project_count": cnt,
            "samples": names,
        })
    return stats
