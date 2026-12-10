"""用行政边界精确反推：每条线路经过哪些区。

判定规则：线路的**站点**只要有一个落在某区边界内，就算该区有这条线。
这比距离阈值准得多，可直接作为 backend/districts.py 的 metro 清单依据。
"""

import json
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def point_in_ring(x: float, y: float, ring: list[list[float]]) -> bool:
    """射线法判断点是否在多边形环内。"""
    inside = False
    n = len(ring)
    j = n - 1
    for i in range(n):
        xi, yi = ring[i][0], ring[i][1]
        xj, yj = ring[j][0], ring[j][1]
        if ((yi > y) != (yj > y)) and (x < (xj - xi) * (y - yi) / (yj - yi + 1e-18) + xi):
            inside = not inside
        j = i
    return inside


def point_in_district(x: float, y: float, rings: list[list[list[float]]]) -> bool:
    """多环判定。

    高德返回的多个环对浦东/金山/崇明等区来说是**飞地**（各自独立的陆地），
    不是"洞"，所以只要落在**任一环**内就算属于本区。
    """
    if not rings:
        return False
    return any(point_in_ring(x, y, ring) for ring in rings)


def main():
    dist_doc = json.loads((ROOT / "data" / "meta" / "districts.json").read_text(encoding="utf-8"))
    districts = dist_doc["districts"]

    metro_dir = ROOT / "data" / "metro"
    lines = []
    for f in sorted(metro_dir.glob("*.json")):
        if f.name == "index.json":
            continue
        d = json.loads(f.read_text(encoding="utf-8"))
        if d.get("stations"):
            lines.append(d)

    result = defaultdict(list)      # slug -> [line]
    line_hits = {}                  # line -> [slug]

    for d in lines:
        hits = []
        for slug, info in districts.items():
            rings = info["rings"]
            for s in d["stations"]:
                if point_in_district(s["lng"], s["lat"], rings):
                    hits.append(slug)
                    break
        line_hits[d["line"]] = hits
        for slug in hits:
            result[slug].append(d["line"])

    order = list(districts.keys())
    print("=" * 100)
    print(f"{'线路':<8}" + "".join(f"{districts[s]['name'][:2]:<6}" for s in order))
    print("-" * 100)
    for ln in sorted(line_hits, key=lambda x: int(x) if x.isdigit() else 99):
        row = f"{ln + '号线' if ln.isdigit() else ln:<8}"
        row = f"{(ln + '号线' if ln.isdigit() else ln):<8}"
        for s in order:
            row += f"{'●' if s in line_hits[ln] else '·':<5} "
        print(row)

    print()
    print("=" * 70)
    print("各区线路清单（粘进 districts.py）：")
    print("=" * 70)
    for slug in order:
        ls = result.get(slug, [])
        nums = sorted([x for x in ls if x.isdigit()], key=int)
        others = sorted([x for x in ls if not x.isdigit()], key=lambda x: (len(x), x))
        ordered = nums + others
        tup = ", ".join(f"'{x}'" for x in ordered)
        name = districts[slug]["name"]
        print(f'    # {name}  {len(ordered)} 条')
        print(f'    {slug:<10} metro=({tup})')


if __name__ == "__main__":
    main()
