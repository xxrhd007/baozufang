"""校验生成的地铁数据质量：站点是否落在折线上、覆盖是否合理。"""

import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LNG_M, LAT_M = 95000.0, 111000.0


def seg_dist(p, a, b):
    px, py = p[0] * LNG_M, p[1] * LAT_M
    ax, ay = a[0] * LNG_M, a[1] * LAT_M
    bx, by = b[0] * LNG_M, b[1] * LAT_M
    dx, dy = bx - ax, by - ay
    s2 = dx * dx + dy * dy
    if s2 == 0:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / s2))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def dist_to_poly(p, poly):
    return min(seg_dist(p, poly[i], poly[i + 1]) for i in range(len(poly) - 1))


def main():
    metro_dir = ROOT / "data" / "metro"
    files = sorted(p for p in metro_dir.glob("*.json") if p.name != "index.json")
    if not files:
        print("没有找到地铁数据")
        return

    print("=" * 74)
    print(f"{'线路':<8}{'颜色':<10}{'站数':>5}{'折线点':>7}{'文件':>9}{'站线偏差中位/最大':>20}")
    print("=" * 74)

    all_ok = True
    for f in files:
        d = json.loads(f.read_text(encoding="utf-8"))
        poly = d.get("polyline", [])
        sts = d.get("stations", [])
        size = f.stat().st_size / 1024

        if len(poly) < 2 or not sts:
            print(f"{d.get('name','?'):<8}{d.get('color','?'):<10}{len(sts):>5}{len(poly):>7}{size:>8.1f}K   数据不全 !")
            all_ok = False
            continue

        errs = sorted(dist_to_poly((s["lng"], s["lat"]), poly) for s in sts)
        med = errs[len(errs) // 2]
        mx = errs[-1]

        flag = "" if mx < 300 else "  <- 偏差偏大"
        if mx >= 300:
            all_ok = False
        print(f"{d.get('name','?'):<8}{d.get('color','?'):<10}{len(sts):>5}{len(poly):>7}{size:>8.1f}K"
              f"{med:>13.0f}m/{mx:.0f}m{flag}")

    print("=" * 74)
    print("判定：站点到折线最大偏差 < 300m 视为合格")
    print("整体：", "通过" if all_ok else "有线路需要检查")

    # 详细看第一条
    d = json.loads(files[0].read_text(encoding="utf-8"))
    print(f"\n{files[0].name} 详情：")
    print(f"  线路: {d['name']}  {d['from']} -> {d['to']}  颜色 {d['color']}")
    print(f"  折线点: {len(d['polyline'])}   站点: {len(d['stations'])}")
    print(f"  站点序列: {', '.join(s['name'] for s in d['stations'][:10])} ...")
    print(f"  首站 {d['polyline'][0]}  末点 {d['polyline'][-1]}")


if __name__ == "__main__":
    main()
