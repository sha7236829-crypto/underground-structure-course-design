"""配筋平面、立面与拉筋剖面。下标对应本人已确认的主筋中心。"""

import math

import cad
from course import known, need, number
from detail import series, spec, tie_spec


def distribution(ys, scale, mode, zones):
    need(mode in ("auto", "full", "sample", "mixed"), "分布筋模式不明")
    n = len(ys)
    gap = (ys[1] - ys[0]) / scale
    if mode == "auto":
        mode = (
            "full"
            if gap >= 2.5 and n <= 48
            else "mixed"
            if gap >= 1.5 and len(zones) > 1
            else "sample"
        )
    if mode == "full":
        return mode, list(range(n))
    picks = {0, (n - 1) // 4, n // 2, 3 * (n - 1) // 4, n - 1}
    if mode == "mixed":
        for x in [0, *[z["end_mm"] for z in zones]]:
            k = min(range(n), key=lambda i: abs(ys[i] - x))
            picks.update(range(max(0, k - 1), min(n, k + 2)))
    return mode, sorted(picks)


from hooks import hook_angle, hook_note


def pattern(v):
    groups = []
    faces = v["faces"]
    if not any(z["spec"] for z in v["zones"]):
        need(
            known(v.get("no_ties_reason")),
            "请确认拉筋构造；确实无拉筋时注明 no_ties_reason",
        )
        return groups
    for z in v["zones"]:
        if not z["spec"]:
            continue
        diameter, pitch, cross_pitch = tie_spec(z["spec"])
        first = z.get("first_mm")
        tail = z.get("tail_mm")
        rows = z.get("rows")
        span = z["end_mm"] - z["start_mm"]
        need(
            number(first)
            and 0 <= first < min(pitch, span)
            and number(tail)
            and tail > 0,
            "补齐拉筋区首排和弯钩直段",
        )
        need(
            isinstance(rows, list) and rows and all(type(k) == int and k for k in rows),
            "每区填写带方向的主筋序号 rows",
        )
        need(len({abs(k) for k in rows}) == len(rows), "拉筋重复定位")
        allxs = [series(v["strip_mm"], f["along_first_mm"], f["along"]) for f in faces]
        radii = [spec(f["along"])[0] / 2 + diameter / 2 for f in faces]
        for f, r in zip(faces, radii):
            need(
                f["along_depth_mm"] - r - diameter / 2 >= v["cover_mm"] - 1e-6,
                "弯钩外缘与保护层不符",
            )
            need(
                f["across_depth_mm"] > f["along_depth_mm"],
                "当前钩型须主筋在外，异形配筋需另绘",
            )
        angle = hook_angle(z)
        gap = v["thickness_mm"] - sum(f["along_depth_mm"] for f in faces)
        need(
            2 * tail * (1 if angle == 180 else 1 / math.sqrt(2)) < gap,
            "弯钩直段与对面冲突",
        )

        def align(rows):
            hooks = []
            need(
                isinstance(rows, list)
                and rows
                and all(type(n) == int and n for n in rows)
                and len(set(map(abs, rows))) == len(rows),
                "拉筋行应为非重复主筋序号",
            )
            for k in rows:
                i = abs(k) - 1
                need(i < len(allxs[0]), "拉筋没有对应主筋")
                sign = 1 if k > 0 else -1
                x0 = allxs[0][i]
                shaft = x0 - sign * radii[0]
                mates = [
                    x
                    for x in allxs[1]
                    if math.isclose(x - sign * radii[1], shaft, abs_tol=1e-6, rel_tol=0)
                ]
                cycle = math.lcm(*[spec(f["along"])[1] for f in faces])
                need(
                    len(mates) == 1,
                    f"{z['name']} 第{k}号切点不合，周期 {cycle} mm；对面需筋心 {shaft + sign * radii[1]:g} mm。A 保留配筋复核定位；B 复算后改筋；C 另绘有依据的连接节点。禁止自动改筋",
                )
                centers = [x0, mates[0]]
                shafts = [shaft, shaft]
                tip = [
                    x + sign * (r if angle == 180 else (r + tail) / math.sqrt(2))
                    for x, r in zip(centers, radii)
                ]
                low = min(shafts + tip) - diameter / 2
                high = max(shafts + tip) + diameter / 2
                need(low >= 0 and high <= v["strip_mm"], "弯钩伸出板带")
                need(
                    all(low >= q["high"] or high <= q["low"] for q in hooks),
                    "相邻弯钩范围重叠，核对朝向和主筋号",
                )
                for xs, x, r in zip(allxs, centers, radii):
                    need(
                        all(
                            xx == x or abs(xx - x) > r * (1 + math.sqrt(2)) for xx in xs
                        ),
                        "弯钩与相邻主筋过近，需局部复核",
                    )
                hooks.append(
                    dict(
                        angle=angle,
                        low=low,
                        high=high,
                        side=sign,
                        x=centers,
                        rad=radii,
                        shaft=shafts[0],
                    )
                )
            if cross_pitch:
                pos = sorted(q["shaft"] for q in hooks)
                need(
                    len(pos) >= 2
                    and all(
                        math.isclose(b - a, cross_pitch, abs_tol=1e-6)
                        for a, b in zip(pos, pos[1:])
                    ),
                    "拉筋横向切点间距不符合双向规格",
                )
            return hooks

        hooks = align(rows)
        alternate = align(z["alternate_rows"]) if "alternate_rows" in z else None
        if alternate:
            need(
                cross_pitch > 0
                and not math.isclose(
                    min(q["shaft"] for q in alternate) % cross_pitch,
                    min(q["shaft"] for q in hooks) % cross_pitch,
                    abs_tol=1e-6,
                ),
                "梅花错排必须给横向节距且两排不能重合",
            )
        z0 = z["start_mm"] + first
        count = math.ceil((z["end_mm"] - z0) / pitch)
        need(0 < count <= 300, "拉筋数量异常")
        need(not alternate or count >= 2, "区间不足两排，无法表达错排")
        groups.append(
            dict(
                zone=z,
                hooks=hooks,
                alternate=alternate,
                stations=[z0 + i * pitch for i in range(count)],
            )
        )
    return groups


def draw_hook(m, hook, l, ys, scale, diameter, tail):
    sign = hook["side"]
    shaft = l + hook["shaft"] / scale
    pts = []
    for i, y in enumerate(ys):
        r = hook["rad"][i] / scale
        x = l + hook["x"][i] / scale
        up = 1 - 2 * i
        angle = hook["angle"]
        off = r if angle == 180 else r / math.sqrt(2)
        delta = 0 if angle == 180 else tail / scale / math.sqrt(2)
        rise = 0 if angle == 180 else off
        drop = tail / scale if angle == 180 else delta
        pts.extend(
            [
                (x + sign * (off + delta), y + up * (rise - drop), 0),
                (
                    x + sign * off,
                    y + up * rise,
                    sign * math.tan(math.radians(angle) / 4) if not i else 0,
                ),
                (shaft, y, 0 if not i else sign * math.tan(math.radians(angle) / 4)),
            ]
            if not i
            else [
                (shaft, y, sign * math.tan(math.radians(angle) / 4)),
                (x + sign * off, y + up * rise, 0),
                (x + sign * (off + delta), y + up * (rise - drop), 0),
            ]
        )
    return m.add_lwpolyline(
        pts,
        format="xyb",
        dxfattribs=dict(layer="REBAR", const_width=diameter / scale, lineweight=0),
    )


def leader(m, target, elbow, end):
    x, y = target
    dx, dy = elbow[0] - x, elbow[1] - y
    length = math.hypot(dx, dy)
    need(length > 1, "引线过短")
    ux, uy = dx / length, dy / length
    m.add_lwpolyline([target, elbow, end], dxfattribs={"layer": "DIM"})
    m.add_solid(
        [
            target,
            (x + 1.5 * ux - 0.28 * uy, y + 1.5 * uy + 0.28 * ux),
            (x + 1.5 * ux + 0.28 * uy, y + 1.5 * uy - 0.28 * ux),
        ],
        dxfattribs={"layer": "DIM"},
    )


def draw(m, v, p, s, ds, main, sec, text, line, box, dim, legend, names):
    wall = v["member"] == "侧墙"
    face1, face2, axis, start, end = names
    length, width, h, c = [
        v[k] for k in ("span_mm", "strip_mm", "thickness_mm", "cover_mm")
    ]
    grade = v.get("steel_grade", "")
    need(known(grade), "需要本人钢筋牌号 steel_grade")
    groups = pattern(v)
    sections = {}
    for g in groups:
        z = g["zone"]
        key = (
            z["spec"],
            tuple(z["rows"]),
            tuple(z.get("alternate_rows", [])),
            z["tail_mm"],
            hook_angle(z),
        )
        sections.setdefault(key, g)
        g["letter"] = "ABC"[list(sections).index(key)]
    panels = list(sections.values()) or [None]
    need(len(panels) <= 3, "剖面过多需另排")
    p["no_ties_reason"] = v.get("no_ties_reason", "") if not groups else ""
    p["hook_handles"] = []
    p["hook_rules"] = {}
    p["cuts"] = []
    p["review_boxes"] = {"notes": [10, 235, 240, 287]}
    p["plan_marks"] = []
    p["views"] = {"展开" if wall else "配筋平面": s}
    if v["views"] == "cut":
        p["views"]["竖剖" if wall else "纵剖"] = s
    p["views"]["剖面"] = ds
    if v.get("node"):
        p["views"]["节点"] = v["node"]["scale"]
    personal = v["layout"] == "personal"
    extra_x = max(0, (width / ds - 69) / 2)
    extra_y = max(0, (h / ds - 35) / 2)
    mark_radius = v.get("mark_radius_mm", 0.6)
    need(
        number(mark_radius) and 0.25 <= mark_radius <= 1.2,
        "位置圆纸面半径不在本工具显示范围内",
    )
    p["representation"] = {
        "位置圆纸面半径mm": mark_radius,
        "符号说明": "示意，不按直径量取",
        "视图": [],
    }
    p["extra_checks"] += [
        "位置圆为示意、代表性分布筋不代替实配根数",
        "梅花奇偶排、肢数与切点对应",
        "尺寸线、引线与字形放大核对",
        "原始计算与图面逐面板带面积 As（mm²）、保护层与锚固",
    ]
    p["steel_area_mm2_per_m"] = {
        f["name"] + key: round(
            math.pi * spec(f[key])[0] ** 2 * 250 / spec(f[key])[1], 3
        )
        for f in v["faces"]
        for key in ("along", "across")
    }
    p["extra_checks"] += [
        n + " 按规格折算 " + str(a) + " mm²（按1 m板带），核计算书"
        for n, a in p["steel_area_mm2_per_m"].items()
    ]

    combined = v["views"] == "combined"
    if personal:
        need(known(v.get("design_reason")), "先从定稿明确这组视图要解决什么问题")
        planpos = v.get("plan_centers", [])
        secpos = v.get("section_centers", [])
        need(
            len(planpos) == (1 if combined else 2) and len(secpos) == len(panels),
            "按实际展开数和独立剖面数布置中心点",
        )
        reserved = []
        for centers, dx, dy in [
            (planpos, max(43, width / s / 2 + 31) if wall else 108, 99 if wall else 48),
            (secpos, 82 + extra_x, 38 + extra_y),
        ]:
            for x0, y0 in centers:
                need(number(x0) and number(y0), "中心点须为纸面毫米数值")
                rect = (x0 - dx, y0 - dy, x0 + dx, y0 + dy)
                need(
                    rect[0] >= 11
                    and rect[1] >= 61
                    and rect[2] <= 409
                    and rect[3] <= 286
                    and cad.fits(rect, reserved, (420, 297), gap=1),
                    "视图区越界或拥挤，核尺寸并另选中心点",
                )
                reserved.append(rect)
        p["section_bounds"] = [
            min(x for x, y in secpos) - 82 - extra_x,
            297 - max(y for x, y in secpos) - 38 - extra_y,
            max(x for x, y in secpos) + 82 + extra_x,
            297 - min(y for x, y in secpos) + 38 + extra_y,
        ]
    along = "竖向" if wall else "跨向"
    across = "水平" if wall else "纵向"
    a = length / s
    ex = v.get("ends_mm", [0, 0])
    need(
        len(ex) == 2
        and all(number(x) and x >= 0 for x in ex)
        and (length + sum(ex)) / s <= (145 if wall else 187),
        "端部尺寸超限，请改主图比例",
    )
    if any(ex):
        need(known(v.get("anchor_note")), "端部延伸须配实际锚固说明")
    for i, f in enumerate(v["faces"]):
        if combined and i:
            continue
        cut = i == 1 and v["views"] == "cut"
        side = h if cut else width
        b = side / s
        need(7 <= b <= (46 if wall else 32), "带宽过大或剖面过窄，请改比例")
        x, y = (main + (-54 if not i else 54), 165) if wall else (main, 220 - 100 * i)

        if personal:
            x, y = planpos[i]
        wall_mid = x
        p["review_boxes"][f"plan{i + 1}"] = [
            x - (43 if wall else 108),
            297 - y - (98 if wall else 47),
            x + (43 if wall else 108),
            297 - y + (98 if wall else 47),
        ]
        face_label = ("内外侧" if wall else "上下层") if combined else f["name"]

        def pt(u, t):
            return (
                (x - b / 2 + t / s, y - a / 2 + u / s)
                if wall
                else (x - a / 2 + u / s, y - b / 2 + t / s)
            )

        heading = (
            ("竖剖" if wall else "纵剖")
            if cut
            else face_label + ("展开图" if wall else "配筋平面图")
        )
        text(
            x,
            y + 90 if wall else y + 42,
            v["member"] + heading + f"（{width / 1000:g} m带）  1:{s:g}",
            3.25,
            100,
        )
        lo, hi = -ex[0], length + ex[1]
        if v.get("break_lines", True) and not cut:
            # 折断标记向外，表示板带继续延伸；净段边界不当作锚固终点。
            for t, sg in [(0, -1), (side, 1)]:
                mid = length * 0.42
                pts = [
                    pt(lo, t),
                    pt(mid - 2 * s, t),
                    pt(mid - s, t + sg * s),
                    pt(mid, t),
                    pt(mid + s, t + sg * s),
                    pt(mid + 2 * s, t),
                    pt(hi, t),
                ]
                m.add_lwpolyline(pts, dxfattribs={"layer": "STRUCT", "lineweight": 25})
            for u in (lo, hi):
                line(pt(u, 0), pt(u, side), "STRUCT")
        else:
            box(*pt(lo, 0), *pt(hi, side))
        if not cut and not wall:
            for left, right in [(lo, 0), (length, hi)]:
                if right - left >= 2 * s:
                    for j in range(1, int((right - left) / (1.5 * s)) + 1):
                        xx = left + j * 1.5 * s
                        line(
                            pt(xx, 0),
                            pt(min(xx + width, right), min(width, right - xx)),
                            "DIM",
                        )
        for j, k in enumerate(ex):
            if k:
                line(pt(j * length, 0), pt(j * length, side), "STRUCT")
        if i == 0:
            for k in range(3):
                a0 = pt((k - 0.05) * length / 3, 0)
                a1 = pt((k + 1.05) * length / 3, side)
                p["review_boxes"][f"part{k}"] = [
                    max(0, a0[0] - 7),
                    max(0, 297 - a1[1] - 9),
                    min(420, a1[0] + 7),
                    min(297, 297 - a0[1] + 9),
                ]
        if cut:
            for j, layer in enumerate(v["faces"]):

                def z(k):
                    t = layer[k + "_depth_mm"]
                    return t if (j == 0) == wall else h - t

                line(pt(lo, z("along")), pt(hi, z("along")), "REBAR")
                for off in series(length, layer["across_first_mm"], layer["across"]):
                    m.add_circle(
                        pt(off, z("across")),
                        spec(layer["across"])[0] / 2 / s,
                        dxfattribs={"layer": "REBAR"},
                    )
            # 纵向投影不虚构未被剖到的弯钩，实际钩形以垂直主筋的剖切为准。
            if groups:
                if wall:
                    text(x + 27, y + 76, "钩形见横切剖面", 2.2, 30)
                else:
                    text(x, y + 14, "分区拉筋弯钩见横切剖面", 2.45)
        else:
            xs = series(width, f["along_first_mm"], f["along"])
            for off in xs:
                line(pt(lo, off), pt(hi, off), "REBAR")
            # 平面只在代表位置画横向筋，具体间距见引注。
            ys = series(length, f["across_first_mm"], f["across"])
            mode, picks = distribution(ys, s, v.get("distribution", "auto"), v["zones"])
            pitch = min(ys[j] - ys[i] for i, j in zip(picks, picks[1:])) / s
            need(pitch >= 1.2, "示意线仍过密，需换比例或局部图")
            p["representation"]["视图"].append(
                dict(
                    面=f["name"],
                    主筋=len(xs),
                    本带分布筋=len(ys),
                    表达=mode,
                    绘制根数=len(picks),
                    纸面最小净分隔参考mm=round(pitch, 3),
                )
            )
            for j in picks:
                m.add_line(
                    pt(ys[j], 0),
                    pt(ys[j], side),
                    dxfattribs={"layer": "REBAR", "lineweight": 13},
                )
            for g in groups:
                # 第一个展开面标注真实剖切排，错排时只标首排类型。
                stations = g["stations"]
                chosen = min(
                    range(0, len(stations), 2 if g["alternate"] else 1),
                    key=lambda k: abs(stations[k] - length * 0.31),
                )
                for row_idx, u in enumerate(stations):
                    row = (
                        g["alternate"] if row_idx % 2 and g["alternate"] else g["hooks"]
                    )
                    for hook in row:
                        mark = m.add_circle(
                            pt(u, hook["x"][i]),
                            mark_radius,
                            dxfattribs={"layer": "REBAR"},
                        )
                        p["plan_marks"].append(mark.dxf.handle)
                    if i == 0 and row_idx == chosen:
                        # 观察方向：板向左、墙向上；剖面横轴对应带宽正向。
                        tip = pt(u, side + 2 * s)
                        before = pt(u + (4 if not wall else -4) * s, side + 2 * s)
                        arrow = m.add_line(
                            before, tip, dxfattribs={"layer": "DIM", "lineweight": 35}
                        )
                        wing = m.add_line(
                            pt(u, side),
                            tip,
                            dxfattribs={"layer": "DIM", "lineweight": 35},
                        )
                        dx, dy = (0, 1) if wall else (-1, 0)
                        pointer = m.add_solid(
                            [
                                tip,
                                (
                                    tip[0] - 1.6 * dx - 0.45 * dy,
                                    tip[1] - 1.6 * dy + 0.45 * dx,
                                ),
                                (
                                    tip[0] - 1.6 * dx + 0.45 * dy,
                                    tip[1] - 1.6 * dy - 0.45 * dx,
                                ),
                            ],
                            dxfattribs={"layer": "DIM"},
                        )
                        label = text(*pt(u, side + 4.7 * s), g["letter"], 2.3)
                        tx, ty = tip
                        p["review_boxes"][f"cut_{len(p['cuts'])}"] = [
                            tx - 18,
                            297 - ty - 14,
                            tx + 18,
                            297 - ty + 14,
                        ]
                        p["cuts"].append(
                            dict(
                                arrow=arrow.dxf.handle,
                                wing=wing.dxf.handle,
                                pointer=pointer.dxf.handle,
                                label=label,
                                letter=g["letter"],
                                wall=wall,
                                axis=pt(u, 0)[int(wall)],
                                origin=pt(u, 0)[int(not wall)],
                                scale=s,
                                marks=p["plan_marks"][-len(row) :],
                            )
                        )

        tag = "纵剖" if cut else f["name"]
        if wall:
            if i == 0 and groups:
                for g in groups:
                    t = pt(
                        g["stations"][
                            2 * (len(g["stations"]) // 6)
                            if g["alternate"]
                            else len(g["stations"]) // 3
                        ],
                        g["hooks"][-1]["x"][i],
                    )
                    u = x + b / 2 + 17
                    leader(m, t, (u, t[1] - 3), (u + 13, t[1] - 3))
                    text(u + 6, t[1] - 0.4, g["letter"] + "区", 2.5, 18)
            dim(
                tag + axis,
                pt(0, 0),
                pt(length, 0),
                (x - b / 2 - 11, y),
                s,
                length,
                True,
            )
            dim(
                tag + ("厚度" if cut else "带宽"),
                pt(0, 0),
                pt(0, side),
                (x, y - a / 2 - 8),
                s,
                side,
            )
            text(x, y + 79, "内侧   /   外侧" if cut else end, 2.45)
            text(x, y - 88, start, 2.45)
            legend(x, y - 96, face_label + along, f["along"], f["source"], 87)
        else:
            dim(tag + axis, pt(0, 0), pt(length, 0), (x, y - b / 2 - 17), s, length)
            dim(
                tag + ("厚度" if cut else "带宽"),
                pt(0, side),
                pt(0, 0),
                (x - a / 2 - 11, y),
                s,
                side,
                True,
            )
            for j, k in enumerate(ex):
                if k:
                    u = [0, length][j]
                    dim(
                        tag + ["左端", "右端"][j],
                        pt(u, 0),
                        pt([lo, hi][j], 0),
                        (x, y - b / 2 - 17),
                        s,
                        k,
                    )
            if not cut:

                def plan_note(xc, yc, role, bar, source, target):
                    key = text(xc, yc, role + "  " + grade + " " + bar, 2.34, 56)
                    if role not in p["bars"]:
                        p["bars"][role] = dict(handle=key, spec=bar, source=source)
                    side0 = 1 if xc > target[0] else -1
                    leader(
                        m,
                        target,
                        (xc - side0 * 21, yc - 2.6),
                        (xc + side0 * 21, yc - 2.6),
                    )

                plan_note(
                    x + 73,
                    y + 33,
                    face_label + along,
                    f["along"],
                    f["source"],
                    pt(length * 0.82, xs[-1]),
                )
                plan_note(
                    x + 25,
                    y + 22,
                    face_label + across,
                    f["across"],
                    f["source"],
                    pt(ys[len(ys) // 2], side * 0.65),
                )
                for gi, g in enumerate(panels[:2] if groups else []):
                    zone = g["zone"]
                    mark = pt(
                        g["stations"][
                            2 * (len(g["stations"]) // 6)
                            if g["alternate"]
                            else len(g["stations"]) // 3
                        ],
                        g["hooks"][-1]["x"][i],
                    )
                    role = g["letter"] + "区拉筋"
                    plan_note(
                        x - 77 + gi * 52,
                        y + 33 - gi * 11,
                        role,
                        zone["spec"],
                        zone["source"],
                        mark,
                    )
            else:
                text(x, y + 25, "上面 / 下面    " + start + " 至 " + end, 2.6)
            if i == 0 and groups:
                text(
                    x + 56 if combined else x,
                    y - 42,
                    "○  拉筋位置示意    各区间距及肢数见对应剖面",
                    2.5,
                )
            if i == 1 and not combined:
                text(
                    x - (48 if combined else 20),
                    y - 42,
                    v.get("anchor_note") or "端部连接待核",
                    2.5,
                    106 if combined else 158,
                )
                if any(ex):
                    leader(m, pt(lo, 0), (x - 95, y - 45), (x - 40, y - 45))
        if len(v["zones"]) > 1:
            for idx, z0 in enumerate(v["zones"]):
                first, last = z0["start_mm"], z0["end_mm"]
                need((last - first) / s >= 10, "分区过密，需改比例")
                g = next((g for g in groups if g["zone"] is z0), None)
                letter = g["letter"] if g else str(idx + 1)
                key = tag + "分区" + str(idx + 1)
                if wall:
                    dim(
                        key,
                        pt(first, side),
                        pt(last, side),
                        (x + b / 2 + 9, y),
                        s,
                        last - first,
                        True,
                    )
                    text(x + b / 2 + 14, pt((first + last) / 2, 0)[1], letter, 2.5)
                else:
                    dim(
                        key,
                        pt(first, 0),
                        pt(last, 0),
                        (x, y - b / 2 - 8),
                        s,
                        last - first,
                    )
                    ww = (last - first) / s
                    tagtext = letter + " " + z0["name"] if ww >= 25 else letter
                    text(
                        pt((first + last) / 2, 0)[0],
                        y - b / 2 - 2.6,
                        tagtext,
                        2.2,
                        ww - 1,
                    )
    # 按真实分区逐种剖切。两端相同时共用一个剖面。
    tall = h / ds
    need(
        (personal and width / ds <= 132 and tall <= 70)
        or (width / ds <= 69 and (tall <= 32 if len(panels) > 2 else tall <= 39)),
        "剖面放不下，请改剖面比例",
    )
    for j, g in enumerate(panels):
        letter = "ABC"[j]
        cy = (
            [212, 145, 78][j]
            if len(panels) == 3
            else [212, 128][j]
            if len(panels) == 2
            else 202
        )
        if len(panels) == 3:
            cy += 14
        if personal:
            sec, cy = secpos[j]
        cx = sec - 34
        l, r = cx - width / ds / 2, cx + width / ds / 2
        bot, top = cy - tall / 2, cy + tall / 2
        role = "、".join(x["zone"]["name"] for x in groups if x["letter"] == letter)
        if g and g["alternate"]:
            role += "  梅花错排（图示首排）"
        text(
            sec,
            cy + max(22, tall / 2 + 6),
            f"{letter}  {role}配筋剖面  1:{ds:g}",
            2.9,
            159,
        )
        p["review_boxes"]["section_" + letter] = [
            sec - 82 - extra_x,
            297 - cy - 38 - extra_y,
            sec + 82 + extra_x,
            297 - cy + 38 + extra_y,
        ]
        for yy in [top, bot]:
            line((l, yy), (r, yy), "STRUCT")
        for xx in (l, r):
            m.add_lwpolyline(
                [
                    (xx, bot),
                    (xx, cy - 1.7),
                    (xx + 0.9, cy - 0.8),
                    (xx - 0.9, cy + 0.8),
                    (xx, cy + 1.7),
                    (xx, top),
                ],
                dxfattribs={"layer": "STRUCT"},
            )
        ys = []
        centers = []
        dist = []
        for i, f in enumerate(v["faces"]):
            y0 = bot if i else top
            sign = 1 if i else -1
            y1 = y0 + sign * f["along_depth_mm"] / ds
            y2 = y0 + sign * f["across_depth_mm"] / ds
            ys.append(y1)
            dist.append(y2)
            for off in series(width, f["along_first_mm"], f["along"]):
                m.add_circle(
                    (l + off / ds, y1),
                    spec(f["along"])[0] / 2 / ds,
                    dxfattribs={"layer": "REBAR"},
                )
            centers.append((l + off / ds, y1))
            m.add_lwpolyline(
                [(l, y2), (r, y2)],
                dxfattribs={"layer": "REBAR", "const_width": spec(f["across"])[0] / ds},
            )
        dim(letter + "厚度", (l, bot), (l, top), (l - 6, cy), ds, h, True)
        dim(letter + "带宽", (l, bot), (r, bot), (cx, bot - 7), ds, width)
        callouts = [
            (centers[0], face1 + along, v["faces"][0]["along"]),
            ((r, dist[0]), "水平筋" if wall else "分布筋", v["faces"][0]["across"]),
        ]
        if g:
            z = g["zone"]
            diameter = tie_spec(z["spec"])[0]
            for hook in g["hooks"]:
                e = draw_hook(m, hook, l, ys, ds, diameter, z["tail_mm"])
                p["hook_handles"].append(e.dxf.handle)
                p["hook_rules"][e.dxf.handle] = dict(
                    angle=hook_angle(z),
                    tail=z["tail_mm"],
                    scale=ds,
                    letter=letter,
                    offset=hook["x"][0],
                    left=l,
                )
            text(sec, bot - 12, hook_note(z), 2.35, 154)
            shaft = max(q["shaft"] for q in g["hooks"])
            callouts.append(
                (
                    (l + shaft / ds, cy),
                    (
                        str(len(g["hooks"]))
                        + (
                            "/" + str(len(g["alternate"]))
                            if g["alternate"] and len(g["alternate"]) != len(g["hooks"])
                            else ""
                        )
                        + "肢拉筋"
                    ),
                    z["spec"],
                )
            )
        if v["faces"][1]["across"] != v["faces"][0]["across"]:
            callouts.append(((r, dist[1]), face2 + across, v["faces"][1]["across"]))
        callouts.append((centers[1], face2 + along, v["faces"][1]["along"]))
        for k, (target, txt, bar) in enumerate(callouts):
            y = cy + ((len(callouts) - 1) / 2 - k) * 8.2
            leader(m, target, (sec + 6 + extra_x, y), (sec + 11 + extra_x, y))
            handle = text(
                sec + 40 + extra_x, y, txt + "  " + grade + " " + bar, 2.42, 63
            )
            if g and txt.endswith("肢拉筋"):
                key = g["zone"]["name"]
                need(key not in p["bars"], "区名与配筋角色重名，请更明确地命名")
                p["bars"][key] = dict(
                    handle=handle, spec=z["spec"], source=z["source"], display=txt
                )
        if g:
            for equiv in groups:
                zone = equiv["zone"]
                if equiv["letter"] == letter and zone["name"] != key:
                    p["bars"][zone["name"]] = {
                        **p["bars"][key],
                        "source": zone["source"],
                        "shared_with": key,
                    }
        if len(panels) < 3 or personal:
            text(
                sec,
                cy - 35 - extra_y,
                "保护层 c=" + str(c) + " mm（至最外层钢筋）",
                2.45,
            )
    if personal and len(panels) == 1 and extra_y > 0 and secpos[0][1] >= 178 and wall:
        for idx, f in enumerate(v["faces"]):
            xx = secpos[0][0]
            text(
                xx,
                99 - idx * 10,
                f"{f['name']}  {along}筋 {f['along']}     {across}筋 {f['across']}     筋心距面 {f['along_depth_mm']:g} mm",
                2.65,
                170,
            )
        text(xx, 76, "○  拉筋位置为放大示意    水平筋间距按标注核对", 2.55, 180)
    if (
        wall
        and groups
        and not (personal and len(panels) == 1 and extra_y > 0 and secpos[0][1] >= 178)
    ):
        text(
            wall_mid if personal else main,
            planpos[-1][1] - 76 if personal else 90,
            "○  拉筋位置示意",
            2.35,
        )
    if len(panels) == 1 and not personal:
        for i, f in enumerate(v["faces"]):
            yy = 150 - i * 16
            for k, label in [("along", along), ("across", across)]:
                key = f["name"] + label
                legend(
                    sec + (-39 if k == "along" else 39),
                    yy,
                    "剖面" + key if key in p["bars"] else key,
                    f[k],
                    f["source"],
                    73,
                )
        text(sec, 106, "各面规格与间距见上表", 2.6)
        text(sec, 92, "首筋中心偏距按本人定位表复核", 2.5)
    for f in v["faces"]:
        for k, label in [("along", along), ("across", across)]:
            key = f["name"] + label
            if key not in p["bars"]:
                target = f[k]
                choices = [
                    e
                    for e in m.query("TEXT")
                    if e.dxf.text.count("@") == 1
                    and target in e.dxf.text
                    and (
                        key in e.dxf.text
                        or (
                            k == "across"
                            and ("分布筋" in e.dxf.text or "水平筋" in e.dxf.text)
                        )
                    )
                ]
                need(choices, "配筋文字无映射")
                q = choices[-1]
                if any(z["handle"] == q.dxf.handle for z in p["bars"].values()):
                    continue
                p["bars"][key] = dict(
                    handle=q.dxf.handle,
                    spec=target,
                    source=f["source"],
                    display=q.dxf.text.split()[0],
                )
