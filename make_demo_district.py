"""生成一个演示用的第二区数据，用来验证多区切换逻辑。

用途：验证前后端分离后「多区」功能是否正常。
真实数据接入后，直接把对应区的 json 放进 data/ 即可替换它。
"""

import json
import random
from pathlib import Path

random.seed(42)

DATA = Path(__file__).resolve().parent / "data"

# 浦东新区几个真实存在的公租房/保租房小区名（仅作演示，坐标由中心点加扰动生成）
NAMES = [
    "碧云国际社区", "金桥碧云国际公寓", "张江集电港人才公寓",
    "川沙新镇人才公寓", "康桥半岛人才公寓", "陆家嘴金融城人才公寓",
    "外高桥保税区人才公寓", "临港奉贤园区人才公寓", "世博人才公寓",
    "周康新苑", "三林城人才公寓", "北蔡人才公寓",
    "高桥新城公寓", "唐镇人才公寓", "合庆人才公寓",
]

ROOM_TYPES = ["一居室", "二居室", "三居室"]

CENTER = (121.5400, 31.2200)  # 浦东粗略中心


def main() -> None:
    projects = []
    for i, name in enumerate(NAMES):
        lng = CENTER[0] + random.uniform(-0.12, 0.12)
        lat = CENTER[1] + random.uniform(-0.09, 0.09)
        types = []
        for rt in random.sample(ROOM_TYPES, random.randint(1, 2)):
            types.append({
                "type": rt,
                "queue": random.choice([0, 0, 12, 25, 38, 60, 88, 120]),
                "available": random.choice([0, 0, 0, 1, 2]),
            })
        projects.append({
            "name": name,
            "lng": round(lng, 6),
            "lat": round(lat, 6),
            "address": f"浦东新区{name}",
            "types": types,
            "nearby": {
                "metro": {"name": f"{random.choice(['张江', '金桥', '世纪大道', '龙阳路', '川沙'])}地铁站",
                          "distance": random.randint(200, 1800)},
            },
            "source": "demo",
        })

    doc = {
        "district": "浦东新区",
        "generated": "2026-12-10 09:00",
        "total": len(projects),
        "projects": projects,
        "_note": "演示数据：用于验证多区切换，非真实房源，请勿对外发布",
    }
    out = DATA / "pudong.json"
    out.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"已写入 {out} （{len(projects)} 个项目）")
    print("注意：这是演示数据，正式接入前请删除或用真实数据覆盖")


if __name__ == "__main__":
    main()
