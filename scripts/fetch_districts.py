"""抓取上海 16 区行政边界，生成 data/districts.json。

来源：高德 v3/config/district（extensions=all 返回 polyline 边界）

边界用途：
    1. 精确判定某条地铁线路是否经过某区（点在多边形内）
    2. 前端可选的区界高亮
"""

from __future__ import annotations

import json
import os
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "meta" / "districts.json"

KEY = "6bebb5bf333e4a7439b913be9290299d"
PROXY = os.environ.get("HTTPS_PROXY") or os.environ.get("HTTP_PROXY") or ""

ADCODES = [
    ("huangpu", "黄浦区", "310101"),
    ("xuhui", "徐汇区", "310104"),
    ("changning", "长宁区", "310105"),
    ("jingan", "静安区", "310106"),
    ("putuo", "普陀区", "310107"),
    ("hongkou", "虹口区", "310109"),
    ("yangpu", "杨浦区", "310110"),
    ("minhang", "闵行区", "310112"),
    ("baoshan", "宝山区", "310113"),
    ("jiading", "嘉定区", "310114"),
    ("pudong", "浦东新区", "310115"),
    ("jinshan", "金山区", "310116"),
    ("songjiang", "松江区", "310117"),
    ("qingpu", "青浦区", "310118"),
    ("fengxian", "奉贤区", "310120"),
    ("chongming", "崇明区", "310151"),
]


def _opener():
    handlers = []
    if PROXY:
        handlers.append(urllib.request.ProxyHandler({"http": PROXY, "https": PROXY}))
    return urllib.request.build_opener(*handlers)


def fetch_boundary(adcode: str) -> tuple[list[list[list[float]]], str]:
    """返回 (多边形列表, 区名)。多边形为 [[lng,lat], ...]，第一段为外环。"""
    url = (
        "https://restapi.amap.com/v3/config/district?"
        + urllib.parse.urlencode({
            "key": KEY, "keywords": adcode, "subdistrict": 0, "extensions": "all",
        })
    )
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with _opener().open(req, timeout=30) as r:
        data = json.loads(r.read().decode("utf-8"))
    if data.get("status") != "1" or not data.get("districts"):
        raise RuntimeError(f"高德返回异常: {data.get('info')}")

    d = data["districts"][0]
    raw = d.get("polyline") or ""
    rings: list[list[list[float]]] = []
    for ring in raw.split("|"):
        pts: list[list[float]] = []
        for p in ring.split(";"):
            if "," not in p:
                continue
            try:
                x, y = p.split(",")
                pts.append([round(float(x), 6), round(float(y), 6)])
            except ValueError:
                continue
        if len(pts) >= 3:
            rings.append(pts)
    return rings, d.get("name", "")


def main() -> int:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    out = {"generated": time.strftime("%Y-%m-%d %H:%M"), "districts": {}}

    total_pts = 0
    for slug, name, adcode in ADCODES:
        try:
            rings, official = fetch_boundary(adcode)
            if not rings:
                print(f"  {name}: 无边界数据")
                continue
            pts = sum(len(r) for r in rings)
            total_pts += pts
            out["districts"][slug] = {
                "name": official or name,
                "adcode": adcode,
                "rings": rings,
            }
            print(f"  {name}: {len(rings)} 个环, {pts} 点")
        except Exception as e:  # noqa: BLE001
            print(f"  {name}: 失败 - {e}")
        time.sleep(1.0)

    OUT.write_text(
        json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
    )
    size = OUT.stat().st_size / 1024
    print(f"\n已写入 {OUT}  ({size:.1f} KB, 共 {len(out['districts'])} 区, {total_pts} 个边界点)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
