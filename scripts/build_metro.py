"""构建地铁线路数据：折线(高德) + 站点/颜色(OSM) -> data/metro/*.json

用法：
    python scripts/build_metro.py                 # 默认构建宝山涉及的 5 条线
    python scripts/build_metro.py --lines 1,7     # 指定线路
    python scripts/build_metro.py --all           # 全市所有已开通线路
    python scripts/build_metro.py --simplify 15   # 简化容差（米），0 表示不简化

数据来源与坐标系：
    - 高德 v3/bus/linename  -> polyline，已是 GCJ-02，直接可用
    - OSM Overpass          -> 站点序列、线路颜色，WGS-84 需转 GCJ-02

注意：
    - 高德接口有 QPS 限制，线路之间加延时
    - OSM 站点需署名 © OpenStreetMap contributors（ODbL）
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "data" / "metro"

AMAP_KEY = "6bebb5bf333e4a7439b913be9290299d"
PROXY = (
    os.environ.get("HTTPS_PROXY")
    or os.environ.get("HTTP_PROXY")
    or ""
)
UA = {"User-Agent": "Shanghai-Housing-Map/1.0 (+research)"}

OVERPASS_MIRRORS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
]

# 宝山区涉及的主要线路
BAOSHAN_LINES = ["1", "3", "7", "15", "18"]

# 上海已开通线路（--all 时使用）
ALL_LINES = [
    "1", "2", "3", "4", "5", "6", "7", "8", "9", "10", "11", "12",
    "13", "14", "15", "16", "17", "18", "浦江", "磁浮",
]


# ------------------------------------------------------------------ 网络

def _opener() -> urllib.request.OpenerDirector:
    handlers = []
    if PROXY:
        handlers.append(urllib.request.ProxyHandler({"http": PROXY, "https": PROXY}))
    return urllib.request.build_opener(*handlers)


def amap_get(url: str, retry: int = 3) -> dict:
    last: Exception | None = None
    for i in range(retry):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with _opener().open(req, timeout=25) as r:
                data = json.loads(r.read().decode("utf-8"))
            info = str(data.get("info", ""))
            if data.get("status") == "0" and "CUQPS" in info:
                raise RuntimeError("QPS 超限")
            return data
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(2 + i * 2)
    raise RuntimeError(f"高德请求失败: {last}")


def overpass(query: str, timeout: int = 120) -> dict:
    last: Exception | None = None
    for attempt in range(10):
        mirror = OVERPASS_MIRRORS[attempt % len(OVERPASS_MIRRORS)]
        try:
            url = mirror + "?data=" + urllib.parse.quote(query)
            req = urllib.request.Request(url, headers=UA)
            with _opener().open(req, timeout=timeout) as r:
                raw = r.read().decode("utf-8")
            # 空响应 / 非 JSON（限流页、502 页）都当作失败重试
            if len(raw) < 150:
                raise ValueError(f"响应过短({len(raw)}字节)")
            return json.loads(raw)
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(3 + attempt * 3)
    raise RuntimeError(f"Overpass 全部失败: {last}")


# ------------------------------------------------------------------ 坐标

def wgs84_to_gcj02(lon: float, lat: float) -> tuple[float, float]:
    """WGS-84 -> GCJ-02（上海偏差约 480 米，必须转换）。"""
    a, ee = 6378245.0, 0.00669342162296594323

    def _tf_lat(x: float, y: float) -> float:
        r = -100.0 + 2.0 * x + 3.0 * y + 0.2 * y * y + 0.1 * x * y + 0.2 * math.sqrt(abs(x))
        r += (20.0 * math.sin(6.0 * x * math.pi) + 20.0 * math.sin(2.0 * x * math.pi)) * 2.0 / 3.0
        r += (20.0 * math.sin(y * math.pi) + 40.0 * math.sin(y / 3.0 * math.pi)) * 2.0 / 3.0
        r += (160.0 * math.sin(y / 12.0 * math.pi) + 320.0 * math.sin(y * math.pi / 30.0)) * 2.0 / 3.0
        return r

    def _tf_lon(x: float, y: float) -> float:
        r = 300.0 + x + 2.0 * y + 0.1 * x * x + 0.1 * x * y + 0.1 * math.sqrt(abs(x))
        r += (20.0 * math.sin(6.0 * x * math.pi) + 20.0 * math.sin(2.0 * x * math.pi)) * 2.0 / 3.0
        r += (20.0 * math.sin(x * math.pi) + 40.0 * math.sin(x / 3.0 * math.pi)) * 2.0 / 3.0
        r += (150.0 * math.sin(x / 12.0 * math.pi) + 300.0 * math.sin(x / 30.0 * math.pi)) * 2.0 / 3.0
        return r

    if not (72.004 <= lon <= 137.8347 and 0.8293 <= lat <= 55.8271):
        return lon, lat

    dlat = _tf_lat(lon - 105.0, lat - 35.0)
    dlon = _tf_lon(lon - 105.0, lat - 35.0)
    rad = lat / 180.0 * math.pi
    magic = 1 - ee * math.sin(rad) ** 2
    sm = math.sqrt(magic)
    dlat = (dlat * 180.0) / ((a * (1 - ee)) / (magic * sm) * math.pi)
    dlon = (dlon * 180.0) / (a / sm * math.cos(rad) * math.pi)
    return round(lon + dlon, 6), round(lat + dlat, 6)


# ------------------------------------------------------------------ 几何

LNG_M = 95000.0   # 上海经度 1 度约 95km
LAT_M = 111000.0  # 纬度 1 度约 111km


def _dist_m(p: tuple[float, float], q: tuple[float, float]) -> float:
    return math.hypot((p[0] - q[0]) * LNG_M, (p[1] - q[1]) * LAT_M)


def _seg_dist_mapping(p, a, b) -> tuple[float, float]:
    """点 p 到线段 ab 的最近距离（米）及投影参数 t。"""
    px, py = p[0] * LNG_M, p[1] * LAT_M
    ax, ay = a[0] * LNG_M, a[1] * LAT_M
    bx, by = b[0] * LNG_M, b[1] * LAT_M
    dx, dy = bx - ax, by - ay
    seg2 = dx * dx + dy * dy
    if seg2 == 0:
        return math.hypot(px - ax, py - ay), 0.0
    t = ((px - ax) * dx + (py - ay) * dy) / seg2
    t = max(0.0, min(1.0, t))
    cx, cy = ax + t * dx, ay + t * dy
    return math.hypot(px - cx, py - cy), t


def simplify(points: list[list[float]], tolerance_m: float) -> list[list[float]]:
    """道格拉斯-普克简化。tolerance_m 为 0 时原样返回。"""
    if tolerance_m <= 0 or len(points) <= 2:
        return points

    def dp(pts: list[list[float]]) -> list[list[float]]:
        if len(pts) < 3:
            return pts
        a, b = pts[0], pts[-1]
        max_d, idx = -1.0, 0
        for i in range(1, len(pts) - 1):
            d, _ = _seg_dist_mapping(pts[i], a, b)
            if d > max_d:
                max_d, idx = d, i
        if max_d > tolerance_m:
            left = dp(pts[:idx + 1])
            right = dp(pts[idx:])
            return left[:-1] + right
        return [a, b]

    return dp(points)


def dist_to_polyline_m(p, poly: list[list[float]]) -> float:
    """点到折线的最短距离（米）。"""
    if not poly:
        return float("inf")
    if len(poly) == 1:
        return _dist_m(p, poly[0])
    best = float("inf")
    for i in range(len(poly) - 1):
        d, _ = _seg_dist_mapping(p, poly[i], poly[i + 1])
        if d < best:
            best = d
    return best


# ------------------------------------------------------------------ 抓取

def fetch_amap_polyline(line_ref: str) -> dict | None:
    """从高德取线路折线（去重双向，取点数完整的那条）。"""
    keyword = f"地铁{line_ref}号线" if line_ref.isdigit() else line_ref
    url = (
        "https://restapi.amap.com/v3/bus/linename?"
        + urllib.parse.urlencode({"key": AMAP_KEY, "city": "上海", "keywords": keyword})
    )
    data = amap_get(url)
    if data.get("status") != "1":
        return None

    lines = [ln for ln in (data.get("buslines") or []) if ln.get("type") == "地铁"]
    if not lines:
        return None

    # 同一线路可能有多条走向（如 10 号线分"到航中路"和"到虹桥火车站"两支），
    # 上下行还会各返回一次。这里按起终点去重，把每个走向都保留下来。
    branches: list[dict] = []
    seen_ends: set[tuple[str, str]] = set()
    for ln in sorted(lines, key=lambda x: len((x.get("polyline") or "").split(";")), reverse=True):
        a = str(ln.get("start_stop", "")).strip()
        b = str(ln.get("end_stop", "")).strip()
        key = (min(a, b), max(a, b))       # 上下行视为同一条
        if key in seen_ends:
            continue
        raw = [p for p in (ln.get("polyline") or "").split(";") if "," in p]
        coords = [[round(float(x), 6), round(float(y), 6)]
                  for x, y in (pt.split(",") for pt in raw)]
        if len(coords) < 2:
            continue
        seen_ends.add(key)
        branches.append({
            "name": ln.get("name", ""),
            "from": a,
            "to": b,
            "polyline": coords,
        })

    if not branches:
        return None

    main = branches[0]
    return {
        "name": main["name"],
        "from": main["from"],
        "to": main["to"],
        "polyline": main["polyline"],
        "branches": branches,
        "line_count": len(lines),
    }


def _stations_covered(poly: list[list[float]], stations: list[dict], tol: float = 300.0) -> int:
    """折线覆盖了多少个站点（用于挑选/合并折线）。"""
    n = 0
    for s in stations:
        p = (s["lng"], s["lat"])
        if dist_to_polyline_m(p, poly) <= tol:
            n += 1
    return n


def choose_polylines(branches: list[dict], stations: list[dict]) -> list[list[list[float]]]:
    """为分支线路挑选折线。

    站点数据包含该线所有支线（如 10 号线既有到航中路也有到虹桥火车站的站），
    单条折线可能覆盖不全。策略：
      1. 先选覆盖站点最多的那条作为主线；
      2. 再补上能覆盖"剩余站点"的其它折线，直到全部覆盖或没有增益。
    """
    if not branches:
        return []
    if len(branches) <= 1 or not stations:
        return [branches[0]["polyline"]]

    def covered_set(poly: list[list[float]]) -> set[str]:
        return {
            s["name"] for s in stations
            if dist_to_polyline_m((s["lng"], s["lat"]), poly) <= 300.0
        }

    scored = sorted(branches, key=lambda b: -len(covered_set(b["polyline"])))

    kept: list[list[list[float]]] = []
    covered: set[str] = set()
    for b in scored:
        cov = covered_set(b["polyline"])
        if not kept:
            kept.append(b["polyline"])
            covered = cov
            continue
        if cov - covered:          # 能带来新站点才保留
            kept.append(b["polyline"])
            covered |= cov
    return kept


def find_osm_relation(line_ref: str) -> dict | None:
    """找该线最完整的 OSM relation（站点最多）。"""
    q = (
        '[out:json][timeout:90];'
        'area["name"="上海市"]->.a;'
        f'(relation["route"="subway"]["ref"="{line_ref}"](area.a););'
        'out body;'
    )
    data = overpass(q)
    rels = data.get("elements", [])
    if not rels:
        return None

    def stop_count(r: dict) -> int:
        return sum(1 for m in r.get("members", []) if m.get("type") == "node" and m.get("role") == "stop")

    return max(rels, key=stop_count)


def fetch_osm_stations(relation: dict) -> list[dict]:
    """从 relation 的 role=stop 节点取有序站点，转成 GCJ-02。"""
    stop_ids = [
        m["ref"] for m in relation.get("members", [])
        if m.get("type") == "node" and m.get("role") == "stop"
    ]
    if not stop_ids:
        return []

    ids = "".join(f"node({i});" for i in stop_ids)
    q = f"[out:json][timeout:90];({ids});out body;"
    nodes = {n["id"]: n for n in overpass(q).get("elements", [])}

    stations: list[dict] = []
    for i, sid in enumerate(stop_ids):
        n = nodes.get(sid)
        if not n:
            continue
        name = (n.get("tags") or {}).get("name") or f"站{i + 1}"
        lon, lat = wgs84_to_gcj02(n["lon"], n["lat"])
        stations.append({"name": name, "lng": lon, "lat": lat})
    return stations


def trim_polyline(poly: list[list[float]], stations: list[dict]) -> list[list[float]]:
    """按站点范围裁掉折线两端多余部分（高德折线可能略长于站点区间）。"""
    if len(poly) < 2 or len(stations) < 2:
        return poly
    first, last = stations[0], stations[-1]
    p0 = (first["lng"], first["lat"])
    p1 = (last["lng"], last["lat"])

    # 找最靠近首站/末站的折线点
    i0 = min(range(len(poly)), key=lambda i: _dist_m((poly[i][0], poly[i][1]), p0))
    i1 = min(range(len(poly)), key=lambda i: _dist_m((poly[i][0], poly[i][1]), p1))

    # 站点方向与折线方向不一致时，反过来用整条
    if i0 <= i1:
        seg = poly[i0:i1 + 1]
        return seg if len(seg) >= 2 else poly
    return poly


# ------------------------------------------------------------------ 主流程

def build_line(line_ref: str, tolerance: float) -> dict | None:
    print(f"\n[{line_ref}] 抓取折线（高德）…", flush=True)
    am = fetch_amap_polyline(line_ref)
    if not am:
        print(f"[{line_ref}] 高德未返回数据，跳过")
        return None
    print(f"[{line_ref}] 折线 {len(am['polyline'])} 点  {am['from']} -> {am['to']}")

    time.sleep(1.2)  # 避开 QPS 限制

    color, stations = "#3B82F6", []
    osm_from = osm_to = ""
    try:
        print(f"[{line_ref}] 抓取站点与颜色（OSM）…", flush=True)
        rel = find_osm_relation(line_ref)
        if rel:
            tags = rel.get("tags", {})
            color = tags.get("colour") or tags.get("color") or color
            osm_from, osm_to = tags.get("from", ""), tags.get("to", "")
            stations = fetch_osm_stations(rel)
            print(f"[{line_ref}] 站点 {len(stations)} 个，颜色 {color}")
        else:
            print(f"[{line_ref}] OSM 无该线路 relation，仅保留折线")
    except Exception as e:  # noqa: BLE001
        print(f"[{line_ref}] OSM 抓取失败（{e}），仅保留折线")

    poly = am["polyline"]
    polylines = [poly]
    if stations:
        polylines = choose_polylines(am.get("branches") or [], stations)
        if len(polylines) > 1:
            print(f"[{line_ref}] 分支线路：保留 {len(polylines)} 条折线以覆盖全部站点")
        poly = polylines[0]
        poly = trim_polyline(poly, stations)

    raw_count = len(poly)
    poly = simplify(poly, tolerance)
    print(f"[{line_ref}] 简化 {raw_count} -> {len(poly)} 点")

    # 朝向导正：让折线方向与站点顺序一致
    if len(stations) >= 2:
        d_start = _dist_m((poly[0][0], poly[0][1]), (stations[0]["lng"], stations[0]["lat"]))
        d_end = _dist_m((poly[-1][0], poly[-1][1]), (stations[0]["lng"], stations[0]["lat"]))
        if d_end < d_start:
            poly = poly[::-1]

    # 其余分支折线也简化
    extra = [simplify(seg, tolerance) for seg in polylines[1:] if len(seg) > 1]

    out = {
        "line": line_ref,
        "name": f"{line_ref}号线" if line_ref.isdigit() else line_ref,
        "color": color,
        "from": am["from"] or osm_from,
        "to": am["to"] or osm_to,
        "polyline": poly,
        "stations": stations,
        "updated": time.strftime("%Y-%m-%d %H:%M"),
        "source": {
            "polyline": "高德 v3/bus/linename (GCJ-02)",
            "stations": "OpenStreetMap (ODbL), WGS-84 -> GCJ-02",
        },
    }
    if extra:
        out["branches"] = extra
        print(f"[{line_ref}] 另含 {len(extra)} 条支线折线")
    return out


def build_stations_only(line_ref: str, tolerance: float) -> dict | None:
    """只补站点/颜色：读取已有折线文件，重抓 OSM 后合并。"""
    slug = line_ref
    path = OUT_DIR / f"{slug}.json"
    if not path.exists():
        print(f"[{line_ref}] 没有已有文件，跳过")
        return None

    existing = json.loads(path.read_text(encoding="utf-8"))
    print(f"[{line_ref}] 已有折线 {len(existing.get('polyline', []))} 点，补抓 OSM 站点…", flush=True)

    rel = find_osm_relation(line_ref)
    if not rel:
        print(f"[{line_ref}] OSM 无该线路 relation")
        return None

    tags = rel.get("tags", {})
    color = tags.get("colour") or tags.get("color") or existing.get("color") or "#3B82F6"
    stations = fetch_osm_stations(rel)
    if not stations:
        print(f"[{line_ref}] 未取到站点")
        return None
    print(f"[{line_ref}] 站点 {len(stations)} 个，颜色 {color}")

    poly = existing.get("polyline", [])
    poly = trim_polyline(poly, stations)

    # 校正折线朝向与站点顺序一致
    d_start = _dist_m((poly[0][0], poly[0][1]), (stations[0]["lng"], stations[0]["lat"]))
    d_end = _dist_m((poly[-1][0], poly[-1][1]), (stations[0]["lng"], stations[0]["lat"]))
    if d_end < d_start:
        poly = poly[::-1]

    existing.update({
        "color": color,
        "from": existing.get("from") or tags.get("from", ""),
        "to": existing.get("to") or tags.get("to", ""),
        "polyline": poly,
        "stations": stations,
        "updated": time.strftime("%Y-%m-%d %H:%M"),
        "source": {
            "polyline": "高德 v3/bus/linename (GCJ-02)",
            "stations": "OpenStreetMap (ODbL), WGS-84 -> GCJ-02",
        },
    })
    return existing


def main() -> int:
    ap = argparse.ArgumentParser(description="构建地铁线路数据")
    ap.add_argument("--lines", default="", help="逗号分隔，如 1,7,15")
    ap.add_argument("--all", action="store_true", help="构建所有已开通线路")
    ap.add_argument("--simplify", type=float, default=8.0, help="简化容差(米)，0=不简化")
    ap.add_argument("--stations-only", action="store_true",
                    help="只补站点与颜色（复用已有折线，不重抓高德）")
    args = ap.parse_args()

    if args.all:
        lines = ALL_LINES
    elif args.lines:
        lines = [x.strip() for x in args.lines.split(",") if x.strip()]
    else:
        lines = BAOSHAN_LINES

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    print(f"输出目录: {OUT_DIR}")
    print(f"待构建: {', '.join(lines)}" + ("  [仅补站点]" if args.stations_only else ""))

    ok, fail = 0, []
    for ref in lines:
        try:
            if args.stations_only:
                result = build_stations_only(ref, args.simplify)
            else:
                result = build_line(ref, args.simplify)
            if not result:
                fail.append(ref)
                continue
            out = OUT_DIR / f"{ref}.json"
            out.write_text(json.dumps(result, ensure_ascii=False, separators=(",", ":")),
                           encoding="utf-8")
            size = out.stat().st_size / 1024
            print(f"[{ref}] 已写入 {out.name} ({size:.1f} KB)")
            ok += 1
        except Exception as e:  # noqa: BLE001
            print(f"[{ref}] 失败: {e}")
            fail.append(ref)
        time.sleep(1.5)

    # 汇总索引
    index = []
    for p in sorted(OUT_DIR.glob("*.json")):
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            index.append({
                "line": d["line"],
                "name": d["name"],
                "color": d["color"],
                "from": d["from"],
                "to": d["to"],
                "station_count": len(d.get("stations", [])),
                "net": d.get("net", ""),
            })
        except Exception:  # noqa: BLE001
            continue
    (OUT_DIR / "index.json").write_text(
        json.dumps({"lines": index}, ensure_ascii=False, indent=1), encoding="utf-8"
    )

    print(f"\n完成：成功 {ok}，失败 {len(fail)} {fail if fail else ''}")
    print(f"索引已更新：{len(index)} 条线路")
    return 0 if not fail else 1


if __name__ == "__main__":
    sys.exit(main())
