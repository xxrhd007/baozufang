"""上海行政区划骨架。

16 个区全部预先登记，即使还没有数据也能在前端显示为"待补充"，
这样后续逐区补数据时，页面结构和交互完全不用再改。

字段说明：
    slug     文件名（data/<slug>.json），也是 API 参数
    name     官方区名
    short    简称（下拉框/标签用）
    adcode   国家行政区划代码
    center   地图视野中心 [lng, lat]（GCJ-02）
    metro    该区涉及的地铁线路

metro 清单不是手写的，而是由 scripts/infer_district_lines.py
用行政边界做"站点是否落在区内"精确判定得出，可随时重跑校验。
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class AdminDistrict:
    slug: str
    name: str
    short: str
    adcode: str
    center: tuple[float, float]
    metro: tuple[str, ...]
    metro_radius: float = 4500.0   # 判定"线路是否经过本区"的兜底半径（米）

    def brief(self) -> dict:
        return {
            "slug": self.slug,
            "name": self.name,
            "short": self.short,
            "adcode": self.adcode,
            "center": list(self.center),
            "metro": list(self.metro),
        }


# 按上海传统习惯排序：中心城区 → 近郊 → 远郊
DISTRICTS: tuple[AdminDistrict, ...] = (
    AdminDistrict("huangpu",   "黄浦区",   "黄浦", "310101", (121.48442, 31.23166),
                  ("1", "2", "4", "8", "9", "10", "13", "14"), 3000),
    AdminDistrict("xuhui",     "徐汇区",   "徐汇", "310104", (121.43631, 31.18833),
                  ("1", "3", "4", "7", "9", "10", "11", "12", "15"), 5000),
    AdminDistrict("changning", "长宁区",   "长宁", "310105", (121.42475, 31.22054),
                  ("2", "3", "4", "10", "11", "15"), 4000),
    AdminDistrict("jingan",    "静安区",   "静安", "310106", (121.44735, 31.22772),
                  ("1", "2", "3", "4", "7", "8", "12", "13", "14"), 3500),
    AdminDistrict("putuo",     "普陀区",   "普陀", "310107", (121.39547, 31.24962),
                  ("3", "4", "7", "11", "13", "14", "15"), 4000),
    AdminDistrict("hongkou",   "虹口区",   "虹口", "310109", (121.50499, 31.26492),
                  ("3", "4", "8", "10", "12"), 3000),
    AdminDistrict("yangpu",    "杨浦区",   "杨浦", "310110", (121.52541, 31.25959),
                  ("4", "8", "10", "12", "18"), 3500),

    AdminDistrict("minhang",   "闵行区",   "闵行", "310112", (121.38086, 31.11283),
                  ("1", "2", "5", "8", "9", "10", "12", "15", "17"), 11000),
    AdminDistrict("baoshan",   "宝山区",   "宝山", "310113", (121.48943, 31.40524),
                  ("1", "3", "7", "15", "18"), 11000),
    AdminDistrict("jiading",   "嘉定区",   "嘉定", "310114", (121.26528, 31.37557),
                  ("11", "13", "14"), 12000),
    AdminDistrict("pudong",    "浦东新区", "浦东", "310115", (121.54435, 31.22146),
                  ("2", "4", "6", "7", "8", "9", "10", "11", "12", "13", "14", "16", "18"), 22000),

    AdminDistrict("songjiang", "松江区",   "松江", "310117", (121.22768, 31.03257),
                  ("9",), 12000),
    AdminDistrict("qingpu",    "青浦区",   "青浦", "310118", (121.12425, 31.15098),
                  ("2", "17"), 14000),
    AdminDistrict("fengxian",  "奉贤区",   "奉贤", "310120", (121.47395, 30.91841),
                  ("5",), 13000),
    AdminDistrict("jinshan",   "金山区",   "金山", "310116", (121.34177, 30.74277),
                  (), 14000),
    AdminDistrict("chongming", "崇明区",   "崇明", "310151", (121.39766, 31.62386),
                  (), 25000),
)

BY_SLUG = {d.slug: d for d in DISTRICTS}
BY_NAME = {d.name: d for d in DISTRICTS}
ORDER = [d.slug for d in DISTRICTS]

# 兼容历史/别名写法
ALIASES = {
    "zhabei": "jingan",      # 闸北并入静安
    "luwan": "huangpu",      # 卢湾并入黄浦
    "nanhui": "pudong",      # 南汇并入浦东
    "chongmingxian": "chongming",
}


def resolve(slug_or_name: str) -> AdminDistrict | None:
    """把 slug / 区名 / 别名 统一解析成区。"""
    s = (slug_or_name or "").strip()
    if not s:
        return None
    if s in BY_SLUG:
        return BY_SLUG[s]
    if s in BY_NAME:
        return BY_NAME[s]
    if s in ALIASES:
        return BY_SLUG.get(ALIASES[s])
    # 去掉"区/新区"后缀再按简称匹配
    for suffix in ("新区", "区"):
        if s.endswith(suffix):
            key = s[: -len(suffix)]
            for d in DISTRICTS:
                if d.short == key:
                    return d
    return None


def all_brief() -> list[dict]:
    return [d.brief() for d in DISTRICTS]
