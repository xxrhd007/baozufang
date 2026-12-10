"""数据层：加载并索引 data/ 目录下各区的保租房 JSON。

约定（新增区只需放一个 JSON 文件到 data/，无需改代码）：

    data/<slug>.json
    {
      "district": "宝山区",
      "generated": "2026-12-09 14:50",
      "total": 66,
      "projects": [
        {
          "name": "四季都会青藤里",
          "lng": 121.418432, "lat": 31.393518,
          "address": "四季都会·青藤里",
          "types": [{"type": "一居室", "queue": 100, "available": 0}],
          "nearby": {"metro": {"name": "...", "distance": 608}},
          "source": "geocode"
        }
      ]
    }

不同区的文件字段若有细微差异，这里做统一规整，保证 API 输出稳定。
"""

from __future__ import annotations

import json
import re
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .districts import BY_SLUG as ADMIN_BY_SLUG
from .districts import DISTRICTS as ADMIN_ORDER

DATA_DIR = Path(__file__).resolve().parent.parent / "data"

# 排队人数达到该值视为"热门"
HOT_THRESHOLD = 50

# 区名 -> slug 的兜底映射（文件里没写 district 时用）
SLUG_CN = {
    "baoshan": "宝山区",
    "pudong": "浦东新区",
    "minhang": "闵行区",
    "jiading": "嘉定区",
    "songjiang": "松江区",
    "qingpu": "青浦区",
    "fengxian": "奉贤区",
    "jinshan": "金山区",
    "chongming": "崇明区",
    "xuhui": "徐汇区",
    "changning": "长宁区",
    "putuo": "普陀区",
    "jingan": "静安区",
    "zhabei": "静安区",  # 闸北已并入静安
    "hongkou": "虹口区",
    "yangpu": "杨浦区",
    "huangpu": "黄浦区",
    "luwan": "黄浦区",  # 卢湾已并入黄浦
    "lingang": "临港新片区",
}

_NEARBY_KEYS = ("metro", "bus", "shop", "hospital", "school")


@dataclass
class Project:
    """规整后的单个项目。"""

    name: str
    lng: float
    lat: float
    address: str
    types: list[dict[str, Any]]
    nearby: dict[str, dict[str, Any]]
    district: str
    district_slug: str
    source: str = ""

    @property
    def queue_total(self) -> int:
        return sum(int(t.get("queue") or 0) for t in self.types)

    @property
    def is_hot(self) -> bool:
        return any(int(t.get("queue") or 0) >= HOT_THRESHOLD for t in self.types)

    @property
    def room_types(self) -> list[str]:
        return [str(t.get("type")) for t in self.types if t.get("type")]

    def to_public(self) -> dict[str, Any]:
        """对外的扁平结构，前端直接用。"""
        return {
            "name": self.name,
            "lng": self.lng,
            "lat": self.lat,
            "address": self.address,
            "types": self.types,
            "nearby": self.nearby,
            "source": self.source,
            "queue_total": self.queue_total,
            "is_hot": self.is_hot,
            "district": self.district,
            "district_slug": self.district_slug,
        }


@dataclass
class District:
    slug: str
    name: str
    generated: str
    projects: list[Project] = field(default_factory=list)

    def summary(self) -> dict[str, Any]:
        total = len(self.projects)
        hot = sum(1 for p in self.projects if p.is_hot)
        queue = sum(p.queue_total for p in self.projects)
        admin = ADMIN_BY_SLUG.get(self.slug)
        return {
            "slug": self.slug,
            "name": self.name,
            "short": admin.short if admin else self.name,
            "adcode": admin.adcode if admin else "",
            "generated": self.generated,
            "project_count": total,
            "hot_count": hot,
            "queue_total": queue,
            "has_data": total > 0,
            # 有数据用实际分布中心，没数据退回行政区中心点
            "center": _district_center(self.projects)
                      or (list(admin.center) if admin else None),
            "metro": list(admin.metro) if admin else [],
        }


def _district_center(projects: list[Project]) -> list[float] | None:
    if not projects:
        return None
    lng = sum(p.lng for p in projects) / len(projects)
    lat = sum(p.lat for p in projects) / len(projects)
    return [round(lng, 6), round(lat, 6)]


def _norm_address(raw: Any) -> str:
    """去掉重复的行政区前缀，例：'上海市上海市宝山区沪联路985弄' -> '沪联路985弄'。"""
    s = str(raw or "").strip()
    if not s:
        return ""
    s = re.sub(r"^(上海市)+", "", s)
    s = re.sub(r"^(宝山区|浦东新区|黄浦区|徐汇区|长宁区|静安区|普陀区|虹口区|杨浦区|"
               r"闵行区|嘉定区|金山区|松江区|青浦区|奉贤区|崇明区)", "", s)
    return s.strip()


def _norm_types(raw: Any) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    if not isinstance(raw, list):
        return out
    for t in raw:
        if not isinstance(t, dict):
            continue
        name = t.get("type") or t.get("houseTypeName") or t.get("name")
        if not name:
            continue
        out.append({
            "type": str(name),
            "queue": int(t.get("queue") or t.get("queueCount") or 0),
            "available": int(t.get("available") or t.get("kezuCount") or 0),
        })
    return out


def _norm_nearby(raw: Any) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    if not isinstance(raw, dict):
        return out
    for k in _NEARBY_KEYS:
        v = raw.get(k)
        if isinstance(v, dict) and v.get("name"):
            try:
                dist = int(v.get("distance") or 0)
            except (TypeError, ValueError):
                dist = 0
            out[k] = {"name": str(v["name"]), "distance": dist}
    return out


class Store:
    """线程安全的区内项目仓库，支持热重载。"""

    def __init__(self, data_dir: Path = DATA_DIR) -> None:
        self.data_dir = data_dir
        self._lock = threading.RLock()
        self._districts: dict[str, District] = {}
        self._loaded_at: float = 0.0
        self._mtimes: dict[str, float] = {}

    # ---------- 加载 ----------

    def reload(self, force: bool = False) -> None:
        """扫描 data/ 下的 json；只有 mtime 变化才重新解析。"""
        with self._lock:
            if not self.data_dir.exists():
                self._districts = {}
                return

            files = sorted(self.data_dir.glob("*.json"))
            seen: set[str] = set()

            for path in files:
                slug = path.stem
                seen.add(slug)
                mtime = path.stat().st_mtime
                if not force and self._mtimes.get(slug) == mtime and slug in self._districts:
                    continue
                try:
                    self._districts[slug] = self._parse(path, slug)
                    self._mtimes[slug] = mtime
                except Exception:  # 单个文件坏了不影响其它区
                    continue

            # 文件被删掉的区也移除
            for slug in list(self._districts):
                if slug not in seen:
                    self._districts.pop(slug, None)
                    self._mtimes.pop(slug, None)

    def _parse(self, path: Path, slug: str) -> District:
        doc = json.loads(path.read_text(encoding="utf-8"))
        district_name = str(doc.get("district") or SLUG_CN.get(slug) or slug)
        projects: list[Project] = []

        for raw in doc.get("projects") or []:
            try:
                lng = float(raw["lng"])
                lat = float(raw["lat"])
            except (KeyError, TypeError, ValueError):
                continue  # 没坐标的项目无法上图，跳过
            name = str(raw.get("name") or "").strip()
            if not name:
                continue
            projects.append(Project(
                name=name,
                lng=lng,
                lat=lat,
                address=_norm_address(raw.get("address")),
                types=_norm_types(raw.get("types")),
                nearby=_norm_nearby(raw.get("nearby")),
                district=district_name,
                district_slug=slug,
                source=str(raw.get("source") or ""),
            ))

        return District(
            slug=slug,
            name=district_name,
            generated=str(doc.get("generated") or ""),
            projects=projects,
        )

    # ---------- 查询 ----------

    def districts(self) -> list[District]:
        """返回全部区（含暂无数据的），保持行政区划骨架顺序。"""
        with self._lock:
            out: list[District] = []
            for admin in ADMIN_ORDER:
                d = self._districts.get(admin.slug)
                out.append(d if d is not None else District(
                    slug=admin.slug, name=admin.name, generated="", projects=[]
                ))
            # 骨架之外的（自定义区）追加在后面
            for slug, d in self._districts.items():
                if slug not in ADMIN_BY_SLUG:
                    out.append(d)
            return out

    def loaded_districts(self) -> list[District]:
        """只返回真正有数据文件的区。"""
        with self._lock:
            return sorted(self._districts.values(), key=lambda d: d.name)

    def get_district(self, slug: str) -> District | None:
        """按 slug 取区；没有数据文件时返回一个空的 District（便于前端统一处理）。"""
        with self._lock:
            d = self._districts.get(slug)
            if d is not None:
                return d
            admin = ADMIN_BY_SLUG.get(slug)
            if admin:
                return District(slug=admin.slug, name=admin.name, generated="", projects=[])
            return None

    def all_projects(self) -> list[Project]:
        with self._lock:
            out: list[Project] = []
            for d in self._districts.values():
                out.extend(d.projects)
            return out

    def find_project(self, name: str, district: str | None = None) -> Project | None:
        with self._lock:
            pool = (
                self._districts[district].projects
                if district and district in self._districts
                else self.all_projects()
            )
            for p in pool:
                if p.name == name:
                    return p
            return None

    def queue_rank(self, project: Project) -> tuple[int, int]:
        """返回 (名次, 参与排名的总数)，按区内合计排队降序。"""
        d = self.get_district(project.district_slug)
        if not d:
            return 0, 0
        ranked = sorted(d.projects, key=lambda p: (-p.queue_total, p.name))
        for i, p in enumerate(ranked, 1):
            if p.name == project.name:
                return i, len(ranked)
        return 0, len(ranked)


store = Store()
