"""按学生确定的两面正交连续配筋画净段工作底图。不得用于反推设计。"""

import math
import re

try:
    import cad
except ImportError as exc:
    raise SystemExit(
        f"{exc}。当前仅可整理示意，请在技能根目录运行 python run.py doctor \"项目目录\"（替换为实际路径），不得声称已完成 DXF。"
    )

from course import known, need, number

# 构件混凝土轮廓线墨线常量（纸面 mm，明显细于钢筋线 0.39/0.58 mm）
STRUCT_LINE_WIDTH = 0.25

MEMBERS = {
    "顶板": ("上面", "下面", "净跨", "左墙内面", "右墙内面"),
    "底板": ("上面", "下面", "净跨", "左墙内面", "右墙内面"),
    "侧墙": ("内侧", "外侧", "净高", "底板顶面", "顶板底面"),
}


def tie_spec(t):
    need(
        isinstance(t, str) and re.fullmatch(r"Φ[1-9]\d*@[1-9]\d*(?:×[1-9]\d*)?", t),
        "拉筋格式 Φ直径@沿程间距 或 Φ直径@沿程间距×带宽间距",
    )
    base, _, step = t.partition("×")
    return (*spec(base), int(step or 0))


def spec(t):
    m = re.fullmatch(r"Φ([1-9]\d*)@([1-9]\d*)", t)
    need(m, "规格请写 Φ直径@间距")
    return tuple(map(int, m.groups()))


def series(length, start, t):
    dia, pitch = spec(t)
    need(
        number(start) and dia / 2 <= start < pitch and dia < pitch,
        "核对首筋中心偏距、直径与间距",
    )
    n = math.floor((length - start - dia / 2) / pitch) + 1
    need(2 <= n <= 300, "区间配筋根数异常或需改用局部放大")
    return [start + i * pitch for i in range(n)]


def validate(v):
    need(v["member"] in MEMBERS, "选择 顶板 / 底板 / 侧墙")
    need(v["layout"] in ("personal", "detail-left", "detail-right"), "确认详图区位置")
    need(v["sheet_mm"] == [420, 297], "此模块只支持 A3 横向，其他图幅用独立方案")
    for k in ["revision", "source", "material", "zone_basis"]:
        need(known(v[k]), "请填写 " + k)
    need(
        isinstance(v["notes"], list)
        and 1 <= len(v["notes"]) <= 3
        and all(known(s) for s in v["notes"]),
        "补充锚固、连接和构造说明",
    )
    for k in ("span_mm", "strip_mm", "thickness_mm", "cover_mm"):
        need(type(v[k]) == int and v[k] > 0, k + " 应为正整数毫米")
    length, width, h, c = [
        v[k] for k in ("span_mm", "strip_mm", "thickness_mm", "cover_mm")
    ]
    need(
        v.get("views") in ("two-faces", "cut", "combined"), "请依据两面实际布置选择表达"
    )
    names = MEMBERS[v["member"]]
    need(
        [f["name"] for f in v["faces"]] == list(names[:2]),
        "两面顺序应为 " + str(names[:2]),
    )
    if v["views"] == "combined":
        a, b = v["faces"]
        need(
            v["layout"] == "personal"
            and all(
                a[k] == b[k]
                for k in (
                    "along",
                    "across",
                    "along_first_mm",
                    "across_first_mm",
                    "along_depth_mm",
                    "across_depth_mm",
                )
            ),
            "两面数据不同不得合并，合并图须自行排版",
        )
    maxdepth = []
    for f in v["faces"]:
        need(known(f["source"]), "补充该面计算依据")
        bounds = []
        for key, limit in [("along", width), ("across", length)]:
            d, _ = spec(f[key])
            depth = f[key + "_depth_mm"]
            need(number(depth) and depth - d / 2 >= c, "筋心深度与保护层冲突")
            bounds.append((depth - d / 2, depth + d / 2))
            series(limit, f[key + "_first_mm"], f[key])
        need(
            bounds[0][1] <= bounds[1][0] or bounds[1][1] <= bounds[0][0],
            "同面两方向钢筋实体相交",
        )
        maxdepth.append(max(x[1] for x in bounds))
    need(sum(maxdepth) < h, "两面配筋层相碰")
    need(isinstance(v["zones"], list) and len(v["zones"]) <= 3, "超出简版分区能力")
    end = 0
    for z in v["zones"]:
        need(
            z["start_mm"] == end
            and number(z["end_mm"])
            and end < z["end_mm"] <= length,
            "分区起止不连续",
        )
        end = z["end_mm"]
        need(
            known(z["source"]) and known(z["name"]) and known(z["note"]),
            "缺少分区名称、构造或依据",
        )
        if z["spec"] is not None:
            tie_spec(z["spec"])
    need(
        len({z["name"] for z in v["zones"]}) == len(v["zones"]),
        "请区分首端、中段、末端的名称",
    )
    need(not v["zones"] or end == length, "末区未覆盖净段")
    return names


def choose(length, space, requested=None, limit=None):
    if requested is not None:
        need(number(requested) and requested > 0, "比例无效")
        cap = space if limit is None else limit
        if length / requested <= cap:
            return requested
        raise ValueError("当前比例放不下，重选布局")
    for den in [5, 8, 10, 12, 15, 20, 25, 30, 35, 40, 50, 60, 75, 80, 100, 125, 150]:
        if length / den <= space:
            return den
    raise ValueError("当前比例放不下，重选布局")


def build(v):
    face1, face2, axis, start, end = validate(v)
    wall = v["member"] == "侧墙"
    length, width, h, c = [
        v[k] for k in ("span_mm", "strip_mm", "thickness_mm", "cover_mm")
    ]
    import titleblock
    import views

    ends = v.get("ends_mm", [0, 0])
    s = choose(
        max(
            (length + sum(ends)) / (137 if wall else 180), width / (42 if wall else 27)
        ),
        1,
        v.get("scale"),
        limit=max(
            (195 / 137) if wall else (350 / 180),
            (100 / 42) if wall else (90 / 27),
        ),
    )
    ds = choose(
        max(
            width / (130 if v["layout"] == "personal" else 63),
            h / (68 if v["layout"] == "personal" else 30),
        ),
        1,
        v.get("section_scale"),
        limit=max(240 / 130, 140 / 68) if v["layout"] == "personal" else 1,
    )
    need(length / s >= 55 and width / ds >= 25 and h / ds >= 8, "视图过小，需重新排图")
    need(
        all(spec(f[k])[1] / s >= 0.9 for f in v["faces"] for k in ("along",)),
        "主筋过密，先放大视图或合理缩短展示带，不改设计间距",
    )
    d = cad.new(v.get("font", "simhei.ttf"))
    m = d.modelspace()
    for layer, lw in [
        ("FRAME", titleblock.FRAME_LAYER_LW),
        ("STRUCT", 35),
        ("REBAR", 50),
        ("DIM", 18),
        ("TEXT", 18),
        ("TITLE", titleblock.TITLE_LAYER_LW),
    ]:
        d.layers.get(layer).dxf.lineweight = lw
    p = dict(
        member=v["member"],
        source=v["source"],
        sheet_mm=[420, 297],
        mode="cad",
        required=[],
        chosen=["分区表"] if v["zones"] else [],
        extra_checks=[
            v["profile"],
            "核锚固、端部连接与分区详图",
            "复测两面钢筋方向、层次、保护层及实绘根数",
        ],
        dimensions={},
        bars={},
    )
    cells = []

    def text(x, y, value, height=2.6, limit=130, layer="TEXT"):
        value = str(value)
        need(value.strip() and not re.search(r"[\r\n]", value), "空文字或换行")
        w = sum(1.12 if ord(i) > 255 else 0.65 for i in value) * height
        need(w <= limit, f"标注过长，请缩写或另设引注区：{value}")
        l, r = x - w / 2, x + w / 2
        need(9 < l < r < 411 and 9 < y < 288, "文字越框 " + value)
        for x0, y0, x1, y1, last in cells:
            need(
                r <= x0
                or l >= x1
                or y + height * 0.62 <= y0
                or y - height * 0.62 >= y1,
                "文字挤压 " + last + " / " + value,
            )
        cells.append((l, y - height * 0.62, r, y + height * 0.62, value))
        return cad.label(m, (x, y), value, height, layer).dxf.handle

    def line(a, b, layer="DIM"):
        if layer == "STRUCT":
            m.add_lwpolyline(
                [a, b],
                dxfattribs={
                    "layer": "STRUCT",
                    "lineweight": 35,
                    "const_width": STRUCT_LINE_WIDTH,
                },
            )
        else:
            m.add_line(a, b, dxfattribs={"layer": layer})

    def box(x, y, r, t, layer="STRUCT"):
        attrs = {"layer": layer}
        if layer == "STRUCT":
            attrs.update(lineweight=35, const_width=STRUCT_LINE_WIDTH)
        m.add_lwpolyline([(x, y), (r, y), (r, t), (x, t)], close=True, dxfattribs=attrs)

    def dim(name, x, y, pos, scale, value, vert=False):
        key = cad.measure(m, x, y, pos, scale, vert)
        p["dimensions"][name] = dict(
            handle=key, mm=value, scale=scale, source=v["source"]
        )

    def legend(x, y, role, bar, source, limit=70):
        key = text(x, y, role + "  " + bar, 2.6, limit)
        need(role not in p["bars"], "配筋标题重复 " + role)
        p["bars"][role] = dict(handle=key, spec=bar, source=source)

    main, sec = (122, 322) if v["layout"] == "detail-right" else (298, 98)
    views.draw(
        m,
        v,
        p,
        s,
        ds,
        main,
        sec,
        text,
        line,
        box,
        dim,
        legend,
        (face1, face2, axis, start, end),
    )
    p["title"] = v["member"] + "配筋图"
    titleblock.stamp(m, 420, 297, p["title"], p["views"])
    # 可选的个人局部节点。只使用给定轮廓、钢筋中心线和标注，不按示例猜构造。
    inset = v.get("node")
    if inset:
        need(known(inset["source"]) and known(inset["title"]), "节点缺少出处或标题")
        den = inset["scale"]
        need(number(den) and den > 0, "节点比例错误")
        line((117, 10), (117, 62), "DIM")
        text(63, 56, inset["title"] + f"   1:{den:g}", 2.7, 97)

        def nodepoint(q):
            need(len(q) == 2 and all(number(k) for k in q), "节点坐标错误")
            x, y = 16 + q[0] / den, 15 + q[1] / den
            need(16 <= x <= 111 and 15 <= y <= 51, "节点超出 95×36 mm 纸面，请单独排图")
            return x, y

        for group, layer in [("edges", "STRUCT"), ("bars", "REBAR")]:
            need(isinstance(inset[group], list) and inset[group], "缺节点轮廓或配筋")
            for row in inset[group]:
                pts = [nodepoint(q) for q in row]
                need(len(set(pts)) >= 2, "节点线段为空")
                attrs = {"layer": layer}
                if layer == "STRUCT":
                    attrs.update(lineweight=35, const_width=STRUCT_LINE_WIDTH)
                m.add_lwpolyline(pts, dxfattribs=attrs)
        need(inset["callouts"], "节点缺少引注")
        for a in inset["callouts"]:
            tip, elbow = map(nodepoint, (a["target"], a["elbow"]))
            need(known(a["label"]), "引注内容为空")
            tx, ty = nodepoint(a["at"])
            need(
                abs(ty - elbow[1]) < 0.01 and abs(tx - elbow[0]) >= 5,
                "引线转折后须留水平空间",
            )
            gap = min(abs(tx - elbow[0]), tx - 13, 114 - tx)
            text(tx, ty, a["label"], 2.3, gap * 2 - 2)
            edge = (
                tx - math.copysign(min(gap, 1 + 1.3 * len(a["label"])), tx - elbow[0]),
                ty,
            )
            line(tip, elbow)
            if edge != elbow:
                line(elbow, edge)
            m.add_circle(tip, 0.48, dxfattribs={"layer": "DIM"})
        p["extra_checks"].append("局部构造、连接路径和标注原件 " + inset["source"])
        text(138, 54, "设计说明", 2.8, 34)
    else:
        text(36, 54, "设计说明", 3.1, 46)
    text(194 if inset else 151, 54, v["material"], 2.8, 77 if inset else 177)
    for i, note in enumerate(v["notes"]):
        text(
            177 if inset else 124,
            43 - i * 9,
            f"{i + 1}.  " + note,
            2.6,
            112 if inset else 220,
        )
    if v["layout"] == "personal":
        p["design_reason"] = v["design_reason"]
        p["extra_checks"].append(
            "根据定稿复核所选视图的必要性和尺寸 " + v["design_reason"]
        )
    p["geometry"] = geometry(d)
    return d, p


def geometry(doc):
    out = {}
    for entity in doc.modelspace():
        if entity.dxf.layer not in ("REBAR", "STRUCT"):
            continue
        attr = entity.dxf
        if entity.dxftype() == "LINE":
            points = [*attr.start, *attr.end]
        elif entity.dxftype() == "CIRCLE":
            points = [*attr.center, attr.radius]
        elif entity.dxftype() == "LWPOLYLINE":
            points = [int(entity.closed), attr.const_width] + [
                c for pt in entity.get_points() for c in pt
            ]
        else:
            raise ValueError("出现未登记图元，请重新核实")
        out[attr.handle] = [
            attr.layer,
            entity.dxftype(),
            *[round(float(c), 6) for c in points],
        ]
    return out
