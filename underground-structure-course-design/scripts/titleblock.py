"""图框、标题栏与比例。DXF 使用纸面毫米，图签固定 170 × 45。"""

import json
import re
from collections import Counter
from pathlib import Path

import ezdxf
from course import need, number
from ezdxf.enums import TextEntityAlignment

TEMPLATE = Path(__file__).resolve().parents[1] / "assets/titleblock.json"

# 图框与图签墨线常量（纸面 mm，明显细于钢筋线：分布筋 0.39 mm、主筋/拉筋环 0.58 mm）
FRAME_OUTER_WIDTH = 0.16   # 外裁切框（DXF 线宽 0.25 mm）
FRAME_INNER_WIDTH = 0.28   # 内图框与图签外框（DXF 线宽 0.50 mm）
FRAME_GRID_WIDTH = 0.18    # 图签内部分隔线（DXF 线宽 0.35 mm）
FRAME_LAYER_LW = 35
TITLE_LAYER_LW = 18


def scales(views):
    need(isinstance(views, dict) and views, "缺实际视图比例")
    need(
        all(
            re.fullmatch("[一-龥A-Z0-9-]{1,10}", n) and number(x) and x > 0
            for n, x in views.items()
        ),
        "视图名称或比例不符",
    )
    ratios = [f"1:{x:g}" for x in views.values()]
    labels = "；".join(n + r for n, r in zip(views, ratios))

    def cost(v):
        return sum(0.55 if ord(c) < 128 else 1.1 for c in v) * 0.87 * 3.3

    if cost(labels) > 66:
        labels = "；".join(dict.fromkeys(ratios))
    need(cost(labels) <= 66, "比例过多，需在固定格内重新排字，不能删比例")
    return labels


def stamp(m, w, h, title, views, *, blank=False):
    need(w >= 200 and h >= 85 and m.doc.units == 4, "图签要求毫米纸面和足够空间")
    need(
        not any(e.dxf.layer in ("FRAME", "TITLE") for e in m),
        "不能叠加图签，请在空白框层开始",
    )
    data = json.loads(TEMPLATE.read_text(encoding="utf8"))
    d = m.doc
    for layer, lw in [("FRAME", FRAME_LAYER_LW), ("TITLE", TITLE_LAYER_LW)]:
        if layer not in d.layers:
            d.layers.add(layer)
        d.layers.get(layer).dxf.lineweight = lw
    if "SONG" not in d.styles:
        d.styles.add("SONG", font="simsun.ttc").set_extended_font_data("SimSun")
    need(d.styles.get("SONG").dxf.font == "simsun.ttc", "SONG 字体定义冲突")
    need(0 < len(title) <= 26 and not re.search(r"[\n\r]", title), "图名长度异常")
    scale = "[实际比例]" if blank else scales(views)

    def xy(x, y):
        return (x + (w - 420 if x > 10 else 0), y + (h - 297 if y > 55 else 0))

    for points, close, lw in data["polylines"]:
        cw = FRAME_INNER_WIDTH if lw >= 50 else FRAME_OUTER_WIDTH
        m.add_lwpolyline(
            [xy(*pt) for pt in points],
            close=close,
            dxfattribs={"layer": "FRAME", "lineweight": lw, "const_width": cw},
        )
    for x, y, u, v, lw in data["lines"]:
        m.add_lwpolyline(
            [xy(x, y), xy(u, v)],
            close=False,
            dxfattribs={
                "layer": "FRAME",
                "lineweight": lw,
                "const_width": FRAME_GRID_WIDTH,
            },
        )
    for x, y, height, width, t in data["text"]:
        m.add_text(
            ""
            if (not blank and t in ("[学号]", "[制图人]", "[审核人]"))
            else t.format(title=title, scale=scale),
            height=height,
            dxfattribs={"layer": "TITLE", "style": "SONG", "width": width},
        ).set_placement(xy(x, y), align=TextEntityAlignment.MIDDLE_CENTER)

    group = d.groups.get("TITLE_BLOCK")
    if group is None:
        group = d.groups.new("TITLE_BLOCK")
    group.set_data(
        [
            e
            for e in m
            if e.dxf.layer == "TITLE"
            or (
                e.dxf.layer == "FRAME"
                and (
                    e.dxf.lineweight == 35
                    or (
                        e.dxftype() == "LWPOLYLINE"
                        and e.closed
                        and e.dxf.lineweight == 50
                    )
                )
            )
        ]
    )


def signature(e):
    a = e.dxf
    k = (e.dxftype(), a.layer, a.lineweight, a.color, a.linetype, a.get("invisible", 0))
    if e.dxftype() == "LINE":
        return (*k, *a.start, *a.end)
    if e.dxftype() == "LWPOLYLINE":
        return (*k, e.closed, a.const_width, *[tuple(pt) for pt in e.get_points()])
    if e.dxftype() == "TEXT":
        return (
            *k,
            *a.insert,
            *a.align_point,
            a.style,
            a.text,
            a.halign,
            a.valign,
            a.width,
            a.height,
            a.rotation,
            a.oblique,
            a.text_generation_flag,
        )
    return k


def verify(d, sheet, title, views):
    ref = ezdxf.new("R2013", units=4)
    stamp(ref.modelspace(), *sheet, title, views)
    m = d.modelspace()
    source = Counter(signature(e) for e in ref.modelspace())
    actual = Counter(signature(e) for e in m if e.dxf.layer in ("FRAME", "TITLE"))
    need(source == actual, "图框、图签坐标、比例、字段或脱敏不符")
    style = d.styles.get("SONG")
    need(
        style.dxf.font == "simsun.ttc"
        and style.get_extended_font_data() == ("SimSun", False, False)
        and style.dxf.width == 1,
        "图签字体已改",
    )
    for name, lw in [("FRAME", FRAME_LAYER_LW), ("TITLE", TITLE_LAYER_LW)]:
        layer = d.layers.get(name)
        need(
            layer.is_on()
            and not layer.is_frozen()
            and layer.dxf.lineweight == lw
            and layer.dxf.color == 7
            and layer.dxf.plot,
            "图签图层不可用",
        )
    for e in d.query("TEXT MTEXT"):
        if e.dxf.layer == "TITLE" or not e.plain_text():
            continue
        for ratio in re.findall(r"(?<!\d)1\s*[:：]\s*(\d+(?:\.\d+)?)", e.plain_text()):
            need(float(ratio) in views.values(), "图内出现图签未列比例 1:" + ratio)
    for e in m:
        if e.dxftype() in ("TEXT", "MTEXT") and e.dxf.layer != "TITLE":
            x, y, _ = e.dxf.insert
            need(
                not (sheet[0] - 180 <= x <= sheet[0] - 10 and 10 <= y <= 55),
                "图签被额外文字覆盖",
            )
    return scales(views)


if __name__ == "__main__":
    import argparse

    from course import load

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("output", type=Path)
    a = parser.parse_args()
    plan = load(a.plan)
    need(
        not a.output.exists() and a.output.suffix.lower() == ".dxf",
        "请另取未使用的 DXF 文件名",
    )
    d = ezdxf.new("R2013", units=4)
    stamp(d.modelspace(), *plan["sheet_mm"], plan["title"], plan["views"])
    d.saveas(a.output)
    print(
        verify(ezdxf.readfile(a.output), plan["sheet_mm"], plan["title"], plan["views"])
    )
