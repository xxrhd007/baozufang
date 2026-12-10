"""校验 data/ 下各区数据文件是否符合规范。

用法：
    python scripts/check_data.py               # 校验全部区
    python scripts/check_data.py pudong        # 只校验某个区
    python scripts/check_data.py --strict      # 严格模式（缺 nearby 也算错误）

检查项：
    1. 文件名是否为已知区 slug（拼错会加载不到）
    2. district 字段是否与文件名一致
    3. 每个项目是否有 name / lng / lat
    4. 坐标是否落在上海范围内、是否落在本区边界内（用 data/districts.json）
    5. 户型 / 排队数据格式
    6. 重复项目名
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"

# 上海大致范围
LNG_MIN, LNG_MAX = 120.85, 122.20
LAT_MIN, LAT_MAX = 30.68, 31.88

VALID_SLUGS = {
    "huangpu", "xuhui", "changning", "jingan", "putuo", "hongkou", "yangpu",
    "minhang", "baoshan", "jiading", "pudong", "jinshan", "songjiang",
    "qingpu", "fengxian", "chongming",
}
SLUG_CN = {
    "huangpu": "黄浦区", "xuhui": "徐汇区", "changning": "长宁区", "jingan": "静安区",
    "putuo": "普陀区", "hongkou": "虹口区", "yangpu": "杨浦区", "minhang": "闵行区",
    "baoshan": "宝山区", "jiading": "嘉定区", "pudong": "浦东新区", "jinshan": "金山区",
    "songjiang": "松江区", "qingpu": "青浦区", "fengxian": "奉贤区", "chongming": "崇明区",
}


def load_boundaries() -> dict:
    p = DATA / "meta" / "districts.json"
    if not p.exists():
        return {}
    return json.loads(p.read_text(encoding="utf-8")).get("districts", {})


def point_in_ring(x: float, y: float, ring: list) -> bool:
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


def in_district(x: float, y: float, rings: list) -> bool:
    return any(point_in_ring(x, y, r) for r in rings) if rings else True


def check_file(path: Path, bounds: dict, strict: bool = False) -> tuple[list[str], list[str], int]:
    errors: list[str] = []
    warns: list[str] = []

    slug = path.stem
    if slug not in VALID_SLUGS:
        errors.append(f"文件名 '{slug}.json' 不是已知的区（会导致加载不到）。"
                      f"可用: {', '.join(sorted(VALID_SLUGS))}")

    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except Exception as e:  # noqa: BLE001
        return [f"JSON 解析失败: {e}"], [], 0

    if not isinstance(doc, dict):
        return ["顶层必须是对象 {...}"], [], 0

    district = str(doc.get("district") or "")
    expect_cn = SLUG_CN.get(slug)
    if not district:
        warns.append("缺少 district 字段（将用文件名推断区名）")
    elif expect_cn and district != expect_cn:
        errors.append(f"district 写的是「{district}」，但文件名对应「{expect_cn}」，两者不一致")

    projects = doc.get("projects")
    if not isinstance(projects, list):
        return errors + ["缺少 projects 数组"], warns, 0
    if not projects:
        warns.append("projects 为空数组")

    seen: dict[str, int] = {}
    bad_coord = 0
    outside = 0
    no_nearby = 0
    rings = bounds.get(slug, {}).get("rings", [])

    for i, p in enumerate(projects):
        tag = f"projects[{i}]"
        if not isinstance(p, dict):
            errors.append(f"{tag} 不是对象")
            continue

        name = str(p.get("name") or "").strip()
        if not name:
            errors.append(f"{tag} 缺少 name")
        else:
            tag = f"{tag}({name})"
            seen[name] = seen.get(name, 0) + 1

        try:
            lng = float(p["lng"])
            lat = float(p["lat"])
        except (KeyError, TypeError, ValueError):
            errors.append(f"{tag} 缺少或非法的 lng/lat")
            bad_coord += 1
            continue

        if not (LNG_MIN <= lng <= LNG_MAX and LAT_MIN <= lat <= LAT_MAX):
            errors.append(f"{tag} 坐标 ({lng},{lat}) 不在上海范围内，检查是否经纬度写反")
            bad_coord += 1
            continue

        if rings and not in_district(lng, lat, rings):
            outside += 1

        types = p.get("types")
        if types is not None:
            if not isinstance(types, list):
                warns.append(f"{tag} types 不是数组")
            else:
                for j, t in enumerate(types):
                    if not isinstance(t, dict):
                        warns.append(f"{tag} types[{j}] 不是对象")
                        continue
                    if not t.get("type"):
                        warns.append(f"{tag} types[{j}] 缺少 type")
                    for k in ("queue", "available"):
                        if k in t and not isinstance(t[k], (int, float)):
                            warns.append(f"{tag} types[{j}].{k} 不是数字")
        else:
            warns.append(f"{tag} 没有 types（前端户型区会空）")

        if not p.get("nearby"):
            no_nearby += 1

    dups = {k: v for k, v in seen.items() if v > 1}
    if dups:
        errors.append(f"有重名项目: {', '.join(f'{k}×{v}' for k, v in list(dups.items())[:5])}")

    if outside:
        pct = outside / max(len(projects), 1) * 100
        msg = f"{outside}/{len(projects)} 个项目坐标不在本区边界内（{pct:.0f}%）"
        if pct > 30:
            errors.append(msg + " —— 可能区搞错了，或坐标来自别的坐标系")
        else:
            warns.append(msg + " —— 少量可能是边界数据精度问题或飞地")

    if no_nearby:
        msg = f"{no_nearby}/{len(projects)} 个项目没有 nearby 配套数据"
        (errors if strict else warns).append(msg)

    return errors, warns, len(projects)


def main() -> int:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    strict = "--strict" in sys.argv

    bounds = load_boundaries()
    if not bounds:
        print("提示：data/districts.json 不存在，跳过边界检查")
        print("      可运行 python scripts/fetch_districts.py 生成\n")

    if args:
        targets = [DATA / f"{a}.json" for a in args]
    else:
        targets = sorted(p for p in DATA.glob("*.json") if p.stem in VALID_SLUGS)

    if not targets:
        print("没有找到数据文件")
        return 1

    total_err = 0
    total_warn = 0
    print("=" * 68)
    print(f"{'区':<12}{'项目':>6}{'错误':>6}{'警告':>6}   状态")
    print("=" * 68)

    detail: list[tuple[str, list[str], list[str]]] = []
    for path in targets:
        if not path.exists():
            print(f"{path.stem:<12}{'-':>6}{'-':>6}{'-':>6}   文件不存在")
            total_err += 1
            continue
        errs, warns, n = check_file(path, bounds, strict)
        total_err += len(errs)
        total_warn += len(warns)
        status = "OK" if not errs else "有问题"
        if errs:
            status += "  <--"
        print(f"{SLUG_CN.get(path.stem, path.stem):<12}{n:>6}{len(errs):>6}{len(warns):>6}   {status}")
        if errs or warns:
            detail.append((path.name, errs, warns))

    print("=" * 68)
    if detail:
        for name, errs, warns in detail:
            print(f"\n[{name}]")
            for e in errs:
                print(f"  ERROR  {e}")
            for w in warns[:8]:
                print(f"  WARN   {w}")
            if len(warns) > 8:
                print(f"  WARN   …另有 {len(warns) - 8} 条警告")

    print(f"\n合计：{total_err} 个错误，{total_warn} 个警告")
    if total_err == 0:
        print("数据格式正确，可以直接被服务加载。")
    return 0 if total_err == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
