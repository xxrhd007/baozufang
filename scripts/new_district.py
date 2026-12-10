"""为还没有数据的区生成空白模板 data/<slug>.json。

用法：
    python scripts/new_district.py                 # 生成全部缺数据的区
    python scripts/new_district.py pudong minhang  # 只生成指定区
    python scripts/new_district.py --force pudong  # 覆盖已存在的文件

生成的模板结构完整、可以直接往里填项目，填完用
    python scripts/check_data.py <slug>
校验，通过后刷新页面即可看到。
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"

sys.path.insert(0, str(ROOT))
from backend.districts import DISTRICTS, resolve  # noqa: E402


def build_template(d) -> dict:
    return {
        "district": d.name,
        "adcode": d.adcode,
        "generated": time.strftime("%Y-%m-%d %H:%M"),
        "note": "把下面的示例项目替换成真实数据；没有的类型/字段可以省略",
        "total": 1,
        "projects": [
            {
                "name": "示例项目（请替换）",
                "lng": round(d.center[0], 6),
                "lat": round(d.center[1], 6),
                "address": "示例地址",
                "types": [
                    {"type": "一居室", "queue": 0, "available": 0},
                    {"type": "二居室", "queue": 0, "available": 0},
                ],
                "nearby": {
                    "metro": {"name": "", "distance": 0},
                    "bus": {"name": "", "distance": 0},
                    "shop": {"name": "", "distance": 0},
                    "hospital": {"name": "", "distance": 0},
                    "school": {"name": "", "distance": 0},
                },
                "source": "manual",
            }
        ],
    }


def main() -> int:
    args = sys.argv[1:]
    force = "--force" in args
    wanted = [a for a in args if not a.startswith("--")]

    if wanted:
        targets = []
        for w in wanted:
            d = resolve(w)
            if d is None:
                print(f"未知的区: {w}")
                return 1
            targets.append(d)
    else:
        # 默认：所有还没有数据文件的区
        targets = [d for d in DISTRICTS if not (DATA / f"{d.slug}.json").exists()]

    if not targets:
        print("所有区都已有数据文件，无需生成。")
        return 0

    created, skipped = 0, 0
    for d in targets:
        out = DATA / f"{d.slug}.json"
        if out.exists() and not force:
            print(f"  跳过 {d.name}（{out.name} 已存在，加 --force 覆盖）")
            skipped += 1
            continue
        out.write_text(
            json.dumps(build_template(d), ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(f"  已生成 {d.name} -> data/{out.name}")
        created += 1

    print(f"\n完成：新建 {created}，跳过 {skipped}")
    if created:
        print("\n下一步：")
        print("  1. 编辑这些文件，把『示例项目』替换成真实数据")
        print("  2. python scripts/check_data.py          检查格式")
        print("  3. 刷新页面即可看到（服务会自动重载，无需重启）")
        print("\n注意：模板里有一条示例项目，不删掉的话页面上会多一个假点。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
