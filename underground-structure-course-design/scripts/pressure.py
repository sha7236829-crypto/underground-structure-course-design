"""按已确认的折线线荷载表，积分校核等截面墙杆固定端作用。不是整框架求解器。"""

import argparse
import json
import math
from pathlib import Path

from course import known, load, need, number


def integrate(points):
    need(
        len(points) >= 2 and all(len(p) == 2 and all(map(number, p)) for p in points),
        "需至少两个有效坐标与线荷载",
    )
    need(
        points[0][0] == 0 and all(a[0] < b[0] for a, b in zip(points, points[1:])),
        "从墙顶轴线向下，纵坐标必须从零递增",
    )
    h = points[-1][0]
    resultant = moment = top = bottom = 0
    for (a, pa), (b, pb) in zip(points, points[1:]):
        # 三点高斯积分，对各段一次荷载乘三次形函数精确到浮点误差。
        for xi, weight in [
            (-math.sqrt(0.6), 5 / 9),
            (0, 8 / 9),
            (math.sqrt(0.6), 5 / 9),
        ]:
            r = (xi + 1) / 2
            y = a + (b - a) * r
            force = (b - a) * weight / 2 * (pa + (pb - pa) * r)
            resultant += force
            moment += force * y
            top += force * y * (1 - y / h) ** 2
            bottom -= force * y * y / h * (1 - y / h)
    return {
        "墙杆合力_kN": resultant,
        "合力对顶端一阶矩_kNm": moment,
        "顶端固定端项_kNm": top,
        "底端固定端项_kNm": bottom,
        "未计入": "角域、节点外力和端位移。按本题左墙正向，使用前核局部坐标。",
    }


def check(x):
    def dimensions(g):
        y0 = g["burial"] + g["top"] / 2
        y1 = g["burial"] + g["top"] + g["net_h"] + g["bottom"] / 2
        return {"中心线杆端深度mm": [y0, y1], "墙杆分段端点mm": [y0, g["water"], y1]}

    need(known(x["source"]) and known(x["combination"]), "给出实际荷载出处和工况")
    g = dimensions(x["geometry"])
    points = x["points"]
    result = integrate(points)
    y0, y1 = g["中心线杆端深度mm"]
    for z in g["墙杆分段端点mm"] + x.get("layer_breaks_mm", []):
        if y0 <= z <= y1:
            need(
                any(math.isclose(y, (z - y0) / 1000, abs_tol=1e-7) for y, _ in points),
                "缺水位或层界折点或轴线端点",
            )
    need(
        math.isclose(points[-1][0], (y1 - y0) / 1000, abs_tol=1e-7),
        "杆长和中心线不一致",
    )
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("input", type=Path)
    args = cli.parse_args()
    try:
        print(json.dumps(check(load(args.input)), ensure_ascii=False, indent=2))
    except Exception as e:
        cli.error(str(e))
